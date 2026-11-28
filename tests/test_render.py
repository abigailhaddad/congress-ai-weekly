import datetime as dt
import re

from congress_ai import classify, render

START = dt.date(2026, 11, 16)


def item(kind, centrality="main subject", topics=("Critical-infrastructure cybersecurity",), **kw):
    base = {"kind": kind, "id": kw.get("id", "x"), "title": "Sample Act", "groups": ["cyber_ci"],
            "verdict": {"status": "kept", "topics": list(topics), "centrality": centrality,
                        "quote": "an entity in a critical infrastructure sector", "quote_from": "claude"}}
    base.update(kw)
    return base


def bill(n, section="moved", centrality="main subject", actions=None, **kw):
    return item("bill", centrality=centrality, id=f"119-hr-{n}", label=f"H.R. {n}", url=f"https://www.congress.gov/bill/119th-congress/house-bill/{n}",
                section=section, sponsor="Rep. Kat Cammack (R-FL)", introduced="2026-11-17" if section == "new" else "2025-01-03",
                week_actions=actions if actions is not None else [{"date": "2026-11-18", "text": "Referred to the Subcommittee on Things."}],
                title=kw.pop("title", f"Act {n}"), **kw)


PASSED = [{"date": "2026-11-19", "text": "Passed/agreed to in Senate: Passed Senate with an amendment by Yea-Nay Vote. 62 - 33."},
          {"date": "2026-11-19", "text": "Passed Senate with an amendment by Yea-Nay Vote. 62 - 33. Record Vote Number: 270."},
          {"date": "2026-11-18", "text": "Cloture on the measure invoked in Senate by Yea-Nay Vote. 65 - 31."},
          {"date": "2026-11-16", "text": "Considered by Senate."}]
REPORTED = [{"date": "2026-11-18", "text": "Committee on Commerce, Science, and Transportation. Ordered to be reported with an amendment in the nature of a substitute favorably."},
            {"date": "2026-11-20", "text": "Placed on Senate Legislative Calendar under General Orders. Calendar No. 728."}]


def speech(i, centrality="main subject", inserted=False):
    return item("record", centrality=centrality, id=f"CREC-{i}", title="AI CHIPS", date="2026-11-20", chamber="SENATE",
                cite="172 Cong. Rec. S1", url="u", speaker={"label": "Sen. Charles E. Schumer (D-NY)", "inserted": inserted})


def week():
    return {"bills": [bill(2347, centrality="passing mention", actions=PASSED, title="Tax Act"),
                      bill(3741, actions=REPORTED, title="Biosecurity Act"),
                      bill(11064, section="new")],
            "meetings": [item("meeting", id="meeting-house-1", date="2026-11-19", type="Hearing", status="Scheduled",
                              committees=["Homeland Security Committee"], url="u")],
            "record": [speech(1)]}


def test_at_most_two_actions_per_bill_without_the_duplicate_prefix():
    b = bill(1, actions=PASSED)
    assert render.top_action(b)["text"].startswith("Passed Senate with an amendment")
    shown = [a["text"] for a in render.top_actions(b)]
    assert len(shown) == 2 and not any(t.startswith("Passed/agreed to in") for t in shown)
    assert shown[0].startswith("Cloture") and shown[1].startswith("Passed Senate")   # date order
    body = render.body(START, {"bills": [b], "meetings": [], "record": []})
    assert "Passed/agreed to in" not in body and "Considered by Senate" not in body
    assert render.action_phrase(b) == "passed the Senate"
    assert render.action_phrase(bill(2, actions=REPORTED)) == "was ordered reported in committee"


def test_lead_is_the_top_main_subject_item_not_a_passing_mention():
    body = render.body(START, week())
    assert body.split("\n")[0] == "H.R. 3741, Biosecurity Act, was ordered reported in committee this week."
    assert "Tax Act" not in body.split("## Also mentioned")[0]          # passing mention: one line, lower down
    assert "[H.R. 2347]" in body.split("## Also mentioned")[1]


