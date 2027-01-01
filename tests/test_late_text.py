"""Bills whose text GovInfo posts after the week's email: what complete_bill keeps for them."""
import datetime as dt

from congress_ai import week

START, END = dt.date(2026, 12, 21), dt.date(2026, 12, 27)


def done(monkeypatch, introduced, issued, actions):
    monkeypatch.setattr(week.sources, "bill_detail", lambda k: {"title": "T", "introducedDate": introduced, "sponsors": []})
    monkeypatch.setattr(week.sources, "bill_actions", lambda k: [{"actionDate": d, "text": t} for d, t in actions])
    item = {"id": "119-hr-7934", "title": "T", "text_issued": issued}
    assert week.complete_bill(item, START, END, {"reported": {}}, False, [], {})
    return item


def test_an_older_bill_found_late_keeps_its_earlier_steps(monkeypatch):
    x = done(monkeypatch, "2026-03-16", "2026-12-16", [("2026-03-16", "Introduced in House"), ("2026-12-18", "Presented to President.")])
    assert x["section"] == "late" and [a["date"] for a in x["week_actions"]] == ["2026-12-18"]


def test_a_bill_whose_first_text_came_late_has_no_steps_to_show(monkeypatch):
    x = done(monkeypatch, "2026-12-16", "2026-12-16", [("2026-12-16", "Introduced in House"), ("2026-12-16", "Referred to the House Committee on X.")])
    assert x["section"] == "late" and x["week_actions"] == [] and week.text_is_as_introduced(x)


def test_the_window_covers_the_slowest_text():
    assert week.LATE_DAYS >= 28      # Dec 2026: text posted up to 21 days after introduction, read at the next Wednesday run


def test_last_weeks_step_is_not_this_weeks_lead():
    """H.R. 7934, sent to the President the week before, must not lead the subject or At a glance."""
    from congress_ai import render
    step = [{"date": "2026-12-18", "text": "Presented to President."}]
    assert render.bill_rank({"section": "late", "week_actions": step}) < 50 < render.bill_rank({"section": "moved", "week_actions": step})
