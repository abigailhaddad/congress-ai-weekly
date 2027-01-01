"""Regression checks, 2026-12-18: a sponsor's nickname was dropped (Eric A. "Rick" Crawford printed as "Eric Crawford"),
and the post-week votes block lost the veto and showed the override as plain passage (H.R. 185, Dec 16-17, 2026)."""
from congress_ai import render, sources, week

CRAWFORD = {"firstName": "Eric", "middleName": 'A. "Rick"', "lastName": "Crawford", "party": "R", "state": "AR",
            "fullName": 'Rep. Crawford, Eric A. "Rick" [R-AR-1]'}


def test_sponsor_nickname_kept():
    assert sources.member_label(CRAWFORD) == "Rep. Rick Crawford (R-AR)"


def test_sponsor_without_nickname_unchanged():
    m = {"fullName": "Rep. Cammack, Kat [R-FL-3]", "firstName": "Kat", "lastName": "Cammack", "party": "R", "state": "FL"}
    assert sources.member_label(m) == "Rep. Kat Cammack (R-FL)"


def test_grouped_bill_api_uses_the_same_label(monkeypatch):
    from congress_ai import grouped

    def fake(path, *a, **k):
        if path.endswith("/actions"):
            return {"actions": []}
        return {"bill": {"sponsors": [CRAWFORD], "introducedDate": "2026-12-01"}}
    monkeypatch.setattr(grouped, "api", fake)
    monkeypatch.setitem(grouped._edition, "congress", 119)
    assert grouped.bill_api("H.R. 11245")["sponsor"] == "Rep. Rick Crawford (R-AR)"


def A(t):
    return {"date": "2026-12-17", "text": t}


def test_veto_is_a_floor_step_and_ranks_first():
    assert week.floor_vote(A("Vetoed by President."))
    assert render.action_rank("Vetoed by President.") > render.action_rank("Signed by President.")
    assert render.plain_action(A("Vetoed by President.")) == "Vetoed by the President"


def test_override_not_worded_as_plain_passage():
    s = render.plain_action(A("Passed Senate over veto by Yea-Nay Vote. 98 - 1. Record Vote Number: 316."))
    assert s == "Passed the Senate over the President's veto, 98–1"
    h = render.plain_action(A("Passed House over veto Two-thirds of the Members present having voted in the affirmative "
                              "the bill is passed, the objections of the President to the contrary notwithstanding."))
    assert h == "Passed the House over the President's veto"


def test_veto_bookkeeping_is_not_shown():
    for t in ["Veto message received in Senate. Ordered held at the desk.", "Veto Message considered in Senate.",
              "The Chair laid before the House the veto message from the President.",
              "Two-thirds of the Members present having voted in the affirmative the bill is passed, the objections of "
              "the President to the contrary notwithstanding."]:
        assert render.plain_action(A(t)) is None, t


def test_top_actions_carry_veto_and_both_overrides():
    b = {"week_actions": [{"date": "2026-12-16", "text": "Vetoed by President."},
                          {"date": "2026-12-17", "text": "Passed House over veto Two-thirds of the Members present."},
                          {"date": "2026-12-17", "text": "Passed Senate over veto by Yea-Nay Vote. 98 - 1. Record Vote Number: 316."}]}
    got = [render.plain_action(a, b) for a in render.top_actions(b, 3)]
    assert got == ["Vetoed by the President", "Passed the House over the President's veto",
                   "Passed the Senate over the President's veto, 98–1"]


def test_meeting_prompt_survives_a_committee_with_no_name():
    """2026-12-18: the 11-30 week crashed item_prompt on a meeting whose committee list held None."""
    from congress_ai import classify
    x = {"id": "m1", "kind": "meeting", "title": "Hearing", "committees": [None, "House Oversight"], "passages": []}
    assert "Committee: House Oversight" in classify.item_prompt(x)


def test_a_member_known_by_a_middle_name_keeps_it():
    """H.R. 11467's sponsor went out as "Rep. J. Hill" and, lines later, "Rep. J. French Hill" (Dec 23, 2026)."""
    from congress_ai import sources
    hill = {"fullName": "Rep. Hill, J. French [R-AR-2]", "firstName": "J.", "middleName": "French", "lastName": "Hill", "party": "R", "state": "AR"}
    assert sources.member_label(hill) == "Rep. J. French Hill (R-AR)"
    assert sources.member_label({**hill, "fullName": "Rep. Doe, Jane Q.", "firstName": "Jane", "middleName": "Q.", "lastName": "Doe"}) == "Rep. Jane Doe (R-AR)"
