"""The email, in Markdown. Code writes every fact: bill numbers, titles, sponsors, dates, actions,
committees, speakers and links. Claude's part is limited to which items appear, their topic labels,
and the quotes, each of which classify.quote_ok has already found word for word in the source.

Readability rules (from Abigail's review of the first test copies):
- link text is only a short identifier ("S. 3741", "Senate hearing", "Congressional Record"), never a title;
- titles are plain text, at most TITLE_MAX characters, cut at a word;
- long hearing and markup titles are replaced by the in-scope bills or nominees they list (meeting_desc);
- Congress.gov action text is translated into plain English (congress_common.actions, short lines); unknown actions keep the raw text;
- a quote that only restates the title or purpose line, or is an all-caps heading, is not shown;
- labels go after the quote, in parentheses; "..., other" labels are not shown;
- procedural Record sections (bill lists, amendment text, communications) never appear in the email.
- a Record heading is shown over a speech only when it describes the speech (title_describes);
- a floor speech that names the topic in passing is only in the full list (passing_speech);
- CRS reports get their own section, under the same rules as any item: kept, more than a passing mention, a checked
  description (crs_shown); a bill's CBO estimate is one line under the bill (cbo_line, cbo.py);
- a nominee is named once per email: the first line that lists them (nominee_plan);
- "On the floor" and CRS reports are in date order, most significant first within a day (email_plan); the lead is
  picked before that, by significance (lead_item);
- an amendment's line says whose it is and the bill it amends; a "TEXT OF AMENDMENTS" set is left out when an
  amendment it prints is shown on its own (select);
- a topic may send some substantial parts to the full list only (list_only: transparency's FOIA exemptions written
  into bills about something else);
- a topic may let only main-subject items lead and fall back to a floor item or CRS report (lead_fallback);
- when nothing from the week can lead, a bill already in the email that is on the House floor schedule leads, its
  line saying so in the schedule's words, with its own checked description (floor_lead);
- GAO legal decisions and ethics committee releases (for the topics that read them) get their own sections under the
  same rules (docs_shown): the B-number or the committee is the link text.
- when the full list has items the email leaves out, the line above the footer says how many and links the list
  (full_list_note);
- a recess week (week.recess) opens with what each chamber did, from the Daily Digest (recess_note), and has a section
  for the days since the week ended once a chamber met, under the same rules as the week's items (back_section); in
  any other week that section has only bills with a floor vote in those days.
"""
from __future__ import annotations

import datetime as dt
import re

from zoneinfo import ZoneInfo

from topic_mail import footer, how_url

from congress_common import subject as subject_line
from congress_common import upcoming
from congress_common import actions
from congress_common.actions import rank as _common_rank

# Veto and override actions (H.R. 185, Dec 16-17, 2026). congress-common ranks "Vetoed by President" as 10 and words
# "Passed House over veto" as a plain passage, so the post-week votes block dropped the veto and showed an override
# as "Passed the House". Handled here until congress-common knows them (a change to a repo other projects use).
VETOED = re.compile(r"^Vetoed by President", re.I)
OVERRIDE = re.compile(r"^(?:Passed/agreed to in (?:House|Senate): )?Passed (House|Senate) over veto", re.I)
VETO_PROCEDURE = re.compile(r"^Veto message received|veto message(?: from the President)?\.?$|"
                            r"^Veto Message considered|^Two-thirds of the Members present|"
                            r"objections of the President to .* would be spread|^POSTPONED CONSIDERATION OF VETO", re.I)


def action_rank(text: str) -> int:
    t = " ".join(str(text or "").split())
    if VETOED.match(t):
        return 97
    if m := OVERRIDE.match(t):
        return 94 if m.group(1).title() == "House" else 93
    return _common_rank(text)
from congress_common.checks import OFFICIAL_TITLE, adds_to, short_title  # noqa: F401
from congress_common.markdown import TITLE_MAX, esc, link, short_date, truncate, url  # noqa: F401
from congress_common.upcoming import (BILL_REF, NOMINEE, committee_short, dedupe_joint, meeting_kind,  # noqa: F401
                                      meeting_link_text)

from . import cbo, classify, explore, week as weekmod
from .topics import TEXT, active

_EASTERN = ZoneInfo("America/New_York")

CHAMBER = TEXT["chambers"]
L, LINES = TEXT["lead"], TEXT["lines"]          # every word below is in config/text.yaml


def week_label(start: dt.date) -> str:
    end = start + dt.timedelta(days=6)
    return (f"{start:%b} {start.day}–{end.day}" if start.month == end.month
            else f"{start:%b} {start.day} – {end:%b} {end.day}")


ACRONYMS = {a.upper(): a for a in ("AI", "U.S.", "USA", "CISA", "NIST", "DHS", "VA", "FBI", "DOD", "DOE", "NASA", "NDAA",
                                    "OPM", "SES", "DOGE", "IT", "FEMA", "PRC", "CCP", "NDAs", "TSA", "IRS", "GAO", "OMB",
                                    "FCC", "FTC", "NSA", "CIA", "MSPB", "FY", "H.R.", "II", "III", "IV", "USPS", "HHS",
                                    "DOJ", "EPA", "ATF", "ICE", "CBP", "NIH", "CDC", "FDA", "TikTok", "DeepSeek")}
NAME_LEAD = re.compile(r"^(NOMINATION OF|HONORING|RECOGNIZING|TRIBUTE TO|REMEMBERING|CELEBRATING|IN MEMORY OF)\s+(.*)$")
# Proper nouns and adjectives sentence case keeps capitalized ("Bipartisan american affordability ...", 2026-11-30)
PROPER = {w.lower(): w for w in (
    "America", "American", "Americans", "United", "States", "Congress", "Senate", "House", "Federal", "Native",
    "Indian", "Indians", "Tribal", "Alaska", "Alaskan", "Hawaii", "Hawaiian", "Puerto", "Rico", "Rican", "Guam",
    "English", "Spanish", "Hispanic", "Latino", "African", "Asian", "European", "Europe", "China", "Chinese", "Russia",
    "Russian", "Ukraine", "Ukrainian", "Israel", "Israeli", "Iran", "Iranian", "Taiwan", "Taiwanese", "Mexico",
    "Mexican", "Canada", "Canadian", "Japan", "Japanese", "Korea", "Korean", "Venezuela", "Cuba", "Cuban", "Gaza",
    "Washington", "Columbia", "Medicare", "Medicaid", "Social", "Security", "Internet", "Christmas", "Thanksgiving",
    "Veterans", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "January", "February",
    "March", "April", "June", "July", "August", "September", "October", "November", "December")}
# "Social", "Security", "United", "States", "Federal", "Veterans", "House" and "Senate" are only proper as part of a
# name; sentence case keeps them capitalized only next to another proper word ("United States", "Social Security").
PAIRED = {"social", "security", "united", "states", "federal", "veterans", "house", "senate", "native", "tribal",
          "puerto", "rico", "columbia", "washington"}
ACT_NAME = re.compile(r"(?i)\bact(?: of \d{4})?$")    # a heading (or part of one) that is a law's or bill's name
SMALL = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with"}


# The Record prints a surname in capitals but keeps a lowercase letter in its prefix: "LoSAPIO", "McCAIN", "DeSAULNIER"
CAPS_SURNAME = re.compile(r"^([A-Z][a-z]{1,2})([A-Z]{2,})$")


def name_case(w: str) -> str:
    """One word of a person's name as the person writes it: 'LoSAPIO' -> 'LoSapio' (Congress.gov's spelling of the
    nominee, Nov 19, 2026), 'MICHAEL' -> 'Michael', "O'NEILL" -> "O'Neill", 'CAMPOAMOR-SANCHEZ' -> 'Campoamor-Sanchez'.
    A word already in mixed case otherwise ('McCain') is kept."""
    def part(p: str) -> str:
        if _core(p).upper() in ACRONYMS:
            return p.replace(_core(p), ACRONYMS[_core(p).upper()])
        m = CAPS_SURNAME.match(p)
        if m:
            return m.group(1) + m.group(2).capitalize()
        if any(c.islower() for c in p):
            return p
        q = re.match(r"^([A-Z])['’]([A-Z]{2,})(.*)$", p)
        if q:
            return q.group(1) + p[1] + q.group(2).capitalize() + q.group(3).lower()
        return p.capitalize()
    return "-".join(part(p) for p in w.split("-"))


def _core(w: str) -> str:
    return w.strip("\"'(),.:;!?“”—")


def _title_case(seg: str) -> str:
    """'SETTLEMENT AGREEMENT INFORMATION DATABASE ACT OF 2026' -> 'Settlement Agreement Information Database Act of
    2026': a bill's name keeps its capitals."""
    out = []
    for i, w in enumerate(seg.split(" ")):
        core = _core(w)
        if core.upper() in ACRONYMS:
            out.append(w.replace(core, ACRONYMS[core.upper()]))
        elif any(c.islower() for c in core) and any(c.isupper() for c in core[1:]):
            out.append(w)
        elif i and core.lower() in SMALL:
            out.append(w.lower())
        else:
            out.append("-".join(p[:1].upper() + p[1:].lower() for p in w.split("-")))
    return " ".join(out)


def _bill_casing(t: str, bill_titles) -> str:
    """Each of this week's bill titles found in t (any case) written as the bill writes it."""
    for b in sorted({" ".join(str(b or "").split()) for b in bill_titles}, key=len, reverse=True):
        if len(b.split()) >= 2 and not OFFICIAL_TITLE.match(b):
            t = re.sub(re.escape(b), lambda m: b, t, flags=re.I)
    return t


def nice_case(title: str, bill_titles=()) -> str:
    """GPO's all-caps (or Title Case) Record headings in sentence case, keeping acronyms. After
    'Nomination of', 'Honoring' and similar, the rest is a name and keeps capitals. A part of the heading that is a
    bill's or law's name ('... Act', '... Act of 2026') keeps Title Case, a bill listed this week (bill_titles) is
    written as the bill writes it, and proper nouns and adjectives ('American') stay capitalized."""
    t = " ".join(str(title or "").replace("--", " — ").split())
    if not t:
        return t
    letters = [c for c in t if c.isalpha()]
    upper = sum(c.isupper() for c in letters) / max(1, len(letters))
    words = t.split(" ")
    stripped = [_core(w) for w in words]
    stripped = [w for w in stripped if w[:1].isalpha()]
    title_case = sum(w[:1].isupper() for w in stripped) >= 0.8 * max(1, len(stripped))
    if upper < 0.8 and not title_case:
        return _bill_casing(t, bill_titles)

    def word(w: str, first: bool, prev: str, nxt: str) -> str:
        core = _core(w)
        if core.upper() in ACRONYMS:
            return w.replace(core, ACRONYMS[core.upper()])
        if CAPS_SURNAME.match(core):
            return w.replace(core, name_case(core))     # LoSAPIO -> LoSapio
        if any(c.islower() for c in core) and any(c.isupper() for c in core[1:]):
            return w                                    # mixed case such as McCain: leave alone
        lw = w.lower()
        c = core.lower()
        proper = c in PROPER and (c not in PAIRED or {prev, nxt} & (PROPER.keys() - PAIRED)
                                  or (prev in PAIRED and prev != c) or (nxt in PAIRED and nxt != c))
        return lw[:1].upper() + lw[1:] if first or proper else lw

    m = NAME_LEAD.match(t.upper()) if upper >= 0.8 else None
    if m:
        head = m.group(1).capitalize()
        rest = t[len(m.group(1)):].strip()
        return head + " " + " ".join(name_case(w) for w in rest.split(" "))
    segs = []
    for k, seg in enumerate(t.split(" — ")):
        if ACT_NAME.search(_core(seg) or seg):
            segs.append(_title_case(seg))
            continue
        ws = seg.split(" ")
        cores = [_core(w).lower() for w in ws]
        segs.append(" ".join(word(w, k == 0 and i == 0, cores[i - 1] if i else "", cores[i + 1] if i + 1 < len(ws) else "")
                             for i, w in enumerate(ws)))
    return _bill_casing(" — ".join(segs), bill_titles)


