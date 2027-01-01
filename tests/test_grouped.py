"""grouped.py, grouped_items.py and run.apply_grouped, offline: Claude and Congress.gov are replaced by fakes, and the
week is test_render's (bills, a meeting, a speech, Coming up)."""
import datetime as dt
import re

import pytest

from congress_ai import grouped, grouped_items, render, run, topics
from test_render import AS_OF, START, bill, item, upcoming_floor, upcoming_meeting, week

GAO = item("gao", id="gao-b-1", label="B-1", url="https://www.gao.gov/products/b-1", date="2026-11-19",
           title="Applicability of the Congressional Review Act", summary="GAO finds the order is a rule.")


def wk():
    return {**week(), "gao": [GAO], "upcoming": [upcoming_meeting(1, "2026-12-02"), upcoming_floor(3741)], "as_of": AS_OF}


@pytest.fixture(autouse=True)
def transparency():
    topics.use("congress-transparency").cfg["GROUPED_LAYOUT"]["min_items"] = 1     # these small test weeks are not what min_items is about


def fake_call(system, user, max_tokens=4000):
    if "Topics:" in user:       # one topic for every item
        ids = re.findall(r"^(i\d\d) \|", user, re.M)
        return {"assignments": {i: "Open Government and Public Information" for i in ids}}
    return {"clauses": {}}      # no clause: the entry uses the bill's own summary


def fake_bill_api(label):
    return {"sponsor": "Rep. Test Member (R-XX)", "introduced": dt.date(2026, 11, 24), "type": "hr", "actions": [],
            "source": "https://api.congress.gov/v3/bill/119/hr/1"}


@pytest.fixture
def fakes(monkeypatch):
    monkeypatch.setattr(grouped, "call", fake_call)
    monkeypatch.setattr(grouped, "bill_api", fake_bill_api)


def test_items_are_the_emails_items_in_its_order():
    w = wk()
    items, intro, window = grouped_items.items_from_week(START, w)
    assert {x["source_id"] for x in items} <= render.email_ids(w)
    assert render.email_ids(w) - {x["source_id"] for x in items} <= {x.get("bill_key") for x in render.select(w)[0]} | set()
    kinds = [x["kind"] for x in items]
    assert {"bill", "meeting", "record", "gao"} <= set(kinds)
    assert [x["id"] for x in items] == [f"i{n:02d}" for n in range(1, len(items) + 1)]
    assert window == {"start": START, "end": START + dt.timedelta(days=6)}


def test_item_fields_follow_the_standard_emails_rules():
    items, _, _ = grouped_items.items_from_week(START, wk())
    new = next(x for x in items if x["kind"] == "bill" and x["label"] == "H.R. 11064")
    assert new["introduced"] == dt.date(2026, 11, 17) and new["sponsor"] == "Rep. Kat Cammack (R-FL)" and new["actions"] == []
    moved = next(x for x in items if x["kind"] == "bill" and x["label"] == "H.R. 3741")
    assert moved["introduced"] is None and moved["actions"] and all(isinstance(d, dt.date) for d, _ in moved["actions"])
    sched = next(x for x in items if x.get("scheduled") and x["kind"] == "bill")
    assert sched["scheduled"] == "House floor, week of Nov 30" and sched["section"] == grouped_items.COMING_UP
    speech = next(x for x in items if x["kind"] == "record")
    assert speech["speaker"] == "Sen. Charles E. Schumer (D-NY)" and speech["place"] == "Senate floor"


def test_regroup_places_every_item_once_and_keeps_every_link(fakes):
    w = wk()
    body = render.body(START, w)
    md, rep = grouped.regroup(START, w, body)
    src_links = {u for _, u in grouped.LINK.findall(body)}
    assert all(u in md for u in src_links if "data-stories" not in u and "github.com" not in u)
    assert "## MEASURES ON THE FLOOR OR IN COMMITTEE" in md and "Written with Claude" in md
    assert rep["items"] == len(grouped_items.items_from_week(START, w)[0])


