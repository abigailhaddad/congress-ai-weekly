"""House floor items in Coming up: a vote on the Senate's changes to a House bill keeps that fact."""
import datetime as dt

from congress_ai import week


def test_a_senate_amendment_entry_is_marked_on_its_item(monkeypatch):
    # week of Nov 30, 2026: "Senate amendment to H.R. 2347" (congress-common reads it; it used to be skipped)
    s = monkeypatch.setattr
    s(week.upcoming, "floor_entries", lambda as_of, c, errors: [
        {"key": "119-hr-2347", "floor_text": "Bipartisan American Affordability and Jobs Act of 2026", "week": "2026-11-30",
         "category": "rule", "senate_changes": True},
        {"key": "119-s-3296", "floor_text": "Workers Act", "week": "2026-11-30", "category": "suspension",
         "senate_changes": False}])
    s(week.sources, "latest_text_package", lambda key: None)
    s(week.screen, "screen_item", lambda x: dict(x))
    s(week.sources, "bill_detail", lambda key: {"title": "T", "sponsors": []})
    out = week.collect_upcoming([], dt.datetime(2026, 11, 29, 12, tzinfo=dt.timezone.utc), 119, {}, False, [], {})
    assert {x["bill_key"]: x["senate_changes"] for x in out} == {"119-hr-2347": True, "119-s-3296": False}
