"""Build (and optionally send) one week's email for one topic (its name and tag: config/<slug>.yaml).

    congress-ai --topic congress-ai --week 2026-11-16 --mode dry-run --out out/

--week is the Monday the week starts (default: the last full Monday–Sunday week, US Eastern).
--mode dry-run (default) writes out/<week>.md, <week>.json (counts, spend, problems) and
<week>.items.json (every screened item with Claude's verdict) and touches nothing else. draft saves a
Buttondown draft (with --preview-to, also a test copy to those addresses); send sends to the topic's tag.

Needs CONGRESS_API_KEY (api.data.gov) and ANTHROPIC_API_KEY. Without the Anthropic key, or with --no-llm,
every screened item is listed as not reviewed and nothing is sent.

What holds a send (topic_mail.LLMCheck, one per run; the owner's rule of 2026-12-05): a missing ANTHROPIC_API_KEY, any
model call that still fails after its retries (classification, the description retry, the subject line), a source
that can't be read (the Record, the floor schedule, a CRS/CBO/GAO/ethics listing: week.route_errors), or more than
half of the run's items failing one by one. The draft is saved, the run exits HELD_EXIT (3) and state is not saved.
One bill, text, CRS report or letter that can't be read, or one item the model gave no usable answer for, does not
hold: it is left out, or listed as not reviewed, and is in the run's JSON (llm_check.item_failures). A week that looks
quiet is checked first: if a call failed, the key is missing, a source was down, or any item went unreviewed, it is
held the same way (exit 3, nothing drafted, state not saved), since a quiet week has no email to carry a plain line.

state/<topic>.json remembers which bill text versions were already screened and which bills were already
reported, so text GovInfo publishes late shows up once, in "Found this week, dated earlier". Scheduled runs
and manual sends save it (--save-state); manual dry-run, draft and example runs don't. It is written only
after the email went out as asked (Buttondown confirms the send, or the requested draft is saved; or the week
was quiet), so a run that fails or is held before then can be rerun and finds the same items.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

from congress_common import http
import topic_mail
from topic_mail import HELD_EXIT, HeldSend, LLMCheck, posts

from . import classify, explore, grouped, render, screen, sources, topics, week

http.UA = {"User-Agent": "congress-ai-weekly (github.com/abigailhaddad/congress-ai-weekly)"}

KEEP_SEEN_DAYS = 90
# the subject's one call costs well under a cent (congress_common/subject.yaml); with less than this much of the cap
# left, the run has reached its cap (classify.SpendCapReached)
SUBJECT_RESERVE_USD = 0.01
# exit code when the Claude spend cap is reached: not 3 (a held send, which saves a draft), so the step and the run fail
CAP_EXIT = 4


def find_raw(quote: str, text: str) -> int:
    """Position of a (normalized) quote in raw Record text, allowing any whitespace and GPO's `` '' quote marks."""
    parts = []
    for ch in classify.norm(quote):
        if ch == " ":
            parts.append(r"\s+")
        elif ch == '"':
            parts.append(r"(?:\"|``|''|“|”)")
        elif ch == "'":
            parts.append(r"(?:'|’|‘)")
        elif ch == "-":
            parts.append(r"(?:-|—|–|--)")
        else:
            parts.append(re.escape(ch))
    m = re.search("".join(parts), text)
    return m.start() if m else -1


def supporting_spans(item: dict, g: dict) -> list[tuple[int, int]]:
    """Where in the granule's text the email's line for this item comes from: every passage Claude was shown
    (its description is written from them), the opening it was shown when the description came from the retry,
    and the quote. Positions in g["text"]; the item's source is the heading, a blank line, then that text."""
    off = len(item.get("source") or "") - len(g["text"])
    spans = [(p["start"] - off, p.get("end", p["start"] + len(p.get("text") or "")) - off)
             for p in item.get("passages") or []]
    v = item["verdict"]
    if v.get("summary") and v.get("summary_retry") and v["summary"] == (v["summary_retry"] or "").strip():
        spans.append((0, screen.HEAD - off))
    q = v.get("quote") or ""
    pos = find_raw(q, g["text"]) if q else -1
    if pos >= 0:
        spans.append((pos, pos + len(q)))
    return [(lo, hi) for lo, hi in spans if hi > 0]


