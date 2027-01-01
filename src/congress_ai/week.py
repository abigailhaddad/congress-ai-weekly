"""Collects one week's screened items: bills with actions, new bills, late-found bill text, committee
meetings, Congressional Record sections and CRS reports, plus the CBO estimates of the bills, and for the topics that
read them (`sources:` in config/<slug>.yaml) GAO legal decisions and ethics committee releases. No model is called here.

The week is Monday through Sunday, US Eastern dates (Congress.gov action dates and Record dates are
Eastern calendar dates; committee meeting times come in UTC and are converted).
"""
from __future__ import annotations

import datetime as dt
import re
import sys
from zoneinfo import ZoneInfo

from congress_common import actions, upcoming
from congress_common import congress as cc
from congress_common.upcoming import UPCOMING_DAYS, meeting_item  # noqa: F401

from . import cbo, crs, ethics, gao, pages, screen, sources
from .topics import active

EASTERN = ZoneInfo("America/New_York")
# Bill text dated this many days before the week, first seen this run, counts as found late. GovInfo dates a bill's text the
# day the bill was introduced and posts it days or weeks later (December 2026: half within about a week, the slowest 21
# days), and its list can leave a bill out one week and have it the next. At 14, such a bill was never read.
LATE_DAYS = 45

# Record granules that only list bills or cosponsors (the bills themselves are screened directly),
# or are page front matter. Counted in meta["excluded"], never silently dropped.
RECORD_SKIP_TITLES = {"PUBLIC BILLS AND RESOLUTIONS", "ADDITIONAL COSPONSORS", "ADDITIONAL SPONSORS",
                      "HOUSE OF REPRESENTATIVES", "SENATE", "DAILY DIGEST", "CONGRESSIONAL RECORD"}
RECORD_SKIP_CLASSES = {"DIGEST"}   # the Daily Digest summarizes the day; its meetings are covered directly

# ---- what each chamber did on a Record day, from the Daily Digest (day_session). A week whose every Record day was a
# Senate pro forma session and a short House session with no votes, with no committee meeting, is a recess week (recess):
# the email says so (Abigail, Dec 2, 2026: the Thanksgiving-week emails were "super thin" with no word why).
DIGEST_PREFIX = "Daily Digest/"
DIGEST_SENATE, DIGEST_HOUSE = DIGEST_PREFIX + "Senate", DIGEST_PREFIX + "House of Representatives"
DIGEST_COMMITTEES = ("Daily Digest/Senate Committee Meetings", "Daily Digest/House Committee Meetings")
SENATE_PRO_FORMA = re.compile(r"The\s+Senate\s+met\s+at\s.{0,40}?\bin\s+pro\s+forma\s+session", re.I)
HOUSE_NO_VOTES = re.compile(r"There\s+were\s+no\s+Yea\s+and\s+Nay\s+votes,\s+and\s+there\s+were\s+no\s+Recorded\s+votes", re.I)
HOUSE_HOURS = re.compile(r"The\s+House\s+met\s+at\s+([\d:]+\s*[ap]\.m\.)[^.]*?\s+and\s+adjourned\s+at\s+([\d:]+\s*[ap]\.m\.)", re.I)
NO_COMMITTEE_MEETINGS = re.compile(r"No\s+(?:committee\s+meetings|hearings)\s+were\s+held", re.I)
NEXT_MEETING = re.compile(r"Next\s+Meeting\s+of\s+the\s+(?:SENATE|HOUSE\s+OF\s+REPRESENTATIVES)\s+[^,]{1,30},\s*[A-Za-z]+day,\s*"
                          r"([A-Z][a-z]+)\s+(\d{1,2})")
BRIEF_MINUTES = 30   # a House session this short with no recorded vote is a pro forma one (Nov 24, 2026: 12:00 to 12:03)


def _clock(t: str) -> int | None:
    """'12 p.m.' / '10:30 a.m.' -> minutes after midnight."""
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.m\.", " ".join(t.split()), re.I)
    if not m:
        return None
    h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0)
    return h * 60 + int(m.group(2) or 0)


def day_session(day: str, gs: list[dict]) -> dict:
    """What the Daily Digest says each chamber did on a Record day: senate is "pro forma", "met" or None (no Senate
    section: it did not meet); house is "brief" (no recorded vote and under BRIEF_MINUTES), "met" or None; committees
    is True when a committee section lists a meeting. digest is False when the day's Record has no Daily Digest chamber
    section at all, which collect counts as a fetch error (the recess note would otherwise rest on nothing)."""
    by: dict[str, str] = {}
    for g in gs:
        if "-PgD" not in (g.get("granule_id") or ""):
            continue
        # a section can share a granule: "Daily Digest/Highlights + Senate" (Nov 19 and 30, 2026)
        for part in (g.get("title") or "").removeprefix(DIGEST_PREFIX).split(" + "):
            by[DIGEST_PREFIX + part.strip()] = by.get(DIGEST_PREFIX + part.strip(), "") + (g.get("text") or "")
    sen, hou = by.get(DIGEST_SENATE), by.get(DIGEST_HOUSE)
    house = None
    if hou is not None:
        house = "met"
        hrs = HOUSE_HOURS.search(hou)
        if HOUSE_NO_VOTES.search(hou) and hrs:
            a, b = _clock(hrs.group(1)), _clock(hrs.group(2))
            if a is not None and b is not None and 0 <= b - a <= BRIEF_MINUTES:
                house = "brief"
    cms = [by[t] for t in DIGEST_COMMITTEES if t in by]
    # when each chamber meets next, from the Digest's "Next Meeting" section: collect checks the Record listing against it
    d0, nxt = dt.date.fromisoformat(day), set()
    for month, dd in NEXT_MEETING.findall(" ".join(by.values())):
        try:
            m = dt.datetime.strptime(month, "%B").month
        except ValueError:
            continue
        nxt.add(str(dt.date(d0.year + (m < d0.month), m, int(dd))))
    return {"date": day, "digest": sen is not None or hou is not None, "next": sorted(nxt),
            "senate": None if sen is None else ("pro forma" if SENATE_PRO_FORMA.search(sen) else "met"),
            "house": house, "committees": any(not NO_COMMITTEE_MEETINGS.search(t) for t in cms)}


