"""House and Senate Ethics Committee releases posted in the week, as items for Claude.

House Committee on Ethics (ethics.house.gov, a WordPress site; its JSON API answers scripts with 403, its feeds don't):
- statements and press releases: ethics.house.gov/press-releases/feed/ (full text of each statement);
- everything else it posts (committee reports, "pink sheet" guidance): ethics.house.gov/feed/.
Both feeds hold the newest 10 posts and are read page by page (?paged=2, ...) back to the week's first day. A committee
report posted with a statement that links the same uploaded files (the report PDF, its appendices) is folded into that
statement: the statement is the item, and the report is counted in info["folded"]. Matching is on the files' URLs,
never on names.

Senate Select Committee on Ethics (ethics.senate.gov): public letters to senators (admonitions), press releases and
Dear Colleague guidance are three dated lists (M/D/YY, no time). Each entry links a PDF; its text is read with pypdf
(a scanned page has no text, so a letter may be screened on its title and a few lines).

An item's date is the day it was posted (US Eastern). Every item goes to Claude, screen hit or not: the lists are the
committees' own, a handful of posts a month. A failure holds the send (Abigail's rule, Dec 2026: a source that can't be
read means no email): a failed read (a feed, a list, a letter's PDF) or a House feed read MAX_PAGES deep without
reaching the week is logged in info["errors"] and week.py copies it into fetch_errors, which hold a scheduled send. A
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
SENATE = "https://www.ethics.senate.gov/public/index.cfm/"
SENATE_LISTS = ("letterstomembers", "pressreleases", "dearcolleagueletters")
MAX_PAGES = 10
CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
UPLOAD = re.compile(r'href="(https://ethics\.house\.gov/wp-content/uploads/[^"]+)"')
WP_TAIL = re.compile(r"\s*The post .{0,400}? appeared first on House Committee on Ethics\s*\.?\s*$", re.S)
ROW = re.compile(r'recordListDate">\s*(\d{1,2})/(\d{1,2})/(\d{2})\s*</td>\s*<td[^>]*recordListTitle[^>]*>\s*'
                 r'<a href="([^"]+)"[^>]*>(.*?)</a>', re.S)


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


def house_posts(url: str, start: dt.date, get) -> list[dict]:
    """A feed's posts, page by page, until a page reaches back before start (or ends)."""
    out = []
    for page in range(1, MAX_PAGES + 1):
        try:
            rows = parse_feed(get(url, {"paged": page} if page > 1 else None))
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

def parse_list(page: str, base: str) -> list[dict]:
    out = []
    for mo, dd, yy, href, title in ROW.findall(page):
        out.append({"title": squash(html.unescape(re.sub(r"<[^>]+>", " ", title))), "link": html.unescape(href),
                    "date": dt.date(2000 + int(yy), int(mo), int(dd)), "list": base})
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
    out = []
    for name in SENATE_LISTS:
        try:
            rows = parse_list(get(SENATE + name), name)
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            info["errors"].append(f"ethics.senate.gov {name}: {type(exc).__name__}: {exc}")
            continue
        if not rows:
            info["errors"].append(f"ethics.senate.gov {name}: no dated entries found on the page")
        for r in rows:
            if not (start <= r["date"] <= end):
                continue
            try:
                r["text"] = senate_text(r["link"], get)
            except Exception as exc:  # noqa: BLE001 - screened on the title alone, counted
                info["errors"].append(f"ethics.senate.gov text {r['link']}: {type(exc).__name__}: {exc}")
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
    info = {"house": 0, "senate": 0, "folded": [], "no_text": [], "errors": []}
    h = house(start, end, get, info)
    s = senate(start, end, get, info)
    info.update(house=len(h), senate=len(s))
    return sorted(h + s, key=lambda x: (x["date"], x["id"])), info