def mark_several_speakers(items: list[dict]) -> None:
    """Before Claude reads them: a Record section whose passages come from more than one member is marked, and the
    prompt tells Claude to describe it as an exchange among members, since its line will name no one (attribute)."""
    for x in items:
        g = x.get("granule")
        if x.get("kind") != "record" or not g:
            continue
        off = len(x.get("source") or "") - len(g["text"])
        who = set()
        for p in x.get("passages") or []:
            who |= sources.speakers_between(g, p["start"] - off, p.get("end", p["start"] + len(p.get("text") or "")) - off)
        if len({b for b in who if b}) > 1:
            x["several_speakers"] = True


def attribute(item: dict) -> None:
    """For a kept Record section: the member speaking where the quote appears, from GovInfo's member list, and
    only when everything the line says comes from that member's own remarks. A Record section often holds several
    members' speeches (the Senate's "Legislative Session" on Nov 18, 2026 ran 26 pages with a dozen senators);
    when the passages behind the description come from more than one member, the line names no one and says so
    (speakers_mixed, render.record_line), and when part of them has no known speaker, it names no one."""
    g = item.pop("granule", None)
    if not g or item["verdict"]["status"] != "kept":
        return
    who = set()
    for lo, hi in supporting_spans(item, g):
        who |= sources.speakers_between(g, lo, hi)
    if len({b for b in who if b}) > 1:
        item["speakers_mixed"] = True
        return
    pos = find_raw(item["verdict"]["quote"], g["text"])
    if pos < 0:
        return
    m, inserted = sources.speaker_at(g, pos)
    if m is None or who - {m["bioguide"]}:
        return                                          # some of the line comes from text no member is known for
    if m and not (m.get("name") and m.get("party") and m.get("state")):
        try:
            m = sources.fill_member(m)
        except Exception as exc:  # noqa: BLE001 - no name is shown rather than a wrong one
            print(f"member lookup failed for {m.get('parsed')}: {exc}", file=sys.stderr)
    if m and m.get("name") and m.get("party") and m.get("state"):   # GovInfo sometimes lists a member with no name
        item["speaker"] = {"label": sources.record_member_label(m), "bioguide": m["bioguide"], "inserted": inserted}


def slim(x: dict) -> dict:
    y = {k: v for k, v in x.items() if k not in ("source", "granule")}
    y["source_chars"] = len(x.get("source") or "")
    return y


def load_state(p: Path) -> dict:
    return json.loads(p.read_text()) if p.exists() else {"seen_versions": {}, "reported": {}}


def save_state(p: Path, state: dict, wk: dict, start: dt.date, as_of: dt.datetime) -> None:
    for v in wk["versions"]:
        state["seen_versions"][v["package_id"]] = v["date_issued"]
    cutoff = str(as_of.date() - dt.timedelta(days=KEEP_SEEN_DAYS))
    state["seen_versions"] = {k: d for k, d in sorted(state["seen_versions"].items()) if (d or "") >= cutoff}
    for b in wk["bills"]:
        if b["verdict"]["status"] == "kept":
            state["reported"].setdefault(b["id"], str(start))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")


def record_week(state_path: Path, state: dict, e: dict, start: dt.date, as_of: dt.datetime, xrows: list[dict]) -> None:
    """state/<topic>.json and the exploration logs, written once the week's email went out as asked (or there was
    nothing to send)."""
    save_state(state_path, state, e["week"], start, as_of)
    explore.append(explore.log_path(), explore.LOG_FIELDS, str(start), xrows)
    explore.append(explore.inscope_path(), explore.INSCOPE_FIELDS, str(start),
                   explore.inscope_rows(str(start), e["items"] + e["explored"]))


