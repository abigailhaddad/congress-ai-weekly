"""House and Senate Ethics Committee releases posted in the week, as items for Claude.

House Committee on Ethics (ethics.house.gov, a WordPress site; its JSON API answers scripts with 403, its feeds don't):
- statements and press releases: ethics.house.gov/press-releases/feed/ (full text of each statement);
- everything else it posts (committee reports, "pink sheet" guidance): ethics.house.gov/feed/.
Both feeds hold the newest 10 posts and are read page by page (?paged=2, ...) back to the week's first day. A committee
report posted with a statement that links the same uploaded files (the report PDF, its appendices) is folded into that
statement: the statement is the item, and the report is counted in info["folded"]. Matching is on the files' URLs,
never on names.

Senate Select Committee on Ethics (ethics.senate.gov, a WordPress site since 2026; the old index.cfm lists still load,
but every entry's ?ID= link is a 404, Dec 1, 2026): its feed, ethics.senate.gov/feed/, is read page by page back to the
week's first day like the House feeds. Kept: posts in the categories that were the old three lists (SENATE_CATEGORIES:
public letters to senators, press releases, Dear Colleague guidance; all 53 entries on those lists are in the feed,
with the same dates, checked Dec 1, 2026). Posts in other categories (training-deadline notices, "Featured" copies)
are counted in info["senate_other"]. Each kept post links its PDF in the feed's content; the text is read from it
with pypdf (a scanned page has no text, so a letter may be screened on its title and a few lines). The item's link is
the post's page on ethics.senate.gov.

An item's date is the day it was posted (US Eastern). Senate posts carried over from the old site are dated midnight
UTC (Jun 16, 2026 is "Tue, 16 Jun 2026 00:00:00 +0000", 8 pm on Jun 15 in Washington): those are read as the date
written, which is the date the old lists showed. Every item goes to Claude, screen hit or not: the lists are the
committees' own, a handful of posts a month. A failed feed or list read, or a House feed read MAX_PAGES deep without
reaching the week, is a source that can't be read and holds the send (owner's rule, 2026-12-05); one letter whose PDF
can't be read does not, unless more than half the items fail. Both are logged in info["errors"] and week.py copies them
into fetch_errors, which run.main sorts with week.route_errors. A
week with no posts is not an error; nor is a scanned PDF with no text layer (counted in info["no_text"]).
"""
from __future__ import annotations

import datetime as dt
import email.utils
import html
import io
import re
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

from congress_common import http

from . import sources

EASTERN = ZoneInfo("America/New_York")
HOUSE_FEEDS = {"statement": "https://ethics.house.gov/press-releases/feed/", "post": "https://ethics.house.gov/feed/"}
SENATE_FEED = "https://www.ethics.senate.gov/feed/"
SENATE_CATEGORIES = ("Public Letters to Members", "Press Releases", "Dear Colleague Letters")
SENATE_PDF = re.compile(r'href="((?:https://www\.ethics\.senate\.gov)?/wp-content/uploads/[^"]+?\.pdf)"', re.I)
SENATE_TAIL = re.compile(r"\s*(?:Continue reading\W*)?The post .{0,400}? appeared first on U\.S\. Senate Select Committee on "
                         r"Ethics\s*\.?\s*$", re.S)
MAX_PAGES = 10
CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
UPLOAD = re.compile(r'href="(https://ethics\.house\.gov/wp-content/uploads/[^"]+)"')
WP_TAIL = re.compile(r"\s*The post .{0,400}? appeared first on House Committee on Ethics\s*\.?\s*$", re.S)


def squash(s: str) -> str:
    return " ".join((s or "").split())


# ---------------------------------------------------------------- House

def parse_feed(xml: str) -> list[dict]:
    root = ET.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    out = []
    for i in root.iter("item"):
        raw = i.findtext(CONTENT) or i.findtext("description") or ""
        try:
            t = email.utils.parsedate_to_datetime(i.findtext("pubDate") or "")
        except (TypeError, ValueError):
            t = None
        out.append({"title": squash(i.findtext("title")), "link": (i.findtext("link") or "").strip(),
                    "date": t.astimezone(EASTERN).date() if t else None, "uploads": set(UPLOAD.findall(raw)),
                    "categories": [squash(c.text) for c in i.findall("category")],
                    "text": WP_TAIL.sub("", squash(sources.strip_html(raw)))})
    return out


def house_posts(url: str, start: dt.date, get, parse=parse_feed) -> list[dict]:
    """A feed's posts, page by page, until a page reaches back before start (or ends)."""
    out = []
    for page in range(1, MAX_PAGES + 1):
        try:
            rows = parse(get(url, {"paged": page} if page > 1 else None))
        except http.NotFound:
            break                                         # past the last page
        out += rows
        if not rows or min((r["date"] for r in rows if r["date"]), default=start) < start:
            break
    else:
        # MAX_PAGES read and still no post before the week: the rest of the week is on pages not read
        raise RuntimeError(f"{url}: {MAX_PAGES} pages read without reaching {start}; posts from the week may be missing")
    return out


