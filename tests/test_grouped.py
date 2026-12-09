"""grouped.py and run.apply_grouped, offline: Claude and Congress.gov are replaced by fakes. The saved Nov 23 post is
the input (minus its 'earlier version' note, which the pipeline's own body never has)."""
import datetime as dt
import re
from pathlib import Path

import pytest

from congress_ai import grouped, run, topics

POST = Path(__file__).resolve().parents[1] / "posts" / "congress-transparency" / "2026-11-23.md"
WEEK = "2026-11-23"


def body():
    text = POST.read_text().split("---", 2)[2]
    return "\n".join(l for l in text.split("\n") if not l.startswith("*An earlier version"))


def fake_call(system, user, max_tokens=4000):
    if "Topics:" in user:       # one topic for every item
        ids = re.findall(r"^(\d{2}-\d{2}-\d{2}) \|", user, re.M)
        return {"assignments": {i: "Open Government and Public Information" for i in ids}}
    return {"clauses": {}}      # no clause: the entry uses the bill's own summary


def fake_bill_api(label):
    return {"sponsor": "Rep. Test Member (R-XX)", "introduced": dt.date(2026, 11, 24), "type": "hr", "actions": [],
            "source": "https://api.congress.gov/v3/bill/119/hr/1"}


@pytest.fixture
def fakes(monkeypatch):
    monkeypatch.setattr(grouped, "call", fake_call)
    monkeypatch.setattr(grouped, "bill_api", fake_bill_api)


def test_regroup_places_every_item_once_and_keeps_every_link(fakes):
    md, rep = grouped.regroup(body(), WEEK)
    src_links = {u for _, u in grouped.LINK.findall(body())}
    assert all(u in md for u in src_links if "data-stories" not in u and "github.com" not in u)
    assert "## MEASURES ON THE FLOOR OR IN COMMITTEE" in md and "Written with Claude" in md
    assert rep["items"] == 16


def test_regroup_fails_loudly_when_congress_gov_data_is_missing(monkeypatch):
    monkeypatch.setattr(grouped, "call", fake_call)
    def boom(label):
        raise grouped.ApiError("bill/119/hr/1: HTTPError")
    monkeypatch.setattr(grouped, "bill_api", boom)
    with pytest.raises(grouped.GroupedError, match="Congress.gov data missing"):
        grouped.regroup(body(), WEEK)


def test_regroup_failure_of_claude_is_a_grouped_error(monkeypatch):
    monkeypatch.setattr(grouped, "bill_api", fake_bill_api)
    def down(*a, **k):
        raise RuntimeError("overloaded")
    monkeypatch.setattr(grouped, "call", down)
    with pytest.raises(grouped.GroupedError):
        grouped.regroup(body(), WEEK)


def test_apply_grouped_keeps_standard_body_on_failure_and_says_so(monkeypatch, tmp_path, capsys):
    def fail(b, w):
        raise grouped.GroupedError("check failed: x")
    monkeypatch.setattr(grouped, "regroup", fail)
    e = {"body": "standard", "subject": "S", "meta": {}}
    run.apply_grouped(e, topics.use("congress-transparency"), tmp_path / "2026-11-23", dt.date(2026, 11, 23))
    assert e["body"] == "standard" and e["meta"]["grouped_layout"]["used"] is False
    assert "::warning::" in capsys.readouterr().err


def test_apply_grouped_only_for_topics_that_ask_for_it(monkeypatch, tmp_path):
    monkeypatch.setattr(grouped, "regroup", lambda b, w: pytest.fail("called"))
    e = {"body": "standard", "subject": "S", "meta": {}}
    run.apply_grouped(e, topics.use("congress-ai"), tmp_path / "x", dt.date(2026, 11, 23))
    assert e["body"] == "standard" and "grouped_layout" not in e["meta"]