def test_regroup_fails_loudly_when_congress_gov_data_is_missing(monkeypatch):
    monkeypatch.setattr(grouped, "call", fake_call)
    def boom(label):
        raise grouped.ApiError("bill/119/hr/1: HTTPError")
    monkeypatch.setattr(grouped, "bill_api", boom)
    w = wk()
    with pytest.raises(grouped.GroupedError, match="Congress.gov data missing"):
        grouped.regroup(START, w, render.body(START, w))


def test_regroup_failure_of_claude_is_a_grouped_error(monkeypatch):
    monkeypatch.setattr(grouped, "bill_api", fake_bill_api)
    def down(*a, **k):
        raise RuntimeError("overloaded")
    monkeypatch.setattr(grouped, "call", down)
    w = wk()
    with pytest.raises(grouped.GroupedError):
        grouped.regroup(START, w, render.body(START, w))


def test_apply_grouped_keeps_standard_body_on_failure_and_says_so(monkeypatch, tmp_path, capsys):
    def fail(s, w, b):
        raise grouped.GroupedError("check failed: x")
    monkeypatch.setattr(grouped, "regroup", fail)
    e = {"body": "standard", "week": {}, "subject": "S", "meta": {}}
    run.apply_grouped(e, topics.use("congress-transparency"), tmp_path / "2026-11-23", dt.date(2026, 11, 23))
    assert e["body"] == "standard" and e["meta"]["grouped_layout"]["used"] is False
    assert "::warning::" in capsys.readouterr().err


def test_apply_grouped_only_for_topics_that_ask_for_it(monkeypatch, tmp_path):
    monkeypatch.setattr(grouped, "regroup", lambda s, w, b: pytest.fail("called"))
    e = {"body": "standard", "week": {}, "subject": "S", "meta": {}}
    t = topics.use("congress-ai")
    monkeypatch.setitem(t.cfg, "GROUPED_LAYOUT", None)       # a topic with no grouped_layout block
    run.apply_grouped(e, t, tmp_path / "x", dt.date(2026, 11, 23))
    assert e["body"] == "standard" and "grouped_layout" not in e["meta"]


def test_an_item_claude_cannot_place_goes_under_other_not_a_failure(monkeypatch, fakes):
    def partial(system, user, max_tokens=4000):
        if "Topics:" in user:
            ids = re.findall(r"^(i\d\d) \|", user, re.M)
            return {"assignments": {i: ("Not A Subject" if n == 0 else "Open Government and Public Information") for n, i in enumerate(ids)}}
        return {"clauses": {}}
    monkeypatch.setattr(grouped, "call", partial)
    w = wk()
    md, rep = grouped.regroup(START, w, render.body(START, w))
    assert rep["under_other"] and "**Other**" in md


def test_code_subjects_and_the_subject_list_come_from_the_topic_yaml():
    c = topics.use("congress-transparency").GROUPED_LAYOUT
    assert set(c["code_subjects"].values()) <= set(c["subjects"]) and c["other"] not in c["subjects"]
    with pytest.raises(SystemExit):
        topics.grouped_layout({"subjects": {"A": "a"}, "code_subjects": {"gao": "Missing"}, "other": "Other"})
    with pytest.raises(SystemExit):
        topics.grouped_layout({"subjects": {"Other": "a"}, "other": "Other"})


def test_the_full_list_note_and_cut_notes_survive_the_regrouping(fakes):
    w = wk()
    w["bills"] = w["bills"] + [bill(n, centrality="passing mention", title=f"Minor Act {n}") for n in (9001, 9002)]
    body = render.body(START, w)
    note = render.full_list_note(START, w)
    assert note and note in body
    md, _ = grouped.regroup(START, w, body)
    assert note in md and md.rstrip().endswith(body.rstrip().split("\n")[-1])


@pytest.mark.parametrize("slug", ["congress-ai", "congress-transparency", "congress-workforce", "congress-permitting", "congress-nuclear"])
def test_topics_with_a_grouped_layout_have_a_valid_one(slug):
    t = topics.use(slug)
    c = t.GROUPED_LAYOUT
    assert c and c["subjects"] and c["other"] not in c["subjects"] and c["min_items"] >= 1
    if slug != "congress-transparency":
        assert list(c["subjects"]) == list(t.LABELS)        # the narrower topics file items under their own labels