def test_no_cap_and_significance_order():
    wk = {"bills": [bill(i, section="new") for i in range(1, 20)] + [bill(500, actions=PASSED)] +
                   [bill(100 + i, centrality="passing mention") for i in range(15)],
          "meetings": [], "record": [speech(i) for i in range(6)]}
    featured, also, rest = render.select(wk)
    assert len(featured) == 19 + 1 + 6 and len(also) == 15 and rest == []
    assert featured[0]["id"] == "119-hr-500"                      # passed a chamber outranks new bills and floor
    assert [x["kind"] for x in featured][-6:] == ["record"] * 6    # floor mentions rank last


def test_floor_needs_a_members_own_remarks_on_the_main_subject():
    assert render.featurable(speech(1))
    assert not render.featurable(speech(2, inserted=True))
    assert not render.featurable(speech(3, centrality="substantial part"))
    r = speech(4)
    r.pop("speaker")
    assert not render.featurable(r)


def test_no_counts_in_subject_or_headings():
    body = render.body(START, week())
    assert not re.search(r"\d", render.subject(START).split("week of")[0])
    for line in body.splitlines():
        if line.startswith("#"):
            assert not re.search(r"\d", line), line


def test_members_labelled_quotes_shown_and_footer():
    body = render.body(START, week())
    assert "Rep. Kat Cammack (R-FL)" in body and "Sen. Charles E. Schumer (D-NY)" in body
    assert "“an entity in a critical infrastructure sector”" in body
    assert "Claude, an AI model" in body and "congress-ai/#how" in body
    assert "lists/congress-ai/2026-11-16.md" in body


def test_no_he_she_or_advice_in_template_text():
    body = render.body(START, week())
    assert not re.search(r"\b(he|she|you should|we recommend)\b", body, re.I)


def test_full_list_has_everything_kept():
    t = render.full_list(START, week())
    for n in ("H.R. 2347", "H.R. 3741", "H.R. 11064"):
        assert n in t


def test_labels_must_be_supported_by_the_quote():
    ok, bad = classify.check_labels(["AI preemption and state laws", "Critical-infrastructure cybersecurity"],
                                    "No State may impose requirements relating to cybersecurity of a provider.", "Telecom Act")
    assert ok == ["Critical-infrastructure cybersecurity"] and bad == ["AI preemption and state laws"]
    ok, _ = classify.check_labels(["Chip and compute export controls"], "quantum information science research", "Quantum Act")
    assert ok == []
    ok, _ = classify.check_labels(["Biosecurity and DNA synthesis"], "zoonotic disease threats through a One Health approach", "Vet Act")
    assert ok == []
    ok, _ = classify.check_labels(["AI preemption and state laws"], "no State may enforce any law regulating artificial intelligence models", "X")
    assert ok == ["AI preemption and state laws"]
    ok, _ = classify.check_labels(["Appropriations language"], "for the Cybersecurity and Infrastructure Security Agency", "Making appropriations for Homeland Security")
    assert ok == ["Appropriations language"]


def test_house_suspension_passage_names_the_house_and_also_list_is_by_significance():
    b = bill(5490, actions=[{"date": "2026-11-18", "text": "On motion to suspend the rules and pass the bill, as amended Agreed to by voice vote."}])
    assert render.action_phrase(b) == "passed the House"
    wk = {"bills": [bill(1, section="new", centrality="passing mention"), bill(2, centrality="passing mention", actions=PASSED)],
          "meetings": [], "record": [speech(9, centrality="substantial part")]}
    _, also, _ = render.select(wk)
    assert [x["id"] for x in also] == ["119-hr-2", "119-hr-1", "CREC-9"]


def test_lower_rank_actions_get_specific_phrases():
    assert render.action_phrase(bill(1, actions=[{"date": "2026-11-18", "text": "Received in the Senate."}])) == "was received in the Senate"
    assert render.action_phrase(bill(2, actions=[{"date": "2026-11-20", "text": "Placed on Senate Legislative Calendar under General Orders. Calendar No. 728."}])) == "was placed on the calendar"
