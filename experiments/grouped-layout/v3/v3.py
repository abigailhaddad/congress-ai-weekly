"""v3: the reader-requested grouped layout from code templates, with Claude limited to (1) a topic from a closed list per item and
(2) one "would ..." clause per bill that code checks against the bill's summary. No hand edits.

    v3.py run <week> [--runs N] [--tag T]    N full runs (topics + clauses), each written to out/<tag><week>-<k>.md
    v3.py parse <week>                       no API: show the parsed items

Input: the published post (posts/congress-transparency/<week>.md), parsed back into items (the renderer writes it
in a fixed format), plus Congress.gov API data for scheduled bills (sponsor, actions), cached in api_cache/.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

from congress_common import actions as A

HERE = Path(__file__).resolve().parent
POSTS = HERE.parents[2] / "posts" / "congress-transparency"   # repo-relative (was a home-dir path)
OUT = HERE / "out"
CACHE = HERE / "api_cache"
MODEL = "claude-sonnet-5-5"
PRICE_IN, PRICE_OUT = 3.0, 15.0           # assumed $/M tokens, not verified for this model id
YEAR = 2026
LINK = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")
MON = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
SEC = {"A": "MEASURES ON THE FLOOR OR IN COMMITTEE", "B": "KEY CONGRESSIONAL ACTIONS", "C": "ALSO THIS WEEK"}

TOPICS = {  # closed list (v2), phrase -> definition
    "Stock Trading Restriction Legislation": "Bills, speeches and CRS reports about banning or restricting stock trading by Members of Congress.",
    "Whistleblower Protection Legislation": "Bills, speeches and floor action on protecting whistleblowers or contractors from retaliation. Nominations to offices with 'whistleblower' in the title go under Watchdog and Oversight Nominations.",
    "Watchdog and Oversight Nominations": "Hearings, markups and floor steps on nominations to inspector general posts, Comptroller General, the Office of Government Ethics, the Federal Election Commission, and offices of accountability or whistleblower protection.",
    "Inspectors General Funding and Independence": "Bills about funding or access for inspectors general (not nominations).",
    "Ethics Committee Actions": "House or Senate Ethics Committee releases, reports, rule changes and statements.",
    "Open Government and Public Information": "Bills about public databases, FOIA, publishing federal spending or settlement information, banning secret agreements, federal records and advisory-committee transparency, and floor speeches on them.",
    "Epstein Files Transparency": "The Epstein Files Transparency Act and related bills, speeches or votes.",
    "Campaign Finance and the FEC": "Campaign finance disclosure bills and CRS reports on the Federal Election Commission itself (not FEC nominations).",
    "Intelligence and Classification": "Intelligence authorization; declassification of documents (including Senate floor discussion of declassifying documents); classified information.",
    "Congressional Budget Office and Budget Scoring": "Bills about CBO scoring and budget-process rules.",
    "Congressional Operations and Procedure": "House and Senate procedure and administration: confirming nominations in batches, regular order and the appropriations process, House administration CRS products.",
    "Oversight Powers and Executive Power": "Congress's investigative and subpoena powers, Speech or Debate, court cases on executive power and civil service protections, the Congressional Review Act.",
    "Conflicts of Interest, Lobbying and Foreign Agents": "Conflict-of-interest and ethics rules for officials and detailees, foreign-agent lobbying, special government employees' outside income.",
    "GAO Legal Decisions": "GAO legal decisions.",
}
CODE_TOPIC = {"ethics": "Ethics Committee Actions", "gao": "GAO Legal Decisions"}


# ---------------------------------------------------------------- dates
def pdate(s: str, year: int = YEAR) -> dt.date | None:
    m = re.search(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* (\d{1,2})\b(?:, (\d{4}))?", s or "")
    return dt.date(int(m.group(3) or year), MON[m.group(1)], int(m.group(2))) if m else None


def fdate(d: dt.date, year: bool = False) -> str:
    return f"{d.strftime('%b')} {d.day}" + (f", {d.year}" if year or d.year != YEAR else "")


# ---------------------------------------------------------------- parse the post
def links(s):
    return [(t, u) for t, u in LINK.findall(s)]


def strip_links(s):
    return LINK.sub(r"\1", s)


def split_items(body):
    """(section, raw block) for every bullet, plus the top-item paragraph and the intro paragraphs."""
    out, intro, section = [], [], ""
    for block in re.split(r"\n(?=## |- )", body.strip()):
        if block.startswith("## "):
            head, _, rest = block.partition("\n")
            section = head[3:].strip()
            rest = rest.strip()
            if section == "Top item" and rest:
                out.append((section, rest.split("\n\n")[0]))
            continue
        if not section:
            intro += [p.strip() for p in block.split("\n\n") if p.strip()]
            continue
        if block.startswith("- "):
            keep = []
            for ln in block.split("\n"):
                if not ln.strip():
                    break
                keep.append(ln)
            out.append((section, "\n".join(keep)[2:]))
    return out, intro


BILL_HEAD = re.compile(r"^\[(?P<label>(?:H\.R\.|S\.|H\. ?Res\.|S\. ?Res\.|H\.J\.Res\.|S\.J\.Res\.) ?\d+)\]\((?P<url>[^)]+)\) ?(?P<title>[^·]*?)\s*(?:· (?P<sponsor>(?:Rep|Sen|Del|Res)\. [^·]+?))?\s*(?:· introduced (?P<intro>[A-Z][a-z]{2} \d+))?\s*$")


def parse_item(section, raw, n, week):
    lines = [l.strip() for l in raw.split("\n")]
    first, rest = lines[0], [l for l in lines[1:] if l]
    x = {"id": f"{week[5:]}-{n:02d}", "section": section, "raw": raw, "links": links(raw), "facts": []}
    if section == "Top item":
        m = re.match(r"New this week: \[(?P<label>[^\]]+)\]\((?P<url>[^)]+)\), (?P<title>.+?) from (?P<sponsor>(?:Rep|Sen)\. .+?\)), introduced (?P<intro>[A-Z][a-z]{2} \d+)\. (?P<summary>.+)$", first)
        if m:
            return {**x, "kind": "bill", "label": m["label"], "url": m["url"], "title": m["title"].strip(), "sponsor": m["sponsor"],
                    "introduced": pdate(m["intro"]), "actions": [], "summary": m["summary"].strip()}
        m = re.match(r"(?P<committee>.+?) held an? (?P<kind>[a-z ]+?) on (?P<date>[A-Z][a-z]{2} \d+): (?P<desc>.+?) \((?P<link>\[[^\]]+\]\([^)]+\))\)\.\s*(?P<summary>.*)$", first)
        if m:
            t, u = links(m["link"])[0]
            return {**x, "kind": "meeting", "committee": m["committee"], "date": pdate(m["date"]), "desc": m["desc"],
                    "link": (t, u), "summary": m["summary"].strip(), "scheduled": False}
        raise ValueError(f"top item not parsed: {first[:120]}")
    if section == "Coming up":
        m = re.match(r"(?P<when>Week of [A-Z][a-z]{2} \d+|[A-Z][a-z]{2} [A-Z][a-z]{2} \d+) · House floor · (?P<bill>.+)$", first)
        if m:
            b = BILL_HEAD.match(m["bill"])
            return {**x, "kind": "bill", "label": b["label"], "url": b["url"], "title": b["title"].strip(), "sponsor": None,
                    "introduced": None, "actions": [], "summary": " ".join(rest), "scheduled": f"for the House floor the {m['when'][0].lower() + m['when'][1:]}" if m["when"].startswith("Week") else f"for the House floor on {m['when']}"}
        m = re.match(r"(?P<when>[A-Z][a-z]{2} [A-Z][a-z]{2} \d+|[A-Z][a-z]{2} \d+) · (?P<committee>[^·]+?) · (?P<desc>.+?) \((?P<link>\[[^\]]+\]\([^)]+\))\)$", first)
        if m:
            t, u = links(m["link"])[0]
            return {**x, "kind": "meeting", "committee": m["committee"], "date": pdate(m["when"]), "when": m["when"], "desc": m["desc"],
                    "link": (t, u), "summary": " ".join(rest), "scheduled": True}
        raise ValueError(f"coming-up item not parsed: {first[:120]}")
    b = BILL_HEAD.match(first)
    if b:
        acts, summ, extra = [], [], []
        for l in rest:
            m = re.match(r"^([A-Z][a-z]{2} \d+): (.+)$", l)
            if m and not l.startswith("[CBO"):
                acts.append((pdate(m[1]), m[2]))
            elif l.startswith("[CBO"):
                extra.append(l)
            else:
                summ.append(l)
        return {**x, "kind": "bill", "label": b["label"], "url": b["url"], "title": b["title"].strip(), "sponsor": (b["sponsor"] or "").strip() or None,
                "introduced": pdate(b["intro"]) if b["intro"] else None, "actions": acts, "summary": " ".join(summ), "cbo": extra}
    m = re.match(r"^\[(?P<id>[A-Z0-9]+)\]\((?P<url>https://www\.congress\.gov/crs-product/[^)]+)\) (?P<title>.+) · (?P<verb>updated|published) (?P<date>[A-Z][a-z]{2} \d+)$", first)
    if m:
        return {**x, "kind": "crs", "label": m["id"], "url": m["url"], "title": m["title"], "verb": m["verb"], "date": pdate(m["date"]), "summary": " ".join(rest)}
    m = re.match(r"^\[(?P<id>B-\d+)\]\((?P<url>[^)]+)\) (?P<title>.+) · posted (?P<date>[A-Z][a-z]{2} \d+)$", first)
    if m:
        return {**x, "kind": "gao", "label": m["id"], "url": m["url"], "title": m["title"], "date": pdate(m["date"]), "summary": " ".join(rest)}
    m = re.match(r"^\[(?P<who>House Ethics|Senate Ethics)\]\((?P<url>[^)]+)\) (?P<title>.+) · posted (?P<date>[A-Z][a-z]{2} \d+)$", first)
    if m:
        return {**x, "kind": "ethics", "label": m["who"], "url": m["url"], "title": m["title"], "date": pdate(m["date"]), "summary": " ".join(rest)}
    m = re.match(r"^(?:(?P<speaker>.+?), )?(?P<chamber>House|Senate) floor, (?P<date>[A-Z][a-z]{2} \d+)(?:: (?P<title>.+?))? \((?P<link>\[Congressional Record\]\([^)]+\))\)$", first)
    if m:
        t, u = links(m["link"])[0]
        return {**x, "kind": "record", "speaker": m["speaker"], "chamber": m["chamber"], "date": pdate(m["date"]), "title": m["title"] or "",
                "link": (t, u), "summary": " ".join(rest)}
    m = re.match(r"^(?P<desc>.+?) · (?P<date>[A-Z][a-z]{2} \d+) · (?P<committee>[^·]+?) \((?P<link>\[[^\]]+\]\([^)]+\))\)$", first)
    if m:
        t, u = links(m["link"])[0]
        return {**x, "kind": "meeting", "committee": m["committee"], "date": pdate(m["date"]), "desc": m["desc"], "link": (t, u),
                "summary": " ".join(rest), "scheduled": False}
    raise ValueError(f"item not parsed ({section}): {first[:140]}")


def parse_post(week):
    text = (POSTS / f"{week}.md").read_text()
    front, body = text.split("---", 2)[1:]
    meta = dict(l.split(": ", 1) for l in front.strip().split("\n") if ": " in l)
    blocks, intro = split_items(body)
    intro = [p for p in intro if not p.startswith("*An earlier version")]
    items = [parse_item(s, r, i + 1, week) for i, (s, r) in enumerate(blocks)]
    start = dt.date.fromisoformat(week)
    end = start + dt.timedelta(days=6)
    for s, _ in blocks:   # "Since Congress returned (Nov 30 and Dec 1)": the edition also covers those days
        if s.startswith("Since Congress returned"):
            ds = re.findall(r"[A-Z][a-z]{2} \d+", s)
            end = max([end] + [pdate(d) for d in ds])
    return items, intro, {"start": start, "end": end, "sent_at": meta.get("sent_at")}


# ---------------------------------------------------------------- Congress.gov (sponsor and actions of scheduled bills)
API_TYPE = {"H.R.": "hr", "S.": "s", "H. Res.": "hres", "S. Res.": "sres", "H.Res.": "hres", "S.Res.": "sres"}


class ApiError(Exception):
    pass


def api(path):
    CACHE.mkdir(exist_ok=True)
    f = CACHE / (path.replace("/", "_") + ".json")
    if not f.exists():
        key = os.environ.get("CONGRESS_API_KEY") or "DEMO_KEY"
        sep = "&" if "?" in path else "?"
        req = urllib.request.Request(f"https://api.congress.gov/v3/{path}{sep}format=json&limit=250&api_key={key}",
                                     headers={"User-Agent": "newsletter-layout-prototype"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
        except Exception as exc:  # noqa: BLE001 - reported as a problem by enrich/verify, never skipped silently
            raise ApiError(f"{path}: {exc}") from None
        if b'"error"' in data[:200]:
            raise ApiError(f"{path}: {data[:200]!r}")
        f.write_bytes(data)
    return json.loads(f.read_text())


def bill_api(label):
    m = re.match(r"(.+?) ?(\d+)$", label)
    t = API_TYPE[m[1].strip()]
    b = api(f"bill/119/{t}/{m[2]}")["bill"]
    acts = api(f"bill/119/{t}/{m[2]}/actions")["actions"]
    sp = b["sponsors"][0] if b.get("sponsors") else None
    sponsor = None
    if sp:   # "Sen. Peters, Gary C. [D-MI]" -> "Sen. Gary Peters (D-MI)"
        first = sp.get("firstName", "").split()[0] if sp.get("firstName") else ""
        title = "Sen." if t in ("s", "sres") else "Rep."
        sponsor = f"{title} {first} {sp['lastName']} ({sp['party']}-{sp['state']})"
    return {"sponsor": sponsor, "introduced": dt.date.fromisoformat(b["introducedDate"]), "type": t, "actions": acts,
            "source": f"https://api.congress.gov/v3/bill/119/{t}/{m[2]}"}


def enrich(items, window):
    """Scheduled bills get Congress.gov's sponsor, actions in the edition's window, and the latest passage before it."""
    for x in items:
        if x["kind"] != "bill" or not x.get("scheduled"):
            continue
        try:
            info = bill_api(x["label"])
        except ApiError as exc:
            x["api_error"] = str(exc)
            continue
        if not x.get("sponsor") and info["sponsor"]:
            x["sponsor"] = info["sponsor"]
            x["facts"].append(("sponsor", info["sponsor"], info["source"]))
        if not x.get("introduced"):
            x["introduced"] = info["introduced"]
        # the same shape congress-ai-weekly's week.py gives the translator
        norm = [{"date": a.get("actionDate"), "text": " ".join(str(a.get("text") or "").split()),
                 "committee": ((a.get("committees") or [{}])[0] or {}).get("name"),
                 "committee_code": ((a.get("committees") or [{}])[0] or {}).get("systemCode")} for a in info["actions"]]
        inside = [a for a in norm if window["start"] <= dt.date.fromisoformat(a["date"]) <= window["end"]]
        x["api_actions"] = [(dt.date.fromisoformat(d[:10]), t) for d, t in A.lines(inside, info["type"])] if inside else []
        earlier = []
        for a in sorted(norm, key=lambda a: a["date"]):
            p = A.plain(a, info["type"])
            if p and p[0] >= 6 and dt.date.fromisoformat(a["date"]) < window["start"]:
                earlier.append((dt.date.fromisoformat(a["date"]), p[1]))
        x["earlier"] = earlier[-1] if earlier else None
        for d, t in x["api_actions"] + ([x["earlier"]] if x["earlier"] else []):
            x["facts"].append(("action", f"{fdate(d)}: {t}", info["source"] + "/actions"))


# ---------------------------------------------------------------- Claude calls
_usage = collections.Counter()


def call(system, user, max_tokens=4000):
    import anthropic
    r = anthropic.Anthropic().messages.create(model=MODEL, max_tokens=max_tokens, system=system,
                                              messages=[{"role": "user", "content": user}])
    _usage["in"] += r.usage.input_tokens
    _usage["out"] += r.usage.output_tokens
    _usage["calls"] += 1
    txt = "".join(b.text for b in r.content if b.type == "text")
    return json.loads(re.search(r"\{.*\}", txt, re.S).group(0))


def describe(x):
    if x["kind"] == "bill":
        s = f"{x['label']} {x.get('title') or ''} · {x.get('sponsor') or ''} || {x.get('summary') or ''}"
    elif x["kind"] == "meeting":
        s = f"{x['committee']} · {x['desc']}"
    elif x["kind"] == "record":
        s = f"{x.get('speaker') or ''} {x['chamber']} floor: {x['title']} || {x['summary']}"
    else:
        s = f"{x['label']} {x['title']} || {x['summary']}"
    return f"{x['id']} | {x['kind']} | {s}"


def topics_for(items):
    pre = {x["id"]: CODE_TOPIC[x["kind"]] for x in items if x["kind"] in CODE_TOPIC}
    todo = [x for x in items if x["id"] not in pre]
    system = ("You file the items of a weekly Congress transparency newsletter under topics, so a reader sees one entry per subject. "
              "Pick for each item exactly one topic from the closed list, copied exactly. Never invent a topic. "
              "Items about the same bill or subject (the bill, its committee steps, floor schedule, speeches about it, CRS reports on it) must share a topic. "
              "Reply with JSON only: {\"assignments\": {\"<id>\": \"<topic>\", ...}} covering every id given.")
    user = "Topics:\n" + "\n".join(f"- {k}: {v}" for k, v in TOPICS.items()) + "\n\nItems:\n" + "\n".join(describe(x) for x in todo)
    a = call(system, user)["assignments"]
    a = {i: t for i, t in a.items() if t in TOPICS}
    for x in todo:
        if x["id"] not in a:
            raise RuntimeError(f"no topic for {x['id']}")
    return {**a, **pre}


CLAUSE_SYSTEM = """For each bill, write what it would do as one clause that starts with "would", for a newsletter sentence like "The Stop Insider Trading Act (H.R. 11142) would restrict ...".
Rules: use only the information in the bill's summary, and keep its wording: change the verbs to follow "would" (Restricts -> would restrict, bars -> bar) and otherwise reuse the summary's own words. You may shorten, but do not add anything: no new facts, names, numbers, judgments or adjectives. At most 30 words. No final period.
Reply with JSON only: {"clauses": {"<id>": "would ...", ...}}"""


def clauses_for(bills):
    user = "\n".join(f"{x['id']} | {x['label']} {x.get('title') or ''} | summary: {x['summary']}" for x in bills if x.get("summary"))
    return call(CLAUSE_SYSTEM, user)["clauses"] if user else {}


# ---------------------------------------------------------------- the clause check
STOP = set("would the a an and or of to for in on by with from as at its their that which this these those under into than over be is are any all other certain".split())


def strip_end(w):
    w = w.lower().strip(".,;:'’\"()")
    for suf in ("ies", "ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)]
    return w


def matches(w, src_words):
    """w is accepted if a source word shares its first min(4, both lengths) letters after a common ending is
    stripped (Creates/create, Bars/bar, Funds/fund). Loose on purpose: it guards against added words, not inflection."""
    a = strip_end(w)
    for b in src_words:
        n = min(4, len(a), len(b))
        if a[:n] == b[:n] and n >= min(3, len(a)):
            return True
    return False


def clause_ok(clause, x):
    """Every content word of the clause and every number must be in the bill's summary or title."""
    if not clause.startswith("would ") or len(clause.split()) > 32:
        return False, "shape"
    src = (x.get("summary") or "") + " " + (x.get("title") or "")
    src_words = {strip_end(w) for w in re.findall(r"[A-Za-z][A-Za-z'’\-]*", src)}
    bad = [w for w in re.findall(r"[A-Za-z][A-Za-z'’\-]*", clause) if w.lower() not in STOP and not matches(w, src_words)]
    nums = [n for n in re.findall(r"\d[\d,]*", clause) if n not in src]
    if re.search(r"\b(he|she|him|her|his|hers)\b", clause, re.I):
        bad.append("pronoun")
    return (not bad and not nums), ", ".join(bad + nums)