def recess(wk: dict) -> bool:
    """Every Record day of the week was a Senate pro forma session (or no Senate session) and a brief House session
    with no recorded vote (or none), no committee met (Daily Digest), and Congress.gov lists no committee meeting in
    the week. A week with no Record at all counts too. Not a recess when the Record listing failed (errors hold the send)."""
    if "session" not in wk or any(e.startswith("record") for e in wk.get("errors", [])):
        return False                                    # the Record was not read (or not all of it)
    ss = wk["session"]
    return (all(d["senate"] in (None, "pro forma") and d["house"] in (None, "brief") and not d["committees"] for d in ss)
            and wk.get("counts", {}).get("meetings_in_week", 0) == 0)


# a floor vote or a step that moves a bill on the floor: passage, clearing (one chamber accepting the other's changes),
# cloture, a recorded vote (actions.rank covers passage and clearing since congress-common a769574)
# (not "rank 58 and up": a committee report ranks 72)
RECORDED_VOTE = re.compile(r"\bYeas and Nays\b|\bYea-Nay Vote\b|\bRoll no\.|\bRecord Vote Number\b", re.I)
CLOTURE = re.compile(r"^Cloture .*invoked", re.I)
PASSAGE_RANK = 90   # actions.RANKS: passed, cleared, presented, signed, law


# Rule (owner, 2026-12-05): a quiet week is only believed if Congress.gov's list of bills updated since the day before
# the week (any change, to the time of the run) is not nearly empty. Under MIN_BILLS_UPDATED the API answered 200 with
# an empty or near-empty list rather than the week being quiet, and the run fails. EXCEPT a recess week, where neither
# chamber sat: GovInfo lists no daily Record issue (record_days is empty), and the floor does not apply.
# A Record that could not be read (an error starting "record") is not a recess, so that still fails.
# Evidence for the number (run logs, not the live API, which needs a key): 843 bills updated in Thanksgiving week 2026
# (Nov 23, a short week with brief House and Senate sessions), 1,809 the week of Nov 16. 25 is far below both.
MIN_BILLS_UPDATED = 25


def api_problems(wk: dict) -> list[str]:
    """Reasons a week that looks quiet may be an empty answer from Congress.gov. A 200 with an empty list is not an
    error to http.get, so without this it was a quiet or recess week. See the rule above."""
    n = (wk.get("counts") or {}).get("bills_updated")
    if n is None or n >= MIN_BILLS_UPDATED:
        return []
    if any(e.startswith("record") for e in wk.get("errors", [])):
        return [f"Congress.gov listed {n} updated bills for the week and the Record could not be read, "
                f"so a recess cannot be told from an empty answer"]
    if "record_days" in wk and not wk["record_days"]:
        return []                                          # no Record issue for either chamber: a recess week
    return [f"Congress.gov listed {n} updated bills for a week in session (a real week lists hundreds; under "
            f"{MIN_BILLS_UPDATED} means an empty answer, not a quiet week)"]


def floor_vote(a: dict) -> bool:
    t = a.get("text") or ""
    return (actions.rank(t) >= PASSAGE_RANK or bool(CLOTURE.search(t) or RECORDED_VOTE.search(t))
            or bool(re.match(r"\s*Vetoed by President", t, re.I)))   # a veto is a step the votes block must show


def last_full_week(today: dt.date) -> dt.date:
    """Monday of the most recent Monday–Sunday week that has ended before today."""
    return today - dt.timedelta(days=today.weekday() + 7)


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _in(d: str | None, start: dt.date, end: dt.date) -> bool:
    try:
        return start <= dt.date.fromisoformat(str(d)[:10]) <= end
    except ValueError:
        return False


def dedupe_actions(actions: list[dict]) -> list[dict]:
    """Congress.gov lists some actions twice (House and Library of Congress sources); keep one per date+text."""
    seen, out = set(), []
    for a in sorted(actions, key=lambda a: (a.get("actionDate") or "", a.get("actionTime") or "")):
        k = (a.get("actionDate"), " ".join(str(a.get("text") or "").split()))
        if k not in seen:
            seen.add(k)
            out.append(a)
    return out


def shows(a: dict, key: str) -> bool:
    """True when the email can say something about this action (render.plain_action): a plain-English line, or the
    raw text of an action no rule covers. Bookkeeping that is never shown (congress_common.actions.dropped: a motion
    to reconsider, "Held at the desk", a markup session with no vote) does not make a bill one that "moved": as a
    week's only action it listed the bill with nothing under it."""
    t = key.split("-")[1] if key.count("-") == 2 else ""
    return bool(actions.plain(a, t)) or (not actions.dropped(a) and bool(actions.raw_line(a)))


