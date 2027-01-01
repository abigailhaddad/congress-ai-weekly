"""Every meeting of the committees in a topic's always_screen_committees (config/<slug>.yaml) reaches Claude whatever
its words; other topics, and other committees, still need the keyword screen. Meetings are matched on Congress.gov's
committee system code. The meetings below are Congress.gov records (committee-meeting API), redated into the test week
where noted: House Administration's Architect of the Capitol hearing (event 119339, June 3, 2026) and its committee
funding hearing (117888, Feb 12, 2025) match no screen word at all."""
import datetime as dt
from types import SimpleNamespace as NS

import pytest

from congress_ai import screen, topics, week

WEEK = dt.date(2026, 11, 16)
AS_OF = dt.datetime(2026, 11, 24, 21, tzinfo=dt.timezone.utc)

ADMIN = {"name": "Committee on House Administration", "systemCode": "hsha00"}


def meeting(event, title, date, committees, chamber="House", witnesses=(), status="Scheduled"):
    return {"eventId": event, "chamber": chamber, "congress": 119, "title": title, "type": "Hearing", "date": date,
            "meetingStatus": status, "committees": committees,
            "witnesses": [{"name": n, "position": p} for n, p in witnesses], "meetingDocuments": [{"name": "Notice"}],
            "relatedItems": None}


AOC = meeting("119339", 'Committee on House Administration Full Committee Hearing, "“Oversight of the Architect of the '
              'Capitol: Addressing Past Lessons, Present Projects, and Future Challenges”', "2026-11-18T14:15:00Z",
              [ADMIN], witnesses=[("Mr. Thomas Austin", "Architect of the Capitol")])
FUNDING = meeting("117888", 'Full Committee Hearing, "Part 2: Committee Funding for the 119th Congress"',
                  "2026-11-19T15:00:00Z", [ADMIN], witnesses=[("The Honorable James Comer", "Member of Congress")])
AG = meeting("900001", "Hearing on the farm economy", "2026-11-18T15:00:00Z",
             [{"name": "House Agriculture", "systemCode": "hsag00"}])
# a later meeting of Senate Rules, for Coming up; Congress.gov sometimes leaves a committee's name out
RULES_NEXT = meeting("900002", "Hearings to examine the operations of the Senate", "2026-11-26T15:00:00Z",
                     [{"name": None, "systemCode": "ssra00"}], chamber="Senate")


def test_the_list_is_the_committees_asked_for():
    t = topics.get("congress-transparency")
    assert t.ALWAYS_SCREEN_COMMITTEES == {
        "hsha00", "hsha27", "hsha06", "hsha08",        # House Administration and its subcommittees (Modernization ...)
        "ssra00",                                      # Senate Rules and Administration
        "hsap24", "ssap08",                            # House and Senate Appropriations, Legislative Branch subcommittees
        "hsso00", "slet00"}                            # House Ethics, Senate Select Ethics
    for slug in topics.MODULES:
        if slug != "congress-transparency":
            assert topics.get(slug).ALWAYS_SCREEN_COMMITTEES == frozenset()


def test_matched_on_the_committee_code_of_any_committee_listed():
    topics.use("congress-transparency")
    try:
        assert week.always_screened(AOC)
        assert week.always_screened({"committees": [{"name": None, "systemCode": "HSAP24"}]})   # a subcommittee, no name
        assert week.always_screened({"committees": [{"systemCode": "hsgo00"}, {"systemCode": "slet00"}]})   # joint
        assert not week.always_screened({"committees": [{"name": "House Appropriations", "systemCode": "hsap00"}]})
        assert not week.always_screened({"committees": [{"name": "Committee on House Administration"}]})   # no code
        assert not week.always_screened(AG) and not week.always_screened({})
        topics.use("congress-ai")
        assert not week.always_screened(AOC)
    finally:
        topics.use("congress-ai")


def test_a_meeting_that_matches_nothing_is_shown_to_claude_as_its_opening():
    topics.use("congress-transparency")
    try:
        src = "Hearing on the farm economy\nMr. A Witness"
        assert screen.screen_item({"id": "m", "kind": "meeting", "title": "t", "source": src}) is None
        x = screen.screen_item({"id": "m", "kind": "meeting", "title": "t", "source": src, "force": True,
                                "always_screened": True})
        assert x["groups"] == [] and [p["text"] for p in x["passages"]] == ["Hearing on the farm economy Mr. A Witness"]
        # a meeting forced in for a listed bill keeps the old behavior: no passages when nothing matches
        assert screen.screen_item({"id": "m", "kind": "meeting", "title": "t", "source": src, "force": True})["passages"] == []
    finally:
        topics.use("congress-ai")


