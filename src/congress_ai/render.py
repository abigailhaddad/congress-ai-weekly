"""The email, in Markdown. Code writes every fact: bill numbers, titles, sponsors, dates, actions,
committees, speakers and links. Claude's part is limited to which items appear, their topic labels,
and the quotes, each of which classify.quote_ok has already found word for word in the source."""
from __future__ import annotations

import datetime as dt
import html
import re
from urllib.parse import quote as urlquote

from . import sources
from .topics import active

CHAMBER = {"HOUSE": "House", "SENATE": "Senate", "EXTENSIONS": "Extensions of Remarks"}


def esc(s) -> str:
    s = html.escape(" ".join(str(s if s is not None else "").split()), quote=False)
    for ch in "\\*_[]`":
        s = s.replace(ch, "\\" + ch)
    return s


def url(u: str) -> str:
    return urlquote(str(u), safe=":/?#=&%@+,;~.-_!$")


def short_date(d, year: int | None = None) -> str:
    try:
        x = dt.date.fromisoformat(str(d)[:10])
    except ValueError:
        return str(d)
    return f"{x:%b} {x.day}" + (f", {x.year}" if year and x.year != year else "")


def week_label(start: dt.date) -> str:
    end = start + dt.timedelta(days=6)
    return (f"{start:%b} {start.day}–{end.day}" if start.month == end.month
            else f"{start:%b} {start.day} – {end:%b} {end.day}")


def why(item: dict) -> str:
    v = item["verdict"]
    topics = v["topics"]
    out = (f"*{esc('; '.join(topics))}:* " if topics else "") + f"“{esc(v['quote'])}”"
    if item.get("explored_in_email"):
        out += " *(Found outside the usual search.)*"
    return out


# ---------------------------------------------------------------- ranking

ACTION_LINES = 2      # a bill shows at most this many of its week's actions, most significant first
CENT = {"main subject": 2, "substantial part": 1, "passing mention": 0}

# (rank, pattern) for one action's text; the highest-ranked action is the bill's action of the week
ACTION_RANKS = [
    (100, re.compile(r"Became Public Law", re.I)),
    (95, re.compile(r"Signed by President", re.I)),
    (92, re.compile(r"Presented to President|Cleared for White House", re.I)),
    (90, re.compile(r"^(?:Passed|On passage Passed)|Passed (?:the )?(?:House|Senate)|Passed/agreed to in|"
                    r"Resolution agreed to in|On motion to suspend the rules and pass the bill.*Agreed to", re.I)),
    (72, re.compile(r"Reported (?:by|with|without|to|\(Amended\))|Ordered to be Reported|ordered to be reported", re.I)),
    (68, re.compile(r"Mark-?up Session Held", re.I)),
    (58, re.compile(r"^Cloture .*invoked|^Motion to proceed .*agreed to", re.I)),
    (50, re.compile(r"Considered by Senate|Considered under suspension|DEBATE|Motion to proceed", re.I)),
    (40, re.compile(r"Placed on (?:the )?(?:Union|House|Senate Legislative) Calendar", re.I)),
    (20, re.compile(r"Received in the|Referred to|Introduced in", re.I)),
]


def action_rank(text: str) -> int:
    return next((r for r, p in ACTION_RANKS if p.search(text or "")), 10)


def top_action(b: dict) -> dict | None:
    """The week's most significant action. Of equal rank, the one without Congress.gov's duplicate
    'Passed/agreed to in ...:' prefix, then the earliest."""
    acts = b.get("week_actions") or []
    if not acts:
        return None
    return sorted(acts, key=lambda a: (-action_rank(a["text"]), a["text"].startswith("Passed/agreed to in"), a["date"]))[0]


def top_actions(b: dict, n: int = ACTION_LINES) -> list[dict]:
    """The week's most significant actions, one per kind (rank), at most n, in date order. Congress.gov's
    duplicate 'Passed/agreed to in ...:' lines and same-rank repeats are left out."""
    acts = sorted(b.get("week_actions") or [],
                  key=lambda a: (-action_rank(a["text"]), a["text"].startswith("Passed/agreed to in"), a["date"]))
    out, ranks = [], set()
    for a in acts:
        r = action_rank(a["text"])
        if r in ranks or (out and r < 40):
            continue
        ranks.add(r)
        out.append(a)
        if len(out) >= n:
            break
    return sorted(out, key=lambda a: a["date"])


def bill_rank(b: dict) -> int:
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


def label_priority(x: dict) -> int:
    """Position of the item's first label in the topic's LABEL_PRIORITY (lower comes first)."""
    pr = list(active().LABEL_PRIORITY)
    ts = x["verdict"]["topics"]
    return pr.index(ts[0]) if ts and ts[0] in pr else len(pr)


def order_key(x: dict):
    """Main-subject items before substantial parts, then by significance of the week's action, then the
    topic's label priority, then date."""
    v = x["verdict"]
    return (-CENT.get(v.get("centrality"), 0), -item_rank(x), label_priority(x), str(x.get("date") or ""), x["id"])