def bill_raw(k: str, check: dict | None, title: str, text: str, pkg: str | None, tv: dict | None) -> dict:
    """A bill as screened: its title and stored text, or, renamed since that text (rename_check), its current title
    alone (the text is not what the bill now is)."""
    if check and check["renamed"]:
        return {"id": k, "kind": "bill", "title": check["title"], "source": check["title"], "text_package": pkg,
                "text_issued": tv and tv["date_issued"], "has_text": False, "rename_checked": True,
                **renamed_fields(check, title, pkg)}
    shown = (check or {}).get("title") or title
    return {"id": k, "kind": "bill", "title": shown, "source": shown + "\n\n" + (text or ""), "text_package": pkg,
            "text_issued": tv and tv["date_issued"], "has_text": bool(text), "rename_checked": check is not None}


def text_is_as_introduced(b: dict) -> bool:
    """True when the bill's text is its first version: GovInfo dates it the day the bill was introduced (not the day the
    text was posted, which is later)."""
    return bool(b.get("introduced")) and str(b.get("text_issued") or "")[:10] == str(b["introduced"])[:10]


def steps_behind_text(acts: list[dict], issued: str, end: dt.date) -> list[dict]:
    """The actions from a week before the date on a bill's new text through the end of the week."""
    return [a for a in acts if _in(a.get("actionDate"), dt.date.fromisoformat(str(issued)[:10]) - dt.timedelta(days=7), end)]


def week_action(a: dict) -> dict:
    return {"date": a.get("actionDate"), "text": " ".join(str(a.get("text") or "").split()),
            "committee": ((a.get("committees") or [{}])[0] or {}).get("name"),
            "committee_code": ((a.get("committees") or [{}])[0] or {}).get("systemCode")}


def complete_bill(item: dict, start: dt.date, end: dt.date, state: dict, first_run: bool,
                  errors: list, excluded: dict) -> bool:
    """Adds sponsor, dates, actions, section and links to a bill item. False if it has no place in the email."""
    k = item["id"]
    try:
        d = sources.bill_detail(k)
        acts = dedupe_actions(sources.bill_actions(k))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"bill {k}: {exc}")
        return False
    if not item.get("rename_checked"):                  # else the title rename_check chose (bill_raw) stays
        item["title"] = d.get("title") or item["title"]
    item["introduced"] = d.get("introducedDate")
    item["sponsor"] = sources.member_label(d["sponsors"][0]) if d.get("sponsors") else None
    item["cbo_estimates"] = cbo.from_detail(d)           # CBO estimates Congress.gov links to the bill (cbo.py)
    item["week_actions"] = [week_action(a) for a in acts if _in(a.get("actionDate"), start, end)]
    item["latest_action"] = {"date": (d.get("latestAction") or {}).get("actionDate"),
                             "text": (d.get("latestAction") or {}).get("text")}
    if _in(item["introduced"], start, end):
        item["section"] = "new"
    elif any(shows(a, k) for a in item["week_actions"]):
        item["section"] = "moved"
    elif k not in state.setdefault("reported", {}) and item.get("text_issued") and not first_run:
        item["section"] = "late"
        if not text_is_as_introduced(item):
            # An older bill: its new text comes from a step it took before the week (passed, sent to the President). That
            # step is what the line says; without it, a bill on the President's desk read as one just published.
            item["week_actions"] = [week_action(a) for a in steps_behind_text(acts, item["text_issued"], end)]
    else:
        why = "bill text matched, no action in the week, already reported or first run"
        excluded[why] = excluded.get(why, 0) + 1
        return False
    item["url"] = sources.bill_url(k)
    item["label"] = sources.bill_label(k)
    return True


def section_errors(name: str, info: dict) -> list[str]:
    """A section's read failures (CRS, CBO, GAO, ethics: info["errors"]), for the week's errors, which become
    fetch_errors (run.main sorts them with route_errors: a whole source that can't be read holds the send, one item
    that can't be read does not unless more than half fail); the run fails and the draft shows what the week had. A section with nothing in the week has no
    errors, so a quiet week is never held. Each one is also an error annotation in the Actions log."""
    out = [" ".join(f"{name}: {e}".split()) for e in info.get("errors") or []]
    for e in out:
        print("::error::" + e, flush=True)
    return out


ITEM_ERROR = re.compile(r"^(?:bill |text |titles |\w+: (?:CRS text |ethics\.senate\.gov text ))")


def route_errors(errors: list[str], llm) -> list[str]:
    """Records the week's fetch errors in the run's topic_mail.LLMCheck (owner's rule, 2026-12-05): one bill, text, CRS
    report or letter that couldn't be read is an item failure (llm.item_failed: it holds only when more than half of
    the items fail); anything else (a listing, a feed, the Record, the floor schedule) is a source that couldn't be
    read (llm.source_down), which holds. Item failures are added to llm.items, since they never reached
    classification. Returns the source-level errors."""
    src = []
    for e in errors:
        inner = re.sub(r"^days since the week \([^)]*\): ", "", e)
        if ITEM_ERROR.match(inner):
            llm.items(1)
            llm.item_failed(inner[:120], inner)
        else:
            llm.source_down(inner[:120], inner)
            src.append(e)
    return src