def collect(monkeypatch, slug):
    s = monkeypatch.setattr
    s(week.sources, "published_versions", lambda lo, end, c: [])
    s(week.sources, "updated_bills", lambda c, a, b: [])
    s(week.sources, "meetings", lambda c, a, b: [AOC, FUNDING, AG, RULES_NEXT])
    s(week.upcoming, "floor_entries", lambda as_of, c, errors, votes=None: [])
    s(week.sources, "house_floor_week", lambda monday, as_of_et, c: [])
    s(week.sources, "record_days", lambda a, b: [])
    s(week.cbo, "collect", lambda bills: {"feed_items": 0, "added_from_feed": 0, "errors": []})
    s(week.crs, "collect", lambda start, end, as_of: ([], {"listed": 0, "in_week": 0, "errors": []}))
    topics.use(slug)
    try:
        return week.collect(WEEK, AS_OF, {"seen_versions": {"x": "2026-11-01"}})
    finally:
        topics.use("congress-ai")


def test_week_and_coming_up_pass_every_meeting_of_a_listed_committee(monkeypatch):
    wk = collect(monkeypatch, "congress-transparency")
    assert [m["id"] for m in wk["meetings"]] == ["meeting-house-119339", "meeting-house-117888"]
    assert all(m["always_screened"] and m["passages"] for m in wk["meetings"])
    assert "Architect of the Capitol" in wk["meetings"][0]["passages"][0]["text"]
    assert [m["id"] for m in wk["misses"]["meetings"]] == ["meeting-house-900001"]       # House Agriculture: the screen decides
    assert [m["id"] for m in wk["upcoming"]] == ["meeting-senate-900002"] and wk["upcoming"][0]["always_screened"]


def test_other_topics_still_screen_those_meetings(monkeypatch):
    wk = collect(monkeypatch, "congress-ai")
    assert wk["meetings"] == [] and wk["upcoming"] == []
    assert {m["id"] for m in wk["misses"]["meetings"]} == {"meeting-house-119339", "meeting-house-117888",
                                                           "meeting-house-900001"}


def test_a_govinfo_outage_on_the_bill_text_listing_is_a_source_error_not_a_crash(monkeypatch):
    """GovInfo timing out on the list of new bill text must not crash the run: it is recorded in the week's errors,
    and route_errors counts it as a source that could not be read (which holds the send), not as one unreadable item."""
    def down(lo, end, c):
        raise RuntimeError("GET https://api.govinfo.gov/published/... failed: ReadTimeout")
    monkeypatch.setattr(week.sources, "published_versions", down)
    s = monkeypatch.setattr
    s(week.sources, "updated_bills", lambda c, a, b: [])
    s(week.sources, "meetings", lambda c, a, b: [])
    s(week.upcoming, "floor_entries", lambda as_of, c, errors, votes=None: [])
    s(week.sources, "house_floor_week", lambda monday, as_of_et, c: [])
    s(week.sources, "record_days", lambda a, b: [])
    s(week.cbo, "collect", lambda bills: {"feed_items": 0, "added_from_feed": 0, "errors": []})
    s(week.crs, "collect", lambda start, end, as_of: ([], {"listed": 0, "in_week": 0, "errors": []}))
    wk = week.collect(WEEK, AS_OF, {"seen_versions": {"x": "2026-11-01"}})
    assert any(e.startswith("GovInfo bill text listing") and "ReadTimeout" in e for e in wk["errors"])
    llm = NS(items=lambda n: None, item_failed=lambda *a: pytest.fail("counted as one item"), source_down=lambda *a: down_calls.append(a))
    down_calls = []
    assert week.route_errors(wk["errors"], llm) == wk["errors"] and len(down_calls) == 1


def test_the_first_week_of_a_congress_still_reads_the_one_that_ended(monkeypatch):
    """Dec 28, 2026 - Jan 3, 2027 ends in the 120th Congress; nine bills of the 119th were signed Dec 30."""
    asked = {"bills": [], "text": [], "meetings": []}
    collect(monkeypatch, "congress-ai")                       # the other sources' fakes
    s = monkeypatch.setattr
    s(week.sources, "updated_bills", lambda c, a, b: asked["bills"].append(c) or [])
    s(week.sources, "published_versions", lambda lo, end, c: asked["text"].append(c) or [])
    s(week.sources, "meetings", lambda c, a, b: asked["meetings"].append(c) or [])
    floor = []
    s(week.sources, "house_floor_week", lambda monday, as_of_et, c: floor.append(c) or [])
    wk = week.collect(dt.date(2026, 12, 28), dt.datetime(2027, 1, 6, 12, tzinfo=dt.timezone.utc), {"seen_versions": {"x": "2026-12-01"}})
    assert all(v == [119, 120] for v in asked.values()) and floor == [119] and wk["congress"] == 120