# ---------------------------------------------------------------- sections (code)
BILLNO = re.compile(r"\b(H\.R\.|S\.|H\. Res\.|S\. Res\.) ?(\d+)")
PERSON = re.compile(r"([A-Z][a-z]+ (?:[A-Z]\. )?[A-Z][a-zA-Z']+)(?= to be| and [A-Z])")


def text_of(x):
    return " ".join(str(x.get(k) or "") for k in ("label", "title", "summary", "desc", "speaker"))


def keys(x):
    t = text_of(x)
    ks = {f"bill:{a}{b}" for a, b in BILLNO.findall(t)}
    if x["kind"] == "bill":
        ks.add("bill:" + x["label"].replace(" ", ""))
    ks |= {f"person:{p}" for p in PERSON.findall(t)}
    for title in re.findall(r"([A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+| for| of| and| the)* Act)\b", t):
        if len(title.split()) >= 3:
            ks.add("title:" + title.lower())
    return {k.replace(" ", "") for k in ks}


def base_kind(x):
    if x.get("scheduled"):
        return "A"
    if x["kind"] == "record" and not x.get("speaker"):
        return "B"            # procedural floor item (a discharged nomination), not a speech
    if x["kind"] in ("meeting", "ethics"):
        return "B"
    if x["kind"] == "bill" and (x["actions"] or x["section"] == "Bills that moved" or x["section"].startswith("Since")):
        return "B"            # a bill with an action this week (not just introduced)
    return "C"                # new bills, speeches, CRS, GAO