def lead_key(x: dict):
    v = x["verdict"]
    return (-item_rank(x), -CENT.get(v.get("centrality"), 0), label_priority(x), str(x.get("date") or ""), x["id"])


def can_lead(x: dict) -> bool:
    """The lead is the most significant item whose main subject is in scope; for topics that allow it, a
    substantial part whose first label is in LEAD_SUBSTANTIAL_LABELS (a hiring authority in a big bill)."""
    if x.get("explored_in_email"):
        return False
    ts = x["verdict"]["topics"]
    if active().LEAD_LABELS is not None and not (ts and ts[0] in active().LEAD_LABELS):
        return False
    c = x["verdict"].get("centrality")
    if c == "main subject":
        return True
    ts = x["verdict"]["topics"]
    return c == "substantial part" and bool(ts) and ts[0] in active().LEAD_SUBSTANTIAL_LABELS


def featurable(x: dict) -> bool:
    """Gets a bullet with a quote: the in-scope topic is the main subject or a substantial part. A Record
    section also needs to be a member's own remarks on the main subject (not printed bill text or lists)."""
    c = x["verdict"].get("centrality")
    if x["kind"] == "record":
        sp = x.get("speaker")
        return c == "main subject" and bool(sp) and not sp.get("inserted")
    return c in ("main subject", "substantial part")


