"""The top item's per-topic rules (lead_substantial_labels, lead_fallback), the list-only rule (list_only) and naming
each nominee once per email. Cases from the capacity and transparency examples for the week of 2026-11-16 (the
capacity topic was folded into congress-transparency on Nov 30, 2026; its rules hold for the merged email)."""
import datetime as dt

from congress_ai import render, topics

START = dt.date(2026, 11, 16)
AS_OF = dt.datetime(2026, 11, 24, 21, 0, tzinfo=dt.timezone.utc)
PASSED = [{"date": "2026-11-19", "text": "Passed/agreed to in House: On motion to suspend the rules and pass the bill Agreed to by voice vote."}]
REPORTED = [{"date": "2026-11-18", "text": "Ordered to be Reported by Unanimous Consent."}]


def v(centrality, labels, quote="q", summary="Does a thing."):
    return {"status": "kept", "centrality": centrality, "topics": list(labels), "quote": quote, "quote_from": "claude",
            "summary": summary}


def bill(n, centrality, labels, actions=PASSED, section="moved", **kw):
    return {"kind": "bill", "id": f"119-hr-{n}", "label": f"H.R. {n}", "title": f"Act {n}", "url": f"u{n}",
            "section": section, "sponsor": "Rep. Jay Obernolte (R-CA)", "week_actions": actions, "introduced": "2026-11-17",
            "verdict": v(centrality, labels, **kw)}


def speech(i, centrality, labels, summary="Discusses changing the cloture rule."):
    return {"kind": "record", "id": f"CREC-{i}", "title": "LEGISLATIVE SESSION", "date": "2026-11-18", "chamber": "SENATE",
            "url": f"r{i}", "speaker": {"label": "Sen. John Thune (R-SD)"}, "verdict": v(centrality, labels, summary=summary)}


def crs(i, centrality, labels):
    return {"kind": "crs", "id": f"crs-{i}", "label": i, "title": "Salaries of Members of Congress", "date": "2026-11-17",
            "url": f"c{i}", "verdict": v(centrality, labels, summary="Tracks votes on member pay adjustments since 1990.")}


def meeting(i, title, date="2026-11-19", upcoming=None, centrality="substantial part", labels=("Inspectors general",),
            summary="Examines inspector general nominations.", committee="Senate Homeland Security and Governmental Affairs"):
    kind = "Open Business Meeting" if title.startswith("Business") else "Open Hearing"
    return {"kind": "meeting", "id": f"meeting-senate-{i}", "title": title, "type": kind, "date": date, "status": "Scheduled",
            "chamber": "Senate", "committees": [committee], "url": f"m{i}", "upcoming": upcoming,
            "verdict": v(centrality, labels, summary=summary)}


def wk(bills=(), meetings=(), record=(), crs_=(), upcoming=()):
    return {"bills": list(bills), "meetings": list(meetings), "record": list(record), "crs": list(crs_),
            "upcoming": list(upcoming), "as_of": AS_OF}


def top_line(body):
    lines = body.split("\n")
    return lines[2] if lines[0] == "## Top item" else None


# ---------------------------------------------------------------- only a main subject leads (transparency and capacity)

def test_capacity_bill_leads_only_when_capacity_is_its_main_subject():
    topics.use("congress-transparency")
    try:
        assert topics.active().LEAD_SUBSTANTIAL_LABELS == ()
        intel = bill(9624, "substantial part", ["Power of the purse"], actions=REPORTED)   # a finding in an intelligence bill
        rules = bill(1, "main subject", ["Rules and procedure"], actions=REPORTED)
        body = render.body(START, wk(bills=[intel, rules]))
        assert top_line(body).startswith("[H.R. 1](u1)")
        assert "[H.R. 9624](u9624)" in body.split("## Bills that moved")[1]   # still in its section
    finally:
        topics.use("congress-ai")


def test_capacity_falls_back_to_floor_then_crs():
    topics.use("congress-transparency")
    try:
        health = bill(4464, "substantial part", ["Support agencies"])               # passed the House; not about Congress
        floor = speech(1, "main subject", ["Rules and procedure"])
        floor_sub = speech(2, "substantial part", ["Rules and procedure"], summary="Urges passing appropriations bills on time.")
        report = crs("97-1011", "main subject", ["Member and staff pay and staffing"])
        body = render.body(START, wk(bills=[health], record=[floor_sub, floor], crs_=[report]))
        assert top_line(body).startswith("Sen. John Thune (R-SD), Senate floor, Nov 18")
        assert "([Congressional Record](r1))" in top_line(body)
        assert body.count("(r1)") == 1                                             # not repeated under On the floor
        assert "(r2)" in body.split("## On the floor")[1]
        assert "[H.R. 4464](u4464)" in body.split("## Bills that moved")[1]
        # no main-subject floor item: the CRS report leads, and is not repeated under CRS reports
        body = render.body(START, wk(bills=[health], record=[floor_sub], crs_=[report]))
        assert top_line(body).startswith("[97-1011](c97-1011) Salaries of Members of Congress")
        assert body.count("(c97-1011)") == 1 and "## CRS reports" not in body
        # a CRS report whose first label is ", other" can't lead: no top item
        report["verdict"]["topics"] = ["Transparency, ethics and capacity, other", "Member and staff pay and staffing"]
        assert top_line(render.body(START, wk(bills=[health], record=[floor_sub], crs_=[report]))) is None
    finally:
        topics.use("congress-ai")