def unify_topics(items, topic):
    """Items about the same bill share one topic: the topic of the scheduled item, else the first item's."""
    groups = collections.defaultdict(list)
    for x in items:
        if x["kind"] == "bill":
            groups[x["label"].replace(" ", "")].append(x)
    for xs in groups.values():
        lead = next((x for x in xs if x.get("scheduled")), xs[0])
        for x in xs:
            topic[x["id"]] = topic[lead["id"]]


def sections(items, topic):
    kind = {x["id"]: base_kind(x) for x in items}
    by_topic = collections.defaultdict(list)
    for x in items:
        by_topic[topic[x["id"]]].append(x)
    for xs in by_topic.values():
        a_keys = set().union(*[keys(x) for x in xs if kind[x["id"]] == "A"])
        for x in xs:
            if kind[x["id"]] != "A" and a_keys & keys(x):
                kind[x["id"]] = "A"
        top = min(kind[x["id"]] for x in xs)
        for x in xs:
            if kind[x["id"]] == "C" and top < "C":
                kind[x["id"]] = top
    return kind


# ---------------------------------------------------------------- templates
def L(t, u):
    return f"[{t}]({u})"


def lower_first(s):
    w = s.split(" ", 1)[0]
    return s[:1].lower() + s[1:] if w[1:].islower() and w.endswith("s") else s