def back_days(wk: dict, as_of: dt.datetime, state: dict) -> dict | None:
    """The days from the Monday after the week through the day before the run (the run is Wednesday: Monday and
    Tuesday), read on a copy of the state (nothing from these days is saved: next week's email reads them again and
    shows them again; each email stands alone, Abigail). Every week: bills with a floor vote in those days (week.floor_vote;
    Dec 1, 2026: the House cleared H.R. 2347, the permitting bill, the Monday after a week the email covered, and Coming
    up had dropped the vote as taken). A recess week (week.recess): bills new or moved, committee meetings and the Record
    too. Bills only as new or moved (not "found late": the week's own text is not in the copy yet). None when there are
    no such days."""
    recess = week.recess(wk)
    b_start = wk["end"] + dt.timedelta(days=1)
    b_end = as_of.astimezone(week.EASTERN).date() - dt.timedelta(days=1)
    if b_end < b_start:
        return None
    st = copy.deepcopy(state)
    for v in wk.get("versions", []):                    # the week's text is screened in the week, not again here
        st.setdefault("seen_versions", {})[v["package_id"]] = str(as_of.date())
    bw = week.collect(b_start, as_of, st, end=b_end,
                      parts=frozenset({"meetings", "record"}) if recess else frozenset())
    bills = [b for b in bw["bills"] if b.get("section") in ("new", "moved")]
    if not recess:
        bills = [b for b in bills if any(week.floor_vote(a) for a in b.get("week_actions") or [])]
    return {"start": b_start, "end": b_end, "recess": recess, "session": bw["session"], "errors": bw["errors"],
            "bills": bills, "meetings": bw["meetings"], "record": bw["record"]}


