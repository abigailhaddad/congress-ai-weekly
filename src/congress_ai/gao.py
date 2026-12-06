"""GAO legal decisions posted in the week (the power of the purse: Impoundment Control Act and Antideficiency Act
decisions, other appropriations-law decisions, and GAO's other opinions for Congress), as items for Claude.

Source: GAO's "Legal Decisions" feed (gao.gov/rss/reportslegal.xml), the one machine-readable list of GAO's legal
work that answers scripts. The rest of gao.gov (the decision search, the Impoundment Control Act page, each decision's
page and PDF) answers scripts with a bot block (403, Nov 2026), and GovInfo's GAOREPORTS collection ends in 2008.
Each feed item has the title, the gao.gov link (its B-number), the time it was posted, and the first 150 or so
characters of GAO's summary; the item's text is that title and summary, nothing more.

The feed mixes three kinds of work, and two are left out before Claude sees anything, counted in info:
- bid protests: B-numbers from 400000 up (B-424701), the protest series; most of the feed;
- reports on agencies' major rules under the Congressional Review Act: their summary always starts "GAO reviewed the".
What is left (B-337988, an Antideficiency Act decision; B-338788, a review of the President's special message under
the Impoundment Control Act; Vacancies Act letters; opinions on whether the Congressional Review Act applies) is a
few items a month. Every one goes to Claude, screen hit or not, and is kept, dropped and checked like any item.

The feed holds only the last 25 items (about two weeks, Nov 2026). If it doesn't reach back before the week's first day,
decisions from the start of the week may have scrolled off: that is logged in info["errors"] (nothing is guessed).

A failed feed read, or a feed that doesn't reach the week's start, is a source that can't be read and holds the send
(owner's rule, 2026-12-05): it is logged in info["errors"] and week.py copies it into fetch_errors, which run.main
sorts with week.route_errors. A week with no decisions in the feed is not an error.
"""
from __future__ import annotations

import datetime as dt
import email.utils
import html
import re
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

from congress_common import http

EASTERN = ZoneInfo("America/New_York")
FEED = "https://www.gao.gov/rss/reportslegal.xml"
PROTEST_FROM = 400000                        # B-numbers from here up are bid protests
MAJOR_RULE = re.compile(r"^GAO reviewed the\b")
B_NUMBER = re.compile(r"/products/(b-(\d+)(?:\.\d+)?)", re.I)


def posted(it: dict) -> dt.datetime | None:
    try:
        t = email.utils.parsedate_to_datetime(it.get("pubDate") or "")
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def day(it: dict) -> dt.date | None:
    t = posted(it)
    return t.astimezone(EASTERN).date() if t else None


def parse(xml: str) -> list[dict]:
    """The feed's items: title, link, description (GAO escapes twice, &amp;amp;: one more unescape), pubDate."""
    root = ET.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    out = []
    for i in root.iter("item"):
        g = lambda k: " ".join(html.unescape(i.findtext(k) or "").split())  # noqa: E731
        out.append({"title": g("title"), "link": (i.findtext("link") or "").strip(), "description": g("description"),
                    "pubDate": (i.findtext("pubDate") or "").strip()})
    return out


def b_number(link: str) -> str | None:
    """'B-337988' from .../products/b-337988; the first of a combined protest link (b-424748%2Cb-424748.2)."""
    m = B_NUMBER.search(link or "")
    return m.group(1).upper() if m else None


def kind(it: dict) -> str:
    """'protest', 'major rule' or 'decision'."""
    m = B_NUMBER.search(it.get("link") or "")
    if m and int(m.group(2)) >= PROTEST_FROM:
        return "protest"
    if MAJOR_RULE.match(it.get("description") or ""):
        return "major rule"
    return "decision"


def item(it: dict) -> dict:
    """A screenable item. `source` (the title and GAO's summary) is everything a quote or description is checked against."""
    b = b_number(it["link"]) or it["link"].rstrip("/").rsplit("/", 1)[-1].upper()   # or GAO's product number, GAO-27-900747
    d = day(it)
    return {"id": f"gao-{b.lower()}", "kind": "gao", "title": it["title"],
            "source": it["title"] + "\n\n" + it["description"], "label": b, "url": it["link"],
            "date": d.isoformat() if d else None, "force": True}


def collect(start: dt.date, end: dt.date, get=None) -> tuple[list[dict], dict]:
    """(raw items posted in the week, info). Never raises: failures go to info["errors"]."""
    get = get or http.get
    info = {"feed_items": 0, "in_week": 0, "protests": [], "major_rules": [], "errors": []}
    try:
        feed = parse(get(FEED))
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - logged here, held by week.py
        info["errors"].append(f"GAO feed: {type(exc).__name__}: {exc}")
        return [], info
    info["feed_items"] = len(feed)
    days = [d for d in (day(x) for x in feed) if d]
    if days and min(days) >= start:   # the feed doesn't reach back before the week: some of it may have scrolled off
        info["errors"].append(f"GAO feed reaches back only to {min(days)}; decisions posted from {start} through "
                              "that day may have scrolled off it")
    out = []
    for it in feed:
        d = day(it)
        if not d or not (start <= d <= end):
            continue
        info["in_week"] += 1
        k = kind(it)
        if k == "protest":
            info["protests"].append(b_number(it["link"]))
        elif k == "major rule":
            info["major_rules"].append(b_number(it["link"]))
        else:
            out.append(item(it))
    return sorted(out, key=lambda x: (x["date"] or "", x["id"])), info