def test_topics_without_lead_fallback_never_lead_with_floor_or_crs():
    for slug in topics.MODULES:
        if slug == "congress-transparency":
            assert topics.get(slug).LEAD_FALLBACK == ("record", "crs")
            continue
        assert topics.get(slug).LEAD_FALLBACK == ()
    body = render.body(START, wk(record=[speech(1, "main subject", ["AI in government"])],
                                 crs_=[crs("R1", "main subject", ["AI in government"])]))
    assert top_line(body) is None


def test_capacity_prompt_says_a_means_to_another_policy_is_not_the_main_subject():
    ex = topics.get("congress-transparency").CENTRALITY_EXAMPLES
    assert "only as the means to that policy" in ex and "substantial part, not the main subject" in ex


# ---------------------------------------------------------------- transparency: FOIA exemptions in other bills

EXEMPT = "Detailed implementation guidance withheld under subparagraph (A) is exempt from disclosure under section 552(b)(3) of title 5"


def test_foia_exemption_in_an_unrelated_bill_is_full_list_only():
    topics.use("congress-transparency")
    try:
        telecom = bill(5508, "substantial part", ["FOIA"], quote=EXEMPT, summary="Exempts telecom guidance from FOIA.")
        b3 = bill(11132, "substantial part", ["FOIA"], section="new",
                  quote="exempt from disclosure under section 552 of title 5, including subsection (b)(3) of that section")
        foia_bill = bill(1099, "main subject", ["FOIA"], quote=EXEMPT)                   # a FOIA bill: shown
        backlog = bill(2, "substantial part", ["FOIA"], quote="each agency shall reduce its backlog of requests")
        mixed = bill(3, "substantial part", ["FOIA", "Open government and government data"], quote=EXEMPT)
        up = dict(bill(4, "substantial part", ["FOIA"], quote=EXEMPT), id="floor-119-hr-4", bill_key="119-hr-4",
                  section="upcoming", floor_week="2026-11-30", upcoming=True)
        w = wk(bills=[telecom, b3, foia_bill, backlog, mixed], upcoming=[up])
        body = render.body(START, w)
        for gone in ("(u5508)", "(u11132)", "(u4)"):
            assert gone not in body
        for shown in ("(u1099)", "(u2)", "(u3)"):
            assert shown in body
        full = render.full_list(START, w)
        assert "(u5508)" in full and "(u11132)" in full
        assert sorted(x["id"] for x in render.select(w)[2]) == ["119-hr-11132", "119-hr-5508"]
    finally:
        topics.use("congress-ai")
    assert render.list_only_rule(bill(5508, "substantial part", ["FOIA"], quote=EXEMPT)) is False   # other topics: no rule


# ---------------------------------------------------------------- each nominee once per email

HSGAC = ("Hearings to examine the nominations of Michael LoSapio, of New Jersey, to be Director of the Cybersecurity and "
         "Infrastructure Security Agency, Department of Homeland Security, Michael Chamberlain, of Virginia, to be Director of "
         "the Office of Government Ethics, Mark Priebe, of Virginia, to be Inspector General, Department of Education, Dennis "
         "Kirk, of Virginia, to be Inspector General, Department of the Interior, and Robert Steinau, of Maryland, to be "
         "Inspector General, National Aeronautics and Space Administration.")
ENERGY = ("Hearings to examine the nominations of Dennis Kirk, of Virginia, to be Inspector General, Department of the "
          "Interior, and Toby Deen, of Colorado, to be an Assistant Secretary of Energy (Hydrocarbons and Geothermal Energy).")
HELP = ("Business meeting to consider the nominations of Mark Priebe, of Virginia, to be Inspector General, Department of "
        "Education, Michael Doyle, of Pennsylvania, to be a Member of the Occupational Safety and Health Review Commission, "
        "and Catherine Eschbach, of Texas, to be General Counsel of the Equal Employment Opportunity Commission.")