def always_screened(m: dict) -> bool:
    """A meeting of a committee or subcommittee in the topic's always_screen_committees (config/<slug>.yaml), matched on
    Congress.gov's committee system code (hsha00): it reaches Claude whatever its words. Any of the meeting's committees
    counts (joint hearings list several)."""
    codes = {str(c.get("systemCode") or "").lower() for c in m.get("committees") or []}
    return bool(codes & active().ALWAYS_SCREEN_COMMITTEES)


INDIVIDUAL_AMENDMENT = re.compile(r"(?i)^text of (?:senate|house) amendment (\d+)")


def amendment_fields(g: dict) -> dict:
    """For a section of amendment text: the amendment numbers it prints ("amendments_in"; a "TEXT OF AMENDMENTS"
    section prints the day's whole set) and, for one amendment's own section, who submitted it and to which bill
    ("amendment", sources.amendment_info), for its line (render.record_line) and to leave out a set whose amendments
    are shown one by one (render.select)."""
    nums = sources.amendments_in(g)
    if not nums:
        return {}
    m = INDIVIDUAL_AMENDMENT.match((g.get("title") or "").strip())
    info = sources.amendment_info(g, m.group(1)) if m else None
    return {"amendments_in": nums, **({"amendment": info} if info else {})}


def congress_titles(key: str) -> list[str]:
    """Every title Congress.gov lists for the bill (congress_common.congress.bill_titles)."""
    from congress_common import congress as cc
    return cc.bill_titles(key)


FLOOR_RULE = "Coming up: House rule for considering other bills"
_RULE = re.compile(r"^\s*providing for (?:the )?consideration of\b", re.I)


def is_rule(f: dict) -> bool:
    """A House resolution on the floor schedule that only provides for considering other bills (a rule)."""
    return f["key"].split("-")[1] == "hres" and bool(_RULE.match(f.get("floor_text") or ""))


# A latest action that can come with a new text version (reported, passed, amended, sent between the chambers,
# enrolled): such a bill's titles are checked before the screen (rename_check), so a bill whose old text misses the
# screen but whose new name would pass is still screened, on that name
VERSION_ACTION = re.compile(r"(?i)\b(?:reported|passed|agreed to|amendments?|concur\w*|message|received|held at the desk"
                            r"|calendar|resolving differences|presented|signed|became (?:public|private) law|enrolled)\b")


def rename_check(k: str, pkg: str | None, text: str, display: str, floor_entry: dict | None = None) -> dict:
    """Whether a bill that moved has been renamed since the text it would be described from (pkg), and the title to
    show: {"renamed": bool, "title": str, "why": "floor" | "titles" | "", "old": the stored text's own title}.

    - floor_entry (the bill on the House floor schedule for the email's week): renamed when the schedule's title is
      none Congress.gov lists, or the text lacks it (congress_common.upcoming.renamed_on_floor,
      text_lacks_floor_title): what Coming up does for the same bill before the vote. H.R. 185, scheduled the week of
      Nov 30, 2026 as the "Epstein Files Transparency Act II" in place of the 2025 Responsible Legislating Act, is
      caught here in the days before Congress.gov lists its passed title.
    - Congress.gov's titles (congress_common.upcoming.renamed_since_text): a version listed after pkg whose titles
      match none of the old ones, its text not yet held (H.R. 2347 between its Senate passage on Nov 19, 2026 and the
      Senate text; S. 1318, S. 1383, H.R. 5334 in 2026).
    - Otherwise not renamed; the title is the one for pkg's text (congress_common.upcoming.title_for_text): S. 1383's
      Congress.gov display title stayed the Veterans Accessibility Advisory Committee Act after its newest text
      became the SAVE America Act."""
    rows = sources.bill_title_rows(k)
    versions = sources.text_versions(k) if pkg else {}
    titles = [display] + [r["title"] for r in rows]
    # the stored text's own title: the newest title of its version or an earlier one (Congress.gov lists newest first)
    held = cc.version_code(pkg)
    hd = versions.get(held or "", "")
    mine = [r for r in rows if r["version"] and (r["version"] == held or "" < versions.get(r["version"], "") <= hd)]
    old = next((r["title"] for r in mine if "short" in r["type"].lower()), mine[0]["title"] if mine else display)
    if floor_entry:
        ft = floor_entry.get("floor_title") or floor_entry.get("floor_text") or ""
        if upcoming.renamed_on_floor(ft, titles) or upcoming.text_lacks_floor_title(ft, text or ""):
            return {"renamed": True, "title": ft, "why": "floor", "old": old}
    t = upcoming.renamed_since_text(rows, versions, pkg, text or None)
    if t:
        return {"renamed": True, "title": t, "why": "titles", "old": old}
    return {"renamed": False, "title": upcoming.title_for_text(display, rows, pkg), "why": "", "old": old}


