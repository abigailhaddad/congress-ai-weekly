"""Fetching: bills and actions (api.congress.gov), bill text and the Congressional Record (GovInfo),
committee meetings (api.congress.gov). Everything returned here is a fact as the source gives it."""
from __future__ import annotations

import datetime as dt
import html
import io
import re
import xml.etree.ElementTree as ET
import zipfile

from . import http

API = "https://api.congress.gov/v3"
GOVINFO = "https://api.govinfo.gov"

TYPE_URL = {"hr": "house-bill", "s": "senate-bill", "hjres": "house-joint-resolution",
            "sjres": "senate-joint-resolution", "hconres": "house-concurrent-resolution",
            "sconres": "senate-concurrent-resolution", "hres": "house-resolution", "sres": "senate-resolution"}
TYPE_LABEL = {"hr": "H.R.", "s": "S.", "hjres": "H.J.Res.", "sjres": "S.J.Res.", "hconres": "H.Con.Res.",
              "sconres": "S.Con.Res.", "hres": "H.Res.", "sres": "S.Res."}
PKG = re.compile(r"^BILLS-(\d+)(hconres|hjres|hres|hr|sconres|sjres|sres|s)(\d+)([a-z]+)$")


def congress_for(d: dt.date) -> int:
    c = (d.year - 1789) // 2 + 1
    if d.year % 2 == 1 and d < dt.date(d.year, 1, 3):
        c -= 1
    return c


def bill_key(congress, btype, number) -> str:
    return f"{int(congress)}-{str(btype).lower()}-{int(number)}"


def bill_url(key: str) -> str:
    c, t, n = key.split("-")
    return f"https://www.congress.gov/bill/{c}th-congress/{TYPE_URL[t]}/{n}"


def bill_label(key: str) -> str:
    c, t, n = key.split("-")
    return f"{TYPE_LABEL[t]} {n}"


def strip_html(s: str) -> str:
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    return html.unescape(s)


