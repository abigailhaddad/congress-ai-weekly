"""GovInfo's /published/{start}/{end} leaves out packages issued on the end date (checked live 2026-12-01:
/published/2026-03-16/2026-03-22?collection=CREC lists 6 days and leaves out CREC-2026-03-22, a Sunday session;
/published/2026-03-16/2026-03-23 lists all 7). sources.published asks for one day more and keeps start..end itself,
and fails when GovInfo reports more packages than it handed over."""
import datetime as dt

import pytest

from congress_ai import sources

D = dt.date


def pkg(pid, day):
    return {"packageId": pid, "dateIssued": str(day), "title": pid}


def fake_govinfo(packages, page_size=2, short=0):
    """GovInfo's /published as it behaves: end date exclusive, offsetMark paging, count = all matching packages."""
    calls = []

    def get(url, params=None, **k):
        calls.append((url, dict(params or {})))
        a, b = (D.fromisoformat(x) for x in url.rsplit("/", 2)[-2:])
        rows = [p for p in packages if a <= D.fromisoformat(p["dateIssued"]) < b]
        i = 0 if params["offsetMark"] == "*" else int(params["offsetMark"])
        page = rows[i:i + page_size]
        more = i + page_size < len(rows) - short
        return {"count": len(rows), "packages": page[:max(0, len(rows) - short - i)],
                "nextPage": f"https://api.govinfo.gov/published/x?offsetMark={i + page_size}&pageSize=2" if more else None}
    get.calls = calls
    return get


WEEK = [pkg(f"CREC-2026-03-{d}", D(2026, 3, d)) for d in range(16, 23)] + [pkg("CREC-2026-03-23", D(2026, 3, 23))]


def test_record_days_include_the_last_day_of_the_week(monkeypatch):
    get = fake_govinfo(WEEK)
    monkeypatch.setattr(sources.http, "get", get)
    days = sources.record_days(D(2026, 3, 16), D(2026, 3, 22))
    assert days == [D(2026, 3, d) for d in range(16, 23)]            # Sunday Mar 22 in, Monday Mar 23 (next week) out
    assert all(u.endswith("/published/2026-03-16/2026-03-23") for u, _ in get.calls)
    assert len(get.calls) == 4                                       # every page followed (2 a page here)


def test_versions_issued_on_the_last_day_are_listed(monkeypatch):
    rows = [pkg("BILLS-119hr100ih", D(2026, 3, 20)), pkg("BILLS-119s7rs", D(2026, 3, 22)),
            pkg("BILLS-119hr9ih", D(2026, 3, 23))]
    monkeypatch.setattr(sources.http, "get", fake_govinfo(rows))
    got = sources.published_versions(D(2026, 3, 16), D(2026, 3, 22), 119)
    assert [v["package_id"] for v in got] == ["BILLS-119hr100ih", "BILLS-119s7rs"]


def test_fewer_packages_than_govinfo_reports_fails(monkeypatch):
    monkeypatch.setattr(sources.http, "get", fake_govinfo(WEEK, short=1))
    with pytest.raises(RuntimeError, match="received 7 packages, GovInfo reports 8"):
        sources.published("CREC", D(2026, 3, 16), D(2026, 3, 23))
