"""week.collect reading only the Record (every other source empty), from the saved Daily Digest fixture."""
import datetime as dt
import json
from pathlib import Path

from congress_ai import week

DIGEST = json.loads((Path(__file__).parent / "fixtures" / "daily_digest_2026-11.json").read_text())


def record_only(monkeypatch, listed):
    s = monkeypatch.setattr
    s(week.sources, "published_versions", lambda lo, end, c: [])
    s(week.sources, "updated_bills", lambda c, a, b: [])
    s(week.sources, "house_floor_week", lambda monday, as_of_et, c: [])
    s(week.sources, "record_days", lambda a, b: [dt.date.fromisoformat(d) for d in listed])
    s(week.sources, "record_day", lambda day: [{**g, "date": str(day), "members": [], "granule_class": "DIGEST", "cite": "",
                                                "url": ""} for g in DIGEST[str(day)]])
    wk = week.collect(dt.date(2026, 11, 23), dt.datetime(2026, 12, 2, 7, tzinfo=week.EASTERN),
                      {"seen_versions": {"x": "y"}, "first_week": "2026-11-23"}, parts=frozenset({"record"}))
    return wk["errors"]
