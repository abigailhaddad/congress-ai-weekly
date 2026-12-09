"""Recess weeks and the full-list line (Abigail, Dec 2, 2026: the Thanksgiving-week emails, Nov 23-29, were "super
thin" and said nothing about why, and the email no longer linked the full list holding the items it leaves out).

- week.day_session reads each Record day's Daily Digest: Senate pro forma, House brief with no votes, committees;
- week.recess: every Record day a pro forma Senate and a brief House session with no committee meeting;
- render.recess_note opens a recess week's email with those facts; render.back_section adds the days since the week
  ended once a chamber met; render.full_list_note says how many items only the full list has, and links it.
Fixtures: the real Daily Digest sections of Nov 19, 20, 24, 27 and 30, 2026 (tests/fixtures/daily_digest_2026-11.json).
"""
import datetime as dt
import json
from pathlib import Path

from congress_ai import render, week

DIGEST = json.loads((Path(__file__).parent / "fixtures" / "daily_digest_2026-11.json").read_text())
START = dt.date(2026, 11, 23)


def sess(day):
    return week.day_session(day, DIGEST[day])


def test_thanksgiving_days_are_pro_forma_brief_and_no_committees():
    for day in ("2026-11-24", "2026-11-27"):
        got = sess(day)
        assert {k: got[k] for k in ("digest", "senate", "house", "committees")} == {
            "digest": True, "senate": "pro forma", "house": "brief", "committees": False}


def test_in_session_days_are_not():
    # Nov 19: the Senate's section shares a granule with the Highlights ("Daily Digest/Highlights + Senate")
    short = lambda d: {k: sess(d)[k] for k in ("digest", "senate", "house", "committees")}
    assert short("2026-11-19") == {"digest": True, "senate": "met", "house": "met", "committees": True}
    assert short("2026-11-30") == {"digest": True, "senate": "met", "house": "met", "committees": True}
    # Nov 20: the House met 2 minutes with no votes, but committees met and the Senate was in session
    assert short("2026-11-20") == {"digest": True, "senate": "met", "house": "brief", "committees": True}


def test_a_day_without_a_digest_is_flagged():
    assert week.day_session("2026-11-24", [])["digest"] is False


def wk(days, meetings_in_week=0, errors=()):
    return {"bills": [], "meetings": [], "record": [], "upcoming": [], "explored": [], "as_of": None,
            "session": [sess(d) for d in days], "errors": list(errors),
            "counts": {"meetings_in_week": meetings_in_week}}


def test_recess_week():
    assert week.recess(wk(["2026-11-24", "2026-11-27"]))
    assert week.recess(wk([]))                                     # no Record at all
    assert not week.recess(wk(["2026-11-24", "2026-11-27", "2026-11-30"]))
    assert not week.recess(wk(["2026-11-20"]))                     # brief House day in a working week
    assert not week.recess(wk(["2026-11-24"], meetings_in_week=1))  # Congress.gov lists a meeting
    assert not week.recess(wk(["2026-11-24"], errors=["record 2026-11-27: timeout"]))
    assert not week.recess({"bills": []})                          # Digest never read


def test_recess_note_words_and_place():
    w = wk(["2026-11-24", "2026-11-27"])
    note = render.recess_note(w)
    assert note == ("The Senate met only in pro forma sessions (Nov 24 and 27). "
                    "The House met only briefly, with no votes (Nov 24 and 27). No committee met.")
    assert render.recess_note(wk(["2026-11-30"])) is None
    w["bills"] = [bill(11157, "main subject")]
    body = render.body(START, w)
    assert body.startswith(note + "\n\n## ")
    assert render.full_list(START, w).count(note) == 1


def test_day_list():
    assert render.day_list(["2026-11-24"]) == "Nov 24"
    assert render.day_list(["2026-11-24", "2026-11-27"]) == "Nov 24 and 27"
    assert render.day_list(["2026-11-27", "2026-11-30", "2026-12-01"]) == "Nov 27, 30 and Dec 1"


def bill(n, centrality, section="new", date="2026-11-24"):
    return {"id": f"119-hr-{n}", "kind": "bill", "label": f"H.R. {n}", "title": f"Bill {n}", "section": section,
            "introduced": date, "sponsor": "Rep. A (R-FL)", "week_actions": [], "cbo_estimates": [],
            "url": f"https://www.congress.gov/bill/119th-congress/house-bill/{n}",
            "verdict": {"status": "kept", "topics": ["Deepfakes"], "quote": None, "quote_from": "claude",
                        "centrality": centrality, "summary": f"Does thing {n}.", "why": None}}