def test_a_short_week_keeps_the_standard_layout_without_a_warning(fakes, tmp_path, capsys):
    w = {"bills": [bill(1)], "meetings": [], "record": []}
    t = topics.use("congress-transparency")
    t.cfg["GROUPED_LAYOUT"]["min_items"] = 8                # as the yaml says
    e = {"body": render.body(START, w), "week": w, "subject": "S", "meta": {}}
    run.apply_grouped(e, t, tmp_path / "2026-11-16", START)
    assert e["meta"]["grouped_layout"]["used"] is False and "failed" not in e["meta"]["grouped_layout"]
    assert "::warning::" not in capsys.readouterr().err


def test_a_scheduled_bill_does_not_pull_in_items_about_a_bill_its_summary_names():
    sched = {"id": "i01", "kind": "bill", "label": "S. 5848", "title": "", "summary": "Technical fixes to the Bipartisan American Affordability and Jobs Act", "scheduled": "x", "actions": []}
    other = {"id": "i02", "kind": "bill", "label": "H.R. 2347", "title": "Bipartisan American Affordability and Jobs Act of 2026", "summary": "", "actions": [], "section": grouped.MOVED}
    speech = {"id": "i03", "kind": "record", "title": "", "summary": "Representatives debate the Bipartisan American Affordability and Jobs Act", "speaker": None}
    topic = {i: "S" for i in ("i01", "i02", "i03")}
    kind = grouped.sections([sched, other, speech], topic)
    assert kind["i01"] == "A" and kind["i02"] == "B" and kind["i03"] == "B"


def test_a_descriptive_title_is_not_called_the_something():
    x = {"id": "i01", "kind": "bill", "label": "S. Res. 9", "url": "https://www.congress.gov/x", "title": "An executive resolution authorizing en bloc consideration of nominations",
         "sponsor": None, "introduced": None, "actions": [], "summary": "", "facts": []}
    assert grouped.bill_sentence([x], None).startswith("***An executive resolution")
    y = {**x, "label": "H.R. 1", "title": "Stop Insider Trading Act"}
    assert grouped.bill_sentence([y], None).startswith("The ***Stop Insider Trading Act***")


def test_narrow_topics_file_each_item_under_its_own_highest_priority_label_without_asking_claude(monkeypatch):
    t = topics.use("congress-ai")
    monkeypatch.setattr(grouped, "call", lambda *a, **k: pytest.fail("Claude was asked"))
    first, second = list(t.LABEL_PRIORITY)[:2]
    items = [{"id": "i01", "kind": "bill", "labels": [second, first]}, {"id": "i02", "kind": "bill", "labels": [second]}]
    got = grouped.topics_for(items)
    assert got == {"i01": first, "i02": second}
    topics.use("congress-transparency")


def test_transparency_has_a_subject_for_member_pay():
    assert "Member and Staff Pay and Staffing" in topics.use("congress-transparency").GROUPED_LAYOUT["subjects"]


def test_scheduled_things_carry_an_upcoming_tag_and_each_bill_is_explained():
    def bill_item(i, label):
        return {"id": i, "kind": "bill", "label": label, "url": f"https://www.congress.gov/{label}", "title": f"Thing {i} Act", "sponsor": None,
                "introduced": None, "actions": [], "summary": f"Does thing {i}.", "facts": [], "scheduled": "House floor, week of Dec 7",
                "section": "Coming up"}
    meeting = {"id": "i03", "kind": "meeting", "committee": "Senate Homeland Security", "date": dt.date(2026, 12, 11), "when": "Fri Dec 11",
               "desc": "Markup of nominations", "link": ("Senate markup", "https://www.congress.gov/event/1"), "summary": "", "scheduled": True,
               "section": "Coming up"}
    xs = [bill_item("i01", "H.R. 1"), bill_item("i02", "H.R. 2"), meeting]
    subj = next(iter(grouped.subjects()))
    md, _ = grouped.assemble(xs, [], {i["id"]: subj for i in xs}, {i["id"]: "A" for i in xs}, {})
    assert md.count(">UPCOMING</span>") == 3 and "<a " not in md  # both bills and the meeting, each a styled span, not a link
    assert "does thing i01" in md and "does thing i02" in md       # every bill is explained, not just listed
    assert "scheduled for the House floor" not in md and "H.R. 1 scheduled" not in md