# ---------------------------------------------------------------- quotes and labels

HEADING = re.compile(r"^[^a-z]*$")
VERB = re.compile(r"\b(?:shall|may|must|will|would|should|is|are|was|were|be|been|has|have|had|can|could|do|does|did|"
                  r"requires?|prohibits?|provides?|establish(?:es)?|directs?|makes?|means|includes?|need|needs)\b", re.I)


def is_heading(q: str) -> bool:
    """A section heading rather than a sentence: all caps, or short with no verb
    ("Department of Veterans Affairs reduction in force notice requirement.")."""
    if HEADING.match(q) or sum(c.isupper() for c in q if c.isalpha()) > 0.8 * max(1, sum(c.isalpha() for c in q)):
        return True
    return len(q.split()) <= 12 and not VERB.search(q)


def quote_shown(item: dict) -> str | None:
    """The quote to print, or None when it adds nothing: an all-caps heading, or a restatement of the
    item's title or purpose line ("To require ...", "A bill to ...", "..., and for other purposes")."""
    q = item["verdict"].get("quote")
    if not q:
        return None
    nq = classify.norm(q).strip(" .;:").lower()
    if is_heading(q):
        return None
    title = classify.norm(item.get("title") or "").strip(" .;:").lower()
    if title and (nq in title or (title in nq and len(nq) <= len(title) + 25)):
        return None
    if re.match(r"^(?:To|A bill to|An Act to|A resolution|A joint resolution|A concurrent resolution)\b", classify.norm(q)):
        return None                                     # the purpose line, which restates the official title
    if nq.endswith("and for other purposes"):
        return None
    summ = item["verdict"].get("summary")
    if summ:                                            # drop a quote that adds nothing beyond the description
        stem = lambda t: {w[:5] for w in re.findall(r"[a-z]+", t.lower()) if len(w) > 3}  # noqa: E731
        qs, ss = stem(q), stem(summ)
        if qs and len(qs & ss) / len(qs) > 0.6:
            return None
    return q


def labels_shown(item: dict) -> list[str]:
    return [l for l in item["verdict"]["topics"] if not l.endswith(", other")]


def why(item: dict) -> str:
    """Nothing extra in the email: no quotes (redundant next to the description) and no topic labels (only some
    items had them). Labels still drive ranking, the lead and the quote check; the full list shows both."""
    return ""


# ---------------------------------------------------------------- actions

ACTION_LINES = 2      # a bill shows at most this many of its week's actions, most significant first
CENT = {"main subject": 2, "substantial part": 1, "passing mention": 0}


def plain_action(a: dict, b: dict | None = None) -> str | None:
    """One action in plain English (congress_common.actions); None for procedure that is never shown. An action no
    rule covers keeps its text, minus Record cites, vote and calendar numbers."""
    t = " ".join(str(a.get("text") or "").split())
    if VETO_PROCEDURE.search(t):                       # bookkeeping around a veto; the veto and the override lines say it
        return None
    if m := OVERRIDE.match(t):
        line = actions.plain(a, "")
        chamber = m.group(1).title()
        votes = line[1].split(",", 1)[1] if line and "," in line[1] else ""
        return f"Passed the {chamber} over the President's veto{',' if votes else ''}{votes}"
    bill_type = str((b or {}).get("bill_key") or (b or {}).get("id") or "").split("-")[1:2]
    p = actions.plain(a, bill_type[0] if bill_type else "")
    if p:
        return p[1]
    return None if actions.dropped(a) else (actions.raw_line(a) or None)


def _ordered(b: dict) -> list[dict]:
    return sorted(b.get("week_actions") or [],
                  key=lambda a: (-action_rank(a["text"]), a["text"].startswith("Passed/agreed to in"), a["date"]))


def top_action(b: dict) -> dict | None:
    """The week's most significant action that has a plain-English form."""
    for a in _ordered(b):
        if plain_action(a, b):
            return a
    return None


def top_actions(b: dict, n: int = ACTION_LINES) -> list[dict]:
    """At most n of the week's most significant actions, one per kind, in date order. Received in the
    Senate, placed on the calendar and referrals are dropped when a more substantive action exists."""
    out, ranks, seen = [], set(), set()
    for a in _ordered(b):
        p = plain_action(a, b)
        r = action_rank(a["text"])
        if not p or r in ranks or p in seen or (out and r <= 40):
            continue
        ranks.add(r)
        seen.add(p)
        out.append(a)
        if len(out) >= n:
            break
    return sorted(out, key=lambda a: a["date"])


def bill_rank(b: dict) -> int:
    if b.get("section") == "late":
        return 15                                       # its steps are from before the week: never the lead or an outcome
    a = top_action(b)
    r = action_rank(a["text"]) if a else 0
    if r >= 68:
        return r
    return 20 if b.get("section") == "new" else max(r, 30) if b.get("section") == "moved" else 15


def item_rank(x: dict) -> int:
    if x["kind"] == "bill":
        return bill_rank(x)
    if x["kind"] == "meeting":
        return 5 if str(x.get("status") or "").lower() in {"canceled", "cancelled", "postponed"} else 60
    return 10


def outcome(rank: int) -> int:
    """What a bill's top action (bill_rank) settled: 2 = it became law or was voted down, 1 = it passed a chamber or went to
    the President, 0 = neither. 89 is congress_common.actions' rank for a bill voted down."""
    return 2 if rank >= 95 or rank == 89 else 1 if rank >= 85 else 0


def label_priority(x: dict) -> int:
    pr = list(active().LABEL_PRIORITY)
    ts = x["verdict"]["topics"]
    return pr.index(ts[0]) if ts and ts[0] in pr else len(pr)


def order_key(x: dict):
    """Main-subject items before substantial parts, then the week's most significant action, then the
    topic's label priority, then date."""
    v = x["verdict"]
    return (-CENT.get(v.get("centrality"), 0), -item_rank(x), label_priority(x), str(x.get("date") or ""), x["id"])


def lead_key(x: dict):
    v = x["verdict"]
    return (-item_rank(x), -CENT.get(v.get("centrality"), 0), label_priority(x), str(x.get("date") or ""), x["id"])


# ---------------------------------------------------------------- Record sections

PROCEDURAL = re.compile(
    r"^(?:introduction of bills|statements on introduced bills|introductory statement|executive (?:and other )?"
    r"communications|reports? of committees|notice of intent|senate committee meetings|house committee meetings|"
    r"committee meetings|additional (?:co)?sponsors|public bills|petitions|memorials|amendments submitted|"
    r"authority for committees|privileges of the floor|orders for|message from the|messages from|appointments?|"
    r"program|morning business|measures? (?:read|placed|referred|discharged)|enrolled bills|submitted resolutions|"
    r"submission of concurrent|daily digest|prayer|pledge of allegiance|adjournment|recess|quorum call)", re.I)

# Headings that say nothing about the speech under them ("Legislative session", "Recognizing ..."): the speech is
# judged on what it says, like any other item, and its line leaves the heading out.
GENERIC_TITLE = re.compile(
    r"^(?:legislative session|executive session|unanimous consent|honoring|recognizing|tribute|remembering|"
    r"celebrating|in memory|departing|congratulating|thanking|i came to work)", re.I)
AMENDMENT_TITLE = re.compile(r"^text of (?:(senate|house) amendment (\d+)|amendments?)", re.I)


