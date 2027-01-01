"""Congressional Budget Office cost estimates for bills already in the week's email. No separate search: an estimate is
only ever attached to a bill the email lists.

Two sources, both naming the bill exactly, so nothing is matched on titles or guessed:
- Congress.gov's bill record (the bill detail week.py already fetches) lists the CBO estimates for that bill
  (cboCostEstimates: title, publish date, CBO link, and CBO's line saying which version was scored);
- CBO's publications feed (public RSS, the last few weeks) catches an estimate Congress.gov has not linked yet: an item
  counts when its title names the bill's number (H.R. 2347, S. 4448) and it is an estimate (CBO's line starts "As ..."
  or the title says "estimate"). Both lists are merged by CBO link.

Which estimate (pick): for a bill that moved this week, the newest estimate published on or before the week's last day,
even if it is older, unless it names a different Act (scores_another_act: the bill's contents were replaced) (a bill that passed the Senate this week is scored by the estimate that exists, and the line says
which version that was and when CBO published it); for a new or late-found bill, only an estimate published this week.

What the email says (render.py): the CBO link, CBO's publish date and CBO's own line on what it scored ("As ordered
reported by ..."), or, when that line is something else (a letter), only what the estimate's title says in a few words
("preliminary", "an amendment to the bill"), never the quoted title. No cost figure: cbo.gov
answers scripts with a bot check (pages and PDFs, Nov 2026), so CBO's text can't be read and checked, and a number
that can't be checked against CBO's text is not printed.

A failed feed read holds the send (a source that can't be read; owner's rule, 2026-12-05): it is logged
in the week's meta (cbo.errors) and week.py copies it into fetch_errors, which run.main sorts with week.route_errors.
"""
from __future__ import annotations

import datetime as dt
import email.utils
import re
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

from congress_common import http, upcoming

EASTERN = ZoneInfo("America/New_York")
FEED = "https://www.cbo.gov/publications/all/rss.xml"
# a bill number as CBO and Congress.gov write it: "H.R. 2347", "S. 4448", "H.J.Res. 12", "S. Con. Res. 3"
_RES = r"(?:Res|RES)"
BILL = re.compile(rf"(?<![A-Za-z.'’])(H\.?\s?R|H\.?\s?J\.?\s?{_RES}|S\.?\s?J\.?\s?{_RES}|H\.?\s?Con\.?\s?{_RES}|"
                  rf"S\.?\s?Con\.?\s?{_RES}|H\.?\s?{_RES}|S\.?\s?{_RES}|S)\.?\s?(\d+)")   # capitals: not "CBO's 2027"


def bill_token(label: str) -> str:
    """'H.R. 2347' -> 'HR2347', 'S.J.Res. 12' -> 'SJRES12'."""
    return re.sub(r"[\s.]", "", label or "").upper()


def named_bills(title: str) -> set[str]:
    return {bill_token(m.group(1) + m.group(2)) for m in BILL.finditer(title or "")}


def when(e: dict) -> dt.datetime | None:
    """An estimate's publish time: Congress.gov's ISO pubDate or the feed's RFC 822 date."""
    s = str(e.get("pubDate") or "")
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        try:
            t = email.utils.parsedate_to_datetime(s)
        except (TypeError, ValueError):
            return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def day(e: dict) -> dt.date | None:
    t = when(e)
    return t.astimezone(EASTERN).date() if t else None


def is_version_line(s: str) -> bool:
    """CBO's line on what it scored: 'As ordered reported by ...', 'As passed by the Senate on ...'."""
    return str(s or "").strip().startswith("As ")


def is_estimate(e: dict) -> bool:
    return is_version_line(e.get("description")) or "estimate" in str(e.get("title") or "").lower()


def feed(get=None) -> list[dict]:
    """CBO's publications feed as [{title, url, description, pubDate}]."""
    get = get or http.get
    raw = get(FEED)
    root = ET.fromstring(raw if isinstance(raw, (str, bytes)) else str(raw))
    return [{"title": " ".join((it.findtext("title") or "").split()), "url": (it.findtext("link") or "").strip(),
             "description": " ".join((it.findtext("description") or "").split()), "pubDate": it.findtext("pubDate"),
             "source": "CBO feed"} for it in root.iter("item")]