def test_soft_flags_name_what_a_person_should_look_at():
    bare = {"id": "i01", "kind": "bill", "label": "H.R. 9", "summary": ""}
    ok = {"id": "i02", "kind": "bill", "label": "H.R. 10", "summary": "Does a thing."}
    flags = grouped.soft_flags([bare, ok], {}, {"i02": "adjective"}, ["S. 5"])
    assert any("H.R. 9" in f and "no description" in f for f in flags)
    assert any("H.R. 10" in f and "rejected" in f for f in flags)
    assert any("S. 5" in f and "fits none" in f for f in flags)
    assert not any("H.R. 10" in f and "no description" in f for f in flags)


def test_only_upcoming_bullets_start_with_a_date_and_a_canceled_meeting_says_so():
    d = dt.date
    items = [
        {"id": "i01", "kind": "bill", "label": "H.R. 1", "url": "u1", "title": "One Act", "sponsor": "Rep. A", "introduced": d(2026, 11, 24), "actions": [],
         "summary": "Does one.", "facts": [], "section": "New bills", "date": d(2026, 11, 24)},
        {"id": "i02", "kind": "bill", "label": "H.R. 2", "url": "u2", "title": "Two Act", "sponsor": None, "introduced": None, "actions": [(d(2026, 12, 1), "Passed the House.")],
         "summary": "Does two.", "facts": [], "section": grouped.MOVED, "date": d(2026, 12, 1)},
        {"id": "i03", "kind": "bill", "label": "H.R. 3", "url": "u3", "title": "Three Act", "sponsor": None, "introduced": None, "actions": [], "summary": "Does three.",
         "facts": [], "section": "Coming up", "scheduled": "House floor, week of Dec 7", "date": d(2026, 12, 7)},
        {"id": "i04", "kind": "meeting", "committee": "House Oversight", "date": d(2026, 12, 2), "desc": "A hearing", "link": ("House hearing", "m1"), "canceled": True,
         "summary": "", "scheduled": False, "section": "x"},
        {"id": "i05", "kind": "record", "speaker": "Rep. B", "chamber": "House", "place": "House floor", "date": d(2026, 12, 2), "title": "", "link": ("Congressional Record", "r1"),
         "summary": "Talks about it.", "section": "x"},
        {"id": "i06", "kind": "crs", "label": "R1", "url": "c1", "title": "A report", "verb": "updated", "date": d(2026, 11, 24), "summary": "Explains.", "section": "x"},
        {"id": "i07", "kind": "meeting", "committee": "Senate Rules", "date": d(2026, 12, 11), "when": "Fri Dec 11", "desc": "Markup", "link": ("Senate markup", "m2"),
         "summary": "", "scheduled": True, "section": "Coming up"},
    ]
    subj = next(iter(grouped.subjects()))
    md, used = grouped.assemble(items, [], {i["id"]: subj for i in items}, {i["id"]: "A" for i in items}, {})
    bullets = [l[2:] for l in md.split("\n") if l.startswith("- ")]
    assert len(bullets) == 7
    assert all(b.startswith("<span") for b in bullets[:2]) and not any(b.startswith(("<span", "**")) for b in bullets[2:])   # upcoming first; the rest start with what they are
    assert "Fri Dec 11" in bullets[0] or "Fri Dec 11" in bullets[1]                  # the button says when
    assert next(b for b in bullets if "House Oversight" in b).endswith("Dec 2: Canceled.")        # said at the end, like a bill's "Nov 30: Reported by ..."
    assert next(b for b in bullets if b.startswith("Rep. B")).endswith("Dec 2: House floor.")   # a speech: what it is, then when and where
    assert next(b for b in bullets if b.startswith("CRS report")).endswith("Nov 24: Updated.")
    assert next(b for b in bullets if "H.R. 1]" in b).startswith("The ***One Act***")   # a bill starts with its name; its dates stay inside its sentence
    assert all(v == 1 for v in used.values()) and len(used) == 7


