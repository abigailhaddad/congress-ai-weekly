"""The items the grouped layout works on, built from the week's own data (the same selection and wording rules the
standard email uses, render.py), not by reading the rendered email back.

items_from_week(start, wk) returns (items, intro, window): items in the standard email's order, each a dict with the
fields grouped.py's templates use (kind, label, url, title, sponsor, introduced, actions, summary, scheduled, ...),
the intro paragraphs (the recess note), and the window the edition covers.
"""
from __future__ import annotations

import datetime as dt

from . import render
from .topics import TEXT

_S = TEXT["sections"]
TOP = _S["top"]
COMING_UP = render.upcoming.HEADING
SINCE = TEXT["since_heading"].split("(", 1)[0].strip()          # "Floor votes since the week ended"
BACK = TEXT["recess"]["back_heading"].split("(", 1)[0].strip()    # "Since Congress returned"


def _date(v) -> dt.date | None:
    if isinstance(v, dt.date):
        return v
    return dt.date.fromisoformat(str(v)[:10]) if v else None


def _summary(x: dict, restated_by: str | None = None) -> str:
    """The checked description, or "" when the email would not show it: a renamed bill's stored text is of the earlier
    bill, and a description that only restates the line adds nothing (featured_block's rules)."""
    if x.get("renamed"):
        return ""
    s = (x.get("verdict") or {}).get("summary") or ""
    if restated_by is not None and not render.adds_to(s, restated_by):
        return ""
    return render.esc(s) if s else ""


def _bill(x: dict, section: str, start: dt.date, year: int) -> dict:
    new = render.just_introduced(x)
    shown = render.top_actions(x) if x.get("section") in ("moved", "late") and not new else []
    d = {"kind": "bill", "section": section, "label": x["label"], "url": x["url"],
         "title": render.esc(render.short_title(x) or "").strip(),
         "sponsor": render.esc(x["sponsor"]) if x.get("sponsor") and not x.get("renamed") else None,
         "introduced": _date(x.get("introduced")) if new else None,
         "actions": [(_date(a["date"]), render.esc(render.plain_action(a, x))) for a in shown],
         "summary": _summary(x), "cbo": [], "rank": render.bill_rank(x),
         "versions": [render.version_text(v, year) for v in x.get("versions") or ()]}   # render.merge_versions
    # the date the bullet leads with: its latest action this week, else when it was introduced, else when its text came out
    when = [d for d, _ in d["actions"]] or [_date(a.get("date")) for a in x.get("week_actions") or []]
    when += [_date(x.get("introduced"))] if new else []
    when += [_date(x.get("text_issued"))] if x.get("section") == "late" and not when else []
    d["date"] = max([w for w in when if w], default=None)
    if x.get("section") == "late" and not new and not shown:     # an older bill whose new text is all there is to report
        d["new_version"] = _date(x.get("text_issued"))
    e = None if x.get("renamed") else render.cbo_for(x, start, start + dt.timedelta(days=6))
    if e:
        d["cbo"] = [render.cbo_line(e, year, x.get("label") or "")]
    return d


def _meeting(x: dict, section: str, bl: dict, skip) -> dict:
    desc = render.meeting_desc(x, bl, skip)
    # "Canceled": the standard email says so, and a grouped line must too
    off = bool(x.get("status")) and x["status"].lower() in ("canceled", "cancelled", "postponed")
    return {"kind": "meeting", "section": section, "canceled": off, "status": x.get("status") or "",
            "committee": render.committees_shown(x["committees"]) if x.get("committees") else (x.get("chamber") or ""),
            "date": _date(x["date"]), "desc": render.esc(desc), "link": (render.meeting_link_text(x), x["url"]),
            "summary": _summary(x, desc), "scheduled": False}


def _record(x: dict, section: str, year: int, bill_titles) -> dict:
    s = x.get("speaker")
    who = (render.esc(s["label"]) + (render.LINES["printed_in_record"] if s.get("inserted") else "")) if s else \
        (render.esc(render.LINES["several_speakers"]) if x.get("speakers_mixed") else None)
    title = ""
    line = render.record_line(x, year, bill_titles)      # the title shows only when the standard email shows it
    t = render.record_title(x.get("title") or "", bill_titles)
    if render.esc(render.truncate(t)) in line:
        title = render.esc(render.truncate(t))
    where = render.CHAMBER.get(x.get("chamber"), x.get("chamber") or "")
    place = render.LINES["extensions"] if x.get("chamber") == "EXTENSIONS" else render.LINES["floor"].format(chamber=render.esc(where))
    return {"kind": "record", "section": section, "speaker": who, "chamber": where, "place": place, "date": _date(x["date"]), "title": title,
            "link": (render.LINES["record_link"], x["url"]), "summary": _summary(x)}