def build(start: dt.date, as_of: dt.datetime, state: dict, use_llm: bool, cap: float, llm=None) -> dict:
    """llm: the run's topic_mail.LLMCheck; every model call made here records into it."""
    wk = week.collect(start, as_of, state)
    back = back_days(wk, as_of, state)
    if back is not None:
        wk["back"] = back
        wk["errors"] += [f"days since the week ({back['start']}..{back['end']}): {e}" for e in back["errors"]]
    back_items = [x for k in render.BACK_KINDS for x in (back or {}).get(k, [])]
    # Record, then CRS reports, GAO decisions and ethics releases, last. If the spend cap is reached anywhere,
    # classify.SpendCapReached stops the run before anything is drafted or sent (main).
    items = (wk["bills"] + wk["meetings"] + wk["upcoming"] + wk["record"] + wk.get("crs", [])
             + [x for k in render.DOC_KINDS for x in wk.get(k, [])])

    # exploration: a seeded sample of what the screen passed over (explore.py)
    explored = []
    for x in explore.sample(wk["misses"], str(start)):
        if x["kind"] == "bill" and not week.complete_bill(x, start, wk["end"], state, wk["first_run"], wk["errors"], {}):
            continue   # no action this week to show it under
        if x["kind"] == "bill" and not week.check_explored_bill(x, wk["errors"]):
            continue   # renamed since its stored text (week.rename_check): that text is not the bill
        explored.append(screen.explore_passages(x))

    mark_several_speakers(items + explored + back_items)
    res_b = None
    if use_llm:
        res = classify.classify(items, cap, llm=llm)
        res_x = classify.classify(explored, max(0.0, cap - (res["spend"]["usd"] or 0)), llm=llm)
        if back_items:
            res_b = classify.classify(back_items, max(0.0, cap - (res["spend"]["usd"] or 0) - (res_x["spend"]["usd"] or 0)),
                                      llm=llm)
    else:
        for x in items + explored + back_items:
            x["verdict"] = {"status": "unreviewed", "topics": [], "quote": None, "quote_from": None, "centrality": None,
                            "why": "no model"}
        res = {"spend": None, "problems": ["model not called"]}
        res_x = {"spend": None, "problems": ["model not called"]}
    for x in explore.pick_for_email(explored, render.item_rank):
        x["explored_in_email"] = True
        {"bill": wk["bills"], "meeting": wk["meetings"], "record": wk["record"]}[x["kind"]].append(x)
    for x in wk["record"] + [x for x in explored if x["kind"] == "record"] + (back or {}).get("record", []):
        attribute(x)
    wk["explored"] = explored
    count = lambda xs, s: sum(1 for x in xs if x["verdict"]["status"] == s)  # noqa: E731
    featured, also, rest = render.select(wk)
    screened = {k: [x for x in wk[k] if not x.get("explored_in_email")] for k in ("bills", "meetings", "record")}
    stats = {k: {"screened": len(v), "kept": count(v, "kept"), "dropped": count(v, "dropped"),
                 "unreviewed": count(v, "unreviewed")} for k, v in screened.items()}
    xstats = {"sampled": len(explored), "broad": sum(x["pool"] == "broad" for x in explored),
              "control": sum(x["pool"] == "control" for x in explored), "kept": count(explored, "kept"),
              "dropped": count(explored, "dropped"), "unreviewed": count(explored, "unreviewed"),
              "in_email": sum(bool(x.get("explored_in_email")) for x in explored),
              "pool_sizes": {"missed_screen": sum(len(v) for v in wk["misses"].values()),
                             "hit_broad": sum(1 for v in wk["misses"].values() for x in v if x.get("broad_terms"))}}
    docs_meta = {k: {**wk[f"{k}_info"], "kept": count(wk[k], "kept"), "dropped": count(wk[k], "dropped"),
                     "unreviewed": count(wk[k], "unreviewed"), "in_email": [x["id"] for x in render.docs_shown(wk, k)]}
                 for k in render.DOC_KINDS if f"{k}_info" in wk}
    # a week whose only news is a GAO decision or an ethics release still has an email
    back_meta = None if back is None else {
        "start": str(back["start"]), "end": str(back["end"]), "session": back["session"], "llm": res_b,
        **{k: {"screened": len(back[k]), "kept": count(back[k], "kept"), "unreviewed": count(back[k], "unreviewed")}
           for k in render.BACK_KINDS},
        "in_email": [x["id"] for x in render.back_shown(wk)]}
    kept = (sum(s["kept"] for s in stats.values()) + xstats["in_email"]
            + sum(len(d["in_email"]) for d in docs_meta.values()) + len((back_meta or {}).get("in_email", [])))
    crs_items = wk.get("crs", [])
    crs_meta = {**wk.get("crs_info", {}), "kept": count(crs_items, "kept"), "dropped": count(crs_items, "dropped"),
                "unreviewed": count(crs_items, "unreviewed"), "in_email": [x["label"] for x in render.crs_shown(wk)]}
    cbo_meta = {**wk.get("cbo_info", {}), "in_email": {b["label"]: e["url"] for b in featured if b["kind"] == "bill"
                                                       for e in [render.cbo_for(b, start, wk["end"])] if e}}
    meta = {"topic": topics.active().TAG, "slug": topics.active().SLUG, "week_start": str(start), "week_end": str(wk["end"]), "as_of": as_of.isoformat(timespec="seconds"),
            "congress": wk["congress"], "first_run": wk["first_run"], "fetched": wk["counts"], "screen": stats,
            "excluded": wk["excluded"], "fetch_errors": wk["errors"], "llm": res, "explore": xstats, "llm_explore": res_x,
            "record_days": wk["record_days"], "session": wk.get("session"), "recess": week.recess(wk), "back": back_meta,
            "quiet": kept == 0, "crs": crs_meta, "cbo": cbo_meta, "floor_votes": wk.get("floor_votes", {}), **docs_meta,
            "email": {"featured": [x["id"] for x in featured], "also": [x["id"] for x in also], "list_only": len(rest),
                      "centrality": {c: sum(1 for x in items + explored if x["verdict"].get("centrality") == c)
                                     for c in classify.CENTRALITY}},
            "quotes_from_screen": sum(1 for x in items if x["verdict"].get("quote_from") == "screen")}
    subject = None
    if kept:
        # one cheap call for the subject (congress_common.subject), inside the week's cap
        spent = sum(float(((r or {}).get("spend") or {}).get("usd") or 0) for r in (res, res_x, res_b))
        if use_llm and cap - spent < SUBJECT_RESERVE_USD:
            raise classify.SpendCapReached(f"Claude spend ${spent:.2f} leaves less than ${SUBJECT_RESERVE_USD:.2f} of the "
                                           f"run's cap ${cap:.2f} for the subject line")
        subject, meta["subject"] = render.subject(start, wk, use_model=use_llm, llm=llm)
    body = render.body(start, wk) if kept else None
    return {"meta": meta, "subject": subject, "body": body, "week": wk, "items": items, "explored": explored}


