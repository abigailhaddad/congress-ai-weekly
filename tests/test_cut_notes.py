"""When a cap leaves qualifying items out of the email, the email says how many (Abigail, Dec 1, 2026):
explore.MAX_IN_EMAIL (explored items beyond the ones shown). Nothing is said when everything fits. Items Claude never
reviewed are not a cut: they hold the send (render.unreviewed)."""
import datetime as dt
import re

from congress_ai import explore, render, topics

WEEK = dt.date(2026, 11, 16)


def v(status, why=None, centrality="main subject"):
    return {"status": status, "topics": ["Deepfakes"] if status == "kept" else [], "quote": None, "quote_from": None,
            "centrality": centrality if status == "kept" else None, "summary": None, "why": why}


def bill(i, status, why=None):
    return {"id": f"119-hr-{i}", "kind": "bill", "label": f"H.R. {i}", "title": f"Bill {i}",
            "url": f"https://www.congress.gov/bill/119th-congress/house-bill/{i}", "verdict": v(status, why)}


def week(**kw):
    return {"bills": [], "meetings": [], "record": [], "upcoming": [], "as_of": None, "explored": [], **kw}


def numbers(note):
    return [int(n) for n in re.findall(r"\b\d+\b", note)]


def test_nothing_cut_no_note():
    wk = week(bills=[bill(1, "dropped"), bill(2, "dropped")])
    assert render.cut_notes(wk) == []
    body = render.body(WEEK, wk)
    assert "not reviewed" not in body and "not shown" not in body


def explored(n_eligible, n_shown):
    xs = []
    for i in range(n_eligible):
        x = {"id": f"x{i}", "kind": "record", "pool": "broad", "verdict": v("kept")}
        x["explored_in_email"] = i < n_shown
        xs.append(x)
    xs.append({"id": "pm", "kind": "record", "pool": "broad", "verdict": v("kept", centrality="passing mention")})
    xs.append({"id": "dr", "kind": "record", "pool": "control", "verdict": v("dropped")})
    return xs


def test_explore_cap_note_counts_the_rest():
    xs = explored(5, explore.MAX_IN_EMAIL)
    (note,) = render.cut_notes(week(explored=xs))
    left = 5 - explore.MAX_IN_EMAIL
    assert note == (f"{left} more items found outside the usual keyword search were judged in scope but not shown: "
                    f"the email shows at most {explore.MAX_IN_EMAIL} a week.")


def test_explore_one_left_is_singular_and_none_left_is_silent():
    (note,) = render.cut_notes(week(explored=explored(explore.MAX_IN_EMAIL + 1, explore.MAX_IN_EMAIL)))
    assert note.startswith("1 more item found") and " was judged" in note
    assert render.cut_notes(week(explored=explored(explore.MAX_IN_EMAIL, explore.MAX_IN_EMAIL))) == []


def test_pick_for_email_and_note_agree():
    # the same rule picks the items and counts the rest, so the note can't drift from what was cut
    xs = explored(4, 0)
    for x in explore.pick_for_email(xs, lambda x: 0):
        x["explored_in_email"] = True
    (note,) = render.cut_notes(week(explored=xs))
    assert numbers(note)[0] == 4 - explore.MAX_IN_EMAIL


def test_capped_list_without_a_note_fails():
    # guard: if the note's wording loses its numbers, this fails
    assert "{n}" in topics.TEXT["explore_cut"] and "{max}" in topics.TEXT["explore_cut"]


def test_action_lines_cap_says_how_many_more():
    from test_render import PASSED, REPORTED, START, bill
    b = bill(1, actions=PASSED)                       # three kinds of action; ACTION_LINES shows two
    assert len(render.top_actions(b)) == render.ACTION_LINES
    lead = bill(9, actions=[{"date": "2026-11-20", "text": "Became Public Law No: 119-99."}])   # takes the top item
    body = render.body(START, {"bills": [lead, b], "meetings": [], "record": []})
    block = body.split("[H.R. 1]")[1].split("\n- ")[0]
    assert "Passed the Senate with changes, 62–33  \n  1 more action this week not listed" in block
    assert render.actions_cut(b, render.ACTION_LINES) == 1
    b2 = bill(2, actions=REPORTED)                    # one action shown, nothing cut: no note
    assert "this week not listed" not in render.body(START, {"bills": [b2], "meetings": [], "record": []})


def test_any_unreviewed_item_of_any_kind_is_counted_for_the_hold():
    # Abigail, Dec 1, 2026: an error does not send. CRS, GAO, ethics and Coming up used to go out without them.
    un = lambda i: {"id": f"x{i}", "verdict": v("unreviewed", "model error")}  # noqa: E731
    assert render.unreviewed(week(bills=[bill(1, "dropped")])) == 0
    for k in ("bills", "meetings", "record", "upcoming", "crs", *render.DOC_KINDS, "explored"):
        assert render.unreviewed(week(**{k: [un(1)]})) == 1, k
    x = un(2)
    assert render.unreviewed(week(bills=[x], explored=[x])) == 1          # the same item in two lists counts once
    body = render.body(WEEK, week(bills=[bill(1, "dropped"), bill(3, "unreviewed", "model error")]))
    assert "not reviewed" not in body