def _coming_up(x: dict, skip) -> dict:
    s = (x.get("verdict") or {}).get("summary") or ""
    if x["kind"] == "meeting":
        d = _date(x["date"])
        desc = render.meeting_desc(x, None, skip)
        com, _ = render.committee_short(x["committees"][0] if x.get("committees") else (x.get("chamber") or ""))
        return {"kind": "meeting", "section": COMING_UP, "committee": render.esc(com), "date": d,
                "when": f"{d:%a} {d:%b} {d.day}", "desc": render.esc(desc),
                "link": (render.meeting_link_text(x), x["url"]),
                "summary": render.esc(s) if s and render.adds_to(s, desc) else "", "scheduled": True}
    w = _date(x["floor_week"])
    st = render.short_title(x)
    return {"kind": "bill", "section": COMING_UP, "label": x["label"], "url": x["url"], "title": render.esc(st or "").strip(),
            "sponsor": None, "introduced": None, "actions": [], "cbo": [], "date": w,
            "summary": render.esc(s) if s and (not st or render.adds_to(s, st)) else "",
            "scheduled": f"{render.upcoming.T['house_floor']}, " + (lambda t: t[:1].lower() + t[1:])(render.upcoming.T["floor_week"].format(date=f"{w:%b} {w.day}"))}


def _doc(x: dict, section: str) -> dict:
    s = (x.get("verdict") or {}).get("summary") or ""
    title = render.doc_title(x)
    summary = render.esc(s) if s and render.adds_to(s, title) else ""
    d = {"kind": x["kind"], "section": section, "url": x["url"], "title": render.esc(title), "date": _date(x["date"]),
         "summary": summary}
    d["label"] = x.get("label") or {"house": render.LINES["ethics_house"], "senate": render.LINES["ethics_senate"]}[x["chamber"]]
    return d


def _crs(x: dict, section: str, year: int) -> dict:
    s = (x.get("verdict") or {}).get("summary") or ""
    return {"kind": "crs", "section": section, "label": x["label"], "url": x["url"],
            "title": render.esc(render.truncate(x.get("title") or "")),
            "verb": "updated" if x.get("updated") or (x.get("version") or 1) > 1 else "published",
            "date": _date(x.get("date")), "summary": render.esc(s) if s and render.adds_to(s, x.get("title") or "") else ""}


def _any(x: dict, section: str, start, year, bl, skip, bill_titles) -> dict:
    if x["kind"] == "bill":
        return _bill(x, section, start, year)
    if x["kind"] == "meeting":
        return _meeting(x, section, bl, skip.get(x["id"], frozenset()))
    if x["kind"] == "record":
        return _record(x, section, year, bill_titles)
    if x["kind"] == "crs":
        return _crs(x, section, year)
    return _doc(x, section)


def items_from_week(start: dt.date, wk: dict) -> tuple[list[dict], list[str], dict]:
    year = (start + dt.timedelta(days=6)).year
    plan = render.email_plan(wk)
    bl, skip, top = plan["bl"], plan["skip"], plan["top"]
    bill_titles = list(bl.values())
    out: list[tuple[dict, dict]] = []                    # (source item, grouped item)

    def add(x, section, **kw):
        out.append((x, kw.get("built") or _any(x, section, start, year, bl, skip, bill_titles)))

    if top is not None:
        add(top, TOP)
    for head, xs in plan["sections"]:
        for x in xs:
            add(x, head)
    for x in plan["crs"]:
        add(x, _S["crs"])
    for kind in render.DOC_KINDS:
        for x in render.docs_shown(wk, kind):
            add(x, _S[kind])
    back = render.back_shown(wk)
    back_end = None
    # A recess week keeps its "Since Congress returned" section. Any other week has no "Floor votes since the
    # week ended" section in the grouped email: it is organized by theme, not by when something happened.
    if back and wk["back"].get("recess", True):
        b = wk["back"]
        bl_back = render._bills_by_label({"bills": b.get("bills", [])})
        for x in back:
            out.append((x, _any(x, BACK, b["start"], year, bl_back, {}, list(bl_back.values()))))
        back_end = _date(b["end"])
    for x in plan["coming_up"]:
        out.append((x, _coming_up(x, skip.get(x["id"], frozenset()))))
    items = []
    for n, (x, d) in enumerate(out, 1):
        items.append({"id": f"i{n:02d}", "source_id": x["id"], "facts": [],
                      "labels": list((x.get("verdict") or {}).get("topics") or []), **d})
    rn = render.recess_note(wk)
    end = start + dt.timedelta(days=6)
    if back_end:
        end = max(end, back_end)
    gl = render.glance(start, wk, plan, with_top=True)        # the same block the standard email has (render.glance)
    return items, ([rn] if rn else []) + (["\n".join(gl).rstrip()] if gl else []), {"start": start, "end": end}