def house(start: dt.date, end: dt.date, get, info: dict) -> list[dict]:
    week = {}
    for kind, url in HOUSE_FEEDS.items():
        try:
            week[kind] = [r for r in house_posts(url, start, get) if r["date"] and start <= r["date"] <= end]
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            info["errors"].append(f"ethics.house.gov {kind} feed: {type(exc).__name__}: {exc}")
            week[kind] = []
    out = []
    for r in week["statement"]:
        out.append(item(r, "house"))
    shared = set().union(*(r["uploads"] for r in week["statement"])) if week["statement"] else set()
    for r in week["post"]:
        if r["uploads"] & shared:
            info["folded"].append(r["link"])              # a report posted with its statement: the statement is the item
        else:
            out.append(item(r, "house"))
    return out


# ---------------------------------------------------------------- Senate

def senate_day(t: dt.datetime) -> dt.date:
    """A Senate post's day: carried-over posts are dated midnight UTC, meaning that date; others, the US Eastern day."""
    if t.utcoffset() == dt.timedelta(0) and t.time() == dt.time(0):
        return t.date()
    return t.astimezone(EASTERN).date()


def parse_senate_feed(xml: str) -> list[dict]:
    root = ET.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    out = []
    for i in root.iter("item"):
        raw = i.findtext(CONTENT) or i.findtext("description") or ""
        try:
            t = email.utils.parsedate_to_datetime(i.findtext("pubDate") or "")
        except (TypeError, ValueError):
            t = None
        pdfs = [html.unescape(u) for u in SENATE_PDF.findall(raw)]
        out.append({"title": squash(html.unescape(i.findtext("title") or "")), "link": (i.findtext("link") or "").strip(),
                    "date": senate_day(t) if t else None,
                    "pdfs": [u if u.startswith("http") else "https://www.ethics.senate.gov" + u for u in pdfs],
                    "categories": [squash(c.text) for c in i.findall("category")],
                    "text": SENATE_TAIL.sub("", squash(sources.strip_html(raw)))})
    return out


def pdf_text(raw: bytes) -> str:
    from pypdf import PdfReader
    return squash(" ".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(raw)).pages))


def senate_text(url: str, get) -> str:
    raw = get(url, binary=True)
    if raw[:4] == b"%PDF":
        return pdf_text(raw)
    return squash(sources.strip_html(raw.decode("utf-8", errors="replace")))


def senate(start: dt.date, end: dt.date, get, info: dict) -> list[dict]:
    try:
        posts = house_posts(SENATE_FEED, start, get, parse_senate_feed)
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        info["errors"].append(f"ethics.senate.gov feed: {type(exc).__name__}: {exc}")
        return []
    out = []
    for r in posts:
        if not r["date"] or not (start <= r["date"] <= end):
            continue
        if not set(r["categories"]) & set(SENATE_CATEGORIES):
            info["senate_other"].append(r["link"])
            continue
        if r["pdfs"]:
            try:
                r["text"] = senate_text(r["pdfs"][0], get)
            except Exception as exc:  # noqa: BLE001 - screened on the title alone, counted; the error holds the send
                info["errors"].append(f"ethics.senate.gov text {r['pdfs'][0]}: {type(exc).__name__}: {exc}")
                r["text"] = ""
        if not r["text"]:
            info["no_text"].append(r["link"])
        out.append(item(r, "senate"))
    return out


# ---------------------------------------------------------------- items

def item(r: dict, chamber: str) -> dict:
    """A screenable item. `source` (title and text) is everything a quote or description is checked against."""
    slug = re.sub(r"[^a-z0-9]+", "-", (r["link"].split("ID=")[-1] if "ID=" in r["link"] else r["link"]).lower()).strip("-")
    return {"id": f"ethics-{chamber}-{slug[-80:]}", "kind": "ethics", "chamber": chamber, "title": r["title"],
            "source": r["title"] + "\n\n" + (r.get("text") or ""), "has_text": bool(r.get("text")),
            "url": r["link"], "date": r["date"].isoformat(), "force": True}


def collect(start: dt.date, end: dt.date, get=None) -> tuple[list[dict], dict]:
    """(raw items posted in the week, info). Never raises: failures go to info["errors"]."""
    get = get or http.get
    info = {"house": 0, "senate": 0, "folded": [], "senate_other": [], "no_text": [], "errors": []}
    h = house(start, end, get, info)
    s = senate(start, end, get, info)
    info.update(house=len(h), senate=len(s))
    return sorted(h + s, key=lambda x: (x["date"], x["id"])), info