MARKUP = ("Business meeting to consider S.5239, to ensure that nitrile glove procurements comply with the requirements of "
          "the Make PPE in America Act, S.4631, to ensure that whistleblowers, including contractors, are protected from "
          "retaliation, and the nominations of Michael Chamberlain, of Virginia, to be Director of the Office of Government "
          "Ethics, Dennis Kirk, of Virginia, to be Inspector General, Department of the Interior, and Mark Priebe, of "
          "Virginia, to be Inspector General, Department of Education.")
FEC = "Hearings to examine the nominations of Ashley Stow, of Texas, and Andrew Woodson, of Virginia, both to be a Member of the Federal Election Commission."
FEC_MARKUP = "Business meeting to consider the nominations of Ashley Stow, of Texas, and Andrew Woodson, of Virginia, both to be a Member of the Federal Election Commission."


def _nominee_week():
    return wk(meetings=[meeting(1, HSGAC, labels=("Ethics, financial disclosure and stock trading",)),
                        meeting(2, ENERGY, date="2026-11-18", committee="Senate Energy and Natural Resources",
                                summary="Examines the nomination of Dennis Kirk, alongside an Energy nominee."),
                        meeting(3, HELP, date="2026-11-18", committee="Senate Health, Education, Labor, and Pensions"),
                        meeting(4, FEC, date="2026-11-17", centrality="main subject", labels=("Campaign-finance disclosure",),
                                committee="Senate Rules and Administration")],
              upcoming=[meeting(5, MARKUP, date="2026-12-01", upcoming=True),
                        meeting(6, FEC_MARKUP, date="2026-12-01", upcoming=True, centrality="main subject",
                                labels=("Campaign-finance disclosure",), committee="Senate Rules and Administration")])


def test_a_kept_meeting_is_never_dropped_for_naming_nominees_named_above():
    # Nov 30, 2026: the Dec 1 Senate Rules markup of the two FEC nominees vanished from Coming up, and Kirk's hearing
    # at Energy and Priebe's at HELP from the sections, because a line above had named the same people
    topics.use("congress-transparency")
    try:
        w = _nominee_week()
        body = render.body(START, w)
        for m in ("(m1)", "(m2)", "(m3)", "(m4)", "(m5)", "(m6)"):
            assert m in body, m                                      # every meeting Claude kept has its line
        assert body.count("Michael Chamberlain") == 1                # a line with other news leaves named ones out
        cu = body.split("## Coming up")[1]
        assert "Markup including S. 4631 ([Senate markup](m5))" in cu   # the rest of the meeting stays
        assert "S. 5239" not in body                                  # the glove bill is judged on its own words
        # the full list keeps every meeting whole, and marks what the email showed
        full = render.full_list(START, w)
        for m in ("(m1)", "(m2)", "(m3)", "(m4)"):
            assert m in full
        assert full.count("Dennis Kirk") >= 3
        assert "in the email" in full.split("(m5)")[1].split("\n")[0]
        assert "not in the email" not in full.split("(m6)")[1].split("\n")[0]
    finally:
        topics.use("congress-ai")


def test_a_meeting_that_leads_names_its_nominees_first():
    topics.use("congress-transparency")
    try:
        w = _nominee_week()
        w["meetings"][3]["verdict"]["centrality"] = "substantial part"   # the FEC hearing can no longer lead
        hs = w["meetings"][0]
        hs["verdict"]["centrality"] = "main subject"
        body = render.body(START, w)
        assert "(m1)" in top_line(body) and "Dennis Kirk" in top_line(body)
    finally:
        topics.use("congress-ai")


def test_a_meeting_with_new_nominees_keeps_only_those():
    topics.use("congress-transparency")
    try:
        w = _nominee_week()
        w["meetings"] = [w["meetings"][2], w["meetings"][0]]   # HELP (Priebe) first
        w["meetings"][0]["verdict"]["centrality"] = "main subject"
        w["meetings"][0]["verdict"]["topics"] = ["Ethics, financial disclosure and stock trading"]
        w["meetings"][0]["verdict"]["summary"] = "Considers an inspector general nomination and others."
        body = render.body(START, w)
        assert body.count("Mark Priebe") == 1 and body.count("Dennis Kirk") == 1
        hs_line = next(l for l in body.split("\n") if "(m1)" in l)
        assert "Mark Priebe" not in hs_line and "Michael Chamberlain" in hs_line
    finally:
        topics.use("congress-ai")


def test_no_nominees_no_change():
    m = meeting(1, "Hearings to examine artificial intelligence in the federal government.",
                labels=("AI in government",), summary="Examines how agencies buy and use AI tools.")
    seen = set()
    assert render.nominee_view(m, {}, seen) == (True, frozenset()) and seen == set()


def test_full_list_judges_a_markup_bill_on_its_own_words():
    topics.use("congress-transparency")
    try:
        full = render.full_list(START, _nominee_week()).split("## Coming up")[1]
        line = next(l for l in full.split("\n") if "(m5)" in l)
        assert "S. 4631" in line and "S. 5239" not in line
    finally:
        topics.use("congress-ai")


