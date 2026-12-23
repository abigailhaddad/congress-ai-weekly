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
  leadership pages are read too (next item).
- Four more leadership offices, same treatment (every item to Claude): republicanleader.senate.gov (Elementor cards,
  "Dec" and "18" in separate tags, NO year: the year is the latest one that puts the date on or before the week's end),
  democraticleader.house.gov (page 1 only: its ?page=N pages repeat and skip items, so a week that page 1 does not reach
  holds the send; "December 19, 2026"), majorityleader.gov (documentquery, Page=N, <time datetime>)
  and speaker.gov (/category/press-releases/page/N/, "Dec 16, 2026"). Most majorityleader.gov items are floor
  schedules and weekly recaps; Claude judges them like the rest.

All of these pages are the publishers' own lists; every item goes to Claude, screen hit or not, like GAO and ethics items.
A page that can't be read, that has no entries, or that has none of the layout it is parsed by is a source that can't
be read and holds the send (info["errors"], copied by week.py into fetch_errors, as in ethics.py). A week with no
entries dated in it is not an error. An entry whose date can't be parsed is an error, never skipped.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from congress_common import http

from . import sources

AOC_URL = "https://www.aoc.gov/about-us/news-notices"
AOC_LINK = "https://www.aoc.gov"
CDTF_URL = "https://usgpo.github.io/innovation/events/"
CDTF_LINK = "https://usgpo.github.io"
SDEM_URL = "https://www.democrats.senate.gov/newsroom/press-releases"
USCP_URL = "https://www.uscp.gov/media-center/press-releases"
OCC_URL = "https://conduct.house.gov/news/press-advisories"
OCWR_API = "https://www.ocwr.gov/wp-json/wp/v2/posts"
OCWR_BOARD_API = "https://www.ocwr.gov/wp-json/wp/v2/board-decisions"
OCWR_LISTS = {"posts": OCWR_API, "board decisions": OCWR_BOARD_API}
OCWR_PARAMS = {"per_page": 100, "_fields": "date,link,title,excerpt"}
OCWR_NAME = "the Office of Congressional Workplace Rights website (ocwr.gov)"
CHA_URL = "https://cha.house.gov/modernization-reports"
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


def paged(name: str, page_url, parse, start: dt.date, end: dt.date, get, info: dict, key: str, max_pages: int = MAX_PAGES) -> list[dict]:
    """Read a newest-first list page by page back to `start`; every failure holds the send (info["errors"]).
    Rows repeated across pages (a list that shifts while it is read) are kept once, by link."""
    rows = []
    for n in range(1, max_pages + 1):
        try:
            got = parse(get(*page_url(n)), end)
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            info["errors"].append(f"{name} page {n}: {type(exc).__name__}: {exc}")
            return []
        if not got:
            if n == 1:
                info["errors"].append(f"{name}: no entries on the first page (layout changed?)")
            break
        rows += [r for r in got if r["url"] not in {x["url"] for x in rows}]
        if min(r["date"] for r in got) < start:
            break
    else:
        info["errors"].append(f"{name}: {max_pages} page{'s' if max_pages > 1 else ''} read without reaching {start}"
                              + ("; this site's page numbers repeat and skip items, so later pages are not read" if max_pages == 1 else ""))
    info[key + "_listed"] = len(rows)
    return [item(r, key, r["blurb"], "posted") for r in rows if start <= r["date"] <= end]


def sdem(start: dt.date, end: dt.date, get, info: dict) -> list[dict]:
    return paged("democrats.senate.gov press releases", lambda n: (SDEM_URL, {"pagenum_rs": n} if n > 1 else None),
                 lambda page, end: parse_sdem(page), start, end, get, info, "sdem")


def cards(page: str, container: str, title: str, date, blurb: str, link: str | None = None) -> list[dict]:
    """Rows from a list page by CSS selectors. `date(card)` returns a date or None; None raises (layout changed)."""
    out = []
    for c in BeautifulSoup(page, "html.parser").select(container):
        t = c.select_one(title)
        a = c if c.name == "a" else (t if t is not None and t.name == "a" else (c.select_one(link) if link else t.find("a") or t.find_parent("a")))
        d = date(c)
        if t is None or a is None or not a.get("href") or d is None:
            raise ValueError(f"a card ({container}) has no title, link or readable date")
        b = c.select_one(blurb)
        out.append({"title": squash(t.get_text(" ")), "url": a["href"], "date": d, "blurb": squash(b.get_text(" ")) if b else ""})
    return out


def _day(text: str, *fmts: str):
    text = " ".join(text.replace("\xa0", " ").split())
    for f in fmts:
        try:
            return dt.datetime.strptime(text, f).date()
        except ValueError:
            pass
    return None


def parse_gop_leader(page: str, end: dt.date) -> list[dict]:
    def date(c):
        m = [t.get_text(strip=True) for t in c.select('li[itemprop="datePublished"] time')]
        if len(m) < 2:
            return None
        for y in (end.year, end.year - 1):          # no year on the page: the latest year that is not after the week's end
            d = _day(f"{m[0]} {m[1]} {y}", "%b %d %Y", "%B %d %Y")
            if d and d <= end:
                return d
        return None
    rows = cards(page, "a.news-item", "h3", date, "p")
    for r in rows:
        r["blurb"] = re.sub(r"\s*Continue Reading\s*$", "", r["blurb"])
    return rows


def parse_dem_leader(page: str, end: dt.date) -> list[dict]:
    rows = cards(page, "div.evo-media-object", ".h3 a", lambda c: _day(c.select_one(".col-auto").get_text(" "), "%B %d, %Y"),
                 ".evo-press-release__body")
    for r in rows:
        r["url"] = urljoin("https://democraticleader.house.gov", r["url"])
    return rows


def parse_majority_leader(page: str, end: dt.date) -> list[dict]:
    rows = cards(page, "div.news-texthold", "h2.newsie-titler", lambda c: _day(c.select_one("time")["datetime"], "%Y-%m-%d"),
                 ".newsbody")
    for r in rows:
        r["url"] = urljoin("https://www.majorityleader.gov/news/", r["url"])
        r["blurb"] = re.sub(r"\s*\.\.\.\s*$", "", r["blurb"])
    return rows


def parse_speaker(page: str, end: dt.date) -> list[dict]:
    return cards(page, "article.et_pb_post", "h3.entry-title", lambda c: _day(c.select_one("span.published").get_text(" "), "%b %d, %Y", "%B %d, %Y"),
                 ".post-content-inner")


LEADERS = {   # key: (name for errors, label, first page, page-N params, parser)
    "sgop": ("republicanleader.senate.gov press releases", "Senate Republican Leader", "https://www.republicanleader.senate.gov/newsroom/press-releases/",
             lambda n: {"e-page-1687717": n}, parse_gop_leader),
    "hdem": ("democraticleader.house.gov press releases", "House Democratic Leader", "https://democraticleader.house.gov/media/press-releases",
             lambda n: {"page": n}, parse_dem_leader),
    "hmaj": ("majorityleader.gov press releases", "House Majority Leader", "https://www.majorityleader.gov/news/documentquery.aspx?DocumentTypeID=27",
             lambda n: {"Page": n}, parse_majority_leader),
    "spkr": ("speaker.gov press releases", "Speaker of the House", "https://www.speaker.gov/category/press-releases/", None, parse_speaker),
}


ONE_PAGE = {"hdem"}      # democraticleader.house.gov: ?page=N pages overlap and skip items (tied dates), checked 2026-12-19


def leaders(start: dt.date, end: dt.date, get, info: dict) -> list[dict]:
    out = []
    for key, (name, _label, url, params, parse) in LEADERS.items():
        def page_url(n, url=url, params=params, key=key):
            if key == "spkr":
                return (url if n == 1 else f"{url}page/{n}/", None)
            return (url, params(n) if n > 1 else None)
        out += paged(name, page_url, parse, start, end, get, info, key, max_pages=1 if key in ONE_PAGE else MAX_PAGES)
    return out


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


def parse_occ(page: str, end: dt.date) -> list[dict]:
    """Office of Congressional Conduct press advisories (same Drupal layout as democraticleader.house.gov)."""
    rows = cards(page, "div.evo-media-object", ".h3 a", lambda c: _day(c.select_one(".col-auto").get_text(" "), "%B %d, %Y"),
                 ".evo-press-release__body")
    for r in rows:
        r["url"] = urljoin("https://conduct.house.gov", r["url"])
    return rows


def parse_uscp(page: str, end: dt.date) -> list[dict]:
    """U.S. Capitol Police press releases: the same Drupal layout, on uscp.gov."""
    rows = parse_occ(page, end)
    for r in rows:
        r["url"] = r["url"].replace("https://conduct.house.gov", "https://www.uscp.gov", 1)
    return rows


def uscp(start: dt.date, end: dt.date, get, info: dict) -> list[dict]:
    return paged("uscp.gov press releases", lambda n: (USCP_URL, {"page": n - 1} if n > 1 else None),
                 parse_uscp, start, end, get, info, "uscp")


def occ(start: dt.date, end: dt.date, get, info: dict) -> list[dict]:
    return paged("conduct.house.gov press advisories", lambda n: (OCC_URL, {"page": n - 1} if n > 1 else None),
                 parse_occ, start, end, get, info, "occ")


def parse_ocwr(text: str) -> list[dict]:
    """Posts from the OCWR WordPress API (the news page shows no dates). A post with no date or link raises."""
    out = []
    for p in (json.loads(text) if isinstance(text, (str, bytes)) else text):   # http.get returns parsed JSON; saved files are text
        if not p.get("date") or not p.get("link"):
            raise ValueError("an OCWR post has no date or link")
        out.append({"title": squash(p["title"]["rendered"]), "url": p["link"], "date": dt.date.fromisoformat(p["date"][:10]),
                    "blurb": squash(p.get("excerpt", {}).get("rendered", ""))})
    return out


def ocwr(start: dt.date, end: dt.date, get, info: dict) -> list[dict]:
    """Every OCWR post (news, reports, awards and settlements, newsletters) and every Board decision published in the week,
    from the newest 100 of each; holds the send if those don't reach back to the week. Other OCWR types (events, rules)
    are not read. ocwr.gov refuses (403) some of GitHub's machines by address, so the weekly workflow asks from several
    and hands over a saved copy (OCWR_DIR, save_ocwr). If every machine is refused, the email goes out and says so
    (info["refused"]; Abigail, Dec 23, 2026); any other failure still holds."""
    saved = sorted(Path(os.environ["OCWR_DIR"]).glob("*.json")) if os.environ.get("OCWR_DIR") else []
    copy = json.loads(saved[0].read_text()) if saved else None
    rows = []
    for name, url in OCWR_LISTS.items():
        try:
            got = parse_ocwr(copy[name] if copy else get(url, OCWR_PARAMS))
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            if str(exc).endswith("HTTP 403"):
                info["refused"] = [OCWR_NAME]
                print(f"::warning::ocwr.gov {name}: {exc}; the email says it could not be checked", flush=True)
            else:
                info["errors"].append(f"ocwr.gov {name}: {type(exc).__name__}: {exc}")
            continue
        if len(got) >= OCWR_PARAMS["per_page"] and min(r["date"] for r in got) >= start:
            info["errors"].append(f"ocwr.gov {name}: the newest {len(got)} don't reach back to {start}")
        rows += got
    info["ocwr_listed"] = len(rows)
    return [item(r, "ocwr", r["blurb"], "posted") for r in rows if start <= r["date"] <= end]


def save_ocwr(path: Path, get=None) -> None:
    """Writes both OCWR lists to path for ocwr() to read. Raises, writing nothing, unless both were read and parse."""
    lists = {name: (get or http.get)(url, OCWR_PARAMS) for name, url in OCWR_LISTS.items()}
    for got in lists.values():
        parse_ocwr(got)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(lists))