def cap(s):
    return s[:1].upper() + s[1:] if s else s


def end(s):
    s = s.rstrip()
    return s if s.endswith((".", "?", "!")) else s + "."


def bill_sentence(xs, clause, schedule_in_lead=False):
    """One bill, from all items about it: title, number, sponsor, purpose, schedule, this window's actions, earlier step."""
    x = next((y for y in xs if y.get("title")), xs[0])
    label, url = x["label"], x["url"]
    sponsor = next((y["sponsor"] for y in xs if y.get("sponsor")), None)
    intro = next((y["introduced"] for y in xs if y.get("introduced")), None)
    name = f"The ***{x['title']}*** ({L(label, url)})" if x.get("title") else L(label, url)
    who = f", introduced by {sponsor}" + (f" on {fdate(intro)}" if intro else "") if sponsor else ""
    summ = next((y["summary"] for y in xs if y.get("summary")), "")
    if clause:
        s = [f"{name}{who + ',' if who else ''} {clause}."]
    elif summ:
        s = [f"{name}{who}: {lower_first(end(summ))}"]
    else:
        s = [f"{name}{who}."]
    for y in xs:
        if y.get("scheduled") and not schedule_in_lead:
            s.append(f"It is scheduled {y['scheduled']}.")
    acts = sorted({(d, t) for y in xs for d, t in (y.get("actions") or []) + (y.get("api_actions") or [])})
    seen = set()
    for d, t in acts:
        if t.lower() in seen or (sponsor and intro and d == intro and t.startswith("Introduced")):
            continue
        seen.add(t.lower())
        s.append(f"{fdate(d)}: {end(t)}")
    early = next((y["earlier"] for y in xs if y.get("earlier")), None)
    if early:
        s.append(f"Earlier: {end(early[1])[:-1]} ({fdate(early[0], year=True)}).")
    for y in xs:
        for c in y.get("cbo") or []:
            m = re.match(r"\[CBO cost estimate\]\(([^)]+)\) for .+?, published ([A-Z][a-z]{2} \d+)", c)
            s.append(f"{L('CBO cost estimate', m[1])} published {m[2]}." if m else end(c))
    return " ".join(s)