def test_one_hearing_listed_three_times_is_one_bullet_and_no_member_means_the_place_leads():
    d = dt.date
    def m(i, url, canceled=False):
        return {"id": i, "kind": "meeting", "committee": "House Oversight", "date": d(2026, 12, 2), "desc": "Defend, Detect", "link": ("House hearing", url),
                "summary": "", "scheduled": False, "canceled": canceled, "section": "x"}
    items = [m("i01", "u1"), m("i02", "u2"), m("i03", "u3", True),
             {"id": "i04", "kind": "record", "speaker": grouped._SEVERAL, "chamber": "House", "place": "House floor", "date": d(2026, 12, 1), "title": "",
              "link": ("Congressional Record", "r1"), "summary": "Representatives debate a rule.", "section": "x"},
             {"id": "i05", "kind": "record", "speaker": None, "chamber": "Senate", "place": "Senate floor", "date": d(2026, 11, 30), "title": "",
              "link": ("Congressional Record", "r2"), "summary": "Lists nominations.", "section": "x"}]
    subj = next(iter(grouped.subjects()))
    md, used = grouped.assemble(items, [], {i["id"]: subj for i in items}, {i["id"]: "B" for i in items}, {})
    bullets = [l[2:] for l in md.split("\n") if l.startswith("- ")]
    hearing = [b for b in bullets if "House Oversight" in b]
    assert len(hearing) == 1 and "](u1)" in hearing[0] and "](u2)" in hearing[0] and "](u3)" in hearing[0]       # every listing keeps its link
    assert hearing[0].endswith("Dec 2: Held (a duplicate listing was canceled).")
    assert any(b.startswith("House floor: Representatives debate a rule") and b.endswith("Dec 1.") for b in bullets)   # not "Several members: Representatives ..."
    assert any(b.startswith("Senate floor: Lists nominations") and b.endswith("Nov 30.") for b in bullets)
    assert all(v == 1 for v in used.values()) and len(used) == 5               # the canceled twin is counted as placed, and its listing is said in the bullet


def test_speech_summaries_open_in_one_voice():
    v = grouped.speech_voice
    assert v("Floor speech warning of AI risks and urging a bill") == "Warns of AI risks and urges a bill"
    assert v("criticizing Commerce Secretary Lutnick over chips") == "Criticizes Commerce Secretary Lutnick over chips"
    assert v("Criticizes a proposed loan") == "Criticizes a proposed loan"          # already in that voice
    assert v("Senators discuss AI's threats to jobs") == "Senators discuss AI's threats to jobs"
    assert v("Floor speech welcoming the new members") == "Floor speech welcoming the new members"   # not on the list: left as written, never ungrammatical


def test_the_grouped_email_has_no_floor_votes_since_section_but_a_recess_week_keeps_its_own():
    # Dec 9, 2026: the grouped emails are organized by theme, so the standard layout's "Floor votes since the week
    # ended" section is not carried over; a recess week's "Since Congress returned" still is
    voted = bill(2347, section="moved")
    voted["week_actions"] = [{"date": "2026-12-01", "text": "On motion that the House agree to the Senate amendment Agreed to by the Yeas and Nays: 249 - 176 (Roll no. 332)."}]
    w = wk()
    base = {"bills": [voted], "meetings": [], "record": [], "session": [], "start": START + dt.timedelta(days=7), "end": START + dt.timedelta(days=8)}
    w["back"] = {**base, "recess": False}
    items, _, window = grouped_items.items_from_week(START, w)
    assert not [x for x in items if x["section"] == grouped_items.SINCE]
    assert window["end"] == START + dt.timedelta(days=6)
    w["back"] = {**base, "recess": True, "session": [{"senate": "met", "house": "met"}]}
    items, _, _ = grouped_items.items_from_week(START, w)
    assert [x for x in items if x["section"] == grouped_items.BACK]