def from_detail(detail: dict) -> list[dict]:
    """cboCostEstimates from a Congress.gov bill record."""
    return [{"title": " ".join(str(e.get("title") or "").split()), "url": e.get("url"),
             "description": " ".join(str(e.get("description") or "").split()), "pubDate": e.get("pubDate"),
             "source": "Congress.gov"} for e in detail.get("cboCostEstimates") or [] if e.get("url")]


def attach(bills: list[dict], items: list[dict]) -> int:
    """Adds feed estimates that name a bill to that bill's cbo_estimates (already holding Congress.gov's), once per
    CBO link. Returns how many were added."""
    n = 0
    for b in bills:
        tok = bill_token(b.get("label") or "")
        have = {e["url"] for e in b.setdefault("cbo_estimates", [])}
        for e in items:
            if tok and tok in named_bills(e["title"]) and is_estimate(e) and e["url"] not in have:
                b["cbo_estimates"].append(e)
                have.add(e["url"])
                n += 1
    return n


def collect(bills: list[dict], get=None) -> dict:
    """Reads the feed and attaches its estimates to the bills. Never raises: failures go to info["errors"]."""
    get = get or http.get
    info = {"feed_items": 0, "added_from_feed": 0, "errors": []}
    try:
        items = feed(get)
    except Exception as exc:  # noqa: BLE001 - logged here, held by week.py
        info["errors"].append(f"CBO feed: {type(exc).__name__}: {exc}")
        return info
    info["feed_items"] = len(items)
    info["added_from_feed"] = attach(bills, items)
    return info


_ACT = re.compile(r"(?:[A-Z][\w’'.\-]*,? (?:(?:of|for|the|and|to|in|on|from|by|with|a) )*)+Act\b")
_YEAR = re.compile(r"\bof \d{4}\b")


def _name(t: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _YEAR.sub("", str(t or "").replace("’", "'").replace("'", "").lower()))


def _spelled_out(short: str, long: str) -> bool:
    """Whether ``long`` spells out an acronym in ``short``: "GOOD Act" and "Guidance Out Of Darkness Act", "Chip EQUIP
    Act" and "Chip Equipment Quality, Usefulness, and Integrity Protection Act of 2026"."""
    words = re.findall(r"[A-Za-z]+", _YEAR.sub("", long))
    for initials in ("".join(w[0] for w in words).upper(), "".join(w[0] for w in words if w.lower() not in ("and", "of", "the", "for", "to")).upper()):
        if any(a in initials for a in re.findall(r"\b[A-Z]{3,}\b", short)):
            return True
    return False


def scores_another_act(e: dict, title: str | None) -> bool:
    """The estimate names an Act, and it is not the one the email names the bill by: the bill's contents were replaced
    after CBO scored it. Dec 23 and 30, 2026: the estimate of the Lower Health Care Premiums for All Americans Act went out
    under the America the Beautiful Act (H.R. 6703), and a World War II memorial bill's under the Pandemic and All-Hazards
    Preparedness and Response Act (H.R. 2290). A difference of year, or an acronym spelled out, is the same Act; an
    estimate that names no Act ("a bill to ...") can't be told apart and is kept."""
    theirs, ours = str(e.get("title") or ""), str(title or "")
    if upcoming.carries(ours):
        return True                                     # an Act was added to the bill since (H.R. 2290): not what CBO scored
    if not _ACT.search(theirs) or not _ACT.search(ours):
        return False
    a, b = " ".join(_name(ours)), " ".join(_name(theirs))
    return not (f" {a} " in f" {b} " or _spelled_out(ours, theirs) or _spelled_out(theirs, ours))


def pick(b: dict, start: dt.date, end: dt.date) -> dict | None:
    """The estimate to show under bill b (see the module note), or None."""
    ok = []
    for e in b.get("cbo_estimates") or []:
        d = day(e)
        if d is None or d > end or (b.get("section") != "moved" and d < start):
            continue
        if scores_another_act(e, b.get("title")):
            continue
        ok.append(e)
    return max(ok, key=lambda e: (when(e), e["url"]), default=None)


def about(e: dict) -> str:
    """What CBO scored, in CBO's words: its 'As ...' line, else the estimate's title."""
    d = str(e.get("description") or "").strip()
    return d if is_version_line(d) else str(e.get("title") or "").strip()