def item_line(x):
    if x["kind"] == "meeting":
        lead = f"{x.get('when') or fdate(x['date'])}, {x['committee']}"
        s = f"{lead}: {x['desc']} ({L(*x['link'])})"
        return s + (f". {end(x['summary'])}" if x.get("summary") else "")
    if x["kind"] == "record":
        who = f"{x['speaker']}, " if x.get("speaker") else ""
        what = x["summary"] or x["title"]
        what = cap(re.sub(r"^Floor speech (?=on |urging |criticizing |introducing |calling |defending )", "", what))   # "House floor, Nov 19: Floor speech urging" repeats itself
        return f"{who}{x['chamber']} floor, {fdate(x['date'])}: {end(what)[:-1]} ({L(*x['link'])})"
    if x["kind"] == "crs":
        return f"CRS report {L(x['label'], x['url'])}, *{x['title']}*, {x['verb']} {fdate(x['date'])}" + (f": {end(x['summary'])[:-1]}" if x["summary"] else "")
    if x["kind"] == "gao":
        return f"GAO decision {L(x['label'], x['url'])}, *{x['title']}*, posted {fdate(x['date'])}" + (f": {end(x['summary'])[:-1]}" if x["summary"] else "")
    if x["kind"] == "ethics":
        return f"{L(x['label'], x['url'])}, posted {fdate(x['date'])}: {end(x['summary'] or x['title'])[:-1]}"
    if x["kind"] == "bill":
        bits = [L(x["label"], x["url"]) + (f" {x['title']}" if x.get("title") else "")]
        if x.get("sponsor"):
            bits.append(x["sponsor"])
        if x.get("introduced"):
            bits.append(f"introduced {fdate(x['introduced'])}")
        return " · ".join(bits) + (f": {end(x['summary'])[:-1]}" if x.get("summary") else "")
    raise ValueError(x["kind"])