def cha(start: dt.date, end: dt.date, get, info: dict) -> list[dict]:
    """The House Administration modernization reports page lists reports with their due dates, not posting dates. All the page
    says about change is its modified time; when that falls in the week, one item says so (it can't say which report changed)."""
    try:
        page = get(CHA_URL)
        m = re.search(r'property="article:modified_time" content="(\d{4}-\d\d-\d\d)', page)
        if not m:
            raise ValueError("no modified time on the page (layout changed?)")
        day = dt.date.fromisoformat(m.group(1))
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        info["errors"].append(f"cha.house.gov modernization reports: {type(exc).__name__}: {exc}")
        return []
    info["cha_listed"] = 1
    if not start <= day <= end:
        return []
    return [item({"title": "Modernization Reports page updated", "url": CHA_URL, "date": day}, "cha",
                 "The Committee on House Administration's list of modernization reports was modified this day; "
                 "the page does not say which report was added or changed.", "posted")]


def item(r: dict, source: str, text: str, when: str) -> dict:
    slug = re.sub(r"[^a-z0-9]+", "-", r["url"].lower()).strip("-")
    label = {"aoc": "Architect of the Capitol", "cdtf": "Congressional Data Task Force", "sdem": "Senate Democratic Leader",
             "occ": "Office of Congressional Conduct", "uscp": "U.S. Capitol Police", "ocwr": "Office of Congressional Workplace Rights",
             "cha": "Committee on House Administration"}.get(source) \
        or LEADERS[source][1]
    return {"id": f"pages-{slug[-80:]}", "kind": "pages", "chamber": source, "title": r["title"], "label": label,
            "source": r["title"] + "\n\n" + text, "has_text": bool(text), "url": r["url"], "date": r["date"].isoformat(),
            "when": when, "force": True}


def collect(start: dt.date, end: dt.date, get=None) -> tuple[list[dict], dict]:
    """(raw items dated in the week, info). Never raises: failures go to info["errors"]."""
    get = get or http.get
    info = {"errors": []}
    a, c, d, ld = aoc(start, end, get, info), cdtf(start, end, get, info), sdem(start, end, get, info), leaders(start, end, get, info)
    ex = occ(start, end, get, info) + uscp(start, end, get, info) + ocwr(start, end, get, info) + cha(start, end, get, info)
    info.update(aoc=len(a), cdtf=len(c), sdem=len(d), **{k: sum(x["chamber"] == k for x in ld) for k in LEADERS},
                **{k: sum(x["chamber"] == k for x in ex) for k in ("occ", "uscp", "ocwr", "cha")})
    return sorted(a + c + d + ld + ex, key=lambda x: (x["date"], x["id"])), info


if __name__ == "__main__":   # python -m congress_ai.pages <file>: the weekly workflow's ocwr job
    from . import run  # noqa: F401 - it sets the User-Agent this pipeline sends with every request
    save_ocwr(Path(sys.argv[1]))