def retitle_record_headings(bills: list[dict], record: list[dict], errors: list) -> int:
    """Replace a listed bill's former title in a Record heading with its current one. GPO heads a debate with the
    title the bill had when the House introduced it ('Providing for consideration of Senate amendment to H.R. 2347,
    Survivor Justice Tax Prevention Act', or the bill's printed text under that title alone), though the bill has
    since been renamed (here, the Bipartisan American Affordability and Jobs Act of 2026); a reader of a permitting
    email is left asking what a tax bill is doing there. The former titles are the ones Congress.gov lists for each
    bill that is in the email's data (sources.bill_title_rows), nothing written down here. Only a title of three
    or more words counts, and one that is another listed bill's current title is skipped, so a heading is never
    pointed at the wrong bill. The heading as printed stays in x["heading_as_printed"]. Returns how many changed."""
    if not record:
        return 0
    current = {" ".join(b["title"].lower().split()) for b in bills}
    former = {}
    for b in bills:
        try:
            rows = sources.bill_title_rows(b["id"])
        except Exception as exc:  # noqa: BLE001
            errors.append(f"titles {b['id']}: {exc}")
            continue
        now = " ".join(b["title"].lower().split())
        for r in rows:
            t = " ".join(r["title"].split())
            low = t.lower()
            if len(t.split()) >= 3 and low != now and low not in current:
                former.setdefault(low, b["title"])
    n = 0
    for x in record:
        head = x.get("title") or ""
        for low, new in former.items():
            fixed = re.sub(rf"(?<![\w]){re.escape(low)}(?![\w])", lambda _m: new, " ".join(head.split()), flags=re.I)
            if fixed != " ".join(head.split()):
                x["heading_as_printed"], x["title"] = head, fixed
                n += 1
                break
    return n


def renamed_fields(check: dict, display: str, pkg: str | None) -> dict:
    """What a renamed bill carries: shown under its current title with no description (render), judged on that title
    alone (classify.item_prompt)."""
    return {"renamed": True, "renamed_why": check["why"], "stale_text_title": check.get("old") or display,
            "stale_text_package": pkg}


def check_explored_bill(x: dict, errors: list) -> bool:
    """An explored bill (explore.sample, after complete_bill) whose titles were not checked before the screen:
    rename_check on its stored text. False (not explored) when it was renamed since that text: a sample is judged on
    its text, and that text is not the bill. Otherwise its title is the one for that text."""
    if x.get("rename_checked") or x.get("section") == "new":
        return True
    title = x.get("title") or ""
    src = x.get("source") or ""
    text = src.split("\n\n", 1)[1] if "\n\n" in src else ""     # bill_raw: the title, a blank line, the text
    try:
        check = rename_check(x["id"], x.get("text_package"), text, title)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"titles {x['id']}: {exc}")
        return False
    x["rename_checked"] = True
    if check["renamed"]:
        return False
    x["title"] = check["title"]
    return True


def collect_upcoming(ms: list[dict], as_of: dt.datetime, congress: int, state: dict, first_run: bool,
                     errors: list, excluded: dict, votes: dict | None = None) -> list[dict]:
    """Coming up: committee meetings scheduled after the send (status Scheduled, within UPCOMING_DAYS) and bills
    on the House floor schedule for the send's week and the next, as published by as_of. Screened like any item.
    The Senate has no machine-readable floor schedule, so Senate floor items are not included."""
    out = []
    by_id = {f"meeting-{str(m.get('chamber')).lower()}-{m.get('eventId')}": m for m in ms}
    for mi in upcoming.upcoming_meetings(ms, as_of, excluded, UPCOMING_DAYS):
        if always_screened(by_id.get(mi["id"]) or {}):
            mi["force"] = mi["always_screened"] = True
        item = screen.screen_item(mi)
        if item:
            item["upcoming"] = True
            out.append(item)
    # a bill the House already voted on or took up since its floor week's Monday is left out (congress-common votes.py);
    # votes gets what was found, and whether the Clerk's roll calls could be read (votes_checked on each entry)
    for f in upcoming.floor_entries(as_of, congress, errors, votes):
        if is_rule(f):
            # 2026-12-01: H.Res. 1678 and 1679, the rules for H.R. 2347 and H.R. 11142, were on the Nov 30 schedule
            # hours before Congress.gov had them, and their 404s would have held every topic's send. A rule only sets
            # up debate on bills the schedule lists as entries of their own, so it is left out of Coming up, counted.
            excluded[FLOOR_RULE] = excluded.get(FLOOR_RULE, 0) + 1
            continue
        try:
            d = sources.bill_detail(f["key"])
            titles = [d.get("title")] + congress_titles(f["key"])
        except Exception as exc:  # noqa: BLE001
            errors.append(f"bill {f['key']}: {exc}")
            continue
        floor_title = f.get("floor_title") or f["floor_text"]
        renamed = upcoming.renamed_on_floor(floor_title, titles)
        if renamed:
            # a vehicle: the floor schedule's title is not one Congress.gov lists for the bill (H.R. 185, Nov 30, 2026:
            # "Epstein Files Transparency Act II" in place of the "Responsible Legislating Act"). The stored text is
            # not what the House votes on, so the item is screened and judged on the floor title alone and shown
            # under that title with no description (render.coming_up, upcoming.coming_up_block).
            text = ""
        else:
            try:
                pkg = sources.latest_text_package(f["key"])
                text = sources.bill_text(pkg) if pkg else ""
            except Exception as exc:  # noqa: BLE001
                errors.append(f"text {f['key']}: {exc}")
                text = ""
            if upcoming.text_lacks_floor_title(floor_title, text):
                # Congress.gov may list the new title before the passed text reaches GovInfo: the stored text is
                # still the old bill (upcoming.text_lacks_floor_title)
                renamed, text = True, ""
        item = screen.screen_item({"id": f"floor-{f['key']}", "kind": "bill", "title": floor_title if renamed else f["floor_text"],
                                   "source": (floor_title if renamed else f["floor_text"] + "\n\n" + text),
                                   "has_text": bool(text)})
        if item is None:
            continue
        # not renamed: the schedule's own title when it differs from Congress.gov's display title, which can lag
        # (H.R. 5334 stayed "SEED Act" Aug 7 - Sep 19, 2026); upcoming.floor_line_title
        item.update({"title": floor_title if renamed else (upcoming.floor_line_title(d.get("title"), floor_title)
                                                           or f["floor_text"]),
                     "label": sources.bill_label(f["key"]),
                     "url": sources.bill_url(f["key"]), "bill_key": f["key"], "section": "upcoming",
                     "sponsor": sources.member_label(d["sponsors"][0]) if d.get("sponsors") else None,
                     "floor_week": f["week"], "senate_changes": f.get("senate_changes", False), "upcoming": True,
                     "votes_checked": bool(f.get("votes_checked")),
                     "week_actions": []})
        if renamed:
            item.update({"renamed_on_floor": True, "congress_gov_title": d.get("title"), "floor_files": f.get("files", [])})
        out.append(item)
    log(f"coming up: {len(out)} items pass the screen (meetings and House floor)")
    return out


