"""Legislative-branch support pages that have no feed, read as pages: items for Claude (kind "pages").

- Architect of the Capitol, News & Notices (aoc.gov/about-us/news-notices): a Drupal list, newest first, 15 to a page
  (?page=0, 1, ...). Each entry has a type, a title, its own link, a date ("December 15, 2026") and a one-sentence
  blurb. The item's text is the title and blurb, nothing more. Read page by page back to the week's first day.
- Congressional Data Task Force events (usgpo.github.io/innovation/events/): a list of "Upcoming" and "Previous"
  events, each a title, a link and a date (MM/DD/YYYY). Kept: events dated in the week (an event is held that day;
  its line says "held", not "posted"). Events after the week are not items: the list has no posting date, so
  "announced this week" can't be told from "announced earlier" without a seen-before file, which this does not keep.

- Senate Democratic Leader press releases (democrats.senate.gov/newsroom/press-releases): 20 to a page, newest first
  (?pagenum_rs=2, 3, ...). Each entry has a date (MM.DD.YYYY), a title, its link and an excerpt. Every release goes
  to Claude, which judges relevance (most are floor remarks and ICYMI clips); the Republican leader and House
  leadership pages are NOT read, so this source is one-sided until they are added.

All of these pages are the publishers' own lists; every item goes to Claude, screen hit or not, like GAO and ethics items.
A page that can't be read, that has no entries, or that has none of the layout it is parsed by is a source that can't
be read and holds the send (info["errors"], copied by week.py into fetch_errors, as in ethics.py). A week with no
entries dated in it is not an error. An entry whose date can't be parsed is an error, never skipped.
"""
from __future__ import annotations

import datetime as dt
import html
import re

from congress_common import http

from . import sources

AOC_URL = "https://www.aoc.gov/about-us/news-notices"
AOC_LINK = "https://www.aoc.gov"
CDTF_URL = "https://usgpo.github.io/innovation/events/"
CDTF_LINK = "https://usgpo.github.io"
SDEM_URL = "https://www.democrats.senate.gov/newsroom/press-releases"
MAX_PAGES = 10

ROW = re.compile(r'<div class="views-row">(.*?)(?=<div class="views-row">|<nav class="pager|</section>|\Z)', re.S)
TITLE = re.compile(r'<h3 class="node-title"><a href="([^"]+)"[^>]*>(.*?)</a></h3>', re.S)
KIND = re.compile(r'field--name-field-article-type.*?field__item">(.*?)</div>', re.S)
META = re.compile(r'<p class="node__meta">\s*(.*?)\s*</p>', re.S)
BLURB = re.compile(r'field--name-field-subtitle-long.*?field__item">(.*?)</div>', re.S)
EVENT = re.compile(r'<li><a href="(/innovation/events/[^"]+)">(.*?)</a><br\s*/?>\s*<em>(\d\d/\d\d/\d{4})</em></li>', re.S)
SDEM_ROW = re.compile(r'<li data-animate="partialFade" class="PageList__item">(.*?)</li>', re.S)
SDEM_DATE = re.compile(r'Heading--time[^>]*>\s*(\d\d\.\d\d\.\d{4})\s*<')
SDEM_TITLE = re.compile(r'<a class="ArticleTitle"[^>]*href="([^"]+)">\s*<h2>(.*?)</h2>', re.S)
SDEM_EXCERPT = re.compile(r'ArticleBlock__excerpt">(.*?)</div>', re.S)


def squash(s: str) -> str:
    return " ".join(html.unescape(sources.strip_html(s or "")).split())


def parse_aoc(page: str) -> list[dict]:
    """The entries on one News & Notices page. An entry missing its title or date raises (the layout changed)."""
    out = []
    for row in ROW.findall(page):
        t, m = TITLE.search(row), META.search(row)
        if not t or not m:
            raise ValueError("an AOC News & Notices entry has no title link or no date")
        k, b = KIND.search(row), BLURB.search(row)
        try:
            day = dt.datetime.strptime(squash(m.group(1)), "%B %d, %Y").date()
        except ValueError as exc:
            raise ValueError(f"AOC date {squash(m.group(1))!r}: {exc}") from exc
        out.append({"title": squash(t.group(2)), "url": AOC_LINK + t.group(1) if t.group(1).startswith("/") else t.group(1),
                    "date": day, "type": squash(k.group(1)) if k else "", "blurb": squash(b.group(1)) if b else ""})
    return out


