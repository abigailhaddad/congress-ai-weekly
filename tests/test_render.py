import datetime as dt
import re

from congress_ai import render


def item(kind, **kw):
    base = {"kind": kind, "id": kw.get("id", "x"), "title": "Sample Act", "groups": ["cyber_ci"],
            "verdict": {"status": "kept", "topics": ["Critical-infrastructure cybersecurity"],
                        "quote": "an entity in a critical infrastructure sector", "quote_from": "claude"}}
    base.update(kw)
    return base


def week():
    b = item("bill", id="119-hr-1", label="H.R. 1", url="https://www.congress.gov/bill/119th-congress/house-bill/1",
             section="moved", sponsor="Rep. Kat Cammack (R-FL)", introduced="2025-01-03",
             week_actions=[{"date": "2026-11-18", "text": "Passed/agreed to in House: On passage Passed by voice vote."}])
    n = item("bill", id="119-s-9", label="S. 9", url="u", section="new", sponsor="Sen. Ted Cruz (R-TX)", introduced="2026-11-17",
             week_actions=[])
    m = item("meeting", id="meeting-house-1", date="2026-11-19", type="Hearing", status="Scheduled",
             committees=["Homeland Security Committee"], url="u")
    r = item("record", id="CREC-x", title="CYBER THREATS", date="2026-11-18", chamber="SENATE", cite="172 Cong. Rec. S1", url="u",
             speaker={"label": "Sen. Ted Cruz (R-TX)", "inserted": False})
    return {"bills": [b, n], "meetings": [m], "record": [r]}


def test_lead_is_the_biggest_item_and_has_at_most_one_number_besides_the_bill_number():
    body = render.body(dt.date(2026, 11, 16), week())
    lead = body.split("\n")[0]
    assert lead == "H.R. 1, Sample Act, passed the House this week."
    assert len(re.findall(r"\d+", lead.replace("H.R. 1", ""))) <= 1


def test_no_counts_in_subject_or_headings():
    body = render.body(dt.date(2026, 11, 16), week())
    assert not re.search(r"\d", render.subject(dt.date(2026, 11, 16)).split("week of")[0])
    for line in body.splitlines():
        if line.startswith("#"):
            assert not re.search(r"\d", line), line


def test_members_are_labelled_and_quotes_shown():
    body = render.body(dt.date(2026, 11, 16), week())
    assert "Rep. Kat Cammack (R-FL)" in body and "Sen. Ted Cruz (R-TX): " in body
    assert "“an entity in a critical infrastructure sector”" in body
    assert "Claude, an AI model" in body and "congress-ai/#how" in body


def test_no_he_she_or_advice_in_template_text():
    body = render.body(dt.date(2026, 11, 16), week())
    assert not re.search(r"\b(he|she|you should|we recommend)\b", body, re.I)