def test_verify_allows_the_words_of_a_bills_own_action_text():
    # H.R. 2347 (Nov 30 week): its week action "Signed by President." is printed on its line, in no post text or fact; the check
    # rejected "Signed" and "President" and the whole topic fell back to the standard layout
    x = {"id": "i01", "label": "H.R. 2347", "facts": [], "actions": [(dt.date(2026, 11, 26), "Signed by President.")], "api_actions": []}
    md = "H.R. 2347\n- Signed by President."
    assert grouped.verify(md, [x], {"i01": 1}, "H.R. 2347") == []
    y = {**x, "actions": []}            # without that action text the words really are unsupported
    assert any("Signed" in p for p in grouped.verify(md, [y], {"i01": 1}, "H.R. 2347"))


def test_verify_does_not_expect_links_from_the_dropped_floor_votes_since_section():
    # Nov 16 workforce/transparency dry-runs fell back to the standard layout: every "post link missing" was a link in the
    # "Floor votes since the week ended" section, which the grouped email does not carry (PR 12)
    x = {"id": "i01", "label": "H.R. 1", "facts": [], "actions": [], "api_actions": []}
    post = ("## Bills that moved\n- [H.R. 1](https://www.congress.gov/bill/119th-congress/house-bill/1)\n\n"
            f"## {grouped.SINCE} (Dec 1)\n- [S. 572](https://www.congress.gov/bill/119th-congress/senate-bill/572)\n\n## Coming up\n")
    md = "[H.R. 1](https://www.congress.gov/bill/119th-congress/house-bill/1)"
    assert not [p for p in grouped.verify(md, [x], {"i01": 1}, post) if "link" in p]
    post_back = post.replace(grouped.SINCE, "Since Congress returned")      # a recess week's own section is still expected
    assert any("senate-bill/572" in p for p in grouped.verify(md, [x], {"i01": 1}, post_back))


def test_verify_still_expects_the_footer_links_when_the_floor_votes_since_section_is_last():
    # Dec 18, 2026 transparency rerun fell back to the standard layout: the section was the last "## " heading, so the
    # old pattern ran to the end of the post and removed the coverage line and footer links with it
    x = {"id": "i01", "label": "H.R. 1", "facts": [], "actions": [], "api_actions": []}
    foot = "[full list](https://github.com/o/r/blob/main/lists/x.md) and [Code](https://github.com/o/r)"
    post = ("## Bills that moved\n- [H.R. 1](https://www.congress.gov/bill/119th-congress/house-bill/1)\n\n"
            f"## {grouped.SINCE} (Dec 9)\n- [S. 572](https://www.congress.gov/bill/119th-congress/senate-bill/572)  \n  Dec 9: Passed.\n\n"
            f"Week of Nov 30.\n\n{foot}\n")
    md = "[H.R. 1](https://www.congress.gov/bill/119th-congress/house-bill/1)\n\n" + foot
    assert not [p for p in grouped.verify(md, [x], {"i01": 1}, post) if "link" in p]


def test_a_bill_that_became_law_leads_and_is_not_also_signed_on_the_same_day():
    law = {"id": "i01", "kind": "bill", "actions": [(dt.date(2026, 12, 3), "Became law (Public Law 119-155)."),
                                                      (dt.date(2026, 12, 3), "Signed by the President.")]}
    assert grouped.item_rank(law) == 100
    assert grouped.item_rank({"id": "i02", "kind": "bill", "actions": [(dt.date(2026, 12, 3), "Passed the Senate by unanimous consent.")]}) < 100
    assert [t for _, t in grouped.past_actions([law])] == ["Became law (Public Law 119-155)."]
    signed_only = {**law, "actions": [(dt.date(2026, 12, 4), "Signed by the President.")]}
    assert [t for _, t in grouped.past_actions([signed_only])] == ["Signed by the President."]


def test_the_glance_block_and_coverage_line_carry_into_the_grouped_email_and_pass_its_check(fakes, monkeypatch):
    monkeypatch.setitem(render.TEXT["at_a_glance"], "min_email_items", 1)
    w = {**wk(), "counts": {"bills_acting": 1234, "meetings_in_week": 21, "record_granules": 784}}
    body = render.body(START, w)
    gl, cv = render.glance(START, w, with_top=True), render.coverage(START, w)
    assert gl and cv and cv in body
    md, _ = grouped.regroup(START, w, body)                      # regroup raises GroupedError if its own check finds a problem
    assert md.startswith("## At a glance") and cv in md
    assert md.index("## At a glance") < md.index("## MEASURES ON THE FLOOR OR IN COMMITTEE") < md.index(cv)


