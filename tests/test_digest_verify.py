"""Regression checks for experiments/digest/digest.py: why lines must match the bill's origin chamber and must not
call an already-adopted House rule pending."""
import sys

sys.path[:0] = ["experiments/digest", "experiments/stories", "src"]
import digest as D  # noqa: E402


def item(i, summary, actions=()):
    return {"id": i, "kind": "bill", "title": "T", "verdict": {"summary": summary, "status": "kept"},
            "sponsor": "x", "introduced": "2026-01-01", "week_actions": list(actions)}


def entry(body, why):
    return {"headline": "House passed it", "body": body, "why": why, "glance": "House passed it"}


def test_second_chamber_not_for_senate_bill():
    by = {"119-s-1": item("119-s-1", "House passed the bill")}
    e = entry("The House passed the bill [[119-s-1]].", "The Senate must pass it in identical form before it goes to the President [[ctx:second_chamber]].")
    assert any("second_chamber" in p for p in D.verify(e, by))


def test_second_chamber_ok_for_hr():
    by = {"119-hr-1": item("119-hr-1", "House passed the bill")}
    e = entry("The House passed the bill [[119-hr-1]].", "The Senate must pass it in identical form before it goes to the President [[ctx:second_chamber]].")
    assert not [p for p in D.verify(e, by) if "second_chamber" in p]


def test_adopted_rule_is_not_pending():
    by = {"119-hr-2": item("119-hr-2", "Rule reported H. Res. 5")}
    D.ALL["119-hres-5"] = [item("119-hres-5", "r", [{"date": "2026-12-02", "text": "On agreeing to the resolution Agreed to by recorded vote: 2 - 1"}])]
    e = entry("The committee reported H. Res. 5 [[119-hr-2]].", "The House must adopt H. Res. 5 before it debates the bill [[ctx:house_rule]].")
    assert any("already adopted" in p for p in D.verify(e, by))