def apply_grouped(e: dict, t, stem: Path, week_start: dt.date) -> None:
    """Topics with `grouped_layout: true` in their config get the body regrouped by subject (grouped.py). Any failure
    or failed check keeps the standard layout and says so in the run log and in the saved counts; main() then holds a send, since
    readers expect the grouping (owner, 2026-12-23). A week too short to group is not a failure."""
    if not t.GROUPED_LAYOUT or not e.get("body"):
        return
    try:
        body, report = grouped.regroup(week_start, e["week"], e["body"])
    except grouped.GroupedSkipped as exc:
        print(f"grouped layout skipped: {exc}", file=sys.stderr)
        e["meta"]["grouped_layout"] = {"used": False, "why": str(exc)}
    except grouped.GroupedError as exc:
        # the readers asked for this layout, so a week that falls back is shown on the run page, not just in the log
        print(f"::warning::grouped layout not used, standard layout kept: {exc}", file=sys.stderr)
        e["meta"]["grouped_layout"] = {"used": False, "why": str(exc), "failed": True}
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
                f.write(f"**{t.NAME}: the grouped layout failed its check, so the standard layout was used.** {exc}\n\n")
    else:
        e["body"] = body
        e["meta"]["grouped_layout"] = {"used": True, **report}
        for f in report.get("flags", []):        # for whoever runs it: shown on the run page, never stops the send
            print(f"::warning::grouped layout: {f}", file=sys.stderr)
        if report.get("flags") and os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as fh:
                fh.write(f"**{t.NAME}: grouped layout, to look at**\n\n" + "".join(f"- {f}\n" for f in report["flags"]) + "\n")
    stem.with_suffix(".json").write_text(json.dumps(e["meta"], indent=1, ensure_ascii=False))
    stem.with_suffix(".md").write_text(e["subject"] + "\n\n" + e["body"] + "\n")