def parse_cdtf(page: str) -> list[dict]:
    out = []
    for href, title, d in EVENT.findall(page):
        out.append({"title": squash(title), "url": CDTF_LINK + href,
                    "date": dt.datetime.strptime(d, "%m/%d/%Y").date()})
    return out


def parse_sdem(page: str) -> list[dict]:
    """The releases on one page. An entry missing its title or date raises (the layout changed)."""
    out = []
    for row in SDEM_ROW.findall(page):
        d, t = SDEM_DATE.search(row), SDEM_TITLE.search(row)
        if not d or not t:
            raise ValueError("a Senate Democrats press release entry has no title link or no date")
        e = SDEM_EXCERPT.search(row)
        out.append({"title": squash(t.group(2)), "url": t.group(1), "date": dt.datetime.strptime(d.group(1), "%m.%d.%Y").date(),
                    "blurb": squash(e.group(1)) if e else ""})
    return out


def sdem(start: dt.date, end: dt.date, get, info: dict) -> list[dict]:
    rows = []
    for n in range(1, MAX_PAGES + 1):
        try:
            got = parse_sdem(get(SDEM_URL, {"pagenum_rs": n} if n > 1 else None))
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            info["errors"].append(f"democrats.senate.gov press releases page {n}: {type(exc).__name__}: {exc}")
            return []
        if not got:
            if n == 1:
                info["errors"].append("democrats.senate.gov press releases: no entries on the first page (layout changed?)")
            break
        rows += got
        if min(r["date"] for r in got) < start:
            break
    else:
        info["errors"].append(f"democrats.senate.gov press releases: {MAX_PAGES} pages read without reaching {start}")
    info["sdem_listed"] = len(rows)
    return [item(r, "sdem", r["blurb"], "posted") for r in rows if start <= r["date"] <= end]


def aoc(start: dt.date, end: dt.date, get, info: dict) -> list[dict]:
    rows = []
    for n in range(MAX_PAGES):
        try:
            page = get(AOC_URL, {"page": n} if n else None)
            got = parse_aoc(page)
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            info["errors"].append(f"aoc.gov News & Notices page {n}: {type(exc).__name__}: {exc}")
            return []
        if not got:
            if n == 0:
                info["errors"].append("aoc.gov News & Notices: no entries on the first page (layout changed?)")
            break
        rows += got
        if min(r["date"] for r in got) < start:
            break
    else:
        info["errors"].append(f"aoc.gov News & Notices: {MAX_PAGES} pages read without reaching {start}")
    info["aoc_listed"] = len(rows)
    return [item(r, "aoc", r["blurb"], "posted") for r in rows if start <= r["date"] <= end]


def cdtf(start: dt.date, end: dt.date, get, info: dict) -> list[dict]:
    try:
        rows = parse_cdtf(get(CDTF_URL))
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        info["errors"].append(f"CDTF events page: {type(exc).__name__}: {exc}")
        return []
    if not rows:
        info["errors"].append("CDTF events page: no events found (layout changed?)")
    info["cdtf_listed"] = len(rows)
    return [item(r, "cdtf", "", "held") for r in rows if start <= r["date"] <= end]


def item(r: dict, source: str, text: str, when: str) -> dict:
    slug = re.sub(r"[^a-z0-9]+", "-", r["url"].lower()).strip("-")
    label = {"aoc": "Architect of the Capitol", "cdtf": "Congressional Data Task Force",
             "sdem": "Senate Democratic Leader"}[source]
    return {"id": f"pages-{slug[-80:]}", "kind": "pages", "chamber": source, "title": r["title"], "label": label,
            "source": r["title"] + "\n\n" + text, "has_text": bool(text), "url": r["url"], "date": r["date"].isoformat(),
            "when": when, "force": True}


def collect(start: dt.date, end: dt.date, get=None) -> tuple[list[dict], dict]:
    """(raw items dated in the week, info). Never raises: failures go to info["errors"]."""
    get = get or http.get
    info = {"errors": []}
    a, c, d = aoc(start, end, get, info), cdtf(start, end, get, info), sdem(start, end, get, info)
    info.update(aoc=len(a), cdtf=len(c), sdem=len(d))
    return sorted(a + c + d, key=lambda x: (x["date"], x["id"])), info