def test_a_cut_off_answer_says_so(monkeypatch):
    from types import SimpleNamespace as N
    import anthropic
    reply = N(usage=N(input_tokens=1, output_tokens=1), stop_reason="max_tokens", content=[N(type="text", text='{"clauses": {"a": "b')])
    monkeypatch.setattr(anthropic, "Anthropic", lambda: N(messages=N(create=lambda **k: reply)))
    with pytest.raises(grouped.GroupedError, match="cut off"):
        grouped.call("s", "u")


def test_an_estimate_from_another_year_says_so(fakes):
    """Permitting, Dec 23, 2026: an estimate of December 2025 read "CBO cost estimate published Dec 16"."""
    x = {"label": "H.R. 1", "url": "u", "title": "T Act", "cbo": ["[CBO cost estimate](https://www.cbo.gov/publication/1) for H.R. 1, published Dec 16, 2025, as introduced"]}
    assert "published Dec 16, 2025." in grouped.bill_sentence([x], None)
    x["cbo"] = ["[CBO cost estimate](https://www.cbo.gov/publication/1) for H.R. 1, published Oct 16, covering the version"]
    assert "published Oct 16." in grouped.bill_sentence([x], None)


def test_bills_are_looked_up_in_the_weeks_own_congress(monkeypatch):
    """The 120th Congress starts Jan 3, 2027 and bill numbers start over: a scheduled H.R. 1 was looked up in the 119th."""
    asked = []
    monkeypatch.setattr(grouped, "api", lambda path: asked.append(path) or (
        {"actions": []} if path.endswith("/actions") else {"bill": {"sponsors": [], "introducedDate": "2027-01-04"}}))
    monkeypatch.setitem(grouped._edition, "congress", 120)
    monkeypatch.setitem(grouped._edition, "year", 2027)
    info = grouped.bill_api("H.R. 1")
    assert asked == ["bill/120/hr/1", "bill/120/hr/1/actions"] and "/120/" in info["source"]
    assert grouped.fdate(dt.date(2027, 1, 5)) == "Jan 5" and grouped.fdate(dt.date(2026, 12, 30)) == "Dec 30, 2026"
    monkeypatch.setitem(grouped._edition, "congress", None)
    with pytest.raises(grouped.ApiError, match="no Congress"):
        grouped.bill_api("H.R. 1")


def test_a_five_item_email_is_grouped():
    """Workforce and permitting, Dec 30, 2026: five items each, and no grouping."""
    import yaml
    from pathlib import Path
    for f in (Path(__file__).resolve().parents[1] / "config").glob("congress-*.yaml"):
        assert yaml.safe_load(f.read_text())["grouped_layout"]["min_items"] <= 5, f.name


def test_a_bill_found_late_gives_the_day_it_was_introduced(fakes):
    """GovInfo dates a bill's first text the day it was introduced: "Text published Dec 16" (H.R. 11501, Dec 30, 2026) was
    its introduction; the text was posted Dec 22."""
    w = wk()
    late = bill(5906, section="late", title="Late Found Act", text_issued="2026-11-05", summary="Requires impact reports.")
    w["bills"].append({**late, "introduced": "2026-11-05", "week_actions": []})
    std = render.body(START, w)
    assert "introduced Nov 5" in std and "ext published" not in std
    md, _ = grouped.regroup(START, w, std)
    line = next(l for l in md.splitlines() if "Late Found Act" in l)
    assert " on Nov 5" in line and "## NEW BILLS\n" in md and "ext published" not in md