ALLEG = re.compile(r"^Releases the Ethics Committee's report on allegations relating to Representative (?P<name>[A-Z][\w.'’\- ]+?)(?:, released [A-Z][a-z]+ \d+, \d{4})?\.?$")


def collapse_ethics(others):
    """House Ethics releases that only release a report on allegations about a member -> one sentence naming them."""
    hits = [x for x in others if x["kind"] == "ethics" and ALLEG.match(x.get("summary") or "")]
    if len(hits) < 2:
        return None, others
    by_date = collections.defaultdict(list)
    for x in hits:
        by_date[x["date"]].append(x)
    parts = []
    for d, xs in sorted(by_date.items()):
        names = [L(ALLEG.match(x["summary"])["name"], x["url"]) for x in xs]
        joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        parts.append(f"{xs[0]['label']} released its reports on allegations relating to Reps. {joined} (posted {fdate(d)}).")
    return (" ".join(parts), hits), [x for x in others if x not in hits]


def lead_status(xs):
    """the reader's opener after the topic phrase: what is scheduled."""
    bits = []
    sched_bills = [x for x in xs if x.get("scheduled") and x["kind"] == "bill"]
    for x in xs:
        if x.get("scheduled") and x["kind"] == "bill":
            many = len({y["label"] for y in xs if y["kind"] == "bill"}) > 1
            bits.append((f"{x['label']} " if many else "") + f"scheduled {x['scheduled']}")
        elif x.get("scheduled") and x["kind"] == "meeting":
            bits.append(f"{x['committee']} {('markup' if 'markup' in x['link'][0].lower() else 'meeting')} scheduled for {x.get('when') or fdate(x['date'])}")
    return "; ".join(bits)