def already_sent(t, start: dt.date, root: Path = Path(".")) -> str | None:
    """Why this week's edition needs no second run, or None. A scheduled retry (the newsletter-cron Worker dispatches the
    run again a few hours later with the same inputs) must not rebuild a week that went out: state/ already holds the
    week's items, so the rebuild would be a different email, rewrite lists/<week>.md (which the sent email links to)
    and pay for the model calls again. Looks at posts/ (a real sent post, not an example) and at Buttondown through
    topic-mail's find_edition (an edition sent or scheduled whose post wasn't committed). A Buttondown lookup that
    fails is not an answer: the run goes on, and topic-mail's send() still never sends an edition twice."""
    path = posts.post_path(root, t.SLUG, str(start))
    if path.is_file():
        meta, _ = posts.read_post(path)
        if str(meta.get("example", "false")).strip().lower() != "true":
            return f"posts/{t.SLUG}/{start}.md exists"
    if os.environ.get("BUTTONDOWN_API_KEY"):
        try:
            from topic_mail import core
            done = [e for e in core.find_edition(t.TAG, edition(t.SLUG, start)) if e.get("status") in core.DONE]
        except Exception as exc:  # noqa: BLE001 - a failed lookup is not "not sent"; go on, send() is the last guard
            print(f"already-sent check could not ask Buttondown ({type(exc).__name__}: {exc}); going on", file=sys.stderr)
            return None
        if done:
            return f"Buttondown has {edition(t.SLUG, start)} as {done[0].get('status')}"
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="congress-ai")
    ap.add_argument("--week", help="Monday the week starts (default: last full week)")
    ap.add_argument("--as-of", help="treat this moment (ISO, UTC) as now for the Congress.gov update window")
    ap.add_argument("--mode", choices=["dry-run", "draft", "send"], default="dry-run")
    ap.add_argument("--out", type=Path, default=Path("out"))
    ap.add_argument("--cache", type=Path, default=Path("cache/http"), help="cache for immutable downloads")
    ap.add_argument("--topic", default="congress-ai", choices=sorted(topics.MODULES),
                    help="which email: congress-ai (AI), congress-workforce (federal workforce), congress-permitting "
                         "(permitting reform), congress-nuclear (nuclear energy) or congress-transparency (government "
                         "transparency and ethics, and Congress's own capacity)")
    ap.add_argument("--state", type=Path, help="default state/<topic>.json")
    ap.add_argument("--lists", type=Path, help="where the full weekly list goes; default lists/<topic>/")
    ap.add_argument("--save-state", action="store_true", help="write state/<topic>.json once the email went out as asked")
    ap.add_argument("--cap", type=float, help="most to spend on Claude this run, USD (default: the topic's config)")
    ap.add_argument("--preview-to", action="append", default=[], help="with --mode draft: email a test copy here")
    ap.add_argument("--example", action="store_true", help="label the draft an example; it never counts as the week's edition")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--send-anyway", action="store_true",
                    help="send although a source could not be read or the grouped layout failed (after looking at the draft); failed "
                         "Claude calls, unreviewed items, too many failed items and a quiet-looking week still hold")
    ap.add_argument("--rebuild", action="store_true",
                    help="with --publish-example: build the week afresh instead of using the approved Buttondown draft")
    ap.add_argument("--publish-example", action="store_true",
                    help="write the approved example to posts/<topic>/<week>.md for the hub with `example: true` in the "
                         "front matter (no note in the body); emails no one. Only after Abigail approves it.")
    a = ap.parse_args(argv)
    if a.preview_to and a.mode != "draft":
        ap.error("--preview-to needs --mode draft")
    if a.publish_example and (a.mode != "dry-run" or a.example or a.preview_to):
        ap.error("--publish-example only writes posts/; use it with --mode dry-run and without --example/--preview-to")
    as_of = dt.datetime.fromisoformat(a.as_of.replace("Z", "+00:00")) if a.as_of else dt.datetime.now(dt.timezone.utc)
    if as_of.tzinfo is None:
        as_of = as_of.replace(tzinfo=dt.timezone.utc)
    if a.publish_example and not a.rebuild:
        # Publish exactly the example Abigail approved: the Buttondown draft for edition <slug>-<week>-example (read only).
        t = topics.use(a.topic)
        start_ = dt.date.fromisoformat(a.week) if a.week else week.last_full_week(as_of.astimezone(week.EASTERN).date())
        subject, body = approved_example(t.TAG, t.SLUG, start_, former=t.FORMER_TAGS)
        p = posts.write_post(Path("."), t.TAG, t.SLUG, str(start_), subject, body, example=True)
        print(json.dumps({"example_post": str(p), "from": f"Buttondown draft {edition(t.SLUG, start_, True)}"}))
        return 0
    start = dt.date.fromisoformat(a.week) if a.week else week.last_full_week(as_of.astimezone(week.EASTERN).date())
    if start.weekday() != 0:
        ap.error("--week must be a Monday")
    if as_of.astimezone(week.EASTERN).date() <= start + dt.timedelta(days=6):
        ap.error("the week has not ended yet")
    http.CACHE = a.cache
    # a missing ANTHROPIC_API_KEY is a problem: it holds a send, quiet week or not. --no-llm asks for no calls (a test
    # run), so the key isn't required then; a send of a week with items is held anyway, since none was reviewed
    llm = LLMCheck(required=not a.no_llm)
    use_llm = not a.no_llm and llm.available
    if not use_llm and not a.no_llm:
        print("ANTHROPIC_API_KEY is not set: items will be listed as not reviewed, and nothing will be sent", file=sys.stderr)

    t = topics.use(a.topic)
    if a.mode == "send" and not a.example and not a.publish_example:
        why = already_sent(t, start)
        if why:   # before any fetch or model call
            print(json.dumps({"topic": t.TAG, "week": str(start), "skipped": f"already sent ({why})"}))
            return 0
    a.state = a.state or t.state_path
    a.lists = a.lists or t.lists_dir
    state = load_state(a.state)
    try:
        e = build(start, as_of, state, use_llm, a.cap if a.cap is not None else t.CAP_USD, llm=llm)
    except classify.SpendCapReached as exc:
        # nothing drafted, sent or saved (state/ untouched, so a rerun finds the same items); the run fails
        print(f"::error::SPEND CAP REACHED, nothing sent: {exc}. The caps are set well above real spend "
              f"(config/{t.SLUG}.yaml cap_usd_per_week), so find out why the run cost that much before rerunning "
              f"(--cap raises it for one run).", file=sys.stderr)
        return CAP_EXIT
    src_errors = week.route_errors(e["meta"]["fetch_errors"], llm)   # sources down hold; single items count toward the share
    held_fetch = src_errors if (src_errors or llm.items_over_share) else []
    if llm.items_over_share:
        held_fetch = e["meta"]["fetch_errors"]
    a.out.mkdir(parents=True, exist_ok=True)
    a.out = a.out / t.SLUG
    a.out.mkdir(parents=True, exist_ok=True)
    stem = a.out / str(start)
    e["meta"]["llm_check"] = {**llm.summary(), "problems": llm.problems, "notes": llm.notes}
    e["meta"]["retry_waited_s"] = round(topic_mail.retry_waited(), 1)   # seconds spent waiting to retry model calls
    stem.with_suffix(".json").write_text(json.dumps(e["meta"], indent=1, ensure_ascii=False))
    stem.with_suffix(".items.json").write_text(json.dumps([slim(x) for x in e["items"] + e["explored"]], indent=1,
                                                          ensure_ascii=False, default=str))
    xrows = explore.log_rows(str(start), e["explored"])
    explore._write(stem.with_suffix(".exploration.csv"), explore.LOG_FIELDS, xrows)
    print(json.dumps({"week": str(start), "quiet": e["meta"]["quiet"], "screen": e["meta"]["screen"],
                      "explore": e["meta"]["explore"], "spend": (e["meta"]["llm"] or {}).get("spend"),
                      "spend_explore": (e["meta"]["llm_explore"] or {}).get("spend")}))
    if e["meta"]["quiet"]:
        back = e["week"].get("back") or {}
        unreviewed = sum(1 for x in e["items"] + e["explored"] + [x for k in render.BACK_KINDS for x in back.get(k, [])]
                         if (x.get("verdict") or {}).get("status") == "unreviewed")
        not_read = llm.problems + ([f"{unreviewed} items were not reviewed by Claude"] if unreviewed else [])
        if a.mode == "send" and held_fetch:
            # nothing to draft, but a source that couldn't be read may be why the week looks quiet: the run fails
            # (exit 3, as a held send) and state is not saved, so a rerun reads the week again
            print(f"HELD: a quiet week with {len(held_fetch)} fetch errors; nothing drafted or sent, "
                  "state not saved", file=sys.stderr)
            return HELD_EXIT
        if not_read:
            # failed calls (or no key, or --no-llm) leave items unreviewed, and an unreviewed week looks quiet: not a
            # quiet week. Nothing to draft; state is not saved in any mode, so a rerun reads the week again. A send
            # run fails.
            print("HELD: the week looks quiet, but the model calls did not all work: " + "; ".join(not_read)
                  + ". Nothing drafted or sent, state not saved", file=sys.stderr)
            return HELD_EXIT if a.mode == "send" else 0
        empty = week.api_problems(e["week"])
        if empty:
            # a 200 with empty lists: nothing drafted, state not saved (a rerun reads the week again), the run fails
            return topic_mail.quiet_exit(empty, t.SLUG)
        if a.save_state:
            record_week(a.state, state, e, start, as_of, xrows)
        return topic_mail.quiet_exit([], t.SLUG)
    stem.with_suffix(".md").write_text(e["subject"] + "\n\n" + e["body"] + "\n")
    # the full list; the email links to it when it has more (render.full_list_note), and the workflow commits lists/
    # so the link works
    a.lists.mkdir(parents=True, exist_ok=True)
    (a.lists / f"{start}.md").write_text(render.full_list(start, e["week"]))
    if a.publish_example:
        apply_grouped(e, t, stem, start)
        p = posts.write_post(Path("."), t.TAG, t.SLUG, str(start), e["subject"], e["body"], example=True)
        print(json.dumps({"example_post": str(p)}))
        return 0
    mode = a.mode
    if mode in ("send", "draft") and e["week"].get("upcoming"):
        # Coming up: re-check meeting status right before saving or sending; canceled or postponed ones drop out
        changed = week.refresh_upcoming(e["week"])
        print(json.dumps({"coming_up_rechecked": changed}), file=sys.stderr)
        if changed:
            e["body"] = render.body(start, e["week"])
            stem.with_suffix(".md").write_text(e["subject"] + "\n\n" + e["body"] + "\n")
        (a.lists / f"{start}.md").write_text(render.full_list(start, e["week"]))   # record what Coming up said, and why
    apply_grouped(e, t, stem, start)   # after the Coming up re-check, which re-renders the standard body
    if a.send_anyway and src_errors and not llm.items_over_share:
        print(f"::warning::sending without {len(src_errors)} source(s), as asked: " + "; ".join(src_errors), file=sys.stderr)
        llm.sources_down.clear()
        held_fetch = []
    if mode == "send":
        why = []
        if held_fetch:
            why.append(f"{len(held_fetch)} fetch errors")
        layout = e["meta"].get("grouped_layout") or {}
        if layout.get("failed") and not a.send_anyway:
            why.append(f"the grouped layout failed ({layout['why']})")
        if not use_llm:       # no key / --no-llm: nothing was reviewed. One refused item is a plain line, not a hold
            why.append(f"{render.unreviewed(e['week'])} items were not reviewed by Claude")
        if why:
            print("NOT SENDING, saving a draft instead: " + "; ".join(why), file=sys.stderr)
            mode = "draft"
    if mode == "dry-run":
        if a.save_state and not llm.problems:
            record_week(a.state, state, e, start, as_of, xrows)
        return 0
    from topic_mail import send
    subject = (topics.TEXT["example_prefix"] if a.example else "") + e["subject"]
    ed = edition(t.SLUG, start, example=a.example)
    try:
        r = send(t.TAG, subject[:250], e["body"], edition=ed, mode=mode, preview_to=a.preview_to or None, llm=llm)
    except HeldSend as exc:
        # mode send and a model call failed (or no key): topic-mail saved the draft instead; state is not saved
        print(f"HELD: the send was saved as a draft, not sent: {exc}", file=sys.stderr)
        return HELD_EXIT
    print(json.dumps({"topic": t.TAG, **{x: r.get(x) for x in ("action", "id", "status", "tag_id")}}))
    if a.mode == "send" and mode == "draft":
        # held: the draft is saved, but the run fails (the workflow opens an issue) and state is not saved,
        # so a rerun of the week finds the same items
        print("HELD: the send was saved as a draft, not sent: " + "; ".join(why + llm.problems), file=sys.stderr)
        return HELD_EXIT   # 3, not 2: argparse exits 2 on a usage error, and the workflow treats 3 as "held"
    if mode == "send" and not posts_sent(r):
        print(f"NOT CONFIRMED: Buttondown did not report the email as sent ({r.get('action')}, status "
              f"{r.get('status')}); state not saved", file=sys.stderr)
        return HELD_EXIT
    if mode == "send" and not a.example:
        sent_subject, sent_body, sent_at = posts.sent_copy(r, e["subject"], e["body"])   # on a rerun, what Buttondown sent
        p = posts.write_post(Path("."), t.TAG, t.SLUG, str(start), sent_subject, sent_body, sent_at=sent_at)
        print(json.dumps({"post": str(p)}))
    if a.save_state and not llm.problems:
        # only now: a run that fails or is held before this point leaves state/ as it was. A draft run whose model
        # calls failed saves no state either: those items were never really reviewed
        record_week(a.state, state, e, start, as_of, xrows)
    return 0