def test_full_list_note_counts_what_only_the_list_has():
    w = wk(["2026-11-30"])
    w["bills"] = [bill(1, "main subject"), bill(2, "substantial part"), bill(3, "passing mention"),
                  bill(4, "passing mention")]
    body = render.body(START, w)
    url = "https://github.com/abigailhaddad/congress-ai-weekly/blob/main/lists/congress-ai/2026-11-23.md"
    assert f"2 more items from the week are in the [full list]({url})." in body
    # independently: the full list's bullets minus the bills the email links
    listed = {l.split("](")[1].split(")")[0] for l in render.full_list(START, w).split("\n") if l.startswith("- [")}
    assert len({u for u in listed if u not in body}) == 2
    w["bills"] = w["bills"][:2]
    assert "full list" not in render.body(START, w)


def test_back_section_only_once_a_chamber_met():
    w = wk(["2026-11-24", "2026-11-27"])
    w["bills"] = [bill(11157, "main subject")]
    back = {"start": dt.date(2026, 11, 30), "end": dt.date(2026, 12, 1),
            "bills": [bill(11200, "main subject", date="2026-12-01"), bill(11201, "passing mention", date="2026-12-01")],
            "meetings": [], "record": [],
            "session": [sess("2026-11-30"), {"date": "2026-12-01", "digest": True, "senate": "met", "house": "met",
                                            "committees": True}]}
    w["back"] = back
    body = render.body(START, w)
    head = "## Since Congress returned (Nov 30 and Dec 1)"
    assert head in body and "H.R. 11200" in body.split(head)[1] and "H.R. 11201" not in body
    assert "1 more item from the week is in the [full list]" not in body   # the back read's passing mention isn't listed
    back["session"] = [sess("2026-11-24")]                              # still out: no section
    assert "Since Congress returned" not in render.body(START, w)


def test_unreviewed_back_items_hold_the_send():
    w = wk(["2026-11-24"])
    b = bill(11200, "main subject")
    b["verdict"] = {"status": "unreviewed", "topics": [], "quote": None, "quote_from": None, "centrality": None}
    w["back"] = {"bills": [b], "meetings": [], "record": [], "session": []}
    assert render.unreviewed(w) == 1


# ---- every week: floor votes between the week's end and the send (run.back_days; H.R. 2347 cleared the House on Mon
# Dec 1, 2026, after the Nov 23-29 week and before the Wednesday send; Coming up had dropped the vote as taken)
HR2347_DEC1 = [
    {"date": "2026-12-01", "text": "Mr. Westerman moved that the House agree to the Senate amendment."},
    {"date": "2026-12-01", "text": "On motion that the House agree to the Senate amendment Agreed to by the Yeas and Nays: "
                                   "249 - 176 (Roll no. 332)."},
]


def test_floor_vote():
    assert week.floor_vote(HR2347_DEC1[1]) and not week.floor_vote(HR2347_DEC1[0])
    assert week.floor_vote({"text": "Passed Senate with an amendment by Yea-Nay Vote. 62 - 33. Record Vote Number: 270."})
    assert week.floor_vote({"text": "Cloture on the measure invoked in Senate by Yea-Nay Vote. 65 - 31."})
    assert not week.floor_vote({"text": "Referred to the House Committee on Natural Resources."})
    assert not week.floor_vote({"text": "Reported by the Committee on Financial Services. H. Rept. 119-889."})


