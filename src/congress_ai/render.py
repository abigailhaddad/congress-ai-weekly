"""The email, in Markdown. Code writes every fact: bill numbers, titles, sponsors, dates, actions,
committees, speakers and links. Claude's part is limited to which items appear, their topic labels,
and the quotes, each of which classify.quote_ok has already found word for word in the source."""
from __future__ import annotations

import datetime as dt
import html
import re
from urllib.parse import quote as urlquote

from . import sources

SITE = "https://data-stories.abigailhaddad.com/congress-ai/"
GROUP_TOPIC = {"ai": "AI and frontier models", "gov_it": "AI in government", "cyber_ci": "Critical-infrastructure cybersecurity",
               "chips_compute": "Chip and compute export controls", "datacenters_energy": "Data centers and energy for AI",
               "bio": "Biosecurity and DNA synthesis", "deepfakes": "Deepfakes", "standards": "AI and frontier models",
               "preemption": "AI preemption and state laws"}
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
    topics = v["topics"] or sorted({GROUP_TOPIC[g] for g in item.get("groups") or []}) or ["In scope"]
    out = f"*{esc('; '.join(topics))}:* “{esc(v['quote'])}”"
    if item.get("explored_in_email"):
        out += " *(Found outside the usual search.)*"
    return out


# ---------------------------------------------------------------- ranking and the lead

PASS = re.compile(r"Became Public Law|Signed by President|Passed/agreed to in (House|Senate)|"
                  r"Passed (?:the )?(House|Senate)|Resolution agreed to in (House|Senate)", re.I)
REPORTED = re.compile(r"Ordered to be Reported|Reported (?:by|with|without|to)|Committee Consideration and Mark-?up", re.I)


def bill_rank(b: dict) -> int:
    texts = " | ".join(a["text"] for a in b.get("week_actions") or [])
    if re.search(r"Became Public Law|Signed by President", texts, re.I):
        return 100
    if PASS.search(texts):
        return 90
    if REPORTED.search(texts):
        return 70
    return 20 if b["section"] == "new" else 30


def item_rank(x: dict) -> int:
    return bill_rank(x) if x["kind"] == "bill" else 60 if x["kind"] == "meeting" else 10


def lead(bills: list[dict], meetings: list[dict], record: list[dict]) -> str:
    """One sentence on the week's single biggest item, written by code from the facts.
    Order: a bill became law > passed a chamber > reported or marked up > a hearing or markup >
    a new bill > a floor mention. Ties go to the item with more matched topics, then the earlier date."""
    cands = []
    bills = [x for x in bills if not x.get("explored_in_email")]      # the lead comes from the regular screen
    meetings = [x for x in meetings if not x.get("explored_in_email")]
    record = [x for x in record if not x.get("explored_in_email")]
    for b in bills:
        r = bill_rank(b)
        cands.append((r, len(b["verdict"]["topics"]), b))
    for m in meetings:
        if str(m.get("status") or "").lower() in {"canceled", "cancelled", "postponed"}:
            continue
        cands.append((60, len(m["verdict"]["topics"]), m))
    for s in record:
        cands.append((10, len(s["verdict"]["topics"]), s))
    if not cands:
        return ""
    r, _, x = sorted(cands, key=lambda c: (-c[0], -c[1], str(c[2].get("date") or c[2].get("introduced") or "")))[0]
    if x["kind"] == "bill":
        name = f"{x['label']}, {esc(x['title'])}"
        texts = [a["text"] for a in x.get("week_actions") or []]
        if r == 100:
            return f"{name}, became law this week."
        if r == 90:
            ch = next((m.group(1) or m.group(2) or m.group(3) for m in map(PASS.search, texts) if m and (m.group(1) or m.group(2) or m.group(3))), None)
            return f"{name}, passed the {ch} this week." if ch else f"{name}, passed a chamber this week."
        if r == 70:
            return f"{name}, moved out of committee or was marked up this week."
        if r == 20:
            return f"New this week: {name}, from {esc(x['sponsor'])}." if x.get("sponsor") else f"New this week: {name}."
        return f"{name} saw action this week."
    if x["kind"] == "meeting":
        com = esc(x["committees"][0]) if x.get("committees") else "A committee"
        kind = "markup" if "markup" in str(x.get("type") or "").lower() else "hearing" if "hearing" in str(x.get("type") or "").lower() else "meeting"
        return f"{com} held a {kind}: {esc(x['title'])}"
    return f"On the {CHAMBER.get(x['chamber'], 'floor')} floor: {esc(x['title'].title() if x['title'].isupper() else x['title'])}."