def edition(slug: str, start: dt.date, example: bool = False) -> str:
    """topic-mail's edition key, with the tag name: what stops a second send and which draft is updated. The
    Federal Register email for the same issue sends to the same tag, so the slug keeps the two apart."""
    return f"{slug}-{start}" + ("-example" if example else "")


def approved_example(tag: str, slug: str, start: dt.date, finder=None, former: tuple[str, ...] = ()) -> tuple[str, str]:
    """Subject (without '[Example] ') and body of the example draft for this week, read from Buttondown.
    Exactly one must exist; nothing is guessed. topic-mail finds drafts by the tag name saved in each draft's
    metadata (not the tag id) and the edition, so drafts saved before the tag was renamed carry a former name:
    those are searched too. Drafts from before editions carried the slug ('<week>-example') are searched only
    under former names: the current tag is shared with the Federal Register email, whose drafts could have that form."""
    if finder is None:
        from topic_mail.core import find_edition as finder
    found = [e for name in (tag, *former) for e in finder(name, edition(slug, start, example=True))]
    found += [e for name in former for e in finder(name, f"{start}-example")]
    if len(found) != 1:
        raise SystemExit(f"expected one Buttondown example draft for {tag} {start}, found {len(found)}")
    e = found[0]
    body = re.sub(r"^\s*<!--\s*buttondown-editor-mode:[^>]*-->\s*", "", e.get("body") or "")   # Buttondown's editor marker
    return re.sub(r"^" + re.escape(topics.TEXT["example_prefix"].strip()) + r"\s*", "", e.get("subject") or ""), body


def posts_sent(r: dict) -> bool:
    return posts.was_sent(r)


if __name__ == "__main__":
    sys.exit(main())