def test_an_older_bill_found_late_says_what_happened_to_it_and_is_not_a_new_bill(fakes):
    """Transparency, Dec 30, 2026: H.R. 7934, sent to the President Dec 18, was listed as "text published Dec 16"."""
    w = wk()
    w["bills"].append(bill(7934, section="late", title="Settlement Act", text_issued="2026-11-10", summary="Creates a database.",
                           actions=[{"date": "2026-11-12", "text": "Presented to President."}]))
    std = render.body(START, w)
    assert "Nov 12: Sent to the President" in std
    md, _ = grouped.regroup(START, w, std)
    line = next(l for l in md.splitlines() if "***Settlement Act***" in l)
    assert "Nov 12: Sent to the President." in line
    assert "NEW BILLS" not in md or md.index(line) < md.index("## NEW BILLS")


def test_the_subjects_item_is_the_first_bullet(fakes):
    """Workforce, Dec 30, 2026: the subject said the farm bill, signed Dec 23; by date it came fourth."""
    day = lambda d, t: [{"date": d, "text": t}]  # noqa: E731
    lead = topics.active().LEAD_LABELS
    label = {"topics": (sorted(lead)[0],)} if lead else {}
    w = {"bills": [bill(1, actions=day("2026-11-16", "Passed Senate without amendment by Unanimous Consent."), title="Early Act", summary="Sets one rule.", **label),
                   bill(2, actions=day("2026-11-20", "Signed by President."), title="Signed Act", summary="Sets another standard.", **label)],
         "meetings": [], "record": [], "as_of": AS_OF, "congress": 119}
    assert render.email_plan(w)["top"]["label"] == "H.R. 2"
    md, _ = grouped.regroup(START, w, render.body(START, w))
    assert md.index("Signed Act") < md.index("Early Act")


def _week(*bills):
    return {"bills": list(bills), "meetings": [], "record": [], "as_of": AS_OF, "congress": 119}


def _acts(d, t):
    return [{"date": d, "text": t}]


def test_a_bill_only_introduced_is_under_new_bills_even_when_its_subject_has_action(fakes):
    """Workforce, Dec 9, 2026: three of the four bills under "on the floor or in committee" had only been introduced."""
    w = _week(bill(1, actions=_acts("2026-11-18", "Passed Senate without amendment by Unanimous Consent."), title="Passed Act", summary="Sets one rule."),
              bill(2, section="new", title="Newborn Act", summary="Creates one office."))
    md, _ = grouped.regroup(START, w, render.body(START, w))
    new = md.index("## NEW BILLS")
    assert md.index("## KEY CONGRESSIONAL ACTIONS") < md.index("***Passed Act***") < new < md.index("***Newborn Act***")
    assert "ALSO THIS WEEK" not in md


def test_a_defeat_comes_before_an_earlier_committee_report_in_its_subject(fakes):
    """The plain wording of a defeat has no rank of its own, so the bill's rank comes from Congress.gov's words."""
    w = _week(bill(1, actions=_acts("2026-11-16", "Reported by the Committee on Armed Services. H. Rept. 119-900."), title="Early Act", summary="Sets one rule."),
              bill(2, actions=_acts("2026-11-17", "Passed Senate without amendment by Unanimous Consent."), title="Passed Act", summary="Names a building."),
              bill(3, actions=_acts("2026-11-20", "Failed of passage/not agreed to in House: On passage Failed by the Yeas and Nays: 205 - 216 (Roll no. 400)."),
                   title="Defeated Act", summary="Funds another program."))
    md, _ = grouped.regroup(START, w, render.body(START, w))
    assert max(md.index("***Passed Act***"), md.index("***Defeated Act***")) < md.index("***Early Act***")


def test_the_new_bills_heading_does_not_call_an_older_bill_new(fakes):
    """Transparency, Dec 30, 2026: H.R. 7934, introduced months before, was there only because a new version of its text was listed."""
    w = _week(bill(1, actions=_acts("2026-11-18", "Passed Senate without amendment by Unanimous Consent."), title="Passed Act", summary="Sets one rule."),
              bill(2, section="late", title="Older Act", text_issued="2026-11-05", summary="Creates one office.", actions=[]))
    md, _ = grouped.regroup(START, w, render.body(START, w))
    assert "## NEW BILLS AND NEWLY PUBLISHED TEXT" in md and "## NEW BILLS\n" not in md
