"""The grouped layout for the transparency email (recovered from the Dec 2026 v3 prototype, experiments/grouped-layout/v3).

regroup(body, week, ...) takes the email body the pipeline rendered and returns it regrouped by subject, with sections
chosen by code: MEASURES ON THE FLOOR OR IN COMMITTEE, KEY CONGRESSIONAL ACTIONS, NEW BILLS, ALSO THIS WEEK.

Claude does two things, both constrained: one subject per item from the topic's closed list (grouped_layout.subjects in its yaml), and one "would ..." clause
per scheduled bill that code accepts only if every content word and number is in the bill's summary or title. Code does
the rest from templates, then verify() (no model) checks the result against the body it came from: every item placed
once, every link and number and capitalized word traceable to the body or Congress.gov, no raw data, no banned words.
regroup raises GroupedError when anything fails; the caller keeps the standard layout.
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import os
import re
import urllib.request

from congress_common import actions as A
from topic_mail import footer, how_url

from . import render, sources
from . import topics as _topics
from .grouped_items import BACK, SINCE, TOP, items_from_week
from .grouped_prompts import CLAUSE_SYSTEM, TOPICS_SYSTEM

MODEL = "claude-sonnet-5-5"
PRICE_IN, PRICE_OUT = 3.0, 15.0           # assumed $/M tokens, not verified for this model id
_SEC = _topics.TEXT["sections"]
_LINE = _topics.TEXT["lines"]
MOVED = _SEC["moved"]
LINK = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")
_G = _topics.TEXT["grouped"]
SEC = {"A": _G["floor_or_committee"], "B": _G["key_actions"], "C": _G["new_bills"], "D": _G["also"]}


def cfg() -> dict:
    """The active topic's grouped_layout block (topics/__init__.grouped_layout)."""
    return _topics.active().GROUPED_LAYOUT or {}


def subjects() -> dict:
    return cfg()["subjects"]


def order_of_subjects() -> list:
    """Subjects as listed in the topic's yaml, then `other`."""
    return [*subjects(), cfg()["other"]]



# ---------------------------------------------------------------- dates
_edition = {"year": None, "congress": None}      # set by regroup from the week it is given


def fdate(d: dt.date, year: bool = False) -> str:
    """'Dec 16'; with the year when it is not the edition's (the year the week ends in, as render.py has it)."""
    return f"{d.strftime('%b')} {d.day}" + (f", {d.year}" if year or d.year != _edition["year"] else "")


# ---------------------------------------------------------------- Congress.gov (sponsor and actions of scheduled bills)
API_TYPE = {"H.R.": "hr", "S.": "s", "H. Res.": "hres", "S. Res.": "sres", "H.Res.": "hres", "S.Res.": "sres"}


class ApiError(Exception):
    pass