def select(wk: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """(featured, also, rest): featured get a bullet and a quote; also (passing mentions, and Record sections
    that aren't a member's own remarks on the main subject) get one line each under "Also mentioned".
    No length cap; rest is kept for callers and is always empty now."""
    kept = sorted([x for k in ("bills", "meetings", "record") for x in wk[k] if x["verdict"]["status"] == "kept"],
                  key=order_key)
    featured = [x for x in kept if featurable(x)]
    also = sorted([x for x in kept if x not in featured], key=lead_key)   # most significant action first
    return featured, also, []


# ---------------------------------------------------------------- the lead

def action_phrase(b: dict) -> str:
    a = top_action(b)
    t = a["text"] if a else ""
    r = action_rank(t)
    m = re.search(r"\b(House|Senate)\b", t)
    chamber = m.group(1) if m else ("House" if re.search(r"suspend the rules", t, re.I) else None)  # suspension: House only
    if r == 100:
        return "became law"
    if r == 95:
        return "was signed by the President"
    if r == 92:
        return "was sent to the President"
    if r == 90:
        return f"passed the {chamber}" if chamber else "passed a chamber"
    if r == 72:
        return "was ordered reported in committee" if re.search(r"ordered to be reported", t, re.I) else "was reported out of committee"
    if r == 68:
        return "was marked up in committee"
    if b.get("section") == "new":
        return "was introduced"
    if r == 58:
        return "cleared a cloture vote" if re.match(r"Cloture", t, re.I) else "was taken up on the floor"
    if r == 50:
        return f"was considered on the {chamber} floor" if chamber else "was considered on the floor"
    if r == 40:
        return "was placed on the calendar"
    if r == 20 and re.search(r"Received in the (House|Senate)", t):
        return f"was received in the {re.search(r'Received in the (House|Senate)', t).group(1)}"
    if r == 20:
        return "was referred to committee"
    return "saw floor or committee action"


def lead(featured: list[dict]) -> str:
    """One sentence on the most significant featured item whose main subject is in scope, written by code.
    Explored items never lead."""
    for x in sorted(featured, key=lead_key):
        if not can_lead(x):
            continue
        if x["kind"] == "bill":
            s = f"{x['label']}, {esc(x['title'])}, {action_phrase(x)} this week"
            if x.get("section") == "new" and x.get("sponsor"):
                s = f"New this week: {x['label']}, {esc(x['title'])}, from {esc(x['sponsor'])}"
            if x["verdict"].get("centrality") == "substantial part":   # say which part, in the bill's own words
                return s + f". Among its provisions: “{esc(x['verdict']['quote'])}”"
            return s + "."
        if x["kind"] == "meeting":
            com = esc(x["committees"][0]) if x.get("committees") else "A committee"
            kind = "markup" if "markup" in str(x.get("type") or "").lower() else "hearing" if "hearing" in str(x.get("type") or "").lower() else "meeting"
            return f"{com} held a {kind}: {esc(x['title'])}"
        title = x["title"].title() if x["title"].isupper() else x["title"]
        return f"{esc(x['speaker']['label'])} spoke on the {CHAMBER.get(x['chamber'], '')} floor: {esc(title)}."
    return ""


# ---------------------------------------------------------------- blocks

def bill_line(b: dict, year: int) -> str:
    bits = [f"**[{esc(b['label'])}]({url(b['url'])})** {esc(b['title'])}"]
    if b.get("sponsor"):
        bits.append(esc(b["sponsor"]))
    if b.get("section") == "new":
        bits.append(f"introduced {short_date(b.get('introduced'), year)}")
    elif b.get("section") == "late":
        bits.append(f"text published {short_date(b.get('text_issued'), year)}")
    line = " · ".join(bits)
    if b.get("section") == "moved":
        line += "".join(f"  \n  {short_date(a['date'], year)}: {esc(a['text'])}" for a in top_actions(b))
    return line


def meeting_line(m: dict, year: int) -> str:
    bits = [f"**[{esc(m['title'])}]({url(m['url'])})**", short_date(m["date"], year), esc(m.get("type") or "Meeting")]
    if m.get("committees"):
        bits.append(esc("; ".join(m["committees"])))
    if m.get("status") and m["status"].lower() != "scheduled":
        bits.append(esc(m["status"]))
    return " · ".join(bits)


def record_line(s: dict, year: int) -> str:
    title = s["title"].title() if s["title"].isupper() else s["title"]
    bits = [f"**[{esc(title)}]({url(s['url'])})**", short_date(s["date"], year), esc(CHAMBER.get(s.get("chamber"), s.get("chamber") or ""))]
    if s.get("speaker"):
        bits.append(esc(s["speaker"]["label"]) + (" (printed in the Record)" if s["speaker"].get("inserted") else ""))
    return " · ".join(bits)


LINE = {"bill": bill_line, "meeting": meeting_line, "record": record_line}


def featured_block(x: dict, year: int) -> list[str]:
    return [f"- {LINE[x['kind']](x, year)}  \n  {why(x)}"]


def also_line(x: dict, year: int) -> str:
    topics = esc("; ".join(x["verdict"]["topics"]))
    tag = f" · *{topics}*" if topics else ""
    if x["kind"] == "bill":
        a = top_action(x)
        when = short_date(x.get("introduced") if x.get("section") == "new" else (a or {}).get("date"), year)
        return f"- [{esc(x['label'])}]({url(x['url'])}) {esc(x['title'])} · {action_phrase(x)}, {when}{tag}"
    if x["kind"] == "meeting":
        return f"- [{esc(x['title'])}]({url(x['url'])}) · {short_date(x['date'], year)} · {esc(x.get('type') or 'Meeting')}{tag}"
    title = x["title"].title() if x["title"].isupper() else x["title"]
    return f"- [{esc(title)}]({url(x['url'])}) · {short_date(x['date'], year)}, {esc(CHAMBER.get(x.get('chamber'), ''))}{tag}"


SECTIONS = [("Bills that moved", lambda x: x["kind"] == "bill" and x.get("section") == "moved"),
            ("Hearings and markups", lambda x: x["kind"] == "meeting"),
            ("New bills", lambda x: x["kind"] == "bill" and x.get("section") == "new"),
            ("On the floor", lambda x: x["kind"] == "record"),
            ("Found this week, dated earlier", lambda x: x["kind"] == "bill" and x.get("section") == "late")]


def body(start: dt.date, wk: dict) -> str:
    year = (start + dt.timedelta(days=6)).year
    featured, also, rest = select(wk)
    out = []
    ld = lead(featured)
    if ld:
        out += [ld, ""]
    for head, pick in SECTIONS:
        xs = [x for x in featured if pick(x)]
        if xs:
            out += [f"## {head}", ""] + [l for x in xs for l in featured_block(x, year)] + [""]
    if also:
        out += ["## Also mentioned", "", "Items where these topics come up in passing.", ""]
        out += [also_line(x, year) for x in also] + [""]
    out += [f"[Everything kept this week, with quotes]({url(active().list_url(start))})", ""]
    unrev = [x for k in ("bills", "meetings", "record") for x in wk[k] if x["verdict"]["status"] == "unreviewed"]
    if unrev:
        out += ["Some items that passed the keyword screen were not reviewed this week; they are in the full list.", ""]
    out += ["*Items found by a keyword screen, plus a small random sample from outside it; Claude, an AI model, chose which "
            "to keep, their topics and the quotes. Code checks every quote appears word for word in the source and writes "
            "every bill number, name, date and link.*", "", f"*How this is made, and past editions: {active().site}#how*"]
    return "\n".join(out)


def full_list(start: dt.date, wk: dict) -> str:
    """Every kept item with its topics, centrality and quote, for lists/<week>.md (linked from the email)."""
    year = (start + dt.timedelta(days=6)).year
    kept = sorted([x for k in ("bills", "meetings", "record") for x in wk[k] if x["verdict"]["status"] == "kept"],
                  key=order_key)
    unrev = [x for k in ("bills", "meetings", "record") for x in wk[k] if x["verdict"]["status"] == "unreviewed"]
    out = [f"# {active().TAG}: everything kept, week of {week_label(start)}, {year}", "",
           "Every item Claude kept from the keyword screen and the exploration sample, most significant first. "
           f"How it is made: {active().site}#how", ""]
    for x in kept:
        out.append(f"- {LINE[x['kind']](x, year)}  \n  *{esc(x['verdict'].get('centrality') or '')}* · {why(x)}")
    if unrev:
        out += ["", "## Passed the keyword screen, not reviewed", ""]
        out += [f"- [{esc(x.get('label') or x['title'])}]({url(x['url'])})" for x in unrev]
    return "\n".join(out) + "\n"


def subject(start: dt.date) -> str:
    return f"{active().TAG}: week of {week_label(start)}"