def item_rank(x):
    """How much an item matters, for ordering entries (congress_common.actions.rank for bill actions)."""
    if x["kind"] == "bill":
        acts = [t for _, t in (x.get("actions") or []) + (x.get("api_actions") or [])]
        r = max([A.rank(t) if "moved to take up" not in t else 58 for t in acts] + [20])
        return max(r, 85) if x.get("scheduled") else r     # scheduled for a floor vote
    if x["kind"] == "ethics":
        return 75
    if x["kind"] == "meeting":
        return 68 if "markup" in x["link"][0].lower() else 45
    if x["kind"] == "record" and not x.get("speaker"):
        return 30
    return 0


def assemble(items, intro, topic, kind, clauses):
    order = list(TOPICS)
    md, used = [], collections.Counter()
    if intro:
        md.append("\n\n".join(intro))
    for s in "AB":
        entries = []
        ranked = sorted(order, key=lambda t: -max([item_rank(x) for x in items if topic[x["id"]] == t and kind[x["id"]] == s] or [0]))
        for t in ranked:
            xs = [x for x in items if topic[x["id"]] == t and kind[x["id"]] == s]
            if not xs:
                continue
            bills = collections.OrderedDict()
            for x in sorted(xs, key=lambda x: (not x.get("scheduled"), x["id"])):
                if x["kind"] == "bill":
                    bills.setdefault(x["label"].replace(" ", ""), []).append(x)
            others = [x for x in xs if x["kind"] != "bill"]
            others.sort(key=lambda x: (not x.get("scheduled"), x.get("date") or dt.date.min, x["id"]))
            head = f"**{t}**"
            status = lead_status(xs) if s == "A" else ""
            sentences = []
            for k, bx in bills.items():
                c = next((clauses.get(y["id"]) for y in bx if clauses.get(y["id"])), None)
                sentences.append(bill_sentence(bx, c, schedule_in_lead=bool(status)))
                for y in bx:
                    used[y["id"]] += 1
            ethics_line, others = collapse_ethics(others)
            if ethics_line:
                sentences.append(ethics_line[0])
                for y in ethics_line[1]:
                    used[y["id"]] += 1
            bullets = []
            if len(bills) > 1:            # several bills: each its own bullet, after the opener
                bullets, sentences = [b for b in sentences], []
            if status:
                text = " ".join([f"{head}, {status}."] + sentences)
            elif sentences:
                text = f"{head}: " + " ".join(sentences)
            else:
                text = head
            bullets += [item_line(y) for y in others]
            if bullets:
                text += "\n\n" + "\n".join(f"- {b}" for b in bullets)
            for y in others:
                used[y["id"]] += 1
            entries.append(text)
        if entries:
            md.append(f"## {SEC[s]}\n\n" + "\n\n".join(entries))
    rest = [x for t in order for x in items if topic[x["id"]] == t and kind[x["id"]] == "C"]
    if rest:
        md.append(f"## {SEC['C']}\n\n" + "\n".join(f"- {item_line(x)}" for x in rest))
        for x in rest:
            used[x["id"]] += 1
    md.append("Written with Claude. [How this is made](https://data-stories.abigailhaddad.com/congress-transparency/#how) · "
              "[Code](https://github.com/abigailhaddad/congress-ai-weekly)")
    return "\n\n".join(md) + "\n", used