def test_back_days_every_week_keeps_only_floor_votes(monkeypatch):
    from congress_ai import run
    voted = {**bill(2347, "main subject", section="moved"), "week_actions": HR2347_DEC1}
    referred = {**bill(11300, "main subject", section="new", date="2026-11-30"),
                "week_actions": [{"date": "2026-11-30", "text": "Referred to the House Committee on Natural Resources."}]}
    seen = {}

    def fake_collect(start, as_of, state, end=None, parts=None):
        seen.update(start=start, end=end, parts=parts)
        return {"bills": [voted, referred], "meetings": [], "record": [], "session": [], "errors": []}
    monkeypatch.setattr(run.week, "collect", fake_collect)
    w = wk(["2026-11-19", "2026-11-20"])                                  # an ordinary week: not a recess
    w.update(end=dt.date(2026, 11, 22), versions=[])
    as_of = dt.datetime(2026, 11, 25, 7, 0, tzinfo=week.EASTERN)
    back = run.back_days(w, as_of, {})
    assert seen == {"start": dt.date(2026, 11, 23), "end": dt.date(2026, 11, 24), "parts": frozenset()}
    assert back["recess"] is False and [b["id"] for b in back["bills"]] == ["119-hr-2347"]
    w["back"] = back
    body = render.body(dt.date(2026, 11, 16), w)
    assert "## Floor votes since the week ended (Dec 1)" in body
    assert "House accepted the Senate's changes" in body.split("## Floor votes since")[1]
    # Wednesday run, so the window is Monday-Tuesday; a run on Monday has no such days
    assert run.back_days(w, dt.datetime(2026, 11, 23, 7, 0, tzinfo=week.EASTERN), {}) is None


def test_late_text_is_not_looked_for_before_the_first_week(monkeypatch):
    # Dec 2, 2026 previews: state began with the Nov 23 week, so text from Nov 10-20 looked "found late"
    asked = {}

    class Stopped(BaseException):      # collect() turns an Exception from the listing into a source error and goes on
        pass

    def fake_versions(lo, end, congress):
        asked["lo"] = lo
        raise Stopped()
    monkeypatch.setattr(week.sources, "published_versions", fake_versions)
    state = {"seen_versions": {"BILLS-119hr1ih": "2026-11-24"}, "first_week": "2026-11-23"}
    for start, lo in ((dt.date(2026, 11, 30), dt.date(2026, 11, 23)), (dt.date(2026, 12, 14), dt.date(2026, 11, 30))):
        try:
            week.collect(start, dt.datetime(2026, 12, 20, tzinfo=week.EASTERN), state)
        except Stopped:
            pass
        assert asked["lo"] == lo
    fresh = {}
    try:
        week.collect(dt.date(2026, 11, 23), dt.datetime(2026, 12, 2, tzinfo=week.EASTERN), fresh)
    except Stopped:
        pass
    assert asked["lo"] == dt.date(2026, 11, 23) and fresh["first_week"] == "2026-11-23"


def test_next_meeting_from_the_digest():
    assert sess("2026-11-24")["next"] == ["2026-11-27"]
    assert sess("2026-11-27")["next"] == ["2026-11-30"]
    assert sess("2026-11-20")["next"] == ["2026-11-24"]
    assert sess("2026-11-30")["next"][0] == "2026-12-01"


def test_a_record_day_missing_from_the_listing_is_an_error(monkeypatch):
    # Dec 2, 2026, 14:18 UTC: GovInfo listed only CREC-2026-11-24 for Nov 23-29
    from tests_helpers_digest import record_only
    errors = record_only(monkeypatch, ["2026-11-24"])
    assert errors == ["record listing 2026-11-23..2026-11-29: the Daily Digest says Congress meets 2026-11-27, "
                      "but GovInfo lists no Record for that day"]
    assert record_only(monkeypatch, ["2026-11-24", "2026-11-27"]) == []


def test_a_record_not_yet_due_is_not_an_error(monkeypatch):
    # the Wednesday run's Monday-Tuesday read: Nov 30's Digest says Congress meets Dec 1, whose Record isn't out at 7:00
    from tests_helpers_digest import DIGEST
    s = monkeypatch.setattr
    s(week.sources, "published_versions", lambda lo, end, c: [])
    s(week.sources, "updated_bills", lambda c, a, b: [])
    s(week.sources, "house_floor_week", lambda monday, as_of_et, c: [])
    s(week.sources, "record_days", lambda a, b: [dt.date(2026, 11, 30)])
    s(week.sources, "record_day", lambda day: [{**g, "date": str(day), "members": [], "granule_class": "DIGEST", "cite": "",
                                                "url": ""} for g in DIGEST[str(day)]])
    wk = week.collect(dt.date(2026, 11, 30), dt.datetime(2026, 12, 2, 7, tzinfo=week.EASTERN),
                      {"seen_versions": {"x": "y"}, "first_week": "2026-11-23"}, end=dt.date(2026, 12, 1),
                      parts=frozenset({"record"}))
    assert wk["errors"] == []