def refresh_upcoming(wk: dict) -> list[str]:
    """Right before a send: re-check each Coming up meeting's status on Congress.gov (no cache) and mark any that
    is no longer Scheduled, so it is dropped. Returns what changed."""
    changed, wk["upcoming_rechecked_at"] = upcoming.refresh(wk.get("upcoming", []))
    return changed


ALL_PARTS = frozenset({"cbo", "upcoming", "crs", "docs", "meetings", "record"})


def collect(start: dt.date, as_of: dt.datetime, state: dict, end: dt.date | None = None,
            parts: frozenset = ALL_PARTS) -> dict:
    """end: the last day (default the Sunday, start + 6); a shorter window is the read of the days since the week
    (run.back_days). parts: which of CBO's feed, Coming up, CRS, GAO and ethics, committee meetings and the Record to read
    besides bills (the days-since read takes meetings and the Record in a recess week, bills alone otherwise)."""
    end = end or start + dt.timedelta(days=6)
    congress = sources.congress_for(end)
    both = sources.congresses_for(start, end)            # the Congress that just ended too, in January of an odd year
    excluded: dict[str, int] = {}
    errors: list[str] = []

    # ---- bill text issued in the week (and late-issued text from the two weeks before, if not yet seen)
    seen = state.setdefault("seen_versions", {})
    first_run = not seen
    # Late text is looked for back to LATE_DAYS before the week, but never before the first week this topic read
    # (state["first_week"]): text from before that was never screened, so it would all look "found late" (the Dec 2,
    # 2026 previews listed 26 AI bills with text from Nov 10-20 under "Found this week, dated earlier").
    if first_run:
        state["first_week"] = str(start)
    earliest = dt.date.fromisoformat(state.get("first_week") or str(start - dt.timedelta(days=LATE_DAYS)))
    lo = start if first_run else max(start - dt.timedelta(days=LATE_DAYS), earliest)
    try:
        listed = [v for c in both for v in sources.published_versions(lo, end, c)]
    except Exception as exc:  # noqa: BLE001 - GovInfo down: a source error (holds the send), not a crashed run
        # the name must not start with "bill " or "text ": route_errors would count it as one unreadable item
        errors.append(f"GovInfo bill text listing {lo}..{end}: {exc}")
        listed = []
    versions = [v for v in listed if v["package_id"] not in seen]
    log(f"bill text versions issued {lo}..{end} not seen before: {len(versions)}")
    text_by_key: dict[str, dict] = {}
    for v in versions:
        try:
            v["text"] = sources.bill_text(v["package_id"])
        except Exception as exc:  # noqa: BLE001 - counted and reported, never silent
            errors.append(f"text {v['package_id']}: {exc}")
            continue
        prev = text_by_key.get(v["key"])
        if prev is None or (v["date_issued"] or "") >= (prev["date_issued"] or ""):
            text_by_key[v["key"]] = v

    # ---- bills with any action dated in the week: Congress.gov's updated list, filtered by latest action date
    upd = [b for c in both for b in sources.updated_bills(
        c, dt.datetime.combine(start - dt.timedelta(days=1), dt.time(), dt.timezone.utc), as_of.astimezone(dt.timezone.utc))]
    acting = {}
    for b in upd:
        k = sources.bill_key(b["congress"], b["type"], b["number"])
        la = (b.get("latestAction") or {}).get("actionDate")
        if la and la >= str(start):
            acting[k] = b
    log(f"bills updated since {start - dt.timedelta(days=1)}: {len(upd)}; latest action on/after {start}: {len(acting)}")

    # ---- the House floor schedule for the week: a bill the House took up under a new name (rename_check)
    try:
        floor_week = {f["key"]: f for f in sources.house_floor_week(
            start, as_of.astimezone(EASTERN).replace(tzinfo=None), sources.congress_for(start))}
    except Exception as exc:  # noqa: BLE001
        errors.append(f"house floor {start}: {exc}")
        floor_week = {}
    # A bill on the week's floor schedule is checked against its own record too: Congress.gov's updated-bills list can
    # carry an older latest action (Dec 2, 2026: H.R. 2347, cleared by the House Dec 1, was not among the bills the list
    # showed acting on or after Nov 30 when the preview read it at 13:08 UTC, though its record had the Dec 1 vote).
    n_floor_added = 0
    for k in sorted(set(floor_week) - set(acting)):
        try:
            d = sources.bill_detail(k)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"bill {k}: {exc}")
            continue
        if ((d.get("latestAction") or {}).get("actionDate") or "") >= str(start):
            acting[k] = d
            n_floor_added += 1
    log(f"floor schedule bills: {len(floor_week)}; acting in the window by their own record but not the list: {n_floor_added}")

    bills = []
    misses = {"bills": [], "meetings": [], "record": []}   # items the screen passed over, for explore.py
    n_checked = n_renamed = 0
    for k in sorted(set(acting) | set(text_by_key)):
        b = acting.get(k)
        tv = text_by_key.get(k)
        title = (b or {}).get("title") or (tv or {}).get("title") or ""
        text = tv["text"] if tv else None
        pkg = tv["package_id"] if tv else None
        if text is None:
            try:
                pkg = sources.latest_text_package(k)
                text = sources.bill_text(pkg) if pkg else ""
            except Exception as exc:  # noqa: BLE001
                errors.append(f"text {k}: {exc}")
                text = ""
        # A bill renamed since its stored text is screened and judged on its current title alone and shown with no
        # description (rename_check). Checked before the screen when the bill is on the week's floor schedule or its
        # latest action can come with a new version; otherwise after the screen, for a bill that is not new.
        check = None
        if k in floor_week or VERSION_ACTION.search(((b or {}).get("latestAction") or {}).get("text") or ""):
            try:
                check = rename_check(k, pkg, text, title, floor_week.get(k))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"titles {k}: {exc}")
                continue
            n_checked += 1
        raw = bill_raw(k, check, title, text, pkg, tv)
        item = screen.screen_item(raw)
        if item is None:
            if k in acting:
                misses["bills"].append(raw)
            continue
        if not complete_bill(item, start, end, state, first_run, errors, excluded):
            continue
        display = item["title"]                         # Congress.gov's display title (complete_bill)
        if check is None and item["section"] != "new":
            try:
                check = rename_check(k, pkg, text, display, floor_week.get(k))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"titles {k}: {exc}")
                continue
            n_checked += 1
            item["rename_checked"] = True
            if check["renamed"]:
                # its old text passed the screen; its current title is screened alone
                again = screen.screen_item(bill_raw(k, check, display, text, pkg, tv))
                if again is None:
                    why = "bill renamed since its stored text: its current title does not pass the screen"
                    excluded[why] = excluded.get(why, 0) + 1
                    continue
                item.update({f: v for f, v in again.items() if f not in ("id", "kind", "text_issued")})
        if check is not None:
            item["title"] = check["title"]
            n_renamed += check["renamed"]
        bills.append(item)
    log(f"bills passing the screen: {len(bills)}; titles checked for a rename: {n_checked}; renamed since their "
        f"stored text: {n_renamed}")
    # ---- CBO estimates from CBO's feed that name a listed bill (Congress.gov's are already on each bill); a failed read
    # holds the send (section_errors)
    cbo_info = {}
    if "cbo" in parts:
        cbo_info = cbo.collect(bills)
        log(f"CBO feed: {cbo_info['feed_items']} items, {cbo_info['added_from_feed']} estimates added; errors: {cbo_info['errors']}")
        errors += section_errors("cbo", cbo_info)

    # ---- committee meetings dated in the week
    ms = [m for c in both for m in sources.meetings(
        c, dt.datetime.combine(start - dt.timedelta(days=45), dt.time(), dt.timezone.utc),
        as_of.astimezone(dt.timezone.utc))] if parts & {"meetings", "upcoming"} else []
    meetings = []
    n_in_week = 0
    bill_keys = {b["id"] for b in bills}
    for m in ms:
        try:
            when = dt.datetime.fromisoformat(str(m.get("date")).replace("Z", "+00:00")).astimezone(EASTERN)
        except ValueError:
            continue
        if not (start <= when.date() <= end) or "meetings" not in parts:
            continue
        n_in_week += m.get("meetingStatus") not in ("Canceled", "Cancelled", "Postponed")
        related = [sources.bill_key(x.get("congress"), x.get("type"), x.get("number"))
                   for x in ((m.get("relatedItems") or {}).get("bills") or []) if x.get("type")]
        wit = [" ".join(x for x in (w.get("name"), w.get("position"), w.get("organization")) if x)
               for w in m.get("witnesses") or []]
        docs = [d.get("description") or d.get("name") or "" for d in m.get("meetingDocuments") or []]
        src = "\n".join([m.get("title") or ""] + wit + docs)
        raw = {"id": f"meeting-{str(m.get('chamber')).lower()}-{m.get('eventId')}",
               "kind": "meeting", "title": m.get("title") or "", "source": src,
               "force": bool(set(related) & bill_keys)}
        if always_screened(m):
            raw["force"] = raw["always_screened"] = True
        item = screen.screen_item(raw)
        (misses["meetings"] if item is None else meetings).append(item or raw)
        (item or raw).update({"date": when.date().isoformat(), "type": m.get("type"), "status": m.get("meetingStatus"),
                     "chamber": m.get("chamber"), "committees": [c["name"] for c in m.get("committees") or [] if c.get("name")],
                     "related_bills": related, "url": sources.meeting_url(m)})
    log(f"committee meetings checked: {len(ms)}; in the week and passing the screen: {len(meetings)}")

    floor_votes: dict = {}
    upcoming = []
    if "upcoming" in parts:
        upcoming = collect_upcoming(ms, as_of, congress, state, first_run, errors, excluded, floor_votes)
        log(f"House floor votes already taken: dropped {floor_votes.get('dropped')}; Clerk read: {floor_votes.get('checked')}"
            + (f"; ERROR {floor_votes['error']}: no top item from the floor schedule this run" if floor_votes.get("error") else ""))

    # ---- Congressional Record, each day of the week
    record = []
    session = []
    n_gran = 0
    try:
        days = sources.record_days(start, end) if "record" in parts else []
    except Exception as exc:  # noqa: BLE001
        errors.append(f"record listing {start}..{end}: {exc}")
        days = []
    for day in days:
        try:
            gs = sources.record_day(day)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"record {day}: {exc}")
            continue
        n_gran += len(gs)
        session.append(day_session(str(day), gs))
        if not session[-1]["digest"]:
            errors.append(f"record {day}: no Daily Digest chamber section (Senate or House) to say what Congress did")
        for g in gs:
            t = (g["title"] or "").strip().upper()
            digest = "-PgD" in g["granule_id"] or t.startswith("DAILY DIGEST")
            if digest or g["granule_class"] in RECORD_SKIP_CLASSES or t in RECORD_SKIP_TITLES or "FrontMatter" in g["granule_id"]:
                why = "Record: Daily Digest" if digest else f"Record: {g['granule_class'] or '?'} / {t or '(untitled)'}"
                excluded[why] = excluded.get(why, 0) + 1
                continue
            raw = {"id": g["granule_id"], "kind": "record", "title": g["title"],
                   "source": g["title"] + "\n\n" + g["text"]}
            item = screen.screen_item(raw)
            (misses["record"] if item is None else record).append(item or raw)
            (item or raw).update({"date": g["date"], "chamber": g["granule_class"], "cite": g["cite"], "url": g["url"],
                                  "granule": g, **amendment_fields(g)})
    # GovInfo's listing is checked against the Digest: a day the Digest says a chamber meets, inside the window, with no
    # Record listed is a fetch error (Dec 2, 2026: a preview's listing at 14:18 UTC had only Nov 24, though Nov 24's
    # Digest says both chambers meet Nov 27; GovInfo's own count agreed with the short list)
    # GovInfo posts a day's Record the next morning or later, so only days at least two days before the run are
    # expected (the Wednesday run's Monday-Tuesday read: Tuesday's Record is usually not out at 7:00)
    listed = {str(d) for d in days}
    due = min(end, as_of.astimezone(EASTERN).date() - dt.timedelta(days=2))
    for want in sorted({n for d in session for n in d.get("next", []) if str(start) <= n <= str(due)} - listed):
        errors.append(f"record listing {start}..{end}: the Daily Digest says Congress meets {want}, "
                      f"but GovInfo lists no Record for that day")
    log(f"Record granules: {n_gran}; passing the screen: {len(record)}; Daily Digest: "
        + "; ".join(f"{d['date']} senate={d['senate']} house={d['house']} committees={d['committees']}" for d in session))

    # ---- CRS reports published in the week (crs.py); a failure holds the send (section_errors)
    crs_items, crs_info = [], {}
    if "crs" in parts:
        crs_raw, crs_info = crs.collect(start, end, as_of)
        errors += section_errors("crs", crs_info)
        crs_items = [x for x in (screen.screen_item(r) for r in crs_raw) if x is not None]
        crs_info["screened"] = len(crs_items)
        log(f"CRS: {crs_info['listed']} listed, {crs_info['in_week']} published in the week, {len(crs_items)} pass the screen; "
            f"errors: {crs_info['errors']}")

    # ---- GAO legal decisions and ethics committee releases, for the topics that read them (gao.py, ethics.py); like CRS,
    # a failure holds the send (section_errors)
    docs = {}
    for name, mod in (("gao", gao), ("ethics", ethics), ("pages", pages)):
        if name not in active().SOURCES or "docs" not in parts:
            continue
        raw, info = mod.collect(start, end)
        docs[name], docs[f"{name}_info"] = [screen.screen_doc(r) for r in raw], info
        log(f"{name}: {len(raw)} items in the week, {sum(x['screen_hit'] for x in docs[name])} with a screen hit; "
            f"info: { {k: v for k, v in info.items() if k != 'errors'} }; errors: {info['errors']}")
        errors += section_errors(name, info)

    n_retitled = retitle_record_headings(bills, record, errors)
    log(f"Record headings carrying a listed bill's former title, now its current one: {n_retitled}")
    return {"start": start, "end": end, "congress": congress, "bills": bills, "meetings": meetings, **docs,
            "upcoming": upcoming, "floor_votes": floor_votes, "as_of": as_of, "crs": crs_items, "crs_info": crs_info, "cbo_info": cbo_info,
            "record": record, "misses": misses, "record_days": [str(d) for d in days], "session": session, "versions": versions, "first_run": first_run, "excluded": excluded,
            "errors": errors, "counts": {"versions_new": len(versions), "bills_updated": len(upd),
                                         "bills_acting": len(acting), "meetings_checked": len(ms), "meetings_in_week": n_in_week,
                                         "record_granules": n_gran}}
