"""Congressional Research Service reports published in the week, as items for the keyword screen and Claude.

The list comes from Congress.gov's API (/crsreport, the same key as the rest of the pipeline): every CRS product
whose record changed since the week began, newest change first, each with its id (R48123, IF13349, IN12757,
LSB11500), title, publish date and version. A product counts for the week when its publish date (US Eastern) is in
the week; an updated report carries the date of its new version, so it counts in the week that version came out.

Each report's text is read from its HTML copy on Congress.gov (public, no key). The item is screened on title and
text with the topic's own patterns, then classified and checked like any other item (classify.py); render.py lists
the ones kept as more than a passing mention under "CRS reports".

Nothing here may stop an email: if the list call fails, the section is left out and the failure is logged in the
week's meta (crs.errors), never in fetch_errors, which would hold the send. A report whose text can't be read is
screened on its title alone and counted in crs.no_text.
"""
from __future__ import annotations

import datetime as dt
import re
from zoneinfo import ZoneInfo

from congress_common import http
from congress_common.congress import API

from . import sources

EASTERN = ZoneInfo("America/New_York")
READER_URL = "https://www.congress.gov/crs-product/{id}"
UPDATED = re.compile(r"\bUpdated (?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4}")
HTML_URL = "https://www.congress.gov/crs_external_products/{prefix}/HTML/{id}.html"
ID = re.compile(r"^([A-Z]+)\d+$")


def publish_date(r: dict) -> dt.date | None:
    """publishDate as a US Eastern calendar date ('2026-11-27T05:00:00Z' is Nov 27)."""
    try:
        t = dt.datetime.fromisoformat(str(r.get("publishDate")).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (t.astimezone(EASTERN) if t.tzinfo else t).date()


def listed(start: dt.date, as_of: dt.datetime, get=None) -> list[dict]:
    """CRS products whose Congress.gov record changed since the week's start (as_of is not sent; see below). The list is newest change
    first; paging stops at the first record older than the start, so it ends even if the date filter is ignored."""
    get = get or http.get
    f = "%Y-%m-%dT%H:%M:%SZ"
    # A day early: this endpoint's times look like US Eastern labelled as UTC (2026-12-01: products shown as updated
    # 11:54Z were left out by toDateTime 16:50Z and kept by 16:55Z), so the margin covers the offset. in_week decides
    # the week from each product's publish date, so the extra day only adds rows that are then dropped.
    since = dt.datetime.combine(start - dt.timedelta(days=1), dt.time(), EASTERN).astimezone(dt.timezone.utc)
    out, offset = [], 0
    while True:
        # No toDateTime (2026-12-01): with it, Congress.gov left out 16 of the 61 products changed since the week
        # began (45 at toDateTime 16:50 UTC, 61 at 16:55 or with none). in_week keeps only products published in the
        # week, so an open end changes nothing else.
        d = get(f"{API}/crsreport", {"fromDateTime": since.strftime(f),
                                     "limit": 250, "offset": offset, "format": "json"}, key="congress")
        rows = d.get("CRSReports") or []
        out += rows
        oldest = min((str(r.get("updateDate") or "") for r in rows), default="")
        if not rows or not (d.get("pagination") or {}).get("next") or (oldest and oldest < since.strftime(f)):
            return out
        offset += len(rows)


def in_week(rows: list[dict], start: dt.date, end: dt.date) -> list[dict]:
    """One row per product id whose publish date is in the week."""
    seen, out = set(), []
    for r in rows:
        d = publish_date(r)
        if r.get("id") and r["id"] not in seen and d and start <= d <= end:
            seen.add(r["id"])
            out.append(r)
    return sorted(out, key=lambda r: (str(publish_date(r)), r["id"]))


def html_url(rid: str) -> str:
    m = ID.match(rid)
    return HTML_URL.format(prefix=m.group(1) if m else rid, id=rid)


def text(rid: str, get=None) -> str:
    """The report's text from its HTML copy on Congress.gov (no key)."""
    get = get or http.get
    raw = get(html_url(rid))
    return sources.strip_html(raw if isinstance(raw, str) else str(raw))


def item(r: dict, body: str) -> dict:
    """A screenable item for one report. `source` is everything a quote or description may be checked against."""
    title = " ".join(str(r.get("title") or "").split())
    d = publish_date(r)
    # The API's version number can lag a revision; the report's own header says "Updated <date>" (IF13151, Nov 2026).
    updated = (r.get("version") or 1) > 1 or bool(UPDATED.search((body or "")[:600]))
    return {"id": f"crs-{r['id']}", "kind": "crs", "updated": updated, "title": title, "source": title + "\n\n" + (body or ""),
            "has_text": bool(body), "label": r["id"], "url": READER_URL.format(id=r["id"]),
            "date": d.isoformat() if d else None, "version": r.get("version"), "content_type": r.get("contentType")}


def collect(start: dt.date, end: dt.date, as_of: dt.datetime, get=None) -> tuple[list[dict], dict]:
    """(raw items for the week, info). Never raises: failures go to info["errors"]."""
    get = get or http.get
    info = {"listed": 0, "in_week": 0, "no_text": 0, "errors": []}
    try:
        rows = listed(start, as_of, get)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - SystemExit is a missing key: the section is left out, the email goes on
        info["errors"].append(f"CRS list: {type(exc).__name__}: {exc}")
        return [], info
    week = in_week(rows, start, end)
    info.update(listed=len(rows), in_week=len(week))
    out = []
    for r in week:
        try:
            body = text(r["id"], get)
        except Exception as exc:  # noqa: BLE001 - screened on the title alone, counted
            info["no_text"] += 1
            info["errors"].append(f"CRS text {r['id']}: {type(exc).__name__}: {exc}")
            body = ""
        out.append(item(r, body))
    return out, info
