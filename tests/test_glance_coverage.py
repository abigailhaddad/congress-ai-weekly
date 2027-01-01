"""At a glance (under the top item) and the coverage line (above the full-list note): both built only from text the
email's sections already show and from counts the run recorded. Nothing new is written by a model."""
import datetime as dt
import re

import pytest

from congress_ai import render
from test_render import PASSED, REPORTED, START, bill



@pytest.fixture(autouse=True)
def short_emails_have_the_block(monkeypatch):
    """These small weeks test what the block says; test_a_short_email_has_no_glance tests when it is there."""
    monkeypatch.setitem(render.TEXT["at_a_glance"], "min_email_items", 1)


SUMMARIES = {1: "Requires owners to report cyber attacks.", 2: "Lets agencies hire interns.", 3: "Funds a pilot program.",
             4: "Creates a public database.", 5: "Bans a practice.", 6: "Sets a deadline.", 7: "Names a post office."}


def week(n=7, **kw):
    bills = [bill(100 + i, actions=PASSED if i == 1 else REPORTED, summary=SUMMARIES[i]) for i in range(1, n + 1)]
    return {"bills": bills, "meetings": [], "record": [], **kw}


def block(body, heading):
    m = re.search(rf"^## {heading}\n\n(.*?)(?=^## |\Z)", body, re.M | re.S)
    return m.group(1) if m else None


def test_glance_follows_the_top_item_and_never_repeats_it():
    body = render.body(START, week())
    assert body.index("## Top item") < body.index("## At a glance") < body.index("## Bills that moved")
    bullets = [l for l in block(body, "At a glance").splitlines() if l.startswith("- ")]
    assert len(bullets) == 5                                      # text.yaml at_a_glance.max
    plan = render.email_plan(week())
    assert plan["top"]["label"] not in "".join(bullets)           # the top item is the opening, not a bullet
    assert len({re.search(r"\[(H\.R\. \d+)\]", b).group(1) for b in bullets}) == 5


def test_each_glance_bullet_is_the_sections_own_checked_description():
    wk = week()
    body = render.body(START, wk)
    for b in [l for l in block(body, "At a glance").splitlines() if l.startswith("- ")]:
        label = re.search(r"\[(H\.R\. \d+)\]", b).group(1)
        summary = b.split(": ", 1)[1]
        assert f"  \n  {summary}" in body                      # the same sentence sits under the bill's own line
        assert label in body.split("## Bills that moved")[1]


def test_glance_links_are_links_the_email_already_has():
    body = render.body(START, week())
    glance_urls = set(re.findall(r"\]\((https://[^)]+)\)", block(body, "At a glance")))
    rest = body.replace(block(body, "At a glance"), "")
    assert glance_urls and all(u in rest for u in glance_urls)


def test_too_few_items_no_glance():
    assert "## At a glance" not in render.body(START, week(n=3))   # the top item leaves 2, below at_a_glance.min


def test_a_bill_with_no_description_is_skipped_not_invented():
    wk = week()
    wk["bills"][3]["verdict"]["summary"] = ""
    body = render.body(START, wk)
    g = block(body, "At a glance") or ""
    assert "H.R. 104" not in g and g.count("\n- ") + g.startswith("- ") >= 3


def test_coverage_says_only_what_was_counted():
    wk = week(counts={"bills_acting": 1234, "meetings_in_week": 21, "record_granules": 784})
    for x in wk["bills"][:2]:
        x["verdict"]["status"] = "dropped"
    line = render.coverage(START, wk)
    assert line.startswith("Week of Nov 16–22, 2026.")
    assert "1,234 bills with a recorded action on or after Nov 16" in line
    assert "21 committee meetings in the week (canceled ones left out)" in line
    assert "784 sections of the Congressional Record" in line
    assert "7 items passed the keyword screen" in line          # kept and dropped, both
    body = render.body(START, wk)
    assert body.index(line) > body.index("## Bills that moved") and "Claude" not in line


def test_coverage_leaves_out_counts_the_run_did_not_record():
    line = render.coverage(START, week(counts={"bills_acting": 5}))
    assert "5 bills" in line and "committee meetings" not in line and "Record" not in line
    assert render.coverage(START, {"bills": [], "meetings": [], "record": []}) is None


def test_explored_items_are_not_counted_as_screened():
    wk = week()
    wk["bills"][0]["explored_in_email"] = True
    assert "6 items passed the keyword screen" in render.coverage(START, wk)


def test_with_top_the_top_item_is_the_first_bullet():
    wk = week()
    top = render.email_plan(wk)["top"]
    first = render.glance(START, wk, with_top=True)[2]
    assert top["label"] in first and top["label"] not in "".join(render.glance(START, wk))


def test_two_bills_with_one_title_are_told_apart_by_sponsor():
    wk = week()
    for i in (1, 2):
        wk["bills"][i]["title"] = "Stop Insider Trading Act"
    g0 = block(render.body(START, wk), "At a glance")
    assert "Stop Insider Trading Act (Rep." not in g0                 # same sponsor: nothing to tell them apart by
    wk["bills"][2]["sponsor"] = "Rep. Anna Luna (R-FL)"
    g = block(render.body(START, wk), "At a glance")
    assert "Stop Insider Trading Act (Rep. Kat Cammack (R-FL))" in g and "Stop Insider Trading Act (Rep. Anna Luna (R-FL))" in g
    assert "(Rep." not in block(render.body(START, week()), "At a glance")       # unique titles stay as they were


def test_an_ethics_release_with_a_checked_description_can_be_in_the_glance_and_one_without_cannot():
    from test_render import item
    ethics = item("ethics", centrality="main subject", id="ethics-x", chamber="house", title="Statement of the Chairman and Ranking Member of the Committee on Ethics Regarding Representative A. B.",
                  url="https://ethics.house.gov/x", date="2026-11-19", summary="Releases an investigative report on a member's conduct.")
    wk = week(n=4)
    wk["ethics"] = [ethics]
    assert "[House Ethics](https://ethics.house.gov/x): Releases an investigative report" in block(render.body(START, wk), "At a glance")
    ethics["verdict"]["summary"] = ""
    assert "ethics.house.gov" not in (block(render.body(START, wk), "At a glance") or "")


def test_a_short_email_has_no_glance(monkeypatch):
    """Dec 30, 2026: workforce and permitting listed five bills each, four of them twice in the same words."""
    monkeypatch.undo()
    limit = render.TEXT["at_a_glance"]["min_email_items"]
    bills = [bill(200 + i, actions=REPORTED, summary=f"Sets rule number {i} for agencies.") for i in range(limit)]
    full = {"bills": bills, "meetings": [], "record": []}
    assert "## At a glance" in render.body(START, full)
    assert "## At a glance" not in render.body(START, {**full, "bills": bills[:-1]})


def test_what_passed_or_failed_is_in_the_glance_and_says_so():
    """AI, Dec 9, 2026: H.R. 2347 became law and the block left it out; workforce, Dec 23: so was the defense bill's defeat."""
    w = week()
    w["bills"].append(bill(200, actions=[{"date": "2026-11-20", "text": "Failed of passage/not agreed to in House: On passage Failed by the Yeas and Nays: 205 - 216 (Roll no. 400)."}],
                           summary="Sets annual defense policy.", centrality="substantial part"))
    lines = [l for l in render.glance(START, w) if l.startswith("- ")]
    assert "[H.R. 200]" in lines[0] and "Nov 20: Failed in the House, 205–216." in lines[0]
    assert not any("Reported" in l for l in lines)               # only an outcome is added to a bullet
