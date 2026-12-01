"""Fetching: bills and actions (api.congress.gov), bill text and the Congressional Record (GovInfo),
committee meetings (api.congress.gov). Everything returned here is a fact as the source gives it."""
from __future__ import annotations

import datetime as dt
import html
import io
import re
import xml.etree.ElementTree as ET
import zipfile

from congress_common import http
from congress_common.congress import (API, FLOOR_URL, LEGIS, LEGIS_TYPE, TYPE_LABEL, TYPE_URL, _paged,  # noqa: F401
                                      bill_key, bill_label, bill_title_rows, bill_url, congress_for, house_floor_week,
                                      meeting_detail_fresh, meeting_url, meetings)

GOVINFO = "https://api.govinfo.gov"

PKG = re.compile(r"^BILLS-(\d+)(hconres|hjres|hres|hr|sconres|sjres|sres|s)(\d+)([a-z]+)$")


def strip_html(s: str) -> str:
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    return html.unescape(s)


def squash(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


# ---------------------------------------------------------------- bills (api.congress.gov)


def updated_bills(congress: int, since: dt.datetime, until: dt.datetime) -> list[dict]:
    """Bills whose Congress.gov record changed between since and until (any change, not just actions)."""
    f = "%Y-%m-%dT%H:%M:%SZ"
    return _paged(f"{API}/bill/{congress}", {"fromDateTime": since.strftime(f), "toDateTime": until.strftime(f),
                                            "sort": "updateDate+asc"}, "bills")


def bill_detail(key: str) -> dict:
    c, t, n = key.split("-")
    return http.get(f"{API}/bill/{c}/{t}/{n}", {"format": "json"}, key="congress", cache=True)["bill"]


def bill_actions(key: str) -> list[dict]:
    c, t, n = key.split("-")
    return _paged(f"{API}/bill/{c}/{t}/{n}/actions", {}, "actions")


def _text_listing(key: str) -> dict:
    c, t, n = key.split("-")
    return http.get(f"{API}/bill/{c}/{t}/{n}/text", {"format": "json"}, key="congress", cache=True)


def text_versions(key: str) -> dict[str, str]:
    """{version code: date} of the text versions Congress.gov lists (congress_common.congress.text_versions)."""
    from congress_common import congress as cc
    return cc.text_versions(_text_listing(key))


def latest_text_package(key: str) -> str | None:
    """GovInfo package id of the newest text version Congress.gov lists, if any."""
    d = _text_listing(key)
    best = None
    for v in d.get("textVersions") or []:
        for f in v.get("formats") or []:
            m = re.search(r"(BILLS-[a-z0-9]+)\.(?:htm|xml|pdf)$", f.get("url") or "")
            if m and (best is None or (v.get("date") or "") > best[0]):
                best = (v.get("date") or "", m.group(1))
    return best and best[1]


def bill_text(package_id: str) -> str:
    """Plain text of one bill version. Package files never change, so they are cached."""
    raw = http.get(f"https://www.govinfo.gov/content/pkg/{package_id}/html/{package_id}.htm", cache=True)
    return strip_html(raw if isinstance(raw, str) else str(raw))


def published(collection: str, start: dt.date, end: dt.date, **params) -> list[dict]:
    """Every package in a GovInfo collection with dateIssued from start through end (inclusive), all pages.

    GovInfo's /published/{start}/{end} leaves out packages issued on the end date (2026-12-01: /published/2026-11-27/
    2026-11-27 lists nothing, 2026-11-27/2026-11-28 lists CREC-2026-11-27). So the request runs to the day after end
    and dateIssued is checked here. Raises if the rows received fall short of the count GovInfo reports."""
    from urllib.parse import unquote
    out, mark, count = [], "*", None
    while mark:
        d = http.get(f"{GOVINFO}/published/{start}/{end + dt.timedelta(days=1)}",
                     {"collection": collection, **params, "pageSize": 1000, "offsetMark": mark}, key="govinfo")
        if count is None:
            count = d.get("count")
        out += d.get("packages") or []
        nxt = d.get("nextPage")
        mark = re.search(r"offsetMark=([^&]+)", nxt).group(1) if nxt else None
        if mark:
            mark = unquote(mark)
    if not isinstance(count, int) or len(out) < count:
        raise RuntimeError(f"GovInfo {collection} published {start}..{end}: received {len(out)} packages, "
                           f"GovInfo reports {count}")
    return [p for p in out if start <= dt.date.fromisoformat(str(p.get("dateIssued"))[:10]) <= end]


def published_versions(start: dt.date, end: dt.date, congress: int) -> list[dict]:
    """Bill text versions GovInfo lists as issued between start and end (inclusive)."""
    out = []
    for p in published("BILLS", start, end, congress=congress):
        m = PKG.match(p.get("packageId") or "")
        if m:
            out.append({"package_id": p["packageId"], "date_issued": p.get("dateIssued"),
                        "title": p.get("title"), "key": bill_key(m.group(1), m.group(2), m.group(3)),
                        "version": m.group(4)})
    return out


def member_label(m: dict) -> str:
    """Congress.gov sponsor record as 'Rep. Kat Cammack (R-FL)'."""
    full = m.get("fullName") or ""
    title = "Sen." if full.startswith("Sen.") else "Del." if full.startswith("Del.") else \
        "Res. Comm." if full.startswith("Res") else "Rep."
    name = " ".join(x for x in (m.get("firstName"), m.get("lastName")) if x)
    return f"{title} {name} ({m.get('party')}-{m.get('state')})"


# ---------------------------------------------------------------- committee meetings (api.congress.gov)


# ---------------------------------------------------------------- Congressional Record (GovInfo)


# ---------------------------------------------------------------- House floor schedule (docs.house.gov)


NS = {"m": "http://www.loc.gov/mods/v3"}


def record_days(start: dt.date, end: dt.date) -> list[dt.date]:
    """Dates from start through end that have a daily Congressional Record package on GovInfo (a Sunday session's
    too: CREC-2026-03-22 is the last day of the week of Mar 16)."""
    return sorted({dt.date.fromisoformat(p["dateIssued"]) for p in published("CREC", start, end)
                   if re.fullmatch(r"CREC-\d{4}-\d{2}-\d{2}", p.get("packageId") or "")})


def record_day(day: dt.date) -> list[dict]:
    """Every granule of the day's Record with its text and the members GovInfo lists as speaking.
    Returns [] when there is no Record for the day (no session)."""
    pkg = f"CREC-{day}"
    try:
        raw = http.get(f"{GOVINFO}/packages/{pkg}/zip", key="govinfo", cache=True, binary=True, timeout=600)
    except http.NotFound:
        return []
    z = zipfile.ZipFile(io.BytesIO(raw))
    mods = ET.fromstring(z.read(f"{pkg}/mods.xml"))
    meta = {}
    for ri in mods.iter("{http://www.loc.gov/mods/v3}relatedItem"):
        gid = (ri.get("ID") or "").removeprefix("id-")
        if not gid.startswith(pkg):
            continue
        ext = ri.find("m:extension", NS)
        members = []
        if ext is not None:
            for cm in ext.findall("m:congMember", NS):
                names = {n.get("type"): (n.text or "").strip() for n in cm.findall("m:name", NS)}
                members.append({"bioguide": cm.get("bioGuideId"), "party": cm.get("party"), "state": cm.get("state"),
                                "chamber": cm.get("chamber"), "role": cm.get("role"),
                                "parsed": names.get("parsed"), "name": names.get("authority-fnf")})
        title = ri.find("m:titleInfo/m:title", NS)
        gclass = ext.find("m:granuleClass", NS) if ext is not None else None
        cite = ri.find("m:identifier[@type='congressional record citation']", NS)
        meta[gid] = {"title": title.text if title is not None else "", "members": members,
                     "granule_class": gclass.text if gclass is not None else "", "cite": cite.text if cite is not None else ""}
    out = []
    for name in z.namelist():
        m = re.match(rf"{pkg}/html/({pkg}-.+)\.htm$", name)
        if not m:
            continue
        gid = m.group(1)
        text = strip_html(z.read(name).decode("utf-8", errors="replace"))
        out.append({"granule_id": gid, "date": str(day), **meta.get(gid, {"title": "", "members": [], "granule_class": "", "cite": ""}),
                    "text": text,
                    "url": f"https://www.govinfo.gov/app/details/{pkg}/{gid}"})
    link_continuations(out)
    return out


GRANULE_PAGE = re.compile(r"-Pg([SH])(\d+)(?:-(\d+))?$")
# the first paragraph of a section: after GPO's header, a line indented two spaces (headings are centered)
FIRST_PARAGRAPH = re.compile(r"(?m)^  (?! )\S")
NOT_A_CONTINUATION = re.compile(r"  (?:The (?:PRESIDING|SPEAKER|ACTING|CLERK|CHIEF|VICE)|The [\w ]+ is recognized|\(|\[)")


def opens_untagged(text: str) -> bool:
    """The section's first paragraph has no speaker tag ("  Mr. President, on Trump adviser corruption, ..."), so it
    goes on from the section before. Not when it opens with a member ("  Mr. MARKEY. Madam President") or the chair."""
    start = text.find("www.gpo.gov")
    m = FIRST_PARAGRAPH.search(text, max(0, start))
    if start < 0 or not m:
        return False
    return not SPEAKER.match(text, m.start()) and not NOT_A_CONTINUATION.match(text, m.start())


def link_continuations(gs: list[dict]) -> None:
    """Each Senate or House section that goes on from the one before it in the Record (same day, same chamber) gets
    "previous_speaker": the member speaking at the end of that section, when speaker_at can name one and the section
    opens without a speaker tag (opens_untagged). GPO splits a
    leader's remarks into a section per subject with no speaker tag after the first: on Nov 20, 2026, S5829-2
    ("Oversight") opens "Mr. SCHUMER." and S5829-3, -4 and -5 ("Trump Administration") go on without one. -5 also
    lists Sen. Armstrong, who speaks after a quorum call at its end, so the section's one listed speaker could not
    name Sen. Schumer (speaker_at)."""
    order = sorted(((m.group(1), int(m.group(2)), int(m.group(3) or 0), g) for g in gs
                    for m in [GRANULE_PAGE.search(g["granule_id"])] if m), key=lambda t: t[:3])
    prev = None
    for ch, _, _, g in order:
        if prev is not None and prev[0] == ch and opens_untagged(g["text"]):
            m, _ = speaker_at(prev[1], len(prev[1]["text"]))
            if m is not None:
                g["previous_speaker"] = m
        prev = (ch, g)


# Surnames are in capitals, but a short mixed-case prefix stays: McCLAIN DELANEY, DeLAURO, LaHOOD, DesJARLAIS
_SURNAME = r"(?:[A-Z][a-z]{0,2})?[A-Z][A-Z'\-]*"
SPEAKER = re.compile(rf"(?m)^  (Mr|Ms|Mrs|Miss)\. ({_SURNAME}(?: {_SURNAME})*)(?: of ([A-Z][a-zA-Z ]+?))?\. ")
MEMBER_NAME = re.compile(rf"\b(?:Mr|Ms|Mrs|Miss)\. ({_SURNAME}(?: {_SURNAME})*(?: of [A-Z][a-zA-Z ]+?)?)(?=[.,:;)\s])")
BREAK = re.compile(r"(?m)^\s*_{5,}\s*$|^\s*SA \d+\. ")


# "  SA 7021. Mr. GALLEGO submitted an amendment intended to be proposed by him to the bill S. 4784, ...; as follows:"
AMENDMENT_HEAD = re.compile(rf"(?m)^  SA (\d+)\. (Mr|Ms|Mrs|Miss)\. ({_SURNAME}(?: {_SURNAME})*)(?: of ([A-Z][a-zA-Z ]+?))?[ ,(]")
TO_THE_BILL = re.compile(r"\bto the (?:bill|joint resolution|concurrent resolution|resolution) (?=[HS]\.)")


def amendments_in(granule: dict) -> list[str]:
    """The Senate amendment numbers whose text a section prints ("SA 7022. Mr. LEE ..."): a "TEXT OF AMENDMENTS"
    section prints every amendment of the day, each of which also has its own section."""
    return [m.group(1) for m in AMENDMENT_HEAD.finditer(granule.get("text") or "")]


def amendment_info(granule: dict, number: str) -> dict | None:
    """Who submitted amendment `number` and to which bill, from the paragraph that opens its text: {"number",
    "chamber", "name" (GovInfo's name for the member, or None), "surname" (as printed), "bill" ("S. 4784"), or None
    when the paragraph names no bill}. An amendment to an amendment ("to amendment SA 6883 proposed by Mr. Thune ...
    to the bill H.R. 2347") is to that bill."""
    text = granule.get("text") or ""
    for m in AMENDMENT_HEAD.finditer(text):
        if m.group(1) != number:
            continue
        end = text.find("as follows:", m.end())
        para = " ".join(text[m.start():end if end >= 0 else m.end() + 1500].split())
        t = TO_THE_BILL.search(para)
        b = LEGIS.match(para, t.end()) if t else None
        if not b:
            return None
        parsed = f"{m.group(2)}. {m.group(3)}" + (f" of {m.group(4)}" if m.group(4) else "")
        names = {x.get("name") for x in granule.get("members") or [] if x.get("parsed") == parsed and x.get("name")}
        return {"number": number, "chamber": granule.get("granule_class"), "name": names.pop() if len(names) == 1 else None,
                "surname": m.group(3), "bill": re.sub(r"\s+", "", b.group(1)) + " " + b.group(2)}
    return None


def speaker_at(granule: dict, pos: int) -> tuple[dict | None, bool]:
    """The member whose remarks contain position pos, and whether the text there is indented as
    material printed in the Record (letters, articles, bill text) rather than spoken.

    Only the nearest speaker marker before pos counts, and only if no section break lies between and
    exactly one member GovInfo lists for the granule has that parsed name. Otherwise (None, ...)."""
    text = granule["text"]
    marks = [m for m in SPEAKER.finditer(text, 0, pos)]
    if not marks:
        # A section continued from an earlier one ("AI Chips" under a leader's remarks) has no marker of
        # its own. Attribute only if GovInfo lists exactly one speaking member and no break comes first.
        speaking = {m["bioguide"]: m for m in granule.get("members") or [] if m.get("role") == "SPEAKING"}
        if BREAK.search(text, 0, pos) or re.search(r"(?m)^  The (?:PRESIDING|SPEAKER|ACTING)", text[:pos]):
            return None, False
        prev = (granule.get("previous_speaker") or {}).get("bioguide")
        if len(speaking) != 1 and prev in speaking and not MEMBER_NAME.search(text, 0, pos):
            # several listed, but the text before the first marker goes on from the section before, whose speaker
            # is listed here too (link_continuations): that member, for that text only
            return speaking[prev], _indented(text, pos)
        if len(speaking) != 1:
            return None, False
        found = list(speaking.values())
        # nor when the section names another member as its source: "Executive Reports of Committees" (Nov 18, 2026)
        # lists Sen. Cruz as its only speaker but holds reports "By Mr. RISCH", "By Mr. CASSIDY" and others
        own = (found[0].get("parsed") or "").split(". ", 1)[-1]
        if any(n != own for n in MEMBER_NAME.findall(text)):
            return None, False
    else:
        mk = marks[-1]
        if BREAK.search(text, mk.end(), pos):
            return None, False
        parsed = f"{mk.group(1)}. {mk.group(2)}" + (f" of {mk.group(3)}" if mk.group(3) else "")
        found = [m for m in granule.get("members") or [] if (m.get("parsed") or "") == parsed]
        if len({m["bioguide"] for m in found}) != 1:
            return None, False
    return found[0], _indented(text, pos)


def _indented(text: str, pos: int) -> bool:
    """The line holding pos is indented as material printed in the Record (letters, articles, bill text)."""
    line_start = text.rfind("\n", 0, pos) + 1
    line_end = text.find("\n", pos)
    line = text[line_start:line_end if line_end >= 0 else len(text)]
    return len(line) - len(line.lstrip(" ")) >= 5


def speakers_between(granule: dict, lo: int, hi: int) -> set:
    """Every member whose remarks overlap text[lo:hi], as bioguide ids; None stands for text whose speaker isn't
    known (after a section break, or a marker naming no unique member). Text before the section's first speaker
    marker (GPO's header and the heading) is nobody's remarks and counts for no one, unless speaker_at gives the
    section's sole speaking member for it."""
    text = granule["text"]
    lo, hi = max(0, lo), min(len(text), hi)
    first = SPEAKER.search(text)
    out = set()
    # from the start of lo's line: a span that begins inside a marker ("Mr. DURBIN. Madam President") still sees it
    starts = [lo] + [m.end() for m in SPEAKER.finditer(text, text.rfind("\n", 0, lo) + 1, hi)]
    for p in starts:
        m, _ = speaker_at(granule, p)
        if m is None and first is not None and p < first.start():
            continue                                    # the header and heading before anyone speaks
        out.add(m["bioguide"] if m else None)
    return out


STATE_CODES = {"Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA", "Colorado": "CO",
               "Connecticut": "CT", "Delaware": "DE", "Florida": "FL", "Georgia": "GA", "Hawaii": "HI", "Idaho": "ID",
               "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS", "Kentucky": "KY", "Louisiana": "LA",
               "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA", "Michigan": "MI", "Minnesota": "MN",
               "Mississippi": "MS", "Missouri": "MO", "Montana": "MT", "Nebraska": "NE", "Nevada": "NV",
               "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM", "New York": "NY", "North Carolina": "NC",
               "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK", "Oregon": "OR", "Pennsylvania": "PA",
               "Rhode Island": "RI", "South Carolina": "SC", "South Dakota": "SD", "Tennessee": "TN", "Texas": "TX",
               "Utah": "UT", "Vermont": "VT", "Virginia": "VA", "Washington": "WA", "West Virginia": "WV",
               "Wisconsin": "WI", "Wyoming": "WY", "District of Columbia": "DC", "Puerto Rico": "PR", "Guam": "GU",
               "American Samoa": "AS", "Virgin Islands": "VI", "Northern Mariana Islands": "MP"}
_current_members: list[dict] | None = None


def current_members() -> list[dict]:
    """Every current member on Congress.gov: {surname, name, party, state, chamber ('H'/'S'), bioguide}."""
    global _current_members
    if _current_members is None:
        out, offset = [], 0
        while True:
            d = http.get(f"{API}/member", {"currentMember": "true", "limit": 250, "offset": offset, "format": "json"},
                         key="congress", cache=True)
            ms = d.get("members") or []
            for m in ms:
                terms = (m.get("terms") or {}).get("item") or []
                ch = str((terms[-1] if terms else {}).get("chamber") or "")
                surname, _, first = str(m.get("name") or "").partition(",")
                party = str(m.get("partyName") or "")
                out.append({"surname": surname.strip(), "name": f"{first.strip()} {surname.strip()}".strip(),
                            "party": {"Democratic": "D", "Republican": "R", "Independent": "I"}.get(party, party[:1]),
                            "state": STATE_CODES.get(m.get("state"), m.get("state")),
                            "chamber": "S" if ch == "Senate" else "H", "bioguide": m.get("bioguideId")})
            if len(ms) < 250:
                break
            offset += 250
        _current_members = out
    return _current_members


def fill_member(m: dict, members: list[dict] | None = None) -> dict:
    """GovInfo sometimes lists a speaking member with only the parsed name ("Mrs. McCLAIN DELANEY", no bioguide,
    party or state). Fill those from Congress.gov's current members: the one member of that chamber with that
    surname (and that state, for "Mr. SMITH of Texas"). Unchanged if it isn't exactly one."""
    if m.get("name") and m.get("party") and m.get("state"):
        return m
    p = re.match(r"(?:Mr|Ms|Mrs|Miss)\. (.+?)(?: of ([A-Z][a-zA-Z ]+))?$", m.get("parsed") or "")
    if not p:
        return m
    surname, state = p.group(1).upper(), STATE_CODES.get(p.group(2) or "", None)
    hits = [x for x in (members if members is not None else current_members())
            if x["surname"].upper() == surname and x["chamber"] == (m.get("chamber") or x["chamber"])
            and (state is None or x["state"] == state)]
    if len(hits) != 1:
        return m
    return {**m, **{k: hits[0][k] for k in ("name", "party", "state", "bioguide")}}


def record_member_label(m: dict) -> str:
    title = "Sen." if m.get("chamber") == "S" else "Rep."
    return f"{title} {m.get('name')} ({m.get('party')}-{m.get('state')})"