def api(path):
    key = os.environ.get("CONGRESS_API_KEY")
    if not key:
        raise ApiError(f"{path}: CONGRESS_API_KEY is not set")
    sep = "&" if "?" in path else "?"
    req = urllib.request.Request(f"https://api.congress.gov/v3/{path}{sep}format=json&limit=250&api_key={key}",
                                 headers={"User-Agent": "congress-ai-weekly"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
    except Exception as exc:  # noqa: BLE001 - becomes a problem in verify(), never skipped silently
        raise ApiError(f"{path}: {type(exc).__name__}") from None   # not exc itself: its text can carry the URL with the key
    if b'"error"' in data[:200]:
        raise ApiError(f"{path}: Congress.gov returned an error")
    return json.loads(data)


def bill_api(label):
    m = re.match(r"(.+?) ?(\d+)$", label)
    t = API_TYPE[m[1].strip()]
    congress = _edition["congress"]
    if not congress:
        raise ApiError(f"{label}: no Congress given to look it up in")     # bill numbers start over every Congress
    b = api(f"bill/{congress}/{t}/{m[2]}")["bill"]
    acts = api(f"bill/{congress}/{t}/{m[2]}/actions")["actions"]
    sp = b["sponsors"][0] if b.get("sponsors") else None
    sponsor = None
    if sp:   # "Sen. Peters, Gary C. [D-MI]" -> "Sen. Gary Peters (D-MI)"
        sponsor = sources.member_label(sp)
    return {"sponsor": sponsor, "introduced": dt.date.fromisoformat(b["introducedDate"]), "type": t, "actions": acts,
            "source": f"https://api.congress.gov/v3/bill/{congress}/{t}/{m[2]}"}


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
            x["facts"].append(("introduced", fdate(info["introduced"]), info["source"]))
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


MAX_TOKENS = 16000   # 4000 cut the AI email's answer off in the week of 2026-12-14, and it lost its grouping


def call(system, user, max_tokens=MAX_TOKENS):
    import anthropic   # the pipeline already requires it (classify.py)
    r = anthropic.Anthropic().messages.create(model=MODEL, max_tokens=max_tokens, system=system,
                                              messages=[{"role": "user", "content": user}])
    _usage["in"] += r.usage.input_tokens
    _usage["out"] += r.usage.output_tokens
    _usage["calls"] += 1
    if r.stop_reason == "max_tokens":
        raise GroupedError(f"Claude's answer was cut off at {max_tokens} tokens")
    txt = "".join(b.text for b in r.content if b.type == "text")
    return json.JSONDecoder().raw_decode(txt[txt.index("{"):])[0]   # the first JSON object; text after it is ignored


def describe(x):
    if x["kind"] == "bill":
        s = f"{x['label']} {x.get('title') or ''} · {x.get('sponsor') or ''} || {x.get('summary') or ''}"
    elif x["kind"] == "meeting":
        s = f"{x['committee']} · {x['desc']}"
    elif x["kind"] == "record":
        s = f"{x.get('speaker') or ''} {x['chamber']} floor: {x['title']} || {x['summary']}"
    else:
        s = f"{x['label']} {x['title']} || {x['summary']}"
    hint = f" [classified as: {'; '.join(x['labels'])}]" if x.get("labels") else ""
    return f"{x['id']} | {x['kind']} | {s}{hint}"


def topics_for(items):
    """{item id: subject}. Code files the kinds in code_subjects; Claude files the rest under the topic's closed list,
    and anything it leaves out or invents goes under `other` (reported by regroup, never a failure)."""
    c = cfg()
    pre = {x["id"]: c["code_subjects"][x["kind"]] for x in items if x["kind"] in c["code_subjects"]}
    if c["file_by_label"]:      # the subjects are the topic's labels: the item's own label decides, the same way every run
        rank = {l: i for i, l in enumerate(_topics.active().LABEL_PRIORITY)}
        for x in items:
            ls = [l for l in x.get("labels") or [] if l in subjects()]
            if ls and x["id"] not in pre:
                pre[x["id"]] = min(ls, key=lambda l: rank.get(l, len(rank)))
    todo = [x for x in items if x["id"] not in pre]
    got = {}
    if todo:
        listed = {**subjects(), c["other"]: "An item that fits none of the subjects above."}
        user = "Topics:\n" + "\n".join(f"- {k}: {v}" for k, v in listed.items()) + "\n\nItems:\n" + "\n".join(describe(x) for x in todo)
        got = {i: t for i, t in call(TOPICS_SYSTEM.format(name=_topics.active().NAME), user)["assignments"].items() if t in listed}
    return {**{x["id"]: got.get(x["id"], c["other"]) for x in todo}, **pre}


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


def _act_titles(t):
    return {"title:" + a.lower() for a in re.findall(r"([A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+| for| of| and| the)* Act)\b", t) if len(a.split()) >= 3}


def identity(x):
    """What a bill IS: its number and its own title, nothing in its summary. A bill whose summary mentions another bill or
    Act (a technical-corrections bill, an appropriations rider) is not that bill."""
    if x["kind"] != "bill":
        return set()
    return {"bill:" + x["label"].replace(" ", "")} | _act_titles(x.get("title") or "")


def mentions(x):
    """What a non-bill item (a speech, a CRS report, a meeting) is about: the bills, Acts and nominees its text names."""
    if x["kind"] == "bill":
        return set()
    t = text_of(x)
    return ({f"bill:{a}{b}".replace(" ", "") for a, b in BILLNO.findall(t)} | _act_titles(t)
            | {f"person:{p}" for p in PERSON.findall(t)})


def base_kind(x):
    if x.get("scheduled"):
        return "A"
    if x["kind"] == "record" and not x.get("speaker"):
        return "B"            # procedural floor item (a discharged nomination), not a speech
    if x["kind"] in ("meeting", "ethics"):
        return "B"
    if x["kind"] == "bill" and (x["actions"] or x["section"] in (MOVED, BACK, SINCE)):
        return "B"            # a bill with an action this week (not just introduced)
    return "C" if x["kind"] == "bill" else "D"      # only introduced (or its text only just published); speeches, CRS, GAO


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
    """A = scheduled, plus whatever is about a scheduled bill or nominee; B = actions; C = bills only introduced; D = the
    rest (speeches, CRS reports, GAO decisions), which moves up to its subject's highest action section. A new bill never
    moves up with its subject: in the Nov 30 to Dec 21, 2026 weeks 74 of them read as floor or committee action."""
    kind = {x["id"]: base_kind(x) for x in items}
    by_topic = collections.defaultdict(list)
    for x in items:
        by_topic[topic[x["id"]]].append(x)
    for xs in by_topic.values():
        sched = [x for x in xs if kind[x["id"]] == "A"]
        a_ids = set().union(set(), *[identity(x) for x in sched])
        a_people = set().union(set(), *[{k for k in mentions(x) if k.startswith("person:")} for x in sched])
        for x in xs:
            if kind[x["id"]] in ("A", "C"):       # a scheduled bill's own second item is settled below, by its number
                continue
            m = mentions(x)
            if identity(x) & a_ids or m & a_ids or (m & a_people):
                kind[x["id"]] = "A"
        top = min(kind[x["id"]] for x in xs)
        for x in xs:
            if kind[x["id"]] == "D" and top < "C":
                kind[x["id"]] = top
    bills = collections.defaultdict(list)             # one bill, one section: the same bill does not appear twice, worded twice
    for x in items:
        if x["kind"] == "bill":
            bills[x["label"].replace(" ", "")].append(x)
    for xs in bills.values():
        best = min(kind[x["id"]] for x in xs)
        for x in xs:
            kind[x["id"]] = best
    return kind


# ---------------------------------------------------------------- templates
def L(t, u):
    return f"[{t}]({u})"


def lower_first(s):
    w = s.split(" ", 1)[0]
    return s[:1].lower() + s[1:] if w[1:].islower() and (w.endswith("s") or w == "Would") else s


def cap(s):
    return s[:1].upper() + s[1:] if s else s


def end(s):
    s = s.rstrip()
    return s if s.endswith((".", "?", "!")) else s + "."


DESCRIPTIVE = re.compile(r"(?:An?|To|Providing|Authorizing|Expressing|Recognizing|Condemning|Supporting|Honoring|Designating|"
                         r"Directing|Establishing|Amending|Making|Relating|Waiving|Disapproving)\b")


def badge():
    """The UPCOMING button: a pill-shaped span (inline style, which is all email clients keep). Not a link: a mail client
    paints a link's text in its own link colour, which made the white text blue on blue."""
    return f'<span style="{_G["upcoming_style"]}">{_G["upcoming"]}</span>'


def past_actions(xs):
    """The dated actions a bill's line reports, oldest first, minus its own introduction when the line already says that."""
    sponsor = next((y["sponsor"] for y in xs if y.get("sponsor")), None)
    intro = next((y["introduced"] for y in xs if y.get("introduced")), None)
    out, seen = [], set()
    for d, t in sorted({(d, t) for y in xs for d, t in (y.get("actions") or []) + (y.get("api_actions") or [])}):
        if t.lower() in seen or (sponsor and intro and d == intro and t.startswith("Introduced")):
            continue
        seen.add(t.lower())
        out.append((d, t))
    law_days = {d for d, t in out if t.startswith("Became law")}
    return [(d, t) for d, t in out if not (t.startswith("Signed by the President") and d in law_days)]   # "Became law" already says it


def bill_sentence(xs, clause):
    """One bill, from all items about it: title, number, sponsor, purpose, schedule, this window's actions, earlier step."""
    x = next((y for y in xs if y.get("title")), xs[0])
    label, url = x["label"], x["url"]
    sponsor = next((y["sponsor"] for y in xs if y.get("sponsor")), None)
    intro = next((y["introduced"] for y in xs if y.get("introduced")), None)
    the = "" if DESCRIPTIVE.match(x.get("title") or "") else "The "      # "The Stop Insider Trading Act", not "The An executive resolution ..."
    name = f"{the}***{x['title']}*** ({L(label, url)})" if x.get("title") else L(label, url)
    who = f", introduced by {sponsor}" + (f" on {fdate(intro)}" if intro else "") if sponsor else ""
    summ = next((y["summary"] for y in xs if y.get("summary")), "")
    if clause:
        s = [f"{name}{who + ',' if who else ''} {clause}."]
    elif summ:
        s = [f"{name}{who}: {lower_first(end(summ))}"]
    else:
        s = [f"{name}{who}."]
    acts = past_actions(xs)
    pub = next((y["text_published"] for y in xs if y.get("text_published")), None)
    if pub and not acts:
        s.append(end(cap(_LINE["text_published"].format(date=fdate(pub)))))
    for d, t in acts:
        s.append(f"{fdate(d)}: {end(t)}")
    sched = next((y["scheduled"] for y in xs if y.get("scheduled")), None)
    if sched and acts:          # what already happened comes first; the schedule closes the line, so no date reads as upcoming
        s.append(f"{badge()} {sched}.")
    for y in xs:
        for v in y.get("versions") or []:            # render.merge_versions: the same proposal's other bill
            s.append(end(v))
    early = next((y["earlier"] for y in xs if y.get("earlier")), None)
    if early:
        s.append(f"Earlier: {end(early[1])[:-1]} ({fdate(early[0], year=True)}).")
    for y in xs:
        for c in y.get("cbo") or []:
            m = re.match(r"\[" + re.escape(_LINE["cbo"]) + r"\]\(([^)]+)\) for .+?, published ([A-Z][a-z]{2} \d+(?:, \d{4})?)", c)   # the year too: a Dec 2025 estimate read as this month's
            s.append(f"{L(_LINE['cbo'], m[1])} published {m[2]}." if m else end(c))
    return " ".join(s)


def lead(x):
    """Only something scheduled starts with a date: the UPCOMING button and when. Everything else starts with what it is
    (the bill, the speaker, the committee), so the list scans by subject, not by calendar."""
    if x.get("scheduled"):
        when = x.get("when") or (x["scheduled"] if isinstance(x["scheduled"], str) else "")
        return f"{badge()} {when} · " if when else f"{badge()} "
    return ""


def speech_voice(s):
    """"Floor speech warning of X" and "criticizing Y" -> "Warns of X", "Criticizes Y", like the summaries that already read that way."""
    m = re.match(r"^(?:Floor speech )?([A-Za-z]+)\b", s)
    verb = _G["gerunds"].get(m[1].lower()) if m else None
    if verb:
        rest = re.sub(r"\band ([a-z]+ing)\b", lambda k: "and " + _G["gerunds"].get(k[1], k[1]), s[m.end():])   # "warns of X and urging Y" -> "and urges Y"
        return cap(verb) + rest
    return cap(s)


def closing(x, what):
    """The way a bill's sentence ends ("Nov 30: Reported by Senate Commerce."), for everything else too: what it is, then
    'Mon D: what happened'."""
    if not x.get("date") or x.get("scheduled"):
        return ""
    return f" {fdate(x['date'])}: {end(what)}" if what else f" {fdate(x['date'])}."


def item_line(x):
    if x["kind"] == "meeting":
        what = _G["canceled"] if x.get("canceled") else _G["held"] + (f" ({_G['canceled_duplicate']})" if x.get("dup_canceled") else "")
        links = ", ".join(L(*k) for k in (x.get("links") or [x["link"]]))
        head = f"{x['committee']}: {x['desc']} ({links})" + (f". {end(x['summary'])[:-1]}" if x.get("summary") else "")
        if x.get("scheduled"):
            return lead(x) + head
        return end(head) + closing(x, what)
    if x["kind"] == "record":
        named = x.get("speaker") and not x["speaker"].startswith(_SEVERAL)      # one member: "Sen. Booker: ..., Dec 3: Senate floor."
        who = f"{x['speaker']}: " if named else f"{x['place']}: "              # no one member: the place leads and the date closes
        what = speech_voice(x["summary"] or x["title"])
        return f"{who}{end(what)[:-1]} ({L(*x['link'])})." + closing(x, x["place"] if named else "")
    if x["kind"] == "crs":
        return f"CRS report {L(x['label'], x['url'])}, *{x['title']}*" + (f": {end(x['summary'])[:-1]}" if x["summary"] else "") + "." + closing(x, cap(x["verb"]))
    if x["kind"] == "gao":
        return f"GAO decision {L(x['label'], x['url'])}, *{x['title']}*" + (f": {end(x['summary'])[:-1]}" if x["summary"] else "") + "." + closing(x, _G["posted"])
    if x["kind"] == "ethics":
        return f"{L(x['label'], x['url'])}: {end(x['summary'] or x['title'])[:-1]}." + closing(x, _G["posted"])
    if x["kind"] == "pages":
        return f"{L(x['label'], x['url'])}: {end(x['summary'] or x['title'])[:-1]}." + closing(x, _G[x.get("when") or "posted"])
    if x["kind"] == "bill":
        bits = [L(x["label"], x["url"]) + (f" {x['title']}" if x.get("title") else "")]
        if x.get("sponsor"):
            bits.append(x["sponsor"])
        if x.get("text_published"):
            bits.append(_LINE["text_published"].format(date=fdate(x["text_published"])))
        return " · ".join(bits) + (f": {end(x['summary'])[:-1]}" if x.get("summary") else "") + \
            "".join(f". {end(v)[:-1]}" for v in x.get("versions") or [])   # render.merge_versions
    raise ValueError(x["kind"])


ALLEG = re.compile(r"^(?:Releases|Announces)\b[^.]*?\breport on allegations relating to Representative (?P<name>[A-Z][\w.'’\- ]+?)(?:, released [A-Z][a-z]+ \d+, \d{4})?\.?$")


def collapse_ethics(others):
    """House Ethics releases that only release a report on allegations about a member -> one bullet a day naming them.
    ([(date, text, items)], the rest)."""
    hits = [x for x in others if x["kind"] == "ethics" and ALLEG.match(x.get("summary") or "")]
    if len(hits) < 2:
        return [], others
    by_date = collections.defaultdict(list)
    for x in hits:
        by_date[x["date"]].append(x)
    out = []
    for d, xs in sorted(by_date.items()):
        names = [L(ALLEG.match(x["summary"])["name"], x["url"]) for x in xs]
        joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        out.append((d, f"{xs[0]['label']} released its reports on allegations relating to Reps. {joined}." + closing(xs[0], _G["posted"]), xs))
    return out, [x for x in others if x not in hits]


_SEVERAL = _topics.TEXT["lines"]["several_speakers"]


def merge_meetings(others):
    """Congress.gov lists one hearing under several event ids (one may be the canceled twin): one bullet, every link kept,
    the canceled twin noted instead of dropped."""
    out, groups = [], collections.OrderedDict()
    for x in others:
        if x["kind"] == "meeting":
            groups.setdefault((x["committee"], x["date"], x["desc"], bool(x.get("scheduled"))), []).append(x)
        else:
            out.append(x)
    for xs in groups.values():
        live = [x for x in xs if not x.get("canceled")] or xs
        rep = dict(live[0], ids=[x["id"] for x in xs], links=[x["link"] for x in xs],
                   canceled=all(x.get("canceled") for x in xs), dup_canceled=len(live) < len(xs))
        out.append(rep)
    return out


def item_rank(x):
    """How much an item matters, for ordering entries (congress_common.actions.rank for bill actions)."""
    if x["kind"] == "bill":
        acts = [t for _, t in (x.get("actions") or []) + (x.get("api_actions") or [])]
        # x["rank"] is the rank of the bill's top action in Congress.gov's own words (render.bill_rank): the plain wording
        # of a defeat or "Sent to the President" has no rank of its own.
        # A.rank scores the translated "Became law (Public Law ...)" and "Signed by the President." at 10, so a bill that
        # became law in the window ranked last in its section (permitting, Nov 30 week: H.R. 2347)
        r = max([100 if t.startswith(("Became law", "Signed by the President")) else
                 A.rank(t) if "moved to take up" not in t else 58 for t in acts] + [20, x.get("rank") or 0])
        return max(r, 85) if x.get("scheduled") else r     # scheduled for a floor vote
    if x["kind"] == "ethics":
        return 75
    if x["kind"] == "pages":
        return 40
    if x["kind"] == "meeting":
        if x.get("canceled"):
            return 5
        return 68 if "markup" in x["link"][0].lower() else 45
    if x["kind"] == "record" and not x.get("speaker"):
        return 30
    return 0


def assemble(items, intro, topic, kind, clauses, notes=()):
    order = list(order_of_subjects())
    md, used = [], collections.Counter()
    if intro:
        md.append("\n\n".join(intro))
    for s in "ABC":
        entries = []
        # the item the subject line is about comes first, under its own theme (Dec 30, 2026 workforce: it was the fourth bullet)
        leads = {topic[x["id"]] for x in items if x["section"] == TOP and kind[x["id"]] == s}
        ranked = sorted(order, key=lambda t: (t not in leads, -max([item_rank(x) for x in items if topic[x["id"]] == t and kind[x["id"]] == s] or [0])))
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
            # (not scheduled, date, text, is the subject's item, outcome): what became law or was voted down, then what
            # passed, then upcoming, then in date order (the date only sorts)
            rows = []
            for k, bx in bills.items():
                c = next((clauses.get(y["id"]) for y in bx if clauses.get(y["id"])), None)
                sched = next((y["scheduled"] for y in bx if y.get("scheduled")), None)
                day = max([y["date"] for y in bx if y.get("date")], default=None)
                lead_text = f"{badge()} {sched} · " if sched and not past_actions(bx) else ""
                rows.append((not sched, day or dt.date.max, lead_text + bill_sentence(bx, c), any(y["section"] == TOP for y in bx),
                             max(r for r in (render.outcome(y.get("rank") or 0) for y in bx))))
                for y in bx:
                    used[y["id"]] += 1
            others = merge_meetings(others)
            ethics_rows, others = collapse_ethics(others)
            for d, text_, hits in ethics_rows:
                rows.append((True, d, text_, False, 0))
                for y in hits:
                    used[y["id"]] += 1
            for y in others:
                rows.append((not y.get("scheduled"), y.get("date") or dt.date.max, item_line(y), y["section"] == TOP, 0))
                for i in y.get("ids") or [y["id"]]:
                    used[i] += 1
            seen, bullets = set(), []
            for _, _, text_, _, _ in sorted(rows, key=lambda r: (not r[3], -r[4], r[0], r[1])):
                if text_ not in seen:                   # the same line twice (Congress.gov lists some hearings twice)
                    seen.add(text_)
                    bullets.append(text_)
            text = head + "\n\n" + "\n".join(f"- {b}" for b in bullets)
            entries.append(text)
        if entries:
            older = s == "C" and any(x.get("text_published") for x in items if kind[x["id"]] == "C")
            md.append(f"## {_G['new_bills_and_text'] if older else SEC[s]}\n\n" + "\n\n".join(entries))
    rest = [x for t in order for x in items if topic[x["id"]] == t and kind[x["id"]] == "D"]
    if rest:
        md.append(f"## {SEC['D']}\n\n" + "\n".join(f"- {item_line(x)}" for x in rest))
        for x in rest:
            used[x["id"]] += 1
    md += [n for n in notes if n]     # what the standard email says above its footer (cut notes, the full-list link)
    md.append(footer(how_url(_topics.active().SLUG), _topics.REPO_URL))
    return "\n\n".join(md) + "\n", used


# ---------------------------------------------------------------- the check (no model)
def verify(md, items, used, post_md):
    problems = [f"Congress.gov data missing for {x['label']}: {x['api_error']}" for x in items if x.get("api_error")]
    for x in items:
        if used[x["id"]] != 1:
            problems.append(f"item {x['id']} placed {used[x['id']]} times")
    # the standard post's "Floor votes since" section is not carried into the grouped email (its items are dropped in
    # grouped_items), so its links are not expected; a recess week's "Since Congress returned" section is a different heading
    post_links = re.sub(rf"^## {re.escape(SINCE)}[^\n]*\n(?:(?:[-\t ][^\n]*)?\n)*", "", post_md, flags=re.M)   # the heading and its bullets only: the coverage line and footer after it stay
    src_links = set(u for _, u in LINK.findall(post_links))
    for u in [u for _, u in LINK.findall(md)] + re.findall(r'href="([^"]+)"', md):
        if u not in src_links:
            problems.append(f"link not in the post: {u}")
    for u in src_links:
        if u not in md and "data-stories" not in u and "github.com" not in u:
            problems.append(f"post link missing: {u}")
    allowed = post_md + " " + " ".join(f[1] for x in items for f in x["facts"]) + " " + " ".join(order_of_subjects()) + " ".join(SEC.values()) + " " + _G["new_bills_and_text"]
    allowed += " " + " ".join(t for x in items for _, t in (x.get("actions") or []) + (x.get("api_actions") or []))   # a bill's own action text is printed on its line
    allowed += f" CRS GAO It Earlier The It is scheduled introduced by report decision posted floor Reps {_G['upcoming']} {_G['held']} {_G['canceled']} {_G['posted']} {' '.join(v.capitalize() for v in _G['gerunds'].values())}"
    md_text = re.sub(r"<[^>]+>", "", md)        # the UPCOMING buttons' markup is not text
    plain = LINK.sub(r"\1", md_text).replace("*", "")
    for tok in set(re.findall(r"\b\d[\d,–\-]*\d\b|\b\d\b", plain)):
        if tok not in allowed:
            problems.append(f"number not in sources: {tok}")
    allowed_lower = allowed.lower()
    for tok in set(re.findall(r"\b[A-Z][a-zA-Z'’\-]{2,}\b", plain)):
        if tok.lower() not in allowed_lower:       # a source word recapitalized by a template is not a new fact
            problems.append(f"capitalized word not in sources: {tok}")
    bare = LINK.sub(r"\1", md_text)
    for pat, what in ((r"[{}]", "brace"), (r"\bNone\b", "None"), (r"https?://", "bare URL"), (r"\[\s*\]|\(\s*\)", "empty brackets"),
                      (r"'[a-zA-Z]+':", "dict key")):
        if re.search(pat, bare):
            problems.append(f"raw data in text: {what}")
    if re.search(r"\b(admonish\w*|sanction\w*|rebuk\w*|condemn\w*|notably)\b", plain, re.I):
        problems.append("banned word")
    return problems


# ---------------------------------------------------------------- run
def soft_flags(items, clauses, rejected, placed_other):
    """Things a person should look at, none of which stops the layout: a bill the entry cannot explain (no description from
    the pipeline and no clause), a bill's clause rejected (its summary is used word for word), what landed under Other."""
    flags = []
    for label in dict.fromkeys(x["label"] for x in items if x["kind"] == "bill"):
        xs = [x for x in items if x["kind"] == "bill" and x["label"] == label]
        if not any(x.get("summary") or clauses.get(x["id"]) for x in xs):
            flags.append(f"{label} is named with no description of what it does")
    flags += [f"{next(x for x in items if x['id'] == i)['label']}: Claude's one-line description was rejected, its summary is used instead" for i in rejected]
    flags += [f"{p} was filed under {cfg()['other']}: it fits none of the subjects" for p in placed_other]
    return flags


class GroupedError(Exception):
    pass


class GroupedSkipped(GroupedError):
    """Not a failure: the week is too short to group (grouped_layout.min_items)."""


def regroup(start, wk, body):
    """(grouped body, report) for the week `wk` (run.build's e["week"]); `body` is the standard email, which the check
    reads the allowed words and links from. Raises GroupedError if the check finds any problem or a step fails."""
    _usage.clear()
    _edition.update(year=(start + dt.timedelta(days=6)).year, congress=wk.get("congress"))
    try:
        items, intro, window = items_from_week(start, wk)
        if len(items) < cfg()["min_items"]:
            raise GroupedSkipped(f"{len(items)} items, fewer than the {cfg()['min_items']} that make grouping worth it")
        enrich(items, window)
        topic = topics_for(items)
        unify_topics(items, topic)
        kind = sections(items, topic)
        bills = [x for x in items if x["kind"] == "bill"]
        raw = clauses_for(bills)
        clauses, rejected = {}, {}
        for x in bills:
            c = (raw.get(x["id"]) or "").strip().rstrip(".")
            if not c:
                continue
            ok, why = clause_ok(c, x)
            if ok:
                clauses[x["id"]] = c
            else:
                rejected[x["id"]] = why
        md, used = assemble(items, intro, topic, kind, clauses, notes=[render.coverage(start, wk), " ".join(render.cut_notes(wk)), render.full_list_note(start, wk)])
    except GroupedError:
        raise
    except Exception as exc:  # noqa: BLE001 - any failure leaves the standard layout in place
        raise GroupedError(f"{type(exc).__name__}: {exc}") from None
    problems = verify(md, items, used, body)
    if problems:
        raise GroupedError("check failed: " + "; ".join(problems[:5]))
    placed_other = [x.get("label") or x["id"] for x in items if topic[x["id"]] == cfg()["other"]]
    flags = soft_flags(items, clauses, rejected, placed_other)
    cost = (_usage["in"] * PRICE_IN + _usage["out"] * PRICE_OUT) / 1e6
    return md, {"items": len(items), "rejected_clauses": rejected, "calls": _usage["calls"], "tokens_in": _usage["in"],
                "tokens_out": _usage["out"], "usd_assumed": round(cost, 3), "model": MODEL, "under_other": placed_other, "flags": flags}