def _words(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", (t or "").lower()) if len(w) > 3}


def same_description(s: dict, b: dict) -> bool:
    """The two checked descriptions share most of their words (the shorter's words, half or more). A bill renamed
    since its stored text (week.rename_check) has no description in the email to share."""
    if s.get("renamed") or b.get("renamed"):
        return False
    a, c = _words(s["verdict"].get("summary")), _words(b["verdict"].get("summary"))
    return bool(a and c) and len(a & c) >= 0.5 * min(len(a), len(c))


def record_bill_dup(s: dict, bills: list[dict], shown: list[dict] | None = None) -> bool:
    """True when the Record section is the floor text of a bill already listed: same title, or a heading
    such as 'SENATE RESOLUTION 961--...' naming one of the listed bills. A speech about a listed bill (a section
    with a speaker whose description says something the bill's doesn't) is not a duplicate: Sen. Lee explaining
    the data center section of a bill is news of its own; the text of a bill passed by unanimous consent is not.
    An amendment to a listed bill whose description matches the bill's is that bill again (workforce, Dec 7 week:
    SA 7045, the substitute S. 572 passed with, showed as a second 'Senate floor' line); an amendment that adds
    something the bill's description doesn't (SA 7059's FOIA exemption to H.R. 1520) is kept."""
    # Text a member had printed in the Record is not a speech: the bill itself, printed on the day it came up (workforce,
    # Dec 14 week: H.R. 11467 and H.Res. 1697 each showed a second time as "Rep. Hill / Rep. Guthrie (printed in the Record)")
    # Only a bill the email shows (shown) counts here: H.R. 11424 was in the full list only, and its text, printed the day
    # it passed, was the permitting email's one line on it.
    printed = bool((s.get("speaker") or {}).get("inserted"))
    if (printed or not is_speech(s)) and any(same_description(s, b) for b in (bills if shown is None else shown)):
        return True
    am = s.get("amendment") or {}
    if am.get("bill"):
        if any(b.get("label") == am["bill"] and same_description(s, b) for b in bills):
            return True
    if is_speech(s) and not printed and not any(same_description(s, b) for b in bills):
        return False
    t = classify.norm(s.get("title") or "").lower().strip(" .")
    for b in bills:
        bt = classify.norm(b.get("title") or "").lower().strip(" .")
        if bt and (t == bt or t.startswith(bt) or (len(t) > 25 and bt.startswith(t))):
            return True
    m = re.match(r"(?i)(senate|house) (joint |concurrent )?(resolution|bill) (\d+)", s.get("title") or "")
    if m:
        kind = {"senate": "s", "house": "h"}[m.group(1).lower()] + \
               {"joint ": "jres", "concurrent ": "conres"}.get((m.group(2) or "").lower(), "") + \
               ("res" if m.group(3).lower() == "resolution" and not m.group(2) else "")
        if m.group(3).lower() == "bill":
            kind = "s" if m.group(1).lower() == "senate" else "hr"
        return any(b["id"].endswith(f"-{kind}-{m.group(4)}") for b in bills)
    return False


def passing_speech(x: dict) -> bool:
    """A floor speech that names a never-passing topic (PROMOTE_LABELS: the CHIPS Act) in passing. The prompt and
    classify treat any CHIPS item as at least a substantial part, which is right for a bill's CHIPS funding line but
    let through Rep. Hoyer recalling the CHIPS Act once in a speech about leadership (Nov 19, 2026). A speech counts
    as passing when Claude called it a passing mention before classify promoted it, or when its only labels are
    promoted ones and their words turn up in one screened passage at most. Speakers are known only after classify
    (run.attribute), so the check is here; bills and amendment text keep the promotion."""
    if x["kind"] != "record" or not is_speech(x):
        return False
    v = x["verdict"]
    if v.get("centrality_claude") == "passing mention":
        return True
    t, ts = active(), v.get("topics") or []
    if not ts or not set(ts) <= set(t.PROMOTE_LABELS):
        return False
    return sum(1 for p in x.get("passages") or [] if any(t.label_re[l].search(p.get("text") or "") for l in ts)) <= 1


def featurable(x: dict) -> bool:
    """Gets a bullet: the in-scope topic is the main subject or a substantial part. A Record section also
    must not be procedural (bill lists, communications, prayers); a generic heading or amendment text is fine.
    A floor speech that mentions the topic in passing is only in the full list (passing_speech)."""
    c = x["verdict"].get("centrality")
    if c not in ("main subject", "substantial part") or not x["verdict"].get("summary"):
        return False                                    # no checked description: one line under Also mentioned
    if passing_speech(x):
        return False
    if x["kind"] == "record":
        return not PROCEDURAL.match(nice_case(x.get("title") or "")) and bool((x.get("title") or "").strip())
    return True


PURPOSE = re.compile(r"^(?:a (?:joint |concurrent )?(?:bill|resolution) )?to ([a-z]+)\b(.*?)(?:,? and for other purposes)?\.?$",
                     re.I | re.S)


def third_person(verb: str) -> str:
    v = verb.lower()
    if re.search(r"(?:s|sh|ch|x|z)$", v):
        v += "es"
    elif re.search(r"[^aeiou]y$", v):
        v = v[:-1] + "ies"
    else:
        v += "s"
    return v[:1].upper() + v[1:]


def purpose_description(title: str | None) -> str | None:
    """'A bill to require the SEC to issue rules ..., and for other purposes.' -> 'Requires the SEC to issue
    rules ....' The official purpose is what the bill does in Congress's own words; used only when Claude's
    sentence failed the checks (it often restates such a title) so a bill kept in scope still says what it does."""
    m = PURPOSE.match((title or "").strip())
    if not m:
        return None
    return f"{third_person(m.group(1))}{m.group(2).rstrip(' ,;.')}."


def fill_missing_descriptions(items: list[dict]) -> None:
    for x in items:
        v = x["verdict"]
        if x["kind"] == "bill" and not v.get("summary") and v.get("status") == "kept" and not x.get("renamed"):
            d = purpose_description(x.get("title"))
            if d:
                v["summary"], v["summary_from"] = d, "official title"


def list_only_rule(x: dict) -> bool:
    """The topic's list_only rule (config/<slug>.yaml): a substantial part whose labels are all in its labels and
    whose verified quote matches its quote_matches goes to the full list only. For transparency: a FOIA (b)(3)
    exemption written into a bill about something else (S. 5508, a telecom cybersecurity bill, Nov 18, 2026)."""
    rule = active().LIST_ONLY
    v = x.get("verdict") or {}
    if not rule or v.get("centrality") != "substantial part" or not v.get("topics"):
        return False
    return set(v["topics"]) <= set(rule["labels"]) and bool(rule["quote_re"].search(v.get("quote") or ""))


def bill_shown(b: dict) -> bool:
    """Whether select gives this kept bill a bullet of its own (the same tests, in the same order)."""
    v = b["verdict"]
    if b.get("renamed"):
        return v.get("centrality") in ("main subject", "substantial part")
    return v.get("quote_from") in (None, "claude") and bool(v["topics"]) and not list_only_rule(b) and featurable(b)


def select(wk: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """(featured, also, list_only): featured get a bullet; also (bills and meetings that mention the topics in
    passing) get one line under "Also mentioned"; list_only (Record sections that are procedural, passing,
    or duplicate a listed bill) appear only in the full list."""
    fill_missing_descriptions(wk["bills"])
    kept = sorted([x for k in ("bills", "meetings", "record") for x in wk[k] if x["verdict"]["status"] == "kept"
                   and not x.get("upcoming")], key=order_key)
    bills = [x for x in kept if x["kind"] == "bill"]
    shown_bills = [b for b in bills if bill_shown(b)]
    featured, also, list_only = [], [], []
    # A "TEXT OF AMENDMENTS" section prints the day's amendments, each of which also has its own section: it is placed
    # after them, and left out when one it prints is shown on its own (permitting, Nov 17, 2026, showed SA 7022 in the
    # set and again in its own section). Placed after them, the set no longer keeps an amendment's own section out as
    # "the same amendment printed again".
    sets = [x for x in kept if is_amendment_set(x)]
    # An amendment left out as a listed bill again (record_bill_dup) counts as shown: the set printing it would say the
    # same thing (workforce, Dec 7 week: dropping SA 7044 and 7045 brought back the TEXT OF AMENDMENTS set printing them).
    dup_amendments = set()
    for x in [x for x in kept if not is_amendment_set(x)] + sets:
        shown_alone = {amendment_number(f) for f in featured if f["kind"] == "record" and f.get("date") == x.get("date")}
        shown_alone |= {n for d, n in dup_amendments if d == x.get("date")}
        if x in sets and shown_alone & set(x.get("amendments_in") or ()):
            list_only.append(x)                         # its amendments that matter are shown one by one
        elif x.get("renamed"):
            # renamed since its stored text (week.rename_check): judged on its current title alone, so there is no
            # description, quote or label to check; shown by that title with its week's actions and no description
            # (featured_block), like a bill renamed on the floor in Coming up
            (featured if x["verdict"].get("centrality") in ("main subject", "substantial part") else also).append(x)
        elif x["verdict"].get("quote_from") not in (None, "claude"):
            list_only.append(x)                         # Claude's quote failed the word-for-word check: not in the email
        elif not x["verdict"]["topics"]:
            list_only.append(x)                         # no label survived the quote check: not shown as in scope
        elif list_only_rule(x):
            list_only.append(x)                         # the topic sends this kind of substantial part to the list only
        elif x["kind"] == "record" and (not featurable(x) or record_bill_dup(x, bills, shown_bills)):
            if amendment_number(x) and featurable(x):
                dup_amendments.add((x.get("date"), amendment_number(x)))
            list_only.append(x)
        elif x["kind"] == "record" and any(f["kind"] == "record" and same_description(x, f) for f in featured):
            list_only.append(x)                         # the same amendment or remarks printed again: shown once
        elif featurable(x):
            featured.append(x)
        else:
            also.append(x)
    featured = drop_concurrence(merge_versions(featured, list_only), list_only)
    return featured, sorted(also, key=lead_key), list_only


CONCURRENCE = re.compile(r"^providing for (?:the )?concurrence by the house in the senate amendments? to ((?:H\.R\.|S\.) ?\d+)", re.I)


def drop_concurrence(featured: list[dict], list_only: list[dict]) -> list[dict]:
    """A House resolution that only sends a listed bill back with the House's changes is that bill's own step, and the
    bill's line says it happened (H.Res. 1697 beside H.R. 2290, workforce, Dec 14 week): full list only."""
    shown = {x["label"].replace(" ", "") for x in featured if x["kind"] == "bill"}
    out = []
    for x in featured:
        m = CONCURRENCE.match(x.get("title") or "") if x["kind"] == "bill" else None
        (list_only if m and m.group(1).replace(" ", "") in shown else out).append(x)
    return out


def _version_title(b: dict) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", classify.norm(short_title(b) or "").lower()))


def merge_versions(featured: list[dict], list_only: list[dict]) -> list[dict]:
    """One line for one proposal introduced twice in the week: the House and Senate versions of the same bill (same
    title, other chamber: the CLAIM Act, H.R. 11312 and S. 5886, congress-ai Dec 7 week), or two bills whose checked
    descriptions are word for word the same (S. 12 and H.R. 11321's fellowship conversions, congress-workforce Dec 7
    week). The first in the email's order keeps its line; the other is named under it (versions) and its own entry
    goes to the full list. Only new bills with no action yet and no rename, so no two bills' actions are mixed.
    Bills that moved are merged only with the same title and word for word the same description, and the other bill's
    line gives its own latest action (H.R. 6703 and H.R. 9250, both the America the Beautiful Act, permitting, Dec 14 week)."""
    out, by_title, by_summary, by_moved = [], {}, {}, {}
    for x in featured:
        x.pop("versions", None)                         # select runs more than once on the same week (email_plan, body)
    for x in featured:
        if x["kind"] == "bill" and x.get("section") == "new" and not x.get("renamed"):
            t, summ = _version_title(x), (x["verdict"].get("summary") or "").strip()
            first = by_title.get(t) if t else None
            how = "version"
            if first is not None and first["label"][:1] == x["label"][:1]:
                first = None                            # same chamber, same title: two bills, not two versions
            if first is None and summ in by_summary:
                first, how = by_summary[summ], "same_text"
            if first is not None:
                first.setdefault("versions", []).append({"how": how, "bill": x})
                list_only.append(x)
                continue
            if t:
                by_title.setdefault(t, x)
            if summ:
                by_summary.setdefault(summ, x)
        elif x["kind"] == "bill" and x.get("section") == "moved" and not x.get("renamed"):
            k = (_version_title(x), (x["verdict"].get("summary") or "").strip())
            act = top_action(x)
            if all(k) and k in by_moved and act:
                by_moved[k].setdefault("versions", []).append({"how": "moved", "bill": x, "action": act})
                list_only.append(x)
                continue
            if all(k):
                by_moved.setdefault(k, x)
        out.append(x)
    return out


def version_text(v: dict, year: int) -> str:
    """'Senate version: [S. 5886](...), Sen. Richard Blumenthal (D-CT), introduced Dec 9' (LINES other_version /
    same_text)."""
    b = v["bill"]
    if v["how"] == "moved":
        return LINES["same_bill_moved"].format(link=link(b["label"], b["url"]), sponsor=esc(b.get("sponsor") or ""),
                                               date=short_date(v["action"]["date"], year), action=esc(plain_action(v["action"], b)))
    chamber = "House" if b["label"].startswith("H") else "Senate"
    return LINES["other_version" if v["how"] == "version" else "same_text"].format(
        chamber=chamber, link=link(b["label"], b["url"]), title=esc(short_title(b) or ""),
        sponsor=esc(b.get("sponsor") or ""), date=short_date(b.get("introduced"), year)).replace(" ,", ",").replace("  ", " ")


def amendment_number(x: dict) -> str | None:
    """'Text of Senate Amendment 7022' -> '7022'; None for any other section."""
    m = AMENDMENT_TITLE.match((x.get("title") or "").strip()) if x.get("kind") == "record" else None
    return m.group(2) if m and m.group(1) else None


def is_amendment_set(x: dict) -> bool:
    """A Record section printing several amendments under one heading ("TEXT OF AMENDMENTS")."""
    m = AMENDMENT_TITLE.match((x.get("title") or "").strip()) if x.get("kind") == "record" else None
    return bool(m and not m.group(1))


# ---------------------------------------------------------------- the lead

def lower_first(p: str) -> str:
    """'Passed the Senate.' -> 'passed the Senate'; keeps House/Senate capitalized at the start."""
    p = p.rstrip(".")
    return p if re.match(r"(House|Senate)\b", p) else p[:1].lower() + p[1:]


def action_phrase(b: dict) -> str:
    a = top_action(b)
    t = a["text"] if a else ""
    r = action_rank(t)
    p = plain_action(a, b) if a else None
    if b.get("section") == "new" and r < 68:
        return L["introduced"]
    if r >= 90 and p:
        return lower_first(p)
    if r == 72:
        return L["approved_in_committee"] if re.search(r"ordered to be reported", t, re.I) else L["reported_by_committee"]
    if r == 68:
        return L["marked_up"]
    if p:
        return lower_first(p)
    return L["saw_action"]


def can_lead(x: dict, on_floor: bool = False) -> bool:
    """The lead is the most significant item whose main subject is in scope (or, for hiring, a substantial
    part whose first label is in LEAD_SUBSTANTIAL_LABELS) and whose week had real news: a floor or committee
    action, a hearing, or a new bill. Being received in the Senate or placed on a calendar is not news.
    on_floor: the bill is on the House floor schedule (floor_lead), which is the news, so its week's action is not
    weighed; every other rule holds."""
    if x.get("explored_in_email") or x["kind"] == "record" or x.get("renamed"):
        return False                                    # a renamed bill (week.rename_check) has no description
    ts = x["verdict"]["topics"]
    if active().LEAD_LABELS is not None and not (ts and ts[0] in active().LEAD_LABELS):
        return False
    if x["kind"] == "bill" and x.get("section") != "new" and bill_rank(x) < 50 and not on_floor:
        return False
    if not x["verdict"].get("summary"):
        return False                                    # the lead must say what the item does
    c = x["verdict"].get("centrality")
    if c == "main subject":
        return True
    return c == "substantial part" and bool(ts) and ts[0] in active().LEAD_SUBSTANTIAL_LABELS


def can_lead_fallback(x: dict) -> bool:
    """A floor item or CRS report may lead (lead_fallback) only when the topic is its main subject and its first label
    is a lead label; it already passed the rules for a line of its own (featurable, crs_shown)."""
    ts = x["verdict"]["topics"]
    if (x.get("explored_in_email") or x.get("renamed") or x["verdict"].get("centrality") != "main subject"
            or not x["verdict"].get("summary")):
        return False
    return active().LEAD_LABELS is None or bool(ts and ts[0] in active().LEAD_LABELS)


def floor_lead(featured: list[dict], floor: list[dict] = ()) -> tuple[dict, dict] | None:
    """(bill, its House floor schedule entry) for the last-resort lead, or None. A bill the email already shows in a
    section (featured) whose House floor schedule entry is in Coming up (floor: the week's upcoming floor items),
    and that would lead on its own verdict (can_lead with on_floor: lead labels, centrality, a checked
    description); the strongest by lead_key. A bill renamed on the floor is never one: its stored description is not
    what the House votes on. 2026-12-01: permitting and nuclear had no top item although H.R. 2347, in both
    emails, was on the House schedule for the week of Nov 30 for a vote on the Senate's changes."""
    on_sched = {}
    for f in floor:
        # votes_checked: the House Clerk's roll calls were read and show no vote on it since its week's Monday
        # (week.collect_upcoming, congress-common votes.py); unread, no top item is built on the schedule that run
        if f.get("floor_week") and f.get("bill_key") and not f.get("renamed_on_floor") and f.get("votes_checked"):
            on_sched.setdefault(f["bill_key"], f)
    bills = [b for b in featured if b["kind"] == "bill" and b["id"] in on_sched and can_lead(b, on_floor=True)]
    b = next(iter(sorted(bills, key=lead_key)), None)
    return (b, on_sched[b["id"]]) if b is not None else None


def lead_item(featured: list[dict], crs: list[dict] = (), floor: list[dict] = ()) -> dict | None:
    """The item the opening line is about (see can_lead), or None. When no bill or meeting can lead, a topic with
    lead_fallback (config/<slug>.yaml) tries those kinds in its order: "record" (the strongest floor item in the
    sections' own order) and "crs" (the strongest CRS report shown). When nothing from the week can lead, a bill in
    the email that is on the House floor schedule (floor_lead) leads, its line saying so."""
    x = next((x for x in sorted(featured, key=lead_key) if can_lead(x)), None)
    if x is not None:
        return x
    pools = {"record": [f for f in featured if f["kind"] == "record"], "crs": list(crs)}
    for kind in active().LEAD_FALLBACK:
        x = next((y for y in sorted(pools[kind], key=order_key) if can_lead_fallback(y)), None)
        if x is not None:
            return x
    fl = floor_lead(featured, floor)
    return fl[0] if fl else None


def _action_clause(p: str) -> str:
    """'Approved by the X Committee.' -> 'was approved by the X Committee'; 'Passed the Senate, 62–33.' -> 'passed ...'."""
    p = re.sub(re.escape(actions.T["approved_changes"]) + "$", actions.T["with_changes"], p.rstrip("."))
    if re.match(r"(Approved|Reported|Signed|Sent|Placed|Received|Referred|Introduced|Debated)\b", p):
        return L["was"] + p[:1].lower() + p[1:]
    if re.match(r"(Passed|Failed|Became|Agreed)\b", p):
        return p[:1].lower() + p[1:]
    return L["saw_action_colon"] + lower_first(p)


def lead(featured: list[dict], year: int | None = None, crs: list[dict] = (), bills_by_label: dict | None = None,
         floor: list[dict] = ()) -> str:
    """The opening line, written by code: the most significant item, with its link, sponsor, plain-English action
    and description. That item does not appear again in the sections below. A floor item or CRS report that leads
    (lead_fallback) is shown as its own section would show it, line and description. A bill that leads because it
    is on the House floor schedule (floor_lead) is introduced by the schedule entry, in Coming up's words, then its
    description as the email shows it."""
    x = lead_item(featured, crs, floor)
    if x is None:
        return ""
    fl = floor_lead(featured, floor)
    if fl and fl[0] is x and not can_lead(x):
        f = fl[1]
        st = short_title(x)
        who = L["sponsor"].format(sponsor=esc(x["sponsor"])) if x.get("sponsor") else ""
        name = link(x["label"], x["url"]) + (f", {esc(st)}{who}" if st else who)
        w = dt.date.fromisoformat(f["floor_week"])
        return L["floor_senate_changes" if f.get("senate_changes") else "floor_bill"].format(
            date=f"{w:%b} {w.day}", name=name, summary=esc(x["verdict"]["summary"]))
    if x["kind"] == "crs":
        return crs_block(x, year)[0][2:]
    if x["kind"] == "record":
        return featured_block(x, year, bills_by_label or {})[0][2:]
    summary = esc(x["verdict"]["summary"])
    if x["kind"] == "bill":
        st = short_title(x)
        who = L["sponsor"].format(sponsor=esc(x["sponsor"])) if x.get("sponsor") else ""
        name = link(x["label"], x["url"]) + (f", {esc(st)}{who}," if st else (f",{who}," if who else ""))
        if x.get("section") == "new":
            return L["new_bill"].format(name=name, date=short_date(x.get("introduced"), year),
                                        summary=summary).replace(",,", ",") + \
                "".join(f" {version_text(v, year)}." for v in x.get("versions") or ())   # merge_versions
        a = top_action(x)
        clause = _action_clause(plain_action(a, x)) if a else action_phrase(x)
        when = L["on_date"].format(date=short_date(a["date"], year)) if a else L["this_week"]
        return f"{name} {esc(clause)}{when}. {summary}"
    if x.get("committees"):
        short, sub = committee_short(x["committees"][0])
        com = L["subcommittee"].format(committee=short) if sub else short
    else:
        com = L["committee"]
    desc = meeting_desc(x)
    if not adds_to(x["verdict"]["summary"], desc):
        summary = ""                                    # it only restates the line (featured_block's rule)
    return L["meeting"].format(committee=esc(com), kind=meeting_kind(x), date=short_date(x["date"], year),
                               desc=esc(desc), link=link(meeting_link_text(x), x["url"]), summary=summary).rstrip()


# ---------------------------------------------------------------- hearings and markups


# ---------------------------------------------------------------- lines

def _name_key(name: str) -> str:
    """'Maria D' Avanzo' and 'Maria D'Avanzo' (upcoming.fix_names) are one person: 'maria davanzo'."""
    name = upcoming.fix_names(name or "")
    return " ".join(re.sub(r"[^a-z ]", "", name.lower().replace("’", "'").replace("'", "")).split())


def in_scope_except(skip=frozenset()):
    """The topic's screen as meeting_desc's in_scope test, leaving out nominees in skip (names, _name_key form).
    meeting_desc tests each bill on the title text up to the next bill, so the last bill's text runs on into the
    nominations listed after it ("S.5239, to ensure that nitrile glove procurements comply ..., and the nominations
    of ... to be Inspector General", Senate Homeland Security, Dec 1, 2026): a bill is judged on its own words, cut
    where the nominations start."""
    def ok(text: str) -> bool:
        n = NOMINEE.match(text or "")
        if n:
            return _name_key(n.group(1)) not in skip and bool(active().groups(text))
        return bool(active().groups(re.split(r"\bnominations? of\b", text or "", maxsplit=1)[0]))
    return ok


def meeting_desc(m: dict, bills_by_label: dict | None = None, skip=frozenset()) -> str:
    """A short description (congress_common.upcoming.meeting_desc); long titles become the bills or nominees they
    list whose own words match this topic's screen. skip: nominees already named higher in the email (nominee_plan)."""
    return upcoming.meeting_desc(m, bills_by_label, in_scope_except(skip))


# "Ashley Stow, of Texas" in a meeting title: a person named for a nomination
NAMED = re.compile(r"([A-Z][A-Za-z.'’\-]+(?: [A-Z][A-Za-z.'’\-]+){1,3}), of (?:the )?[A-Z]")


def names_in(m: dict, desc: str) -> set[str]:
    """Nominees a meeting's line names: people the meeting's title names for a nomination whose names the line shows."""
    title = upcoming.fix_names(" ".join((m.get("title") or "").split()))   # as meeting_desc shows the names
    found = {n.group(1) for n in NOMINEE.finditer(title)} | {n.group(1) for n in NAMED.finditer(title)}
    return {_name_key(n) for n in found if n in desc}


def nominee_view(m: dict, bills_by_label: dict | None, seen: set) -> tuple[bool, frozenset]:
    """Whether the meeting gets a line, and which nominees its line leaves out, given the nominees already named
    higher in the email (seen). A meeting Claude kept is never dropped (Nov 30, 2026: the Dec 1 Senate Rules markup of
    the two FEC nominees vanished from Coming up because a hearing above had named them; a later meeting is news):
    - a line naming no one already named is unchanged;
    - a line built from the in-scope items a long title lists ("Markup including S. 5239, Dennis Kirk to be ...")
      leaves the named nominees out and keeps the rest ("Markup including S. 5239"); when nothing in scope is left
      without them, it names them again;
    - a line that is the meeting's own title is shown whole (a title can't be shortened).
    Adds the nominees the line shows to seen."""
    full = meeting_desc(m, bills_by_label)
    named = names_in(m, full)
    if not named & seen:
        seen |= named
        return True, frozenset()
    skip = frozenset(seen)
    short = meeting_desc(m, bills_by_label, skip)
    if short == full:                                   # the meeting's own title: shown whole, names and all
        seen |= named
        return True, frozenset()
    if short == upcoming.meeting_desc(m, bills_by_label, lambda text: False):
        return True, frozenset()                        # nothing in scope left without them: the line names them again
    seen |= names_in(m, short)
    return True, skip


def just_introduced(b: dict) -> bool:
    """A bill whose news is its introduction: in the week, or before it when the text was posted too late for that week."""
    return b.get("section") == "new" or b.get("section") == "late" and weekmod.text_is_as_introduced(b)


def bill_line(b: dict, year: int, actions: bool = True) -> str:
    st = short_title(b)
    bits = [link(b["label"], b["url"]) + (f" {esc(st)}" if st else "")]
    if b.get("sponsor") and not b.get("renamed"):      # a renamed bill's sponsor introduced the earlier bill
        bits.append(esc(b["sponsor"]))
    if just_introduced(b):
        bits.append(LINES["introduced"].format(date=short_date(b.get("introduced"), year)))
    elif b.get("section") == "late" and not top_actions(b):
        bits.append(LINES["new_version"].format(date=short_date(b.get("text_issued"), year)))
    line = " · ".join(bits)
    for v in b.get("versions") or ():                  # merge_versions: the same proposal's other bill
        line += f"  \n  {version_text(v, year)}"
    if actions and (b.get("section") == "moved" or b.get("section") == "late" and not just_introduced(b)):
        shown = top_actions(b)
        line += "".join(f"  \n  {short_date(a['date'], year)}: {esc(plain_action(a, b))}" for a in shown)
        more = actions_cut(b, len(shown))
        if more:
            line += f"  \n  {esc(LINES['more_actions'].format(n=more, actions='action' if more == 1 else 'actions'))}"
    return line


def actions_cut(b: dict, shown: int) -> int:
    """How many of the week's actions top_actions would list but ACTION_LINES left out (0 when all fit)."""
    return max(0, len(top_actions(b, n=10**6)) - shown)


def committees_shown(names: list[str]) -> str:
    """'House Small Business Subcommittee on Contracting and Infrastructure' -> 'House Small Business
    (subcommittee)'; several committees joined with '; ', each once."""
    out = []
    for n in names:
        short, sub = committee_short(n)
        shown = LINES["subcommittee"].format(committee=short) if sub else short
        if shown not in out and not (sub is False and LINES["subcommittee"].format(committee=short) in out):
            out.append(shown)
    return "; ".join(out)


def meeting_line(m: dict, year: int, bills_by_label: dict | None = None, full_names: bool = False,
                 skip=frozenset()) -> str:
    """full_names: Congress.gov's committee names (the full list, a record), else short names (the email).
    skip: nominees named higher in the email (nominee_view)."""
    bits = [esc(meeting_desc(m, bills_by_label, skip)), short_date(m["date"], year)]
    if m.get("committees"):
        bits.append(esc("; ".join(m["committees"]) if full_names else committees_shown(m["committees"])))
    if m.get("status") and m["status"].lower() != "scheduled":
        bits.append(esc(m["status"]))
    return " · ".join(bits) + f" ({link(meeting_link_text(m), m['url'])})"


# Words that say nothing about what a speech is about: shared only these, a heading and a speech are unrelated.
_FILLER = {"act", "acts", "bill", "bills", "senate", "house", "congress", "congressional", "federal", "amendment",
           "amendments", "text", "floor", "speech", "speeches", "session", "executive", "legislative", "calendar",
           "continued", "resolution", "joint", "concurrent", "nomination", "that", "this", "with", "from", "their",
           "which", "would", "about", "other", "purposes", "united", "states"}


def _stems(t: str) -> set[str]:
    """Content words of t, roughly stemmed ('chips' and 'chip', 'permits' and 'permitting' match)."""
    out = set()
    for w in re.findall(r"[a-z0-9]+", classify.norm(t or "").lower().replace("'s ", " ")):
        if len(w) > 3 and w not in _FILLER:
            out.add(w.rstrip("s")[:5])
    return out


def _bare_heading(title: str) -> str:
    """'Survivor justice tax prevention act — continued (Executive Session)' -> 'survivor justice tax prevention act'."""
    t = re.sub(r"\([^)]*\)", " ", classify.norm(title or "")).replace("—", " ").replace("--", " ")
    t = re.sub(r"\bcontinued\b", " ", t, flags=re.I)
    return " ".join(t.lower().split()).strip(" .,;:")


def title_describes(s: dict, bill_titles=()) -> bool:
    """True when the Record's section heading says what this speech (a section with a speaker) is about, so the line may show it. GPO heads a
    section with the business before the chamber (often a bill under a shell title, 'Survivor justice tax prevention
    act'), and a senator may speak on anything under it. The heading is shown when it matches the topic's screen
    terms ('AI chips'), shares a content word with the speech's checked description or verified quote ('National
    cyber director' over a speech on the cyber director's firing), or is the title of a bill listed this week (a
    heading marked 'continued' doesn't count as that: the debate under it ranges widely). Otherwise it is left out."""
    title = s.get("title") or ""
    if not title.strip():
        return False
    if active().groups(_bare_heading(title)):
        return True
    v = s.get("verdict") or {}
    if _stems(_bare_heading(title)) & _stems(f"{v.get('summary') or ''} {v.get('quote') or ''}"):
        return True
    if re.search(r"continued", title, re.I):
        return False
    bare = _bare_heading(title)
    return any(bare and bare == _bare_heading(b) for b in bill_titles if b)


def is_speech(s: dict) -> bool:
    """Members' remarks: one named member (run.attribute), or several, none named (speakers_mixed)."""
    return bool(s.get("speaker") or s.get("speakers_mixed"))


def record_title(title: str, bill_titles=()) -> str:
    """A Record heading as the email shows it: sentence case (nice_case) and 'H.r.' written 'H.R.'. (A bill's former
    title in a heading is already replaced at collection: week.retitle_record_headings.)"""
    t = nice_case(title or "", bill_titles)
    return re.sub(r"\b([HS])\.(r|res|j\. ?res|con\. ?res)\.", lambda m: f"{m.group(1)}.{m.group(2).title()}.", t)


def record_line(s: dict, year: int, bill_titles=()) -> str:
    """bill_titles: titles of the bills listed this week (title_describes). A member is named only when the whole
    line comes from their remarks (run.attribute); a line drawn from several members' remarks says so instead."""
    who = ""
    if s.get("speaker"):
        who = esc(s["speaker"]["label"]) + (LINES["printed_in_record"] if s["speaker"].get("inserted") else "") + ", "
    elif s.get("speakers_mixed"):
        who = esc(LINES["several_speakers"]) + ", "
    where = CHAMBER.get(s.get("chamber"), s.get("chamber") or "")
    title = record_title(s.get("title") or "", bill_titles)
    am = AMENDMENT_TITLE.match(title)
    a = s.get("amendment") or {}
    if am and am.group(1) and a.get("bill"):
        # "Sen. Ruben Gallego's amendment to S. 4784": whose and to which bill, from the text's opening paragraph
        # ("SA 7021. Mr. GALLEGO submitted an amendment ... to the bill S. 4784"; sources.amendment_info)
        sponsor = a.get("name") or " ".join(name_case(w) for w in (a.get("surname") or "").split())
        title = LINES["amendment_by"].format(member=LINES["amendment_member_senate" if a.get("chamber") == "SENATE"
                                                          else "amendment_member_house"].format(name=sponsor), bill=a["bill"])
    elif am:
        title = (LINES["amendment"].format(chamber=am.group(1).capitalize(), number=am.group(2)) if am.group(1)
                 else LINES["amendments"])
    # a section with no speaker (amendment text, communications, committee meetings) is named by its own heading;
    # a speech shows the heading only when it describes the speech
    shown = bool(am) or (not GENERIC_TITLE.match(title) and (not is_speech(s) or title_describes(s, bill_titles)))
    head = f": {esc(truncate(title))}" if shown else ""
    # Extensions of Remarks are printed, not spoken: "Extensions of Remarks floor" (Nov 24, 2026) said otherwise
    place = LINES["extensions"] if s.get("chamber") == "EXTENSIONS" else LINES["floor"].format(chamber=esc(where))
    return (f"{who}{place}, {short_date(s['date'], year)}{head} "
            f"({link(LINES['record_link'], s['url'])})")


def crs_line(x: dict, year: int) -> str:
    """'[IF13349](...) The Role of Circular Finance in Funding AI Investment · published Nov 16'."""
    when = LINES["updated" if x.get("updated") or (x.get("version") or 1) > 1 else "published"].format(date=short_date(x.get("date"), year))
    return f"{link(x['label'], x['url'])} {esc(truncate(x.get('title') or ''))} · {when}"


def crs_shown(wk: dict) -> list[dict]:
    """CRS reports that get a line: kept, a label the quote supports, Claude's quote found word for word, more than a
    passing mention, and a checked description (featurable). Passing mentions are only in the full list."""
    return sorted([x for x in wk.get("crs", []) if x["verdict"]["status"] == "kept" and x["verdict"]["topics"]
                   and x["verdict"].get("quote_from") in (None, "claude") and featurable(x)], key=order_key)


def crs_block(x: dict, year: int) -> list[str]:
    line = f"- {crs_line(x, year)}"
    if not adds_to(x["verdict"]["summary"], x.get("title") or ""):
        return [line]                                   # the description only restated the report's title
    return [f"{line}  \n  {esc(x['verdict']['summary'])}"]


DOC_KINDS = ("gao", "ethics", "pages")                           # wk keys and item kinds; section headings in text.yaml
_STATEMENT = re.compile(r"^Statement of the (?:Chairman and Ranking Member of the )?Committee on Ethics Regarding (.+)$", re.I)


def doc_title(x: dict) -> str:
    """A House Ethics statement's title is mostly boilerplate ("Statement of the Chairman and Ranking Member of the
    Committee on Ethics Regarding Representative Mike Collins"): shown as LINES["ethics_statement"]."""
    t = x.get("title") or ""
    m = _STATEMENT.match(t) if x["kind"] == "ethics" else None
    return LINES["ethics_statement"].format(who=m.group(1)) if m else t


def doc_line(x: dict, year: int) -> str:
    """'[B-337988](...) Application of the Antideficiency Act—... · posted Nov 17';
    '[House Ethics](...) Statement regarding Representative Mike Collins · posted Nov 23'."""
    label = x.get("label") or {"house": LINES["ethics_house"], "senate": LINES["ethics_senate"]}[x["chamber"]]
    return (f"{link(label, x['url'])} {esc(truncate(doc_title(x)))} · "
            f"{LINES[x.get('when') or 'posted'].format(date=short_date(x.get('date'), year))}")


def docs_shown(wk: dict, kind: str) -> list[dict]:
    """GAO decisions or ethics releases that get a line: kept as the main subject or a substantial part. Unlike other
    items, no label or quote is needed: the section, not a label, places the item, and the line is code's (link,
    title, date) plus a description only when it passed its check. (Full dry run, Nov 23, 2026: B-338606 was kept,
    but its one label failed the quote check, so it vanished from the email.)"""
    return sorted([x for x in wk.get(kind, []) if x["verdict"]["status"] == "kept"
                   and x["verdict"].get("centrality") in ("main subject", "substantial part")], key=order_key)


def doc_block(x: dict, year: int) -> list[str]:
    line = f"- {doc_line(x, year)}"
    if not x["verdict"].get("summary") or not adds_to(x["verdict"]["summary"], doc_title(x)):
        return [line]                                   # no checked description, or it only restated the title
    return [f"{line}  \n  {esc(x['verdict']['summary'])}"]


def cbo_for(b: dict, start: dt.date, end: dt.date) -> dict | None:
    return cbo.pick(b, start, end) if b.get("kind") == "bill" else None


_CBO_VERSION = re.compile(r"^As (ordered reported|reported|passed) by (.+?) on ([A-Z][a-z]+ \d{1,2}, \d{4})\.?$")
_CBO_INTRODUCED = re.compile(r"^As introduced on ([A-Z][a-z]+ \d{1,2}, \d{4})\.?$")


# A CBO estimate whose line is not a version line (a letter) is not named by its quoted title (2026-12-01: "titled
# “Preliminary Estimate of the Budgetary Effects of the Bipartisan American Affordability and Jobs Act of 2026, an
# Amendment in the Nature of a Substitute to H.R. 2347, the Survivor Justice Tax Prevention Act”" was most of the email's
# line). Only what the title itself says is kept: "Preliminary Estimate" -> the link reads "CBO preliminary estimate";
# "an Amendment in the Nature of a Substitute to H.R. 2347" (or "Amendment ... to") naming this bill -> "of an amendment
# to the bill". Any other title: the bare line, link, bill and date.
_CBO_PRELIMINARY = re.compile(r"\bpreliminary estimate\b", re.I)
_CBO_AMENDMENT = re.compile(r"(?i:\bamendment\b(?:\s+in\s+the\s+nature\s+of\s+a\s+substitute)?\s+to\s+)"
                            r"(?P<bill>" + cbo.BILL.pattern + r")")      # the bill number in capitals, as cbo.BILL


def cbo_parts(e: dict, bill: str = "") -> tuple[str, str]:
    """(link text, what the estimate covers) in plain words built from CBO's own line: 'As ordered reported by the
    House Committee on X on March 18, 2026' -> 'covering the version the House Committee on X approved on March 18,
    2026'. A line in another 'As ...' form is kept in CBO's words. A letter (no version line) is never quoted: its title
    gives at most 'preliminary' (link text) and 'of an amendment to the bill' (when the amendment is to ``bill``)."""
    what = " ".join(cbo.about(e).split())
    m = _CBO_VERSION.match(what)
    if m:
        return LINES["cbo"], LINES["cbo_version"].format(
            who=m.group(2), verb=LINES["cbo_passed"] if m.group(1) == "passed" else LINES["cbo_approved"], when=m.group(3))
    m = _CBO_INTRODUCED.match(what)
    if m:
        return LINES["cbo"], LINES["cbo_introduced"].format(when=m.group(1))
    if cbo.is_version_line(what):
        return LINES["cbo"], what[0].lower() + what[1:]
    text = LINES["cbo_preliminary"] if _CBO_PRELIMINARY.search(what) else LINES["cbo"]
    am = _CBO_AMENDMENT.search(what)
    to_this = bool(am and bill and cbo.named_bills(am.group("bill")) == {cbo.bill_token(bill)})
    return text, LINES["cbo_amendment"] if to_this else ""


def cbo_what(e: dict, bill: str = "") -> str:
    """What the estimate covers (cbo_parts), or "" for the bare line."""
    return cbo_parts(e, bill)[1]


def cbo_line(e: dict, year: int, bill: str) -> str:
    """'[CBO cost estimate](...) for H.R. 7934, published May 19, covering the version the House Committee on ...
    approved on March 18, 2026': whose estimate, when, and what it scored. A letter: '[CBO preliminary estimate](...)
    for H.R. 2347, published Nov 13, of an amendment to the bill', or the bare '[CBO cost estimate](...) for H.R. X,
    published DATE'. No cost figure (cbo.py says why)."""
    text, what = cbo_parts(e, bill)
    return esc(LINES["cbo_line"].format(link="\0LINK\0", bill=bill, date=short_date(cbo.day(e), year),
                                        what=what).rstrip(", ")).replace("\0LINK\0", link(text, e["url"]))


def with_cbo(text: str, x: dict, start: dt.date, year: int) -> str:
    """text, plus the bill's CBO line underneath when it has an estimate to show (cbo.pick). Not under a bill renamed
    since its stored text (week.rename_check): the estimate is of the earlier bill."""
    if x.get("renamed"):
        return text
    e = cbo_for(x, start, start + dt.timedelta(days=6))
    return text + (f"  \n  {cbo_line(e, year, x.get('label') or '')}" if e else "")


def line_for(x: dict, year: int, bills_by_label: dict, full_names: bool = False, skip=frozenset()) -> str:
    if x["kind"] == "crs":
        return crs_line(x, year)
    if x["kind"] in DOC_KINDS:
        return doc_line(x, year)
    if x["kind"] == "bill":
        return bill_line(x, year)
    if x["kind"] == "meeting":
        return meeting_line(x, year, bills_by_label, full_names, skip)
    return record_line(x, year, (bills_by_label or {}).values())


def featured_block(x: dict, year: int, bills_by_label: dict, skip=frozenset()) -> list[str]:
    w = why(x)
    line = f"- {line_for(x, year, bills_by_label, skip=skip)}"
    if x.get("renamed"):
        return [line]                                   # renamed since its stored text: no description from it
    if x["kind"] == "meeting" and not adds_to(x["verdict"]["summary"], meeting_desc(x, bills_by_label, skip)):
        return [line + (f"  \n  {w}" if w else "")]      # the description only restated the meeting's title
    return [f"{line}  \n  {esc(x['verdict']['summary'])}" + (f" {w}" if w else "")]


def also_line(x: dict, year: int, bills_by_label: dict) -> str:
    tag = ""                                            # no topic labels in the email (Abigail)
    if x["kind"] == "bill":
        if x.get("section") == "new":
            when = LINES["introduced"].format(date=short_date(x.get("introduced"), year))
        else:
            a = top_action(x)
            when = f"{short_date(a['date'], year)}: {lower_first(plain_action(a, x))}" if a else ""
        na = LINES["no_text"] if not x.get("has_text", True) else ""
        st = short_title(x)
        return f"- {link(x['label'], x['url'])}" + (f" {esc(st)}" if st else "") + f" · {esc(when)}{na}{tag}"
    if x["kind"] == "meeting":
        return f"- {esc(meeting_desc(x, bills_by_label))} · {short_date(x['date'], year)} ({link(meeting_link_text(x), x['url'])}){tag}"
    return f"- {record_line(x, year, (bills_by_label or {}).values())}{tag}"


def coming_up(wk: dict, shown: set | None = None) -> list[dict]:
    """Coming up items worth a line: kept, main subject or substantial part, a checked description, a passing quote
    and a label; meetings still Scheduled and dated after the send. A floor bill already shown above (shown) gets a
    line whatever its own verdict says, without its description (upcoming.due): the bill above passed, and the
    line is the only place the email says it is coming to the House floor. (S. 3296, the Nov 16 workforce email's
    top item, was on the schedule for the week of Nov 30; its floor item had no label, so Coming up left it out.)"""
    ok = []
    for x in wk.get("upcoming", []):
        if x.get("floor_week") and x.get("bill_key") in (shown or ()):
            ok.append(x)
            continue
        v = x.get("verdict") or {}
        if v.get("status") != "kept" or v.get("centrality") not in ("main subject", "substantial part"):
            continue
        if x.get("renamed_on_floor"):
            # judged on the floor title alone (week.collect_upcoming): no description, quote or labels to check;
            # shown as the title with no description (upcoming.coming_up_block)
            ok.append(x)
            continue
        if not v.get("summary") or not v.get("topics") or v.get("quote_from") not in (None, "claude"):
            continue
        if list_only_rule(x):
            continue
        ok.append(x)
    return upcoming.due(ok, wk.get("as_of"), shown)


def coming_up_block(x: dict, skip=frozenset()) -> list[str]:
    return upcoming.coming_up_block(x, x["verdict"]["summary"], in_scope_except(skip))


_S = TEXT["sections"]
SECTIONS = [(_S["moved"], lambda x: x["kind"] == "bill" and x.get("section") == "moved"),
            (_S["meetings"], lambda x: x["kind"] == "meeting"),
            (_S["new"], lambda x: x["kind"] == "bill" and x.get("section") == "new"),
            (_S["floor"], lambda x: x["kind"] == "record"),
            (_S["late"], lambda x: x["kind"] == "bill" and x.get("section") == "late")]


def _bills_by_label(wk: dict) -> dict:
    """Bills Claude kept as in scope (main subject or substantial part), by label: a markup is described by these."""
    return {b["label"]: b["title"] for b in wk.get("bills", []) if b.get("label") and b["verdict"]["status"] == "kept"
            and b["verdict"].get("centrality") in ("main subject", "substantial part")}


def floor_items(wk: dict) -> list[dict]:
    """The House floor schedule entries the email's Coming up would show for a bill in it (coming_up, every bill
    shown: a floor bill already in the email gets its line whatever its own verdict): floor_lead's candidates."""
    featured, _, _ = select(wk)
    return [x for x in coming_up(wk, {x.get("bill_key") or x["id"] for x in featured}) if x.get("floor_week")]


def email_plan(wk: dict) -> dict:
    """What the email shows, in its order: the lead, each section's items, CRS reports and Coming up, with each
    meeting's nominee_view applied in that order (a nominee is named on the first line that lists them). The email
    (body) and the full list's "in the email" marks both come from here."""
    featured, _, _ = select(wk)
    bl = _bills_by_label(wk)
    crs_xs = crs_shown(wk)
    top = lead_item(featured, crs_xs, floor_items(wk))
    seen, skip = set(), {}
    if top is not None and top["kind"] == "meeting":
        seen |= names_in(top, meeting_desc(top))
    sections = []
    for head, pick in SECTIONS:
        xs = []
        picked = dedupe_joint([x for x in featured if pick(x) and x is not top])   # the lead item is not repeated below
        if head in (_S["floor"], _S["meetings"]):
            picked.sort(key=lambda x: str(x.get("date") or ""))   # by day; on one day, most significant first
        for x in picked:
            if x["kind"] == "meeting":
                keep, skip[x["id"]] = nominee_view(x, bl, seen)
                if not keep:
                    continue
            xs.append(x)
        sections.append((head, xs))
    # Passing mentions and items without a checked description are only in the full list (Abigail: "Not helpful").
    cu = []
    for x in coming_up(wk, {x.get("bill_key") or x["id"] for x in featured}):
        if top is not None and not can_lead(top) and x.get("floor_week") and x.get("bill_key") == top["id"]:
            continue                                    # the top item is this floor entry (floor_lead): said once
        if x["kind"] == "meeting":
            keep, skip[x["id"]] = nominee_view(x, None, seen)
            if not keep:
                continue
        cu.append(x)
    return {"featured": featured, "bl": bl, "top": top, "sections": sections,
            "crs": sorted([x for x in crs_xs if x is not top], key=lambda x: str(x.get("date") or "")),   # by day
            "coming_up": cu, "skip": skip}


REVIEW_KINDS = ("bills", "meetings", "upcoming", "record", "crs", *DOC_KINDS)   # every list sent to Claude (run.build)
BACK_KINDS = ("bills", "meetings", "record")                                    # the recess week's days since (run.build)


def unreviewed(wk: dict) -> int:
    """Items sent for review that Claude never judged, of every kind, explored samples included, and the recess week's
    days since. They go out as plain lines under "not reviewed" (full list); they hold a send only through the run's
    LLMCheck (a failed call, a source down, or more than half the items failing), or in a week that looks quiet."""
    back = wk.get("back") or {}
    return len({id(x) for x in [x for k in (*REVIEW_KINDS, "explored") for x in wk.get(k, [])]
                + [x for k in BACK_KINDS for x in back.get(k, [])]
                if (x.get("verdict") or {}).get("status") == "unreviewed"})


def day_list(days: list[str]) -> str:
    """['2026-11-24', '2026-11-27'] -> 'Nov 24 and 27'; across months 'Nov 30 and Dec 1'."""
    ds = [dt.date.fromisoformat(d) for d in days]
    out = [f"{d:%b} {d.day}" if i == 0 or d.month != ds[i - 1].month else str(d.day) for i, d in enumerate(ds)]
    return out[0] if len(out) == 1 else ", ".join(out[:-1]) + " and " + out[-1]


def recess_note(wk: dict) -> str | None:
    """A recess week's opening line, from the Daily Digest (week.day_session): only pro forma Senate sessions, only brief
    House sessions with no votes, no committee meetings. None in any other week."""
    if not weekmod.recess(wk):
        return None
    R, ss = TEXT["recess"], wk.get("session") or []
    sen = [d["date"] for d in ss if d["senate"] == "pro forma"]
    hou = [d["date"] for d in ss if d["house"] == "brief"]
    return " ".join([R["senate_pro_forma"].format(days=day_list(sen)) if sen else R["senate_none"],
                     R["house_brief"].format(days=day_list(hou)) if hou else R["house_none"],
                     R["no_committees"]])


def back_shown(wk: dict) -> list[dict]:
    """The days since the week (wk["back"], run.back_days), the items that would be featured in a week's email: every
    week, bills with a floor vote in those days; a recess week, everything, once a chamber met (a recess that goes on has
    no "since Congress returned")."""
    back = wk.get("back") or {}
    if back.get("recess", True) and not any(d["senate"] == "met" or d["house"] == "met" for d in back.get("session") or []):
        return []
    featured, _, _ = select({k: back.get(k, []) for k in BACK_KINDS})
    return featured


def back_section(wk: dict, year: int) -> list[str]:
    xs = back_shown(wk)
    if not xs:
        return []
    back = wk["back"]
    if back.get("recess", True):
        # the window's days, not the Record's: the run is early Wednesday and Tuesday's Record is often not out yet
        # (Dec 2, 2026: the section had Dec 1 items under a "(Nov 30)" heading)
        n = (back["end"] - back["start"]).days + 1
        days = [str(back["start"] + dt.timedelta(days=i)) for i in range(n)]
        head = TEXT["recess"]["back_heading"]
    else:
        days = sorted({a["date"] for x in xs for a in x.get("week_actions") or [] if weekmod.floor_vote(a)})
        head = TEXT["since_heading"]
    bl = _bills_by_label({"bills": back.get("bills", [])})
    return ([f"## {head.format(days=day_list(days))}", ""]
            + [with_cbo(l, x, back["start"], year) for x in xs for l in featured_block(x, year, bl)] + [""])


def full_list_ids(wk: dict) -> set:
    """Every item the full list shows (full_list): kept items of the week, kept Coming up entries, and the recess week's
    days since that the email shows."""
    return ({x["id"] for k in ("bills", "meetings", "record", "crs", *DOC_KINDS) for x in wk.get(k, [])
             if x["verdict"]["status"] == "kept"}
            | {x["id"] for x in wk.get("upcoming", []) if (x.get("verdict") or {}).get("status") == "kept"}
            | {x["id"] for x in back_shown(wk)})


def email_ids(wk: dict) -> set:
    """Every item the email shows (body)."""
    plan = email_plan(wk)
    ids = {x["id"] for _, xs in plan["sections"] for x in xs} | {x["id"] for x in plan["crs"]}
    ids |= {x["id"] for x in plan["coming_up"]} | {x["id"] for x in back_shown(wk)}
    ids |= {x["id"] for k in DOC_KINDS for x in docs_shown(wk, k)}
    ids |= {v["bill"]["id"] for _, xs in plan["sections"] for x in xs for v in x.get("versions") or ()}
    if plan["top"] is not None:
        ids.add(plan["top"]["id"])
        ids.add(plan["top"].get("bill_key") or plan["top"]["id"])
    return ids


def full_list_note(start: dt.date, wk: dict) -> str | None:
    """'9 more items from the week are in the full list.' when the full list shows items the email doesn't."""
    n = len(full_list_ids(wk) - email_ids(wk))
    if n <= 0:
        return None
    return TEXT["full_list_link"].format(n=n, items="item" if n == 1 else "items", are="is" if n == 1 else "are",
                                         url=active().list_url(start))


def cut_notes(wk: dict) -> list[str]:
    """What the email leaves out; empty when nothing was: a source that refused the run (pages.ocwr), and, with numbers,
    explored items that qualified beyond the explore.MAX_IN_EMAIL shown. (Items Claude never reviewed hold the send instead: unreviewed.)"""
    refused = (wk.get("pages_info") or {}).get("refused") or []
    out = [TEXT["not_checked"].format(sources=" and ".join(refused))] if refused else []
    xs = wk.get("explored", [])
    left = len(explore.eligible(xs)) - sum(bool(x.get("explored_in_email")) for x in xs)
    if left > 0:
        out.append(TEXT["explore_cut"].format(n=left, items="item" if left == 1 else "items",
                                              were="was" if left == 1 else "were", max=explore.MAX_IN_EMAIL))
    return out


def _glance_text(x: dict, year: int, bl: dict, skip) -> str | None:
    """One At a glance bullet for a bill or meeting: its identifier and the checked description its section shows,
    or None when it has no description of its own to show (a renamed bill, a meeting whose description only restates
    its title)."""
    G = TEXT["at_a_glance"]
    summ = ((x.get("verdict") or {}).get("summary") or "").strip()
    if not summ or x.get("renamed"):
        return None
    summ = esc(summ if summ.endswith((".", "!", "?")) else summ + ".")
    if x["kind"] == "bill":
        st = short_title(x)
        line = G["bill"].format(link=link(x["label"], x["url"]), title=esc(st) if st else "", summary=summ).replace("  ", " ").replace(" :", ":")
        a = top_action(x) if outcome(bill_rank(x)) else None
        what = plain_action(a, x) if a else None
        if not what:
            return line
        what = esc(what)
        return G["bill_outcome"].format(line=line, date=short_date(a["date"], year), what=what if what.endswith(".") else what + ".")
    if x["kind"] in DOC_KINDS:
        if x["verdict"].get("status") != "kept" or x["verdict"].get("centrality") not in ("main subject", "substantial part") \
                or not adds_to(summ, doc_title(x)):
            return None
        label = x.get("label") or {"house": LINES["ethics_house"], "senate": LINES["ethics_senate"]}.get(x.get("chamber"), "")
        return G["doc"].format(link=link(label, x["url"]), summary=summ)
    if x["kind"] == "meeting":
        if not adds_to(x["verdict"]["summary"], meeting_desc(x, bl, skip)):
            return None
        return G["meeting"].format(what=esc(committees_shown(x["committees"])) if x.get("committees") else G["meeting_unnamed"],
                                   link=link(meeting_link_text(x), x["url"]), date=short_date(x["date"], year), summary=summ)
    return None


def glance(start: dt.date, wk: dict, plan: dict | None = None, with_top: bool = False) -> list[str]:
    """The At a glance block, under the top item: up to `max` of the other bills and meetings the email shows, one line each
    from the item's checked description. Bills that became law or were voted down come first, then those that passed or went to the President, then the
    order the sections use (order_key): H.R. 2347 became law on Dec 3, 2026 and the AI email's block left it out. [] when
    fewer than `min` qualify."""
    G = TEXT["at_a_glance"]
    plan = plan or email_plan(wk)
    year = (start + dt.timedelta(days=6)).year
    top = plan["top"]
    cands = sorted([x for _, xs in plan["sections"] for x in xs if x is not top]
                   + [x for k in DOC_KINDS for x in docs_shown(wk, k)],
                   key=lambda x: (-outcome(bill_rank(x)) if x["kind"] == "bill" else 0, *order_key(x)))
    if with_top and top is not None:
        cands.insert(0, top)
    shown = (sum(len(xs) for _, xs in plan["sections"]) + (top is not None) + len(plan["crs"]) + len(plan["coming_up"])
             + sum(len(docs_shown(wk, k)) for k in DOC_KINDS))
    if shown < G["min_email_items"]:
        return []                                       # a short email: the block would be the list below, twice
    out = []
    seen = {top.get("bill_key") or top["id"]} if top is not None and not with_top else set()   # else the top item is already the opening
    for x in cands:
        if x["kind"] not in ("bill", "meeting", *DOC_KINDS):
            continue
        key = x.get("bill_key") or x["id"]
        if key in seen:
            continue
        text = _glance_text(x, year, plan["bl"], plan["skip"].get(x["id"], frozenset()))
        if text:
            seen.add(key)
            out.append((x, text))
        if len(out) == G["max"]:
            break
    lines = []
    for x, text in out:       # two bills with the same short title are told apart by sponsor (text is code-built, so the sponsor is checked data)
        if x["kind"] == "bill" and x.get("sponsor") and not x.get("renamed") and short_title(x) and len({y.get("sponsor") for y, _ in out if y["kind"] == "bill" and short_title(y) == short_title(x)}) > 1:
            text = text.replace(esc(short_title(x)), f"{esc(short_title(x))} ({esc(x['sponsor'])})", 1)
        lines.append(f"- {text}")
    out = lines
    return [f"## {G['heading']}", "", *out, ""] if len(out) >= G["min"] else []


def coverage(start: dt.date, wk: dict) -> str | None:
    """What the week's scan covered, from the counts the run recorded (week.collect) and the verdicts: how many bills,
    meetings and Record sections were scanned, and how many items passed the keyword screen and were judged. A count
    the run did not record is left out; None when there is nothing to say. Says nothing about what was kept or shown
    (the line above the footer does)."""
    C = TEXT["coverage"]
    n = wk.get("counts") or {}
    parts = [f for f in (
        C["scanned_bills"].format(n=f"{n['bills_acting']:,}", date=short_date(start, start.year)) if "bills_acting" in n else None,
        C["scanned_meetings"].format(n=f"{n['meetings_in_week']:,}") if "meetings_in_week" in n else None,
        C["scanned_record"].format(n=f"{n['record_granules']:,}") if "record_granules" in n else None) if f]
    judged = [x for k in ("bills", "meetings", "record", "crs", *DOC_KINDS) for x in wk.get(k, [])
              if not x.get("explored_in_email") and (x.get("verdict") or {}).get("status") in ("kept", "dropped")]
    reviewed = C["reviewed"].format(n=f"{len(judged):,}", items="item" if len(judged) == 1 else "items") if judged else ""
    scanned = C["scanned"].format(parts=", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]) if parts else ""
    if not (scanned or reviewed):
        return None
    year = (start + dt.timedelta(days=6)).year
    return C["line"].format(week=week_label(start), year=year, scanned=scanned, reviewed=reviewed).strip()


def body(start: dt.date, wk: dict) -> str:
    year = (start + dt.timedelta(days=6)).year
    plan = email_plan(wk)
    featured, bl, top, skip = plan["featured"], plan["bl"], plan["top"], plan["skip"]
    out = []
    rn = recess_note(wk)
    if rn:
        out += [rn, ""]
    ld = lead(featured, year, crs_shown(wk), bl, floor_items(wk))
    if ld:
        out += [f"## {_S['top']}", "", with_cbo(ld, top, start, year), ""]
    out += glance(start, wk, plan)
    for head, xs in plan["sections"]:
        if xs:
            out += [f"## {head}", ""] + [with_cbo(l, x, start, year) for x in xs
                                         for l in featured_block(x, year, bl, skip.get(x["id"], frozenset()))] + [""]
    if plan["crs"]:
        out += [f"## {_S['crs']}", ""] + [l for x in plan["crs"] for l in crs_block(x, year)] + [""]
    for kind in DOC_KINDS:
        xs = docs_shown(wk, kind)
        if xs:
            out += [f"## {_S[kind]}", ""] + [l for x in xs for l in doc_block(x, year)] + [""]
    out += back_section(wk, year)
    cu = plan["coming_up"]
    if cu:
        out += [f"## {upcoming.HEADING}", ""] + [l for x in cu for l in coming_up_block(x, skip.get(x["id"], frozenset()))] + [""]
    cv = coverage(start, wk)
    if cv:
        out += [cv, ""]
    notes = cut_notes(wk)
    if notes:
        out += [" ".join(notes), ""]
    fl = full_list_note(start, wk)
    if fl:
        out += [fl, ""]
    from .topics import REPO_URL
    out += [footer(how_url(active().SLUG), REPO_URL)]   # one line (topic_mail.footer)
    return "\n".join(out)


def full_list(start: dt.date, wk: dict) -> str:
    """Every kept item with its topics, centrality and quote, for lists/<slug>/<week>.md (linked from the email)."""
    year = (start + dt.timedelta(days=6)).year
    bl = _bills_by_label(wk)
    kept = sorted([x for k in ("bills", "meetings", "record", "crs", *DOC_KINDS) for x in wk.get(k, [])
                   if x["verdict"]["status"] == "kept"],
                  key=order_key)
    unrev = [x for k in REVIEW_KINDS for x in wk.get(k, [])
             if (x.get("verdict") or {}).get("status") == "unreviewed"]
    F = TEXT["full_list"]
    out = [F["title"].format(name=active().NAME, week=week_label(start), year=year), "",
           F["intro"].format(how=active().site + "#how"), ""]
    rn = recess_note(wk)
    if rn:
        out += [rn, ""]
    for x in kept:
        q = x["verdict"].get("quote")
        ls = "; ".join(x["verdict"]["topics"])
        summ = None if x.get("renamed") else x["verdict"].get("summary")
        ren = (" · " + esc(F["renamed"].format(title=x.get("title") or "", old=x.get("stale_text_title") or "",
                                                  package=x.get("stale_text_package") or ""))) if x.get("renamed") else ""
        out.append(with_cbo(f"- {line_for(x, year, bl, full_names=True)}" + (f"  \n  {esc(summ)}" if summ else "") + f"  \n  *{esc(x['verdict'].get('centrality') or '')}*" + ren
                            + (F["outside_search"] if x.get("pool") else "")
                            + (f" · *({esc(ls)})*" if ls else "") + (f" · “{esc(q)}”" if q else ""), x, start, year))
    up = [x for x in wk.get("upcoming", []) if (x.get("verdict") or {}).get("status") == "kept"]
    if up:
        in_email = {x["id"] for x in email_plan(wk)["coming_up"]}
        out += upcoming.record_header(wk.get("as_of"), wk.get("upcoming_rechecked_at"))
        for x in up:
            renamed = x.get("renamed_on_floor")
            out.append(upcoming.record_line(x, x["id"] in in_email,
                                            f"*{esc(x['verdict'].get('centrality') or '')}*"
                                            + (" · " + esc(F["renamed_on_floor"].format(floor=x.get("title") or "",
                                                                                      congress=x.get("congress_gov_title") or ""))
                                               if renamed else "")
                                            + (f" · {esc(x['verdict']['summary'])}" if x["verdict"].get("summary") and not renamed else "")
                                            + (f" · “{esc(x['verdict']['quote'])}”" if x["verdict"].get("quote") else ""),
                                            in_scope_except()))
    bs = back_section(wk, year)
    if bs:
        out += [""] + bs
    if unrev:
        out += ["", F["unreviewed"], ""]
        out += [f"- {link(x.get('label') or F['item'], x['url'])} {esc(truncate(x['title']))}" for x in unrev]
    return "\n".join(out) + "\n"


def top_text(start: dt.date, wk: dict) -> str | None:
    """The top item as the reader sees it, in plain text (the opening line under "Top item"), or None when no item
    leads. The subject line is written from this and checked against it."""
    year = (start + dt.timedelta(days=6)).year
    plan = email_plan(wk)
    return subject_line.plain(lead(plan["featured"], year, crs_shown(wk), plan["bl"], floor_items(wk))) or None


def floor_top(wk: dict) -> tuple[dict, dict] | None:
    """(bill, floor entry) when the top item is a bill on the House floor schedule (floor_lead), else None."""
    plan = email_plan(wk)
    top = plan["top"]
    if top is None or top["kind"] != "bill" or can_lead(top):
        return None
    fl = floor_lead(plan["featured"], floor_items(wk))
    return fl if fl and fl[0] is top else None


def floor_subject(x: dict, f: dict, max_chars: int = subject_line.MAX_CHARS) -> str:
    """The written part of the subject for a floor_lead top item, without a model call and no stronger than the
    schedule, which lists the bill as one that "may be considered": 'House floor schedule lists vote on Senate changes
    to H.R. 2347', or, when that is too long, 'House floor schedule lists vote on H.R. 2347' (Haiku's 'House vote set
    on ...' and 'House to vote on ...', Dec 1, 2026, said more than the schedule)."""
    S = TEXT["subject_floor"]
    forms = [S["senate_changes"], S["short"]] if f.get("senate_changes") else [S["bill"]]
    for form in forms:
        t = form.format(bill=x["label"])
        if len(t) <= max_chars:
            return t
    return forms[-1].format(bill=x["label"])


def subject(start: dt.date, wk: dict, use_model: bool = True, ask_fn=None, llm=None) -> tuple[str, dict]:
    """(the subject, how it was written) by congress_common.subject: the topic's readable name and a short, checked
    version of the top item; the name alone when no item leads. No date (2026-12-01). A top item from the House floor
    schedule (floor_lead) gets fixed wording (floor_subject), no model call, checked against the top item like any
    option; if the check found a problem, the top item's own words (subject.fallback). llm: the run's
    topic_mail.LLMCheck; a subject call that fails is recorded there (congress_common.subject.write) and holds a send."""
    ft = floor_top(wk)
    if ft is None:
        return subject_line.write(active().NAME, top_text(start, wk), use_model=use_model, ask_fn=ask_fn, llm=llm)
    top = top_text(start, wk)
    written = floor_subject(*ft)
    problems = subject_line.check(written, top)
    rec = {"top": subject_line.norm(top), "how": "House floor schedule top item: fixed wording, no model call",
           "options": [written], "turned_down": [], "usd": 0.0}
    if problems:
        rec["turned_down"] = [{"value": written, "reason": "; ".join(problems)}]
        written = subject_line.fallback(top)
        rec["how"] = "fallback: the top item's own words"
    rec["written"] = written
    return subject_line.compose(active().NAME, written), rec