def test_transparency_quote_names_the_subject_not_a_side_detail():
    # dry run, week of Nov 23, 2026, with the capacity labels merged in: twice Claude quoted H.R. 11142's fee rule ("A
    # Member of Congress may not pay any of the fees under this section by using amounts from the following sources:"),
    # which no label's check accepts, so the Stop Insider Trading Act lost its label and left the email
    q = topics.get("congress-transparency").QUOTE_RULE
    assert "in words that name its subject" in q and "not a side detail" in q


def test_ethics_label_accepts_the_senate_prediction_market_rule():
    # CRS R48641 (Nov 19, 2026), dry run with the merged labels: Claude quoted S.Res. 708's ban on prediction-market
    # trading, which the screen counts as ethics but the label check did not, so the report lost its label
    from congress_ai import classify
    topics.use("congress-transparency")
    try:
        q = ("708 (as amended), which amends Rule XXXVII of the Standing Rules of the Senate to prohibit Senators, Senate "
             "officers, and Senate employees from participating in prediction markets.")
        assert classify.check_labels(["Ethics, financial disclosure and stock trading"], q, "") == (
            ["Ethics, financial disclosure and stock trading"], [])
    finally:
        topics.use("congress-ai")


def _classify_one(monkeypatch, slug, item, labels, quote):
    from types import SimpleNamespace as NS
    from congress_ai import classify
    verdict = NS(id=item["id"], keep=True, centrality="main subject", quote=quote, what_it_does="",
                 topics=[NS(label=l, confidence="high") for l in labels])
    fake = NS(stop_reason="end_turn", parsed_output=NS(verdicts=[verdict]),
              usage=NS(input_tokens=10, output_tokens=10, cache_read_input_tokens=0))
    monkeypatch.setattr(classify, "_call", lambda prompt: fake)
    topics.use(slug)
    try:
        classify.classify([item], cap=1.0)
    finally:
        topics.use("congress-ai")
    return item["verdict"]


FEE = "A Member of Congress may not pay any of the fees under this section by using amounts from the following sources:"


def test_a_bill_whose_quote_backs_no_label_is_checked_on_its_title(monkeypatch):
    # H.R. 11142, dry run for the week of Nov 23, 2026
    bill_ = {"id": "119-hr-11142", "kind": "bill", "title": "Stop Insider Trading Act", "source": "Stop Insider Trading Act\n\n" + FEE}
    v = _classify_one(monkeypatch, "congress-transparency", bill_, ["Ethics, financial disclosure and stock trading"], FEE)
    assert v["topics"] == ["Ethics, financial disclosure and stock trading"] and v["labels_checked_on"] == "title"
    assert v["quote"] == FEE                                             # the quote is still Claude's
    # a speech or a report is not checked on its title; nor is a bill in a topic without label_check_title
    speech_ = {**bill_, "id": "CREC-x", "kind": "record"}
    assert _classify_one(monkeypatch, "congress-transparency", speech_, ["Ethics, financial disclosure and stock trading"], FEE)["topics"] == []
    assert not topics.get("congress-ai").LABEL_CHECK_TITLE
    ai_bill = {"id": "119-hr-1", "kind": "bill", "title": "Artificial Intelligence Act", "source": "Artificial Intelligence Act\n\n" + FEE}
    assert _classify_one(monkeypatch, "congress-ai", ai_bill, ["AI and frontier models"], FEE)["topics"] == []


def test_a_meeting_lead_does_not_repeat_its_line_and_hearings_are_in_date_order():
    # Nov 16 transparency: "...: Hearing on nominations of Ashley Stow and Andrew Woodson to be Members of the Federal
    # Election Commission (...). Hearing on nominations of Ashley Stow and Andrew Woodson to be members of the ..."
    topics.use("congress-transparency")
    try:
        w = _nominee_week()
        fec = w["meetings"][3]
        fec["verdict"]["summary"] = render.meeting_desc(fec).replace("Members", "members") + "."
        body = render.body(START, w)
        top = top_line(body)
        assert top.endswith("([Senate nomination hearing](m4)).") and top.count("Ashley Stow") == 1, top
        fec["verdict"]["summary"] = "Weighs two FEC nominees as the commission lacks a quorum."
        assert render.body(START, w).split("\n")[2].endswith("Weighs two FEC nominees as the commission lacks a quorum.")
        # Hearings and markups: Nov 18, Nov 18, Nov 19 (it listed Nov 19 first)
        sec = body.split("## Hearings and markups")[1].split("##")[0]
        assert [l.split(" · ")[1] for l in sec.splitlines() if l.startswith("- ")] == ["Nov 18", "Nov 18", "Nov 19"]
    finally:
        topics.use("congress-ai")