def squash(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


# ---------------------------------------------------------------- bills (api.congress.gov)

def _paged(url: str, params: dict, field: str) -> list[dict]:
    out, offset = [], 0
    while True:
        d = http.get(url, {**params, "limit": 250, "offset": offset, "format": "json"}, key="congress")
        rows = d.get(field) or []
        out += rows
        if not rows or not (d.get("pagination") or {}).get("next"):
            return out
        offset += len(rows)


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


def latest_text_package(key: str) -> str | None:
    """GovInfo package id of the newest text version Congress.gov lists, if any."""
    c, t, n = key.split("-")
    d = http.get(f"{API}/bill/{c}/{t}/{n}/text", {"format": "json"}, key="congress", cache=True)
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


def published_versions(start: dt.date, end: dt.date, congress: int) -> list[dict]:
    """Bill text versions GovInfo lists as issued between start and end (inclusive)."""
    out, mark = [], "*"
    while mark:
        d = http.get(f"{GOVINFO}/published/{start}/{end}",
                     {"collection": "BILLS", "congress": congress, "pageSize": 1000, "offsetMark": mark}, key="govinfo")
        for p in d.get("packages") or []:
            m = PKG.match(p.get("packageId") or "")
            if m:
                out.append({"package_id": p["packageId"], "date_issued": p.get("dateIssued"),
                            "title": p.get("title"), "key": bill_key(m.group(1), m.group(2), m.group(3)),
                            "version": m.group(4)})
        nxt = d.get("nextPage")
        mark = re.search(r"offsetMark=([^&]+)", nxt).group(1) if nxt else None
        if mark:
            from urllib.parse import unquote
            mark = unquote(mark)
    return out


def member_label(m: dict) -> str:
    """Congress.gov sponsor record as 'Rep. Kat Cammack (R-FL)'."""
    full = m.get("fullName") or ""
    title = "Sen." if full.startswith("Sen.") else "Del." if full.startswith("Del.") else \
        "Res. Comm." if full.startswith("Res") else "Rep."
    name = " ".join(x for x in (m.get("firstName"), m.get("lastName")) if x)
    return f"{title} {name} ({m.get('party')}-{m.get('state')})"


# ---------------------------------------------------------------- committee meetings (api.congress.gov)

def meetings(congress: int, since: dt.datetime, until: dt.datetime) -> list[dict]:
    f = "%Y-%m-%dT%H:%M:%SZ"
    rows = _paged(f"{API}/committee-meeting/{congress}",
                  {"fromDateTime": since.strftime(f), "toDateTime": until.strftime(f)}, "committeeMeetings")
    seen, out = set(), []
    for r in rows:
        k = (r.get("chamber"), r.get("eventId"))
        if k in seen:
            continue
        seen.add(k)
        d = http.get(f"{API}/committee-meeting/{congress}/{str(r['chamber']).lower()}/{r['eventId']}",
                     {"format": "json"}, key="congress", cache=True).get("committeeMeeting") or {}
        out.append(d)
    return out


def meeting_url(m: dict) -> str:
    return f"https://www.congress.gov/event/{m.get('congress')}th-congress/{str(m.get('chamber')).lower()}-event/{m.get('eventId')}"


# ---------------------------------------------------------------- Congressional Record (GovInfo)

def meeting_detail_fresh(m: dict) -> dict:
    """The meeting as Congress.gov has it right now (no cache): used to re-check status before a send."""
    return http.get(f"{API}/committee-meeting/{m.get('congress')}/{str(m.get('chamber')).lower()}/{m.get('eventId')}",
                    {"format": "json"}, key="congress").get("committeeMeeting") or {}


# ---------------------------------------------------------------- House floor schedule (docs.house.gov)

FLOOR_URL = "https://docs.house.gov/floor/Download.aspx?file=/billsthisweek/{d:%Y%m%d}/{d:%Y%m%d}.xml"
LEGIS = re.compile(r"^(H\.\s?R\.|S\.|H\.\s?Res\.|S\.\s?Res\.|H\.\s?J\.\s?Res\.|S\.\s?J\.\s?Res\.|H\.\s?Con\.\s?Res\.|S\.\s?Con\.\s?Res\.)\s*(\d+)")
LEGIS_TYPE = {"H.R.": "hr", "S.": "s", "H.Res.": "hres", "S.Res.": "sres", "H.J.Res.": "hjres", "S.J.Res.": "sjres",
              "H.Con.Res.": "hconres", "S.Con.Res.": "sconres"}


def house_floor_week(monday: dt.date, as_of_eastern: dt.datetime, congress: int) -> list[dict]:
    """Bills on the Majority Leader's weekly schedule for the week starting monday, as the schedule stood at
    as_of_eastern (naive Eastern time): items added by then and not removed by then. [] if not published."""
    try:
        raw = http.get(FLOOR_URL.format(d=monday))
    except http.NotFound:
        return []
    if not isinstance(raw, str) or "<floorschedule" not in raw:
        return []
    root = ET.fromstring(raw)
    out = []
    for cat in root.iter("category"):
        for it in cat.iter("floor-item"):
            add = it.get("add-date") or ""
            rem = it.get("remove-date") or ""
            if add and dt.datetime.fromisoformat(add[:19]) > as_of_eastern:
                continue
            if rem and dt.datetime.fromisoformat(rem[:19]) <= as_of_eastern:
                continue
            m = LEGIS.match((it.findtext("legis-num") or "").strip())
            if not m:
                continue
            t = LEGIS_TYPE.get(re.sub(r"\s+", "", m.group(1)))
            if not t:
                continue
            out.append({"key": bill_key(congress, t, m.group(2)), "floor_text": " ".join((it.findtext("floor-text") or "").split()),
                        "category": cat.get("type"), "week": str(monday)})
    return out


NS = {"m": "http://www.loc.gov/mods/v3"}


def record_days(start: dt.date, end: dt.date) -> list[dt.date]:
    """Dates between start and end that have a daily Congressional Record package on GovInfo."""
    d = http.get(f"{GOVINFO}/published/{start}/{end}", {"collection": "CREC", "pageSize": 100, "offsetMark": "*"},
                 key="govinfo")
    return sorted({dt.date.fromisoformat(p["dateIssued"]) for p in d.get("packages") or []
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
    return out


# Surnames are in capitals, but a short mixed-case prefix stays: McCLAIN DELANEY, DeLAURO, LaHOOD, DesJARLAIS
_SURNAME = r"(?:[A-Z][a-z]{0,2})?[A-Z][A-Z'\-]*"
SPEAKER = re.compile(rf"(?m)^  (Mr|Ms|Mrs|Miss)\. ({_SURNAME}(?: {_SURNAME})*)(?: of ([A-Z][a-zA-Z ]+?))?\. ")
BREAK = re.compile(r"(?m)^\s*_{5,}\s*$|^\s*SA \d+\. ")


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
        if len(speaking) != 1 or BREAK.search(text, 0, pos) or re.search(r"(?m)^  The (?:PRESIDING|SPEAKER|ACTING)", text[:pos]):
            return None, False
        found = list(speaking.values())
    else:
        mk = marks[-1]
        if BREAK.search(text, mk.end(), pos):
            return None, False
        parsed = f"{mk.group(1)}. {mk.group(2)}" + (f" of {mk.group(3)}" if mk.group(3) else "")
        found = [m for m in granule.get("members") or [] if (m.get("parsed") or "") == parsed]
        if len({m["bioguide"] for m in found}) != 1:
            return None, False
    line_start = text.rfind("\n", 0, pos) + 1
    line_end = text.find("\n", pos)
    line = text[line_start:line_end if line_end >= 0 else len(text)]
    indent = len(line) - len(line.lstrip(" "))
    return found[0], indent >= 5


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