# ---------------------------------------------------------------- blocks

def bill_block(b: dict, year: int) -> list[str]:
    bits = []
    if b.get("sponsor"):
        bits.append(esc(b["sponsor"]))
    if b.get("introduced"):
        bits.append(f"introduced {short_date(b['introduced'], year)}")
    if b["section"] == "late" and b.get("text_issued"):
        bits.append(f"text published {short_date(b['text_issued'], year)}")
    if b["section"] == "late" and (b.get("latest_action") or {}).get("date"):
        bits.append(f"latest action {short_date(b['latest_action']['date'], year)}: {esc(b['latest_action']['text'])}")
    out = [f"- **[{esc(b['label'])}]({url(b['url'])})** {esc(b['title'])}  \n  " + " · ".join(bits) + "  \n  " + why(b)]
    if b["section"] == "moved":
        out += [f"  - {short_date(a['date'], year)}: {esc(a['text'])}" for a in b["week_actions"]]
    return out


def meeting_block(m: dict, year: int) -> list[str]:
    bits = [short_date(m["date"], year), esc(m.get("type") or "Meeting")]
    if m.get("committees"):
        bits.append(esc("; ".join(m["committees"])))
    if m.get("status") and m["status"].lower() != "scheduled":
        bits.append(esc(m["status"]))
    return [f"- **[{esc(m['title'])}]({url(m['url'])})**  \n  " + " · ".join(bits) + "  \n  " + why(m)]


def record_block(s: dict, year: int) -> list[str]:
    ch = CHAMBER.get(s.get("chamber"), s.get("chamber") or "")
    title = s["title"].title() if s["title"].isupper() else s["title"]
    bits = [short_date(s["date"], year), esc(ch)]
    if s.get("cite"):
        bits.append(esc(s["cite"]))
    sp = s.get("speaker")
    who = ""
    if sp:
        who = (f"Printed in the Record by {esc(sp['label'])}. " if sp["inserted"] else f"{esc(sp['label'])}: ")
    return [f"- **[{esc(title)}]({url(s['url'])})**  \n  " + " · ".join(bits) + "  \n  " + who + why(s)]


def body(start: dt.date, wk: dict) -> str:
    year = (start + dt.timedelta(days=6)).year
    kept = lambda xs: [x for x in xs if x["verdict"]["status"] == "kept"]  # noqa: E731
    bills, meetings, record = kept(wk["bills"]), kept(wk["meetings"]), kept(wk["record"])
    out = []
    ld = lead(bills, meetings, record)
    if ld:
        out += [ld, ""]
    moved = sorted([b for b in bills if b["section"] == "moved"], key=lambda b: (-bill_rank(b), b["id"]))
    new = sorted([b for b in bills if b["section"] == "new"], key=lambda b: (b.get("introduced") or "", b["id"]))
    late = sorted([b for b in bills if b["section"] == "late"], key=lambda b: (b.get("introduced") or "", b["id"]))
    if moved:
        out += ["## Bills that moved", ""] + [l for b in moved for l in bill_block(b, year)] + [""]
    if meetings:
        out += ["## Hearings and markups", ""] + [l for m in sorted(meetings, key=lambda m: (m["date"], m["id"]))
                                                   for l in meeting_block(m, year)] + [""]
    if new:
        out += ["## New bills", ""] + [l for b in new for l in bill_block(b, year)] + [""]
    if record:
        out += ["## On the floor", ""] + [l for s in sorted(record, key=lambda s: (s["date"], s["id"]))
                                          for l in record_block(s, year)] + [""]
    if late:
        out += ["## Found this week, dated earlier", "",
                "Bill text first published by GovInfo this week for bills introduced earlier.", ""]
        out += [l for b in late for l in bill_block(b, year)] + [""]
    unrev = [x for k in ("bills", "meetings", "record") for x in wk[k] if x["verdict"]["status"] == "unreviewed"]
    if unrev:
        out += ["## Passed the keyword screen, not reviewed", ""]
        for x in unrev:
            name = x.get("label") or x["title"]
            out.append(f"- [{esc(name)}]({url(x['url'])}) {esc(x['title']) if x.get('label') else ''}".rstrip())
        out.append("")
    out += ["*Items found by a keyword screen, plus a small random sample from outside it; Claude, an AI model, chose which to keep, their topics and the quotes. "
            "Code checks every quote appears word for word in the source and writes every bill number, name, date and link.*",
            "", f"*How this is made, and past editions: {SITE}#how*"]
    return "\n".join(out)


def subject(start: dt.date) -> str:
    return f"AI safety in Congress: week of {week_label(start)}"