# ---------------------------------------------------------------- the check (no model)
def verify(md, items, used, post_md):
    problems = [f"Congress.gov data missing for {x['label']}: {x['api_error']}" for x in items if x.get("api_error")]
    for x in items:
        if used[x["id"]] != 1:
            problems.append(f"item {x['id']} placed {used[x['id']]} times")
    src_links = set(u for _, u in LINK.findall(post_md))
    for t, u in LINK.findall(md):
        if u not in src_links:
            problems.append(f"link not in the post: {u}")
    for u in src_links:
        if u not in md and "data-stories" not in u and "github.com" not in u:
            problems.append(f"post link missing: {u}")
    allowed = post_md + " " + " ".join(f[1] for x in items for f in x["facts"]) + " " + " ".join(TOPICS) + " ".join(SEC.values())
    allowed += " CRS GAO It Earlier The It is scheduled introduced by report decision posted floor Reps"
    plain = LINK.sub(r"\1", md).replace("*", "")
    for tok in set(re.findall(r"\b\d[\d,–\-]*\d\b|\b\d\b", plain)):
        if tok not in allowed:
            problems.append(f"number not in sources: {tok}")
    allowed_lower = allowed.lower()
    for tok in set(re.findall(r"\b[A-Z][a-zA-Z'’\-]{2,}\b", plain)):
        if tok.lower() not in allowed_lower:       # a source word recapitalized by a template is not a new fact
            problems.append(f"capitalized word not in sources: {tok}")
    bare = LINK.sub(r"\1", md)
    for pat, what in ((r"[{}]", "brace"), (r"\bNone\b", "None"), (r"https?://", "bare URL"), (r"\[\s*\]|\(\s*\)", "empty brackets"),
                      (r"'[a-zA-Z]+':", "dict key")):
        if re.search(pat, bare):
            problems.append(f"raw data in text: {what}")
    if re.search(r"\b(admonish\w*|sanction\w*|rebuk\w*|condemn\w*|notably)\b", plain, re.I):
        problems.append("banned word")
    return problems


# ---------------------------------------------------------------- run
def run_once(week, tag=""):
    items, intro, window = parse_post(week)
    enrich(items, window)
    topic = topics_for(items)
    unify_topics(items, topic)
    kind = sections(items, topic)
    bills = [x for x in items if x["kind"] == "bill"]
    raw = clauses_for(bills)
    clauses, report = {}, {}
    for x in bills:
        c = (raw.get(x["id"]) or "").strip().rstrip(".")
        if not c:
            continue
        ok, why = clause_ok(c, x)
        report[x["id"]] = (ok, why if not ok else "")
        if ok:
            clauses[x["id"]] = c
    md, used = assemble(items, intro, topic, kind, clauses)
    post_md = (POSTS / f"{week}.md").read_text()
    problems = verify(md, items, used, post_md)
    rejected = {i: why for i, (ok, why) in report.items() if not ok}
    return md, {"topic": topic, "kind": kind, "clauses": clauses, "rejected_clauses": rejected, "problems": problems,
                "raw_clauses": raw}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "parse"])
    ap.add_argument("week")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    if a.cmd == "parse":
        items, intro, window = parse_post(a.week)
        enrich(items, window)
        print("window", window)
        for x in items:
            print(x["id"], x["section"][:12].ljust(12), x["kind"].ljust(7), base_kind(x), (x.get("label") or "")[:12].ljust(12),
                  (x.get("title") or x.get("desc") or x.get("speaker") or "")[:50], "|", (x.get("sponsor") or ""), x["facts"] or "")
        return 0
    OUT.mkdir(exist_ok=True)
    for k in range(a.runs):
        md, rep = run_once(a.week, a.tag)
        (OUT / f"{a.tag}{a.week}-{k}.md").write_text(md)
        (OUT / f"{a.tag}{a.week}-{k}.json").write_text(json.dumps(rep, indent=1, default=str))
        print(f"{a.week} run {k}: problems={rep['problems']} rejected clauses={rep['rejected_clauses']}")
    cost = (_usage['in'] * PRICE_IN + _usage['out'] * PRICE_OUT) / 1e6
    print(f"tokens in {_usage['in']} out {_usage['out']} calls {_usage['calls']} ≈ ${cost:.3f}")
    with open(OUT / "usage.log", "a") as f:
        f.write(json.dumps({**_usage, "week": a.week, "runs": a.runs}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())


def reassemble(week, saved_json):
    """Rebuild a run from its saved topics and clauses (no Claude call): for template changes."""
    rep = json.loads(Path(saved_json).read_text())
    items, intro, window = parse_post(week)
    enrich(items, window)
    topic = rep["topic"]
    unify_topics(items, topic)
    kind = sections(items, topic)
    md, used = assemble(items, intro, topic, kind, rep["clauses"])
    return md, verify(md, items, used, (POSTS / f"{week}.md").read_text())
