import datetime as dt
import re

from topic_mail import checks, how_url

from congress_ai import classify, render, topics

START = dt.date(2026, 11, 16)
QUOTE = "an entity in a critical infrastructure sector shall report covered cyber incidents to the Agency"


def item(kind, centrality="main subject", topics=("Critical-infrastructure cybersecurity",), **kw):
    base = {"kind": kind, "id": kw.get("id", "x"), "title": "Sample Act", "groups": ["cyber_ci"],
            "verdict": {"status": "kept", "topics": list(topics), "centrality": centrality,
                        "quote": kw.pop("quote", QUOTE), "quote_from": "claude",
                        "summary": kw.pop("summary", "Requires critical infrastructure owners to report cyber attacks to CISA.")}}
    base.update(kw)
    return base


def bill(n, section="moved", centrality="main subject", actions=None, **kw):
    return item("bill", centrality=centrality, id=f"119-hr-{n}", label=f"H.R. {n}", url=f"https://www.congress.gov/bill/119th-congress/house-bill/{n}",
                section=section, sponsor="Rep. Kat Cammack (R-FL)", introduced="2026-11-17" if section == "new" else "2025-01-03",
                week_actions=actions if actions is not None else [{"date": "2026-11-18", "text": "Referred to the Subcommittee on Things."}],
                title=kw.pop("title", f"Act {n}"), **kw)


PASSED = [{"date": "2026-11-19", "text": "Passed/agreed to in Senate: Passed Senate with an amendment by Yea-Nay Vote. 62 - 33."},
          {"date": "2026-11-19", "text": "Passed Senate with an amendment by Yea-Nay Vote. 62 - 33. Record Vote Number: 270."},
          {"date": "2026-11-18", "text": "Cloture on the measure invoked in Senate by Yea-Nay Vote. 65 - 31. Record Vote Number: 268. (CR S5736)"},
          {"date": "2026-11-16", "text": "Considered by Senate."}]
REPORTED = [{"date": "2026-11-18", "text": "Committee on Commerce, Science, and Transportation. Ordered to be reported with an amendment in the nature of a substitute favorably."},
            {"date": "2026-11-20", "text": "Placed on Senate Legislative Calendar under General Orders. Calendar No. 728."}]
RECEIVED = [{"date": "2026-11-18", "text": "Received in the Senate."}]


def speech(i, centrality="main subject", inserted=False, title="AI CHIPS", **kw):
    kw.setdefault("speaker", {"label": "Sen. Charles E. Schumer (D-NY)", "inserted": inserted})
    return item("record", centrality=centrality, id=f"CREC-{i}", title=title, date="2026-11-20", chamber="SENATE",
                cite="172 Cong. Rec. S1", url="https://www.govinfo.gov/x", **kw)


def week():
    return {"bills": [bill(2347, centrality="passing mention", actions=PASSED, title="Tax Act"),
                      bill(3741, actions=REPORTED, title="Biosecurity Act"),
                      bill(11064, section="new")],
            "meetings": [item("meeting", id="meeting-house-1", date="2026-11-19", type="Hearing", status="Scheduled",
                              committees=["Homeland Security Committee"], chamber="House", url="https://www.congress.gov/event/x",
                              title="Securing critical infrastructure")],
            "record": [speech(1)]}


# 1. link text is only a short identifier

def test_links_are_short_identifiers_never_titles():
    body = render.body(START, week())
    texts = re.findall(r"\[([^\]]+)\]\(", body)
    assert texts and all(re.fullmatch(r"(?:H\.R\.|S\.) \d+|(?:House|Senate) (?:hearing|markup|nomination hearing|meeting)|"
                                      r"Congressional Record|How this is made|Code|full list", t) for t in texts), texts


# 2. titles capped, long meeting titles replaced by what's in scope

def test_titles_are_capped_at_a_word():
    long = "To amend the Homeland Security Act of 2002 to establish within the Cybersecurity and Infrastructure Security Agency the National Cyber and AI Investigations Board"
    t = render.truncate(long)
    assert len(t) <= render.TITLE_MAX and t.endswith("…") and not t[:-1].endswith(" ")


def test_long_meeting_titles_become_the_in_scope_items():
    m = {"title": ("Business meeting to consider S.69, to amend the Communications Act of 1934 to address content moderation, "
                   "S.3301, to prohibit purchases of certain semiconductor manufacturing equipment from foreign entities of "
                   "concern, S.3741, to require the Secretary of Commerce to improve nucleic acid synthesis security, and the "
                   "nominations of Leslie Becera, of Virginia, to be an Assistant Secretary of Transportation."),
         "type": "Open Business Meeting", "chamber": "Senate"}
    d = render.meeting_desc(m, {"S. 3741": "Biosecurity Modernization and Innovation Act of 2026"})
    assert d == "Markup including S. 3741"   # only bills Claude kept; no titles in the markup line
    d = render.meeting_desc(m, {})
    assert d.startswith("Markup including S. 3301") and "S. 3741" in d and "S. 69" not in d   # none kept: screen hits
    n = {"title": ("Hearings to examine the nominations of Michael LoSapio, of New Jersey, to be Director of the Cybersecurity "
                   "and Infrastructure Security Agency, Department of Homeland Security, Robert Steffens, of Texas, to be a "
                   "Governor of the United States Postal Service."), "type": "Open Hearing", "chamber": "Senate"}
    assert render.meeting_desc(n).startswith("Nomination hearing including Michael LoSapio to be Director of the Cybersecurity")
    assert "Steffens" not in render.meeting_desc(n)
    assert render.meeting_link_text(n) == "Senate nomination hearing"


# 3. Record titles in sentence case

def test_record_titles_in_sentence_case():
    assert render.nice_case("AI CHIPS") == "AI chips"
    assert render.nice_case("Introduction Of Bills And Joint Resolutions") == "Introduction of bills and joint resolutions"
    assert render.nice_case("CALLING FOR FEDERAL EMPLOYEE PAY RAISE") == "Calling for federal employee pay raise"
    assert render.nice_case("SURVIVOR JUSTICE TAX PREVENTION ACT--Continued") == "Survivor Justice Tax Prevention Act — continued"
    assert render.nice_case("AI Chips (Executive Session)") == "AI chips (executive session)"
    assert render.nice_case("Beyond Go-Live: VA electronic health record modernization") == "Beyond Go-Live: VA electronic health record modernization"


def test_record_headings_keep_bill_names_and_proper_adjectives():
    # 2026-11-30: "Settlement agreement information database act of 2026" (House, Nov 18) and "Bipartisan american
    # affordability and jobs act of 2026" in the posted editions
    assert render.nice_case("SETTLEMENT AGREEMENT INFORMATION DATABASE ACT OF 2026") == (
        "Settlement Agreement Information Database Act of 2026")
    assert render.nice_case("BIPARTISAN AMERICAN AFFORDABILITY AND JOBS ACT OF 2026") == (
        "Bipartisan American Affordability and Jobs Act of 2026")
    assert render.nice_case("BIPARTISAN AMERICAN AFFORDABILITY AND JOBS ACT OF 2026--Continued") == (
        "Bipartisan American Affordability and Jobs Act of 2026 — continued")
    # a bill's name inside a longer heading: written as the week's bill writes it
    assert render.nice_case("CONSIDERATION OF THE NO SECRET DEALS ACT OF 2026 IN COMMITTEE", ["No Secret Deals Act of 2026"]) == (
        "Consideration of the No Secret Deals Act of 2026 in committee")
    # proper nouns and adjectives are never lowercased; "United States" and "Social Security" only as a pair
    assert render.nice_case("PROTECTING AMERICAN WORKERS FROM CHINESE AI") == "Protecting American workers from Chinese AI"
    assert render.nice_case("THE UNITED STATES POSTAL SERVICE") == "The United States postal service"
    assert render.nice_case("SOCIAL SECURITY FAIRNESS") == "Social Security fairness"
    assert render.nice_case("BORDER SECURITY") == "Border security"


def test_a_name_after_nomination_of_is_written_as_the_person_writes_it():
    # Nov 2026: "Nomination of Michael LoSAPIO"; Congress.gov's meeting title spells the nominee "Michael LoSapio"
    assert render.nice_case("NOMINATION OF MICHAEL LoSAPIO") == "Nomination of Michael LoSapio"
    assert render.nice_case("NOMINATION OF JOHN McCAIN") == "Nomination of John McCain"
    assert render.nice_case("TRIBUTE TO PATRICK O'NEILL") == "Tribute to Patrick O'Neill"
    assert render.nice_case("NOMINATION OF FERNANDO CAMPOAMOR-SANCHEZ") == "Nomination of Fernando Campoamor-Sanchez"
    assert render.nice_case("CONFIRMING MICHAEL LoSAPIO").endswith(" LoSapio")   # outside a name lead too


# 4. plain-English actions

def test_actions_in_plain_english():
    p = lambda t, **kw: render.plain_action({"text": t, **kw})  # noqa: E731
    assert p("Passed Senate without amendment by Unanimous Consent. (consideration: CR S5701; text: CR S5701)") == "Passed the Senate by unanimous consent"
    assert p("Passed Senate with an amendment by Yea-Nay Vote. 62 - 33. Record Vote Number: 270.") == "Passed the Senate with changes, 62–33"
    assert p("Cloture on the measure invoked in Senate by Yea-Nay Vote. 65 - 31. Record Vote Number: 268. (CR S5736)") == "Senate voted 65–31 to end debate"
    assert p(REPORTED[0]["text"]) == "Approved by Senate Commerce, with changes"
    assert p("Reported (Amended) by the Committee on Education and Workforce. H. Rept. 119-887.") == \
        "Reported by House Education and Workforce (H. Rept. 119-887)"
    assert p("Ordered to be Reported by Unanimous Consent.", committee="Natural Resources Committee", committee_code="hsii00") == \
        "Approved by House Natural Resources"
    assert p("On motion to suspend the rules and pass the bill, as amended Agreed to by voice vote. (text: CR H6262-6264)") == "Passed the House by voice vote"
    assert p("Message on Senate action sent to the House.") == "Senate formally notified the House of its action on the bill"
    assert p("Motion by Senator Thune to commit to Senate Committee on Finance with instructions (SA 6888) fell when cloture was invoked.") is None
    assert p("Some new kind of action (consideration: CR S1). Calendar No. 12.") == "Some new kind of action"


def test_at_most_two_actions_and_no_bookkeeping():
    b = bill(1, actions=PASSED)
    shown = [render.plain_action(a) for a in render.top_actions(b)]
    assert shown == ["Senate voted 65–31 to end debate", "Passed the Senate with changes, 62–33"]
    body = render.body(START, {"bills": [b], "meetings": [], "record": []})
    for junk in ("Passed/agreed to in", "Record Vote Number", "Calendar No.", "consideration: CR", "in the nature of a substitute"):
        assert junk not in body
    rep = [render.plain_action(a) for a in render.top_actions(bill(2, actions=REPORTED))]
    assert rep == ["Approved by Senate Commerce, with changes"]   # calendar dropped


# 5. the lead says something newsworthy

def test_lead_is_newsworthy_main_subject():
    body = render.body(START, week())
    assert body.split("\n")[2] == ("[H.R. 3741](https://www.congress.gov/bill/119th-congress/house-bill/3741), Biosecurity Act "
                                   "from Rep. Kat Cammack (R-FL), was approved by Senate Commerce with changes "
                                   "on Nov 18. Requires critical infrastructure owners to report cyber attacks to CISA.")
    assert "Tax Act" not in body and "Also mentioned" not in body   # passing mentions are only in the full list
    assert "Tax Act" in render.full_list(START, week())


def test_no_description_no_lead_and_no_full_entry():
    b = bill(9237, actions=PASSED, quote="Department of Veterans Affairs reduction in force notice requirement.", summary=None)
    assert not render.can_lead(b) and not render.featurable(b)
    featured, also, _ = render.select({"bills": [b], "meetings": [], "record": []})
    assert featured == [] and also == [b]
    nt = bill(5794, section="new", summary=None, has_text=False, title="A bill to ensure merit-based promotions")
    wk = {"bills": [nt], "meetings": [], "record": []}
    # no checked sentence, but the official purpose says what it does: shown, in Congress's words
    assert "Ensures merit-based promotions." in render.body(START, wk)


def test_description_line_comes_before_quote_and_redundant_quote_dropped():
    b = bill(11114, section="new", summary="Lets the new museum hire staff outside the usual competitive-service rules.",
             quote="such additional employees may be appointed without regard to the provisions of title 5 governing appointments in the competitive service")
    block = render.featured_block(b, 2026, {})[0].split("\n")
    assert block[1].strip() == "Lets the new museum hire staff outside the usual competitive-service rules."
    assert len(block) == 2
    same = bill(1, summary="Requires critical infrastructure owners to report cyber attacks.",
                quote="critical infrastructure owners shall report cyber attacks")
    assert render.quote_shown(same) is None


def test_received_or_calendar_alone_cannot_lead():
    wk = {"bills": [bill(9237, actions=RECEIVED), bill(11042, section="new")], "meetings": [], "record": []}
    assert render.body(START, wk).split("\n")[2].startswith("New this week: [H.R. 11042](")
    wk = {"bills": [bill(9237, actions=RECEIVED)], "meetings": [], "record": []}
    assert render.body(START, wk).startswith("## Bills that moved")


# 6. quotes that restate the title, or are headings, are not shown

def test_title_restatements_and_headings_not_shown():
    assert render.quote_shown(bill(1, title="GITS Act", quote="To direct the Bureau of Labor Statistics to report on the usage of artificial intelligence in the workplace.")) is None
    assert render.quote_shown(bill(2, title="Sample Act", quote="A bill to ensure merit-based promotions, and for other purposes.")) is None
    assert render.quote_shown(bill(3, quote="WASTEWATER SURVEILLANCE FOR PATHOGEN DETECTION.")) is None
    m = item("meeting", title="Beyond Go-Live: VA Electronic Health Record Modernization Status Update",
             quote="Beyond Go-Live: VA Electronic Health Record Modernization Status Update")
    assert render.quote_shown(m) is None
    assert render.quote_shown(bill(4)) == QUOTE
    for heading in ("Department of Veterans Affairs reduction in force notice requirement.",
                    "Data Center Community Assistance Program.", "Chief Artificial Intelligence Officer of the Intelligence Community."):
        assert render.quote_shown(bill(5, quote=heading)) is None, heading
    assert render.quote_shown(bill(6, quote="We must--we must--pass bipartisan export control bills.")) is not None


# 7. labels after the quote; "..., other" not shown

def test_email_shows_description_but_no_quote_and_no_labels():
    body = render.body(START, week())
    assert QUOTE not in body and "Requires critical infrastructure owners" in body
    assert "Critical-infrastructure cybersecurity" not in body
    full = render.full_list(START, week())
    assert QUOTE in full and "Critical-infrastructure cybersecurity" in full


def test_failed_quote_keeps_item_out_of_the_email():
    b = bill(9, title="Failed Quote Act")
    b["verdict"]["quote_from"] = "screen"
    featured, also, list_only = render.select({"bills": [b], "meetings": [], "record": []})
    assert featured == [] and also == [] and list_only == [b]


# 8. no Also mentioned section: passing mentions and fallbacks are only in the full list

def test_no_also_mentioned_section():
    wk = {"bills": [bill(1, section="new", centrality="passing mention"), bill(2, centrality="passing mention", actions=PASSED),
                    bill(3741, actions=REPORTED, title="Biosecurity Act")], "meetings": [], "record": []}
    body = render.body(START, wk)
    assert "Also mentioned" not in body and "[H.R. 1]" not in body and "[H.R. 2]" not in body
    full = render.full_list(START, wk)
    assert "H.R. 1" in full and "H.R. 2" in full

# 9. procedural and passing Record sections stay out of the email; a speech under a generic heading is judged on
#    what it says, with the heading left out; floor text of a listed bill is deduped, a speech about it is not

def test_procedural_and_passing_record_sections_only_in_full_list():
    procedural = [speech(i, title=t) for i, t in enumerate(
        ["INTRODUCTION OF BILLS AND JOINT RESOLUTIONS", "EXECUTIVE COMMUNICATIONS, ETC.", "PRAYER", ""])]
    empire = speech(50, centrality="passing mention", title="THE EMPIRE IS STRIKING BACK")
    empire["verdict"]["summary"] = "Warns FISA reauthorization may ride along on an omnibus."
    wk = {"bills": [], "meetings": [], "record": procedural + [empire, speech(51)]}
    featured, also, list_only = render.select(wk)
    assert [x["id"] for x in featured] == ["CREC-51"] and also == []
    body = render.body(START, wk)
    assert "Introduction of bills" not in body and "FISA" not in body and "Prayer" not in body
    assert "FISA" in render.full_list(START, wk)


def test_generic_headings_and_amendments_are_judged_on_content():
    rec = [speech(1, title="LEGISLATIVE SESSION"), speech(2, title="HONORING MARY TURNER"),
           speech(3, title="RECOGNIZING THE DEATH OF JOHN DAVISON \"JAY\" ROCKEFELLER IV"),
           speech(4, title="Text of Senate Amendment 7021"), speech(5, title="HONORING A RETIRING STAFFER", centrality="passing mention")]
    for r, w in zip(rec, ["chips", "deepfakes", "biosecurity", "quantum", "satellites"]):
        r["verdict"]["summary"] = f"On {w}."
    featured, _, _ = render.select({"bills": [], "meetings": [], "record": rec})
    assert [x["id"] for x in featured] == ["CREC-1", "CREC-2", "CREC-3", "CREC-4"]
    lines = [render.record_line(x, 2026) for x in rec]
    assert lines[0].startswith("Sen. Charles E. Schumer (D-NY), Senate floor, Nov 20 ([Congressional Record]")
    assert "Mary Turner" not in lines[1] and "Rockefeller" not in lines[2]
    assert ": Senate Amendment 7021 (" in lines[3]


def test_record_heading_shown_only_when_it_describes_the_speech():
    """GPO heads a section with the business before the Senate; a speech under it can be about anything (Nov 19,
    2026: Sen. Whitehouse on NEPA and Sen. Ricketts on AI chips under 'Survivor justice tax prevention act')."""
    def sp(i, title, summary, **kw):
        x = speech(i, title=title, **kw)
        x["verdict"]["summary"] = summary
        return x
    ricketts = sp(1, "SURVIVOR JUSTICE TAX PREVENTION ACT--Continued",
                  "Warns in a floor speech that China wants U.S. advanced AI chips.")
    whitehouse = sp(2, "SURVIVOR JUSTICE TAX PREVENTION ACT",
                    "Floor speech explaining BAAJA's NEPA changes, including exemptions for small and retrofit projects.")
    chips = sp(3, "AI Chips (Executive Session)", "Criticizes approval of chip sales to Chinese companies.")
    cyber = sp(4, "NATIONAL CYBER DIRECTOR (Executive Session)", "Criticizes the firing of the National Cyber Director.")
    lee = sp(5, "BIPARTISAN AMERICAN AFFORDABILITY AND JOBS ACT OF 2026",
             "Explains section 2107 requiring FERC to make data centers pay grid interconnection costs.")
    lee_cont = sp(6, "BIPARTISAN AMERICAN AFFORDABILITY AND JOBS ACT OF 2026--Continued", lee["verdict"]["summary"])
    meetings = sp(7, "SENATE COMMITTEE MEETINGS", "Lists meetings on chipmaking equipment.", speaker=None)
    baaja = ["Bipartisan American Affordability and Jobs Act of 2026"]
    line = lambda x, bills=(): render.record_line(x, 2026, bills)   # noqa: E731
    assert line(ricketts).startswith("Sen. Charles E. Schumer (D-NY), Senate floor, Nov 20 ([Congressional Record]")
    assert "Survivor" not in line(ricketts) and "Survivor" not in line(whitehouse)
    assert ": AI chips (executive session) (" in line(chips)
    assert ": National cyber director (executive session) (" in line(cyber)
    assert "Bipartisan" not in line(lee)                          # names no listed bill, shares no word: left out
    assert ": Bipartisan American Affordability and Jobs Act of 2026 (" in line(lee, baaja)
    assert "Bipartisan" not in line(lee_cont, baaja)              # 'continued': the debate under it ranges widely
    assert line(meetings).startswith("Senate floor, Nov 20: Senate committee meetings (")   # no speaker: its own heading
    # Extensions of Remarks are printed, not given on the floor ("Extensions of Remarks floor", Nov 24, 2026)
    ext = {**ricketts, "chamber": "EXTENSIONS", "speaker": {"label": "Rep. Jodey C. Arrington (R-TX)", "inserted": True}}
    assert line(ext).startswith("Rep. Jodey C. Arrington (R-TX) (printed in the Record), Extensions of Remarks, Nov 20 (")
    # the email and the full list both follow the rule
    b = bill(2347, title=baaja[0])
    wk = {"bills": [b], "meetings": [], "record": [whitehouse, lee]}
    for text in (render.body(START, wk), render.full_list(START, wk)):
        assert "Survivor" not in text and ": Bipartisan American Affordability and Jobs Act of 2026 (" in text


def test_passing_chips_mention_in_a_speech_is_full_list_only():
    """Rep. Hoyer, Nov 19, 2026: one line recalling the CHIPS Act in a speech on leadership. The CHIPS rule (never a
    passing mention) is for bills; a speech that names it in passing stays out of the email."""
    chips = ("CHIPS Act and chip manufacturing",)
    hoyer = speech(1, title="LESSONS IN LEADERSHIP", centrality="substantial part", topics=chips)
    hoyer["speaker"] = {"label": "Rep. Steny H. Hoyer (D-MD)", "inserted": False}
    hoyer["verdict"].update(summary="Recalls enactment of the bipartisan CHIPS and Science Act among past accomplishments.",
                            centrality_claude="substantial part")
    hoyer["passages"] = [{"text": "We enacted the American Rescue Plan to lift us out of the pandemic."},
                         {"text": "We enacted the bipartisan CHIPS and Science Act to reinvigorate American manufacturing."}]
    sustained = speech(2, title="CHIPS FUNDING", centrality="substantial part", topics=chips)
    sustained["verdict"]["summary"] = "Defends CHIPS Act grants to chip plants in Ohio."
    sustained["passages"] = [{"text": "The CHIPS Act grant to Intel in Ohio is working."},
                             {"text": "Clawbacks of semiconductor awards would cost jobs."}]
    promoted = speech(3, title="DATA CENTERS", centrality="substantial part")
    promoted["verdict"]["centrality_claude"] = "passing mention"
    cbill = bill(5, centrality="substantial part", topics=chips)
    cbill["verdict"]["centrality_claude"] = "passing mention"   # a CHIPS funding line in a bill: still promoted
    assert render.passing_speech(hoyer) and render.passing_speech(promoted)
    assert not render.passing_speech(sustained) and not render.passing_speech(cbill)
    wk = {"bills": [cbill], "meetings": [], "record": [hoyer, sustained, promoted]}
    featured, _, _ = render.select(wk)
    assert {x["id"] for x in featured} == {"119-hr-5", "CREC-2"}
    body, full = render.body(START, wk), render.full_list(START, wk)
    assert "Hoyer" not in body and "Hoyer" in full


def test_speech_about_a_listed_bill_is_shown_when_it_adds_something():
    b = bill(2347, title="Bipartisan American Affordability and Jobs Act of 2026",
             summary="Creates a Data Center Community Assistance Program and promotes AI tools for permitting reviews.")
    lee = speech(7, title="BIPARTISAN AMERICAN AFFORDABILITY AND JOBS ACT OF 2026")
    lee["verdict"]["summary"] = "Explains section 2107 requiring FERC to make data centers pay their interconnection costs."
    assert not render.record_bill_dup(lee, [b])
    passed = speech(8, title="BIPARTISAN AMERICAN AFFORDABILITY AND JOBS ACT OF 2026")
    passed["verdict"]["summary"] = "Creates a Data Center Community Assistance Program and promotes AI tools for permitting."
    assert render.record_bill_dup(passed, [b])


def test_record_floor_text_of_a_listed_bill_is_deduped():
    b = bill(3296, title="Improving Access to Workers’ Compensation for Injured Federal Workers Act of 2025")
    r1 = speech(1, title="IMPROVING ACCESS TO WORKERS' COMPENSATION FOR INJURED FEDERAL WORKERS ACT OF 2025")
    sres = item("bill", id="119-sres-961", label="S.Res. 961", url="u", section="new", title="A resolution on FEMA",
                introduced="2026-11-19", week_actions=[])
    r2 = speech(2, title="SENATE RESOLUTION 961--EXPRESSING THE SENSE OF THE SENATE THAT FEMA")
    assert render.record_bill_dup(r1, [b]) and render.record_bill_dup(r2, [sres])
    assert not render.record_bill_dup(speech(3), [b, sres])


# 10. labels must be supported by the quote (VA EHR is IT modernization, not "AI in government")

def test_ehr_modernization_is_not_ai_in_government():
    ok, bad = classify.check_labels(["AI in government"],
                                    "the current and future path of VA's electronic health record modernization program", "X")
    assert ok == [] and bad == ["AI in government"]
    ok, _ = classify.check_labels(["AI in government"], "agencies' use of artificial intelligence to process claims", "X")
    assert ok == ["AI in government"]
    from congress_ai import topics
    assert "Federal IT modernization" not in topics.get("congress-ai").LABELS
    assert "only when AI is involved" in topics.get("congress-ai").KEEP_RULE


def test_items_without_a_checked_label_stay_out_of_the_email():
    m = item("meeting", id="m1", title="Beyond Go-Live: VA EHR status", topics=[], date="2026-11-19", type="Hearing",
             chamber="House", url="u", summary="Reviews the VA electronic health record rollout.")
    featured, also, list_only = render.select({"bills": [], "meetings": [m], "record": []})
    assert featured == [] and also == [] and list_only == [m]


# kept from before

def test_no_counts_in_subject_or_headings():
    body = render.body(START, week())
    for line in body.splitlines():
        if line.startswith("#"):
            assert not re.search(r"\d", line), line


def test_members_labelled_and_one_line_footer():
    body = render.body(START, week())
    assert "Rep. Kat Cammack (R-FL)" in body and "Sen. Charles E. Schumer (D-NY)" in body
    assert not checks.footer_problems(body, how_url("congress-ai"), "https://github.com/abigailhaddad/congress-ai-weekly", claude=True)
    # the full list is linked once, on the line that says how many items the email leaves out (Abigail, Dec 2, 2026)
    lines = [l for l in body.split("\n") if "lists/" in l]
    n = len(render.full_list_ids(week()) - render.email_ids(week()))
    assert n > 0 and lines == [f"{n} more {'item' if n == 1 else 'items'} from the week {'is' if n == 1 else 'are'} in the [full list]"
                                f"(https://github.com/abigailhaddad/congress-ai-weekly/blob/main/lists/congress-ai/{START}.md)."]


def test_no_he_she_or_advice_in_template_text():
    assert not re.search(r"\b(he|she|you should|we recommend)\b", render.body(START, week()), re.I)


def test_full_list_has_everything_kept():
    t = render.full_list(START, week())
    for n in ("H.R. 2347", "H.R. 3741", "H.R. 11064", "Congressional Record"):
        assert n in t


def test_no_cap_and_significance_order():
    wk = {"bills": [bill(i, section="new") for i in range(1, 20)] + [bill(500, actions=PASSED)] +
                   [bill(100 + i, centrality="passing mention") for i in range(15)],
          "meetings": [], "record": [speech(i) for i in range(6)]}
    for r, w in zip(wk["record"], ["chips", "deepfakes", "biosecurity", "quantum", "satellites", "elections"]):
        r["verdict"]["summary"] = f"On {w}."              # six different speeches, not one printed six times
    for i, b in enumerate(wk["bills"][:19]):
        b["verdict"]["summary"] = f"Bill number {i} does its own thing."   # 19 different bills (merge_versions joins word-for-word twins)
    featured, also, _ = render.select(wk)
    assert len(featured) == 19 + 1 + 6 and len(also) == 15
    assert featured[0]["id"] == "119-hr-500"


def test_explored_items_unmarked_in_email_but_marked_in_full_list():
    x = bill(77, explored_in_email=True, pool="broad")
    wk = {"bills": [bill(3741, actions=REPORTED, title="Biosecurity Act"), x], "meetings": [], "record": []}
    body = render.body(START, wk)
    assert "outside the usual search" not in body.lower() and "H.R. 77" in body
    assert not body.startswith("H.R. 77")
    assert "found outside the usual search" in render.full_list(START, wk)


def test_speaker_needs_a_name_party_and_state():
    from congress_ai import run
    g = {"text": "  AI Chips\n\n  Mr. President, now on AI chips to China and export controls.",
         "members": [{"parsed": None, "bioguide": "X1", "name": None, "party": None, "state": None, "chamber": "H", "role": "SPEAKING"}]}
    it = {"verdict": {"status": "kept", "quote": "now on AI chips to China and export controls"}, "granule": g}
    run.attribute(it)
    assert "speaker" not in it


def test_example_edition_post_for_the_hub(tmp_path):
    from topic_mail import posts
    body = render.body(START, week())
    p = posts.write_post(tmp_path, "AI news", "congress-ai", "2026-11-16", render.subject(START, week(), use_model=False)[0], body, example=True)
    text = p.read_text()
    assert p.as_posix().endswith("posts/congress-ai/2026-11-16.md")
    front, rest = text.split("---\n", 2)[1], text.split("---\n", 2)[2]
    assert "example: true" in front and "[Example]" not in front
    assert rest.strip() == body.strip()                     # no note in the body
    assert "example" not in posts.write_post(tmp_path, "T", "congress-ai", "2026-11-23", "S", "b").read_text().split("---")[1]


def test_publish_example_uses_the_approved_draft_exactly():
    from congress_ai import run
    drafts = [{"subject": "[Example] AI news in Congress: week of Nov 16–22",
               "body": "<!-- buttondown-editor-mode: fancy -->Approved body.", "status": "draft"}]
    finder = lambda tag, ed: drafts if (tag, ed) == ("AI news", "congress-ai-2026-11-16-example") else []
    assert run.approved_example("AI news", "congress-ai", START, finder=finder) == \
        ("AI news in Congress: week of Nov 16–22", "Approved body.")
    import pytest
    with pytest.raises(SystemExit):
        run.approved_example("AI news", "congress-ai", START, finder=lambda tag, ed: [])


def test_publish_example_without_week_uses_last_full_week(monkeypatch, tmp_path):
    # Regression: with no --week, main() read as_of before setting it and crashed.
    from congress_ai import run
    seen = {}
    def fake_approved(tag, slug, start, finder=None, former=()):
        seen["start"] = start
        return "Subject", "Body."
    monkeypatch.setattr(run, "approved_example", fake_approved)
    monkeypatch.setattr(run.posts, "write_post", lambda *a, **k: tmp_path / "post.md")
    assert run.main(["--topic", "congress-ai", "--publish-example", "--as-of", "2026-11-24T12:00:00Z"]) == 0
    assert seen["start"] == START


def test_edition_is_unique_per_topic():
    # the Federal Register email sends to the same tag the same week: the slug keeps their editions apart
    from congress_ai import run, topics
    eds = {run.edition(s, START) for s in topics.MODULES} | {run.edition(s, START, example=True) for s in topics.MODULES}
    assert len(eds) == 2 * len(topics.MODULES)
    assert run.edition("congress-ai", START) == "congress-ai-2026-11-16"
    assert run.edition("congress-ai", START, example=True) == "congress-ai-2026-11-16-example"
    for s in topics.MODULES:
        assert not run.edition(s, START).startswith("fr-")


def test_tag_strings():
    from congress_ai import topics
    assert {s: (topics.get(s).TAG, topics.get(s).FORMER_TAGS) for s in topics.MODULES} == {
        "congress-ai": ("AI news", ("AI: Congress", "AI news in Congress")),
        "congress-workforce": ("Federal workforce", ("Federal workforce: Congress", "Federal workforce in Congress")),
        "congress-permitting": ("Permitting reform", ("Permitting reform: Congress",)),
        "congress-nuclear": ("Nuclear energy", ("Nuclear energy: Congress",)),
        "congress-transparency": ("Transparency, ethics and congressional capacity", ("Government transparency and ethics",))}


class FakeButtondown:
    """find_edition's matching: a draft's metadata topic and edition, both exact."""
    def __init__(self, drafts):
        self.drafts = drafts

    def __call__(self, tag, ed):
        return [d for d in self.drafts if d["metadata"] == {"topic": tag, "edition": ed}]


def _draft(topic, ed, body):
    return {"subject": "[Example] S", "body": body, "status": "draft", "metadata": {"topic": topic, "edition": ed}}


def test_approved_example_finds_old_and_new_edition_formats():
    from congress_ai import run, topics
    import pytest
    t = topics.get("congress-ai")
    find = lambda drafts: run.approved_example(t.TAG, t.SLUG, START, finder=FakeButtondown(drafts), former=t.FORMER_TAGS)[1]
    assert find([_draft("AI news", "congress-ai-2026-11-16-example", "new")]) == "new"
    assert find([_draft("AI news in Congress", "2026-11-16-example", "old name, old format")]) == "old name, old format"
    assert find([_draft("AI: Congress", "2026-11-16-example", "middle name, old format")]) == "middle name, old format"
    assert find([_draft("AI: Congress", "congress-ai-2026-11-16-example", "middle name, new format")]) == "middle name, new format"
    p = topics.get("congress-permitting")
    assert run.approved_example(p.TAG, p.SLUG, START, former=p.FORMER_TAGS, finder=FakeButtondown(
        [_draft("Permitting reform: Congress", "2026-11-16-example", "permitting")]))[1] == "permitting"
    with pytest.raises(SystemExit):     # one under each name: ambiguous, nothing is guessed
        find([_draft("AI news", "congress-ai-2026-11-16-example", "a"), _draft("AI news in Congress", "2026-11-16-example", "b")])


def test_approved_example_never_picks_up_a_federal_register_draft():
    # same tag, same week: the Federal Register email's drafts carry its slug in the edition, or (old format) its own
    # former tag names, which are not this topic's
    from congress_ai import run, topics
    import pytest
    t = topics.get("congress-ai")
    fr = [_draft("AI news", "fr-ai-2026-11-16-example", "fr new"),
          _draft("AI news", "2026-11-16-example", "old format under the shared tag"),
          _draft("AI: Federal Register", "2026-11-16-example", "fr old"),
          _draft("AI news in the Federal Register", "2026-11-16-example", "fr old name")]
    with pytest.raises(SystemExit):
        run.approved_example(t.TAG, t.SLUG, START, finder=FakeButtondown(fr), former=t.FORMER_TAGS)
    mine = _draft("AI news", "congress-ai-2026-11-16-example", "mine")
    assert run.approved_example(t.TAG, t.SLUG, START, finder=FakeButtondown(fr + [mine]), former=t.FORMER_TAGS)[1] == "mine"
    for s in topics.MODULES:
        names = {topics.get(s).TAG, *topics.get(s).FORMER_TAGS}
        assert not any("Federal Register" in n for n in names)


def test_description_is_checked_against_the_text():
    src = ("National Museum of American LGBTQI+ History and Culture. such additional employees may be appointed without "
           "regard to the provisions of title 5 governing appointments in the competitive service. Department of Veterans Affairs.")
    ok = lambda s, t="X": classify.check_summary(s, src, t)[0]  # noqa: E731
    assert ok("Lets the new museum hire staff outside the usual competitive-service rules.")
    assert ok("Requires the VA to give notice before layoffs.")                      # VA = Veterans Affairs, in the text
    assert not ok("Lets the museum hire 40 staff outside competitive-service rules.")  # 40 is not in the text
    assert not ok("Lets the Smithsonian hire staff outside competitive-service rules.")  # Smithsonian is not in the text
    assert not ok("Ensures merit-based promotions.", "Merit-Based Promotions Act")
    assert ok("Ensures merit-based promotions.", "A bill to ensure merit-based promotions, and for other purposes.")  # official title: fine
    assert classify.check_summary("Examines cybersecurity challenges for small business contractors.", "cybersecurity small business contractors",
                                  "Examining Cybersecurity Challenges for Small Business Contractors", "meeting")[0]
    assert classify.check_summary("Directs CDC to run wastewater surveillance.", "Centers for Disease Control and Prevention wastewater", "X")[0]
    assert classify.check_summary("Warns of AI-enabled threats.", "artificial intelligence threats", "X")[0]
    assert not ok(" ".join(["word"] * 26))
    assert classify.check_summary("Records OPM's telework report.", "Office of Personnel Management telework report", "X")[0]
    assert classify.check_summary("Urges a pay raise, citing DOGE-driven shortages.", "DOGE cuts and pay raise", "X")[0]



def test_official_titles_are_not_shown_short_titles_are():
    off = bill(5781, section="new", title="A bill to require the Director of the Office of Personnel Management to carry out a research program",
               summary="Requires OPM to run a research program testing modernized position classification.")
    line = render.bill_line(off, 2026)
    assert line.startswith("[H.R. 5781](") and "A bill to" not in line and "Rep. Kat Cammack (R-FL) · introduced Nov 17" in line
    assert render.lead([off]) == ("New this week: [H.R. 5781](https://www.congress.gov/bill/119th-congress/house-bill/5781), "
                                  "from Rep. Kat Cammack (R-FL), introduced Nov 17. Requires OPM to run a research program "
                                  "testing modernized position classification.")
    short = bill(5776, section="new", title="Parental Bereavement Leave Expansion Act of 2026")
    assert "Parental Bereavement Leave Expansion Act of 2026" in render.bill_line(short, 2026)
    passing = bill(1672, section="new", centrality="passing mention", title="Recognizing violence against women in politics")
    assert "Recognizing" not in render.body(START, {"bills": [passing], "meetings": [], "record": []})
    assert render.short_title({"title": "To direct the Secretary of Energy to develop a website"}) == ""



def test_lead_item_is_not_repeated_below():
    for wk in (week(), {"bills": [bill(11042, section="new"), bill(11114, section="new")], "meetings": [], "record": []}):
        body = render.body(START, wk)
        head, _, lead, rest = body.split("\n", 3)
        assert head == "## Top item"
        lead_ids = set(re.findall(r"\[((?:H\.R\.|S\.) \d+)\]", lead))
        rest_ids = set(re.findall(r"\[((?:H\.R\.|S\.) \d+)\]", rest))
        assert lead_ids and not (lead_ids & rest_ids), (lead_ids, rest_ids)


# Coming up

import datetime as _dt


def upcoming_meeting(i, date, status="Scheduled", centrality="main subject"):
    return item("meeting", id=f"meeting-senate-{i}", title="Hearings to examine CHIPS Act implementation", date=date,
                type="Hearing", status=status, chamber="Senate", committees=["Senate Commerce, Science, and Transportation"],
                url="https://www.congress.gov/event/x", upcoming=True, centrality=centrality,
                summary="Examines how Commerce is spending CHIPS Act manufacturing funds.")


def upcoming_floor(n, week="2026-11-30"):
    return item("bill", id=f"floor-119-s-{n}", bill_key=f"119-s-{n}", label=f"S. {n}", title="Workers Act",
                url=f"https://www.congress.gov/bill/119th-congress/senate-bill/{n}", section="upcoming", floor_week=week,
                upcoming=True, week_actions=[], summary="Lets physician assistants certify federal workers' injury claims.")


AS_OF = _dt.datetime(2026, 11, 24, 21, 0, tzinfo=_dt.timezone.utc)


def test_coming_up_lists_future_scheduled_items_one_line_each():
    wk = {**week(), "upcoming": [upcoming_meeting(1, "2026-12-02"), upcoming_floor(3296)], "as_of": AS_OF}
    body = render.body(START, wk)
    cu = body.split("## Coming up")[1].split("Written with Claude")[0]
    assert "- Wed Dec 2 · Senate Commerce · Hearing on CHIPS Act implementation" in cu
    assert "[Senate hearing](https://www.congress.gov/event/x)" in cu
    assert "- Week of Nov 30 · House floor · [S. 3296](" in cu
    assert body.index("## Coming up") < body.index("Written with Claude")


def test_past_or_canceled_meetings_never_show_and_empty_section_is_omitted():
    wk = {**week(), "upcoming": [upcoming_meeting(1, "2026-11-24"),                       # the send day itself: not upcoming
                                 upcoming_meeting(2, "2026-11-20"),                       # past
                                 upcoming_meeting(3, "2026-12-02", status="Canceled"),
                                 upcoming_meeting(4, "2026-12-03", status="Postponed"),
                                 upcoming_meeting(5, "2026-12-03", centrality="passing mention")], "as_of": AS_OF}
    assert "Coming up" not in render.body(START, wk)


def test_coming_up_floor_bill_already_shown_above_keeps_its_line_without_the_description():
    # Nov 16 workforce: S. 3296, the top item, was on the House floor schedule for the week of Nov 30 and nothing in
    # the email said so; its floor item had no label, which also kept it out
    wk = {**week(), "upcoming": [upcoming_floor(3741)], "as_of": AS_OF}
    wk["upcoming"][0]["bill_key"] = "119-hr-3741"   # the same bill is in this week's sections
    wk["upcoming"][0]["verdict"]["topics"] = []
    cu = render.body(START, wk).split("## Coming up")[1].split("Written with Claude")[0]
    assert cu.strip().split("\n\n")[0] == "- Week of Nov 30 · House floor · [S. 3741](https://www.congress.gov/bill/119th-congress/senate-bill/3741) Workers Act"
    wk["upcoming"][0]["bill_key"] = "119-s-1"       # not above: its own verdict decides, as before
    assert "Coming up" not in render.body(START, wk)


def test_a_moved_bill_whose_only_action_is_the_senate_message_gets_a_line():
    # H.R. 2347, week of Nov 23, 2026: its only action was "Message on Senate action sent to the House." (Nov 24), and the
    # AI, permitting and nuclear emails listed it under Bills that moved with no line under it
    b = bill(2347, actions=[{"date": "2026-11-24", "text": "Message on Senate action sent to the House."}], title="Jobs Act")
    body = render.body(START, {"bills": [b], "meetings": [], "record": []})
    assert "Nov 24: Senate formally notified the House of its action on the bill" in body
    # with a real action the same week, the message is left out
    b = bill(2347, actions=PASSED + [{"date": "2026-11-20", "text": "Message on Senate action sent to the House."}])
    assert [render.plain_action(a) for a in render.top_actions(b)] == [
        "Senate voted 65–31 to end debate", "Passed the Senate with changes, 62–33"]


def test_a_bill_renamed_on_the_floor_has_its_floor_title_and_no_description():
    # H.R. 185, week of Nov 30, 2026: on the House schedule as "Epstein Files Transparency Act II, as amended"; on
    # Congress.gov it is still McGovern's 2025 "Responsible Legislating Act", whose text the emails described.
    # Judged on the floor title alone (week.collect_upcoming), it is kept without a summary, quote or label.
    x = upcoming_floor(185)
    x.update({"id": "floor-119-hr-185", "bill_key": "119-hr-185", "label": "H.R. 185", "title": "Epstein Files Transparency Act II",
              "url": "https://www.congress.gov/bill/119th-congress/house-bill/185", "renamed_on_floor": True,
              "congress_gov_title": "Responsible Legislating Act"})
    x["verdict"].update({"summary": "Amends the House Code of Official Conduct to bar disclosing whistleblowers' identities.",
                         "topics": [], "quote_from": "screen"})
    wk = {**week(), "upcoming": [x], "as_of": AS_OF}
    cu = render.body(START, wk).split("## Coming up")[1].split("Written with Claude")[0]
    assert cu.strip().split("\n\n")[0] == ("- Week of Nov 30 · House floor · [H.R. 185](https://www.congress.gov/bill/119th-congress/house-bill/185) "
                          "Epstein Files Transparency Act II")
    full = render.full_list(START, wk).split("## Coming up")[1]
    assert "Congress.gov's title: “Responsible Legislating Act”" in full and "Code of Official Conduct" not in full
    x["verdict"]["centrality"] = "passing mention"
    assert "Coming up" not in render.body(START, wk)


def test_refresh_drops_a_meeting_canceled_before_send(monkeypatch):
    from congress_ai import week as weekmod
    from congress_common import congress as sources
    wk = {**week(), "upcoming": [upcoming_meeting(9, "2026-12-02")], "as_of": AS_OF}
    monkeypatch.setattr(sources, "meeting_detail_fresh", lambda m: {"meetingStatus": "Canceled"})
    assert weekmod.refresh_upcoming(wk) == ["meeting-senate-9: Scheduled -> Canceled"]
    assert "Coming up" not in render.body(START, wk)



def test_joint_hearing_listed_once_and_quoted_titles_cleaned():
    a = upcoming_meeting(1, "2026-12-02")
    b = upcoming_meeting(2, "2026-12-02")
    for x in (a, b):
        x["title"] = "“Defend, Detect, Disclose: Responding to AI-Enabled Cyber Incidents”"
    b["committees"] = ["House Oversight Subcommittee on Cybersecurity"]
    wk = {**week(), "upcoming": [a, b], "as_of": AS_OF}
    cu = render.body(START, wk).split("## Coming up")[1]
    assert cu.count("Defend, Detect, Disclose") == 1 and "“" not in cu
    assert render.meeting_desc({"title": "Oversight hearings to examine United States export controls."}) == \
        "Oversight hearing on United States export controls"



def test_full_list_records_coming_up_with_as_of_and_status():
    wk = {**week(), "upcoming": [upcoming_meeting(1, "2026-12-02"), upcoming_meeting(3, "2026-12-02", status="Canceled")],
          "as_of": AS_OF}
    full = render.full_list(START, wk).split("## Coming up")[1]
    assert "as of 2026-11-24 16:00 EST" in full
    assert "status: Scheduled · in the email" in full and "status: Canceled · not in the email" in full



def test_coming_up_short_committee_names_and_no_restated_description():
    assert render.committee_short("House Oversight and Government Reform Subcommittee on Economic Growth, Energy Policy, "
                                  "and Regulatory Affairs") == ("House Oversight", True)
    assert render.committee_short("Senate Banking, Housing, and Urban Affairs") == ("Senate Banking", False)
    assert render.committee_short("Senate Aging (Special)") == ("Senate Aging", False)
    assert render.committee_short("Senate Health, Education, Labor, and Pensions") == ("Senate HELP", False)
    a, b = upcoming_meeting(1, "2026-12-02"), upcoming_meeting(2, "2026-12-02")
    for x in (a, b):
        x["title"] = "Defend, Detect, Disclose: Responding to AI-Enabled Cyber Incidents"
        x["chamber"] = "House"
        x["committees"] = ["House Oversight and Government Reform Subcommittee on Cybersecurity, Information Technology, "
                           "and Government Innovation"]
        x["verdict"]["summary"] = "Examines how to defend against, detect and disclose cyber incidents enabled by AI."
    c = upcoming_meeting(3, "2026-12-03")
    c["title"] = "Oversight hearings to examine United States export controls."
    c["committees"] = ["Senate Banking, Housing, and Urban Affairs"]
    c["verdict"]["summary"] = "Holds oversight hearings on United States export controls."
    cu = render.body(START, {**week(), "upcoming": [a, b, c], "as_of": AS_OF}).split("## Coming up")[1].split("Written")[0]
    assert ("- Wed Dec 2 · House Oversight (joint subcommittee hearing) · Defend, Detect, Disclose: Responding to "
            "AI-Enabled Cyber Incidents ([House hearing](") in cu
    assert "Hearing:" not in cu and "Subcommittee on" not in cu
    assert "- Thu Dec 3 · Senate Banking · Oversight hearing on United States export controls ([Senate hearing](" in cu
    assert "Holds oversight hearings" not in cu                     # description restated the title: dropped
    assert "Examines how to defend" not in cu                       # same


def test_committee_table_covers_congress_gov_list_and_every_entry_shortens():
    from congress_common import committees
    for code, chamber, name, short in committees.TABLE:
        meeting_name = re.sub(r" Committee$", "", name)
        meeting_name = meeting_name if chamber == "Joint" else f"{chamber} {meeting_name}"
        assert render.committee_short(meeting_name) == (short, False), meeting_name
        assert render.committee_short(f"{meeting_name} Subcommittee on Oversight") == (short, True), meeting_name
        assert render.committee_short(f"{chamber} {name}") == (short, False), name
    expect = {"House Ways and Means": "House Ways and Means", "House Energy and Commerce": "House Energy and Commerce",
              "House Education and Workforce": "House Education and Workforce",
              "House Oversight and Government Reform": "House Oversight", "Senate Aging (Special)": "Senate Aging",
              "Senate Intelligence (Select)": "Senate Intelligence",
              "Senate Health, Education, Labor, and Pensions": "Senate HELP",
              "Senate Commerce, Science, and Transportation": "Senate Commerce",
              "House Judiciary Select Subcommittee to Investigate the Remaining Questions Surrounding January 6, 2021":
                  "House Judiciary"}
    for name, short in expect.items():
        assert render.committee_short(name)[0] == short, name


def test_committee_curly_apostrophe():
    assert render.committee_short("House Veterans\u2019 Affairs") == ("House Veterans' Affairs", False)


def test_unknown_committee_shown_in_full():
    name = "House Select Committee on Something New, Created Next Year"
    assert render.committee_short(name) == (name, False)
    assert render.committee_short("Judiciary Subcommittee on Courts") == ("Judiciary Subcommittee on Courts", False)


def test_past_meeting_description_dropped_when_it_restates_the_title():
    m = upcoming_meeting(9, "2026-11-19")
    m.update(upcoming=False, title="Hearings to examine the nominations of Michael LoSapio, of New York, to be Director of "
             "the Cybersecurity and Infrastructure Security Agency, Department of Homeland Security, and others")
    m["verdict"]["summary"] = ("Examines nominations including Michael LoSapio to be Director of the Cybersecurity and "
                               "Infrastructure Security Agency.")
    out = render.featured_block(m, 2026, {})
    assert len(out) == 1 and "Examines nominations" not in out[0] and "LoSapio" in out[0]
    m["verdict"]["summary"] = "Examines how Commerce is spending CHIPS Act manufacturing funds and plant delays."
    m["title"] = "Hearings to examine CHIPS Act implementation"
    assert "Examines how Commerce" in render.featured_block(m, 2026, {})[0]


def test_hearings_section_and_lead_use_short_committee_names():
    m = upcoming_meeting(5, "2026-11-18")
    m.update(upcoming=False, title="Protecting Main Street, Securing America: Examining Cybersecurity Challenges",
             committees=["House Small Business Subcommittee on Contracting and Infrastructure"], chamber="House")
    line = render.meeting_line(m, 2026)
    assert "· House Small Business (subcommittee) (" in line and "Contracting and Infrastructure" not in line
    m["committees"] = ["Senate Commerce, Science, and Transportation"]
    assert "· Senate Commerce (" in render.meeting_line(m, 2026)
    assert render.committees_shown(["Senate Commerce, Science, and Transportation", "Senate Finance"]) == \
        "Senate Commerce; Senate Finance"
    m["committees"] = ["House Small Business Subcommittee on Contracting and Infrastructure"]
    assert render.lead([m], 2026).startswith("A House Small Business subcommittee held a hearing on Nov 18")
    m["committees"] = ["Senate Commerce, Science, and Transportation"]
    assert render.lead([m], 2026).startswith("Senate Commerce held a hearing on Nov 18")


def test_full_list_keeps_congress_gov_committee_names():
    m = upcoming_meeting(5, "2026-11-18")
    m.update(upcoming=False, committees=["House Small Business Subcommittee on Contracting and Infrastructure"])
    assert "House Small Business Subcommittee on Contracting and Infrastructure" in render.meeting_line(m, 2026, full_names=True)


def test_same_amendment_printed_again_is_shown_once():
    rec = [speech(1, title="Text of Senate Amendment 7015"), speech(2, title="TEXT OF AMENDMENTS"),
           speech(3, title="Text of Senate Amendment 7024")]
    rec[2]["verdict"]["summary"] = "Bars data centers from public lands managed by the Interior Department."
    featured, _, list_only = render.select({"bills": [], "meetings": [], "record": rec})
    assert [x["id"] for x in featured] == ["CREC-1", "CREC-3"] and [x["id"] for x in list_only] == ["CREC-2"]


def test_bill_without_a_checked_sentence_says_what_it_does_from_its_official_purpose():
    assert render.purpose_description("A bill to require the Securities and Exchange Commission to issue rules relating "
                                      "to the use of artificial intelligence by public companies, and for other purposes.") == \
        "Requires the Securities and Exchange Commission to issue rules relating to the use of artificial intelligence by public companies."
    assert render.purpose_description("A bill to amend the Internal Revenue Code of 1986 to extend the advanced manufacturing "
                                      "investment credit.") == \
        "Amends the Internal Revenue Code of 1986 to extend the advanced manufacturing investment credit."
    assert render.purpose_description("To modify the process, and for other purposes.") == "Modifies the process."
    assert render.purpose_description("Stealth Bot Prohibition Act") is None
    b = bill(5785, section="new", summary=None, title="A bill to require the SEC to issue rules on AI, and for other purposes.")
    featured, _, _ = render.select({"bills": [b], "meetings": [], "record": []})
    assert featured == [b] and b["verdict"]["summary"] == "Requires the SEC to issue rules on AI."


def test_core_ai_label_wins_a_tie_for_the_top_item():
    # same centrality and same action: the label priority decides, and the core AI label comes first
    bio = bill(3741, actions=REPORTED, title="Biosecurity Act", topics=("Biosecurity and DNA synthesis",))
    ai = bill(3742, actions=REPORTED, title="Frontier AI Act", topics=("AI and frontier models",))
    assert render.lead_key(bio)[:2] == render.lead_key(ai)[:2] and render.order_key(bio)[:2] == render.order_key(ai)[:2]
    for featured in ([bio, ai], [ai, bio]):
        assert render.lead_item(featured) is ai
    wk = {"bills": [bio, ai], "meetings": [], "record": []}
    assert render.select(wk)[0] == [ai, bio]
    assert render.body(START, wk).split("\n")[2].startswith("[H.R. 3742]")


# amendment lines and "TEXT OF AMENDMENTS" sets (permitting and AI, Nov 16, 2026)

def on(day, x):
    x["date"] = day
    return x


def amendment(i, number, date="2026-11-16", summary=None, info=True, **kw):
    a = {"number": str(number), "chamber": "SENATE", "name": "Ruben Gallego", "surname": "GALLEGO", "bill": "S. 4784"}
    return on(date, speech(i, title=f"Text of Senate Amendment {number}", speaker=None, amendments_in=[str(number)],
                           **({"amendment": a} if info else {}),
                           summary=summary or f"Bars the Defense Department from leasing land for data centers ({number}).", **kw))


def test_an_amendment_line_says_whose_it_is_and_which_bill():
    # "Senate floor, Nov 16: Senate Amendment 7021" said neither; the text opens "SA 7021. Mr. GALLEGO submitted an
    # amendment intended to be proposed by him to the bill S. 4784"
    assert render.record_line(amendment(1, 7021), 2026).startswith(
        "Senate floor, Nov 16: Sen. Ruben Gallego's amendment to S. 4784 ([Congressional Record]")
    no_name = amendment(2, 7021)
    no_name["amendment"]["name"] = None                  # GovInfo gave no name: the surname as printed, in name case
    assert "Sen. Gallego's amendment to S. 4784" in render.record_line(no_name, 2026)
    assert "Senate Amendment 7021" in render.record_line(amendment(3, 7021, info=False), 2026)   # no bill found


def test_real_amendment_text_gives_the_sponsor_and_the_bill():
    from congress_ai import sources, week as wk_
    g = {"title": "Text of Senate Amendment 7021", "granule_class": "SENATE",
         "members": [{"parsed": "Mr. GALLEGO", "name": "Ruben Gallego", "bioguide": "G000574"}],
         "text": ("\n  SA 7021. Mr. GALLEGO submitted an amendment intended to be proposed \nby him to the bill S. 4784, to "
                  "authorize appropriations for fiscal year \n2027 for military activities of the Department of Defense; "
                  "which was ordered to lie on the table; as follows:\n\n     SEC. 2873. PROHIBITION.\n")}
    assert wk_.amendment_fields(g) == {"amendments_in": ["7021"], "amendment": {
        "number": "7021", "chamber": "SENATE", "name": "Ruben Gallego", "surname": "GALLEGO", "bill": "S. 4784"}}
    lee = ("  SA 7022. Mr. LEE (for himself, Mr. Heinrich, Mrs. Capito, and Mr. \nWhitehouse) submitted an amendment "
           "intended to be proposed to amendment \nSA 6883 proposed by Mr. Thune (for Mrs. Capito (for herself, Mr. Lee, "
           "\nMr. Whitehouse, and Mr. Heinrich)) to the bill H.R. 2347, to amend the \nInternal Revenue Code of 1986; "
           "which was ordered to lie on the table; as follows:\n")
    info = sources.amendment_info({"text": lee, "granule_class": "SENATE", "members": []}, "7022")
    assert info["bill"] == "H.R. 2347" and info["surname"] == "LEE" and info["name"] is None
    merkley = lee.replace("SA 7022. Mr. LEE (for himself, Mr. Heinrich, Mrs. Capito, and Mr. \nWhitehouse)",
                          "SA 7023. Mr. MERKLEY")
    assert sources.amendments_in({"text": "\n                TEXT OF AMENDMENTS\n\n" + lee + "\n" + merkley}) == ["7022", "7023"]


def test_a_set_of_amendments_is_left_out_when_one_it_prints_is_shown_alone():
    # permitting, Nov 17: "Amendments" (the TEXT OF AMENDMENTS set: SA 7022 and 7023) and SA 7022's own section both
    # showed SA 7022
    one = amendment(1, 7022, date="2026-11-17", summary="Requires any federal authorization or permit to be made public.")
    s = on("2026-11-17", speech(2, title="TEXT OF AMENDMENTS", speaker=None, amendments_in=["7022", "7023"],
               summary="Amendments requiring permits be made public and letting staff shortages excuse missed deadlines."))
    other_day = on("2026-11-18", speech(3, title="TEXT OF AMENDMENTS", speaker=None, amendments_in=["7024"],
                       summary="Amendment text limiting court remedies to remand without vacatur."))
    wk = {"bills": [], "meetings": [], "record": [s, one, other_day]}
    featured, _, list_only = render.select(wk)
    assert [x["id"] for x in featured if x["kind"] == "record"] == ["CREC-1", "CREC-3"] and s in list_only
    floor = render.body(START, wk).split("## On the floor")[1]
    assert floor.count("[Congressional Record]") == 2 and "Sen. Ruben Gallego's amendment to S. 4784" in floor


def test_on_the_floor_is_in_date_order():
    # Nov 16 AI email: Nov 16, Nov 19, Nov 20, Nov 20, Nov 20, Nov 16, Nov 19, Nov 18, Nov 17, ...
    xs = [on("2026-11-19", speech(1, title="CHIP EXPORTS", summary="Warns China wants U.S. advanced AI chips.")),
          on("2026-11-16", speech(2, centrality="substantial part", title="DATA CENTERS",
                 summary="Criticizes a permitting bill for easing data center construction.")),
          on("2026-11-20", speech(3, title="AI CHIPS", summary="Criticizes AI chip sales to Chinese companies."))]
    wk = {"bills": [bill(3741, actions=REPORTED, title="Biosecurity Act")], "meetings": [], "record": xs}
    floor = render.body(START, wk).split("## On the floor")[1].split("##")[0]
    days = re.findall(r"Senate floor, (Nov \d+)", floor)
    assert days == ["Nov 16", "Nov 19", "Nov 20"]


# The top item from a House floor vote (2026-12-01): permitting and nuclear, week of Nov 23, had no top item although
# H.R. 2347, in both emails, was on the House schedule for the week of Nov 30 ("Senate amendment to H.R. 2347").

MESSAGE = [{"date": "2026-11-24", "text": "Message on Senate action sent to the House."}]
BAAJA_DESC = ("Overhauls federal permitting, covering programmatic environmental documents, shared categorical exclusions, "
              "judicial review, limits on claims for FAST-41 projects, Clean Water Act and transmission permitting.")


def baaja(**kw):
    kw.setdefault("summary", BAAJA_DESC)
    b = bill(2347, actions=MESSAGE, title="Bipartisan American Affordability and Jobs Act of 2026", **kw)
    b["sponsor"] = "Rep. Lloyd Smucker (R-PA)"
    return b


def baaja_floor(senate_changes=True, **kw):
    x = upcoming_floor(2347)
    x.update({"id": "floor-119-hr-2347", "bill_key": "119-hr-2347", "label": "H.R. 2347",
              "title": "Bipartisan American Affordability and Jobs Act of 2026",
              "url": "https://www.congress.gov/bill/119th-congress/house-bill/2347", "senate_changes": senate_changes,
              "votes_checked": True, **kw})
    x["verdict"]["summary"] = "A different floor-item description that must not be used."
    return x


FLOOR_TOP = ("Coming up: the House floor schedule for the week of Nov 30 lists a vote on the Senate's changes to "
             "[H.R. 2347](https://www.congress.gov/bill/119th-congress/house-bill/2347), Bipartisan American Affordability "
             "and Jobs Act of 2026 from Rep. Lloyd Smucker (R-PA). " + BAAJA_DESC)


def test_a_bill_on_the_house_floor_schedule_leads_when_nothing_from_the_week_can():
    wk = {"bills": [baaja()], "meetings": [], "record": [], "upcoming": [baaja_floor()], "as_of": AS_OF}
    body = render.body(START, wk)
    assert "## Top item\n\n" + FLOOR_TOP in body                 # the bill's own checked description, not the floor item's
    assert "different floor-item description" not in body
    assert "## Bills that moved" not in body                      # the lead is not repeated below
    assert "## Coming up" not in body                             # nor its floor line: the top item says it
    assert render.top_text(START, wk).startswith("Coming up: the House floor schedule for the week of Nov 30 lists a vote "
                                                 "on the Senate's changes to H.R. 2347, Bipartisan")
    # without the floor entry there is no top item, as before
    assert "## Top item" not in render.body(START, {**wk, "upcoming": []})


def test_a_floor_bill_never_displaces_a_real_top_item():
    wk = {"bills": [baaja(), bill(3741, actions=REPORTED, title="Biosecurity Act")], "meetings": [], "record": [],
          "upcoming": [baaja_floor()], "as_of": AS_OF}
    body = render.body(START, wk)
    assert body.split("## Top item\n\n")[1].startswith("[H.R. 3741]")
    assert "## Bills that moved" in body and "[H.R. 2347]" in body.split("## Bills that moved")[1]
    cu = body.split("## Coming up")[1]
    assert "Vote on the Senate's changes to [H.R. 2347]" in cu      # its Coming up line stays
    # a new bill this week leads too (AI, workforce and transparency kept theirs)
    wk["bills"][1] = bill(11157, section="new", title="RSI Safety Act of 2026")
    assert render.body(START, wk).split("## Top item\n\n")[1].startswith("New this week: [H.R. 11157]")


def test_floor_lead_needs_a_bill_in_the_email_that_could_lead_on_its_own_verdict():
    up = [baaja_floor()]
    # the floor entry alone, its bill not in the email: no top item
    assert "## Top item" not in render.body(START, {"bills": [], "meetings": [], "record": [], "upcoming": up, "as_of": AS_OF})
    # a passing mention is not in the email's sections and cannot lead
    wk = {"bills": [baaja(centrality="passing mention")], "meetings": [], "record": [], "upcoming": up, "as_of": AS_OF}
    assert "## Top item" not in render.body(START, wk)
    # no checked description: cannot lead
    b = baaja()
    b["verdict"]["summary"] = None
    b["title"] = "Bipartisan American Affordability and Jobs Act of 2026"
    assert render.floor_lead([b], up) is None
    # renamed on the floor: its stored description is not what the House votes on
    assert render.floor_lead([baaja()], [baaja_floor(renamed_on_floor=True)]) is None


def test_floor_lead_keeps_the_topics_lead_labels():
    topics.use("congress-nuclear")
    try:
        ok = baaja(centrality="substantial part", topics=("Reactor licensing and the NRC",),
                   summary="Amends Atomic Energy Act hearing requirements for Nuclear Regulatory Commission proceedings.")
        assert render.floor_lead([ok], [baaja_floor()])[0] is ok
        other = baaja(centrality="substantial part", topics=("Nuclear, other",))
        assert render.floor_lead([other], [baaja_floor()]) is None   # a label that may not lead still may not
    finally:
        topics.use("congress-ai")


def test_floor_lead_for_a_bill_not_from_the_senate():
    wk = {"bills": [baaja()], "meetings": [], "record": [], "upcoming": [baaja_floor(senate_changes=False)], "as_of": AS_OF}
    assert render.body(START, wk).split("## Top item\n\n")[1].startswith(
        "Coming up: the House floor schedule for the week of Nov 30 lists [H.R. 2347](")


def test_no_floor_top_item_when_the_clerk_could_not_be_read():
    # congress-common votes.py could not read the Clerk's roll calls: the Coming-up line stays, no top item from it
    wk = {"bills": [baaja()], "meetings": [], "record": [], "upcoming": [baaja_floor(votes_checked=False)], "as_of": AS_OF}
    body = render.body(START, wk)
    assert "## Top item" not in body and "## Bills that moved" in body
    assert "Vote on the Senate's changes to [H.R. 2347]" in body.split("## Coming up")[1]
    assert render.subject(START, wk, use_model=False)[0] == topics.active().NAME


def test_floor_top_item_subject_is_fixed_wording_without_a_model_call():
    wk = {"bills": [baaja()], "meetings": [], "record": [], "upcoming": [baaja_floor()], "as_of": AS_OF}
    def no_call(*a):
        raise AssertionError("the model must not be asked")
    subj, rec = render.subject(START, wk, use_model=True, ask_fn=no_call)
    # "... vote on Senate changes to H.R. 2347" is 62 characters, past subject.yaml's 60: the shorter form
    assert subj == "AI news in Congress: House floor schedule lists vote on H.R. 2347"
    assert rec["usd"] == 0.0 and rec["turned_down"] == [] and "no model call" in rec["how"]
    written = subj.split(": ", 1)[1]
    assert len(written) <= 60 and not re.search(r"\b(?:set|will|to vote|scheduled)\b", written)
    # a longer bill number: the shorter form; a bill not from the Senate: 'lists H.R. X'
    assert render.floor_subject({"label": "S. 12"}, {"senate_changes": True}) == \
        "House floor schedule lists vote on Senate changes to S. 12"
    assert render.floor_subject({"label": "H.R. 2347"}, {}) == "House floor schedule lists H.R. 2347"
    wk["upcoming"] = [baaja_floor(senate_changes=False)]
    assert render.subject(START, wk, ask_fn=no_call)[0] == "AI news in Congress: House floor schedule lists H.R. 2347"


def test_a_real_top_item_still_gets_the_model_subject():
    wk = {"bills": [baaja(), bill(3741, actions=REPORTED, title="Biosecurity Act")], "meetings": [], "record": [],
          "upcoming": [baaja_floor()], "as_of": AS_OF}
    seen = []
    def ask(name, top, m):
        seen.append(top)
        return ["Biosecurity Act reported"], 0.001
    subj, rec = render.subject(START, wk, ask_fn=ask)
    assert seen and seen[0].startswith("H.R. 3741") and rec["how"] == "model option, checked"



def test_record_headings_show_the_bills_current_title_not_its_former_one(monkeypatch):
    """Dec 9, 2026: the permitting and nuclear emails showed 'Survivor Justice Tax Prevention Act' (H.R. 2347's title
    when introduced, which GPO still heads the House debate with) and 'H.r. 2347'. The former titles come from
    Congress.gov's title list for each listed bill, not from anything written down."""
    from congress_ai import week
    new = "Bipartisan American Affordability and Jobs Act of 2026"
    rows = {"119-hr-2347": [{"title": new, "type": "Display Title", "version": None},
                            {"title": "Survivor Justice Tax Prevention Act", "type": "Short Title", "version": "IH"},
                            {"title": "To amend the Internal Revenue Code of 1986", "type": "Official Title", "version": "IH"}],
            "119-hr-11": [{"title": "Sample Act", "type": "Display Title", "version": None}]}
    monkeypatch.setattr(week.sources, "bill_title_rows", lambda k: rows[k])
    bills = [bill(2347, title=new), bill(11, title="Sample Act")]
    rule = speech(1, title="PROVIDING FOR CONSIDERATION OF SENATE AMENDMENT TO H.r. 2347, SURVIVOR JUSTICE TAX PREVENTION ACT", speaker=None)
    text = speech(2, title="SURVIVOR JUSTICE TAX PREVENTION ACT", speaker=None)       # the bill's printed text
    other = speech(3, title="AI CHIPS")
    errors = []
    assert week.retitle_record_headings(bills, [rule, text, other], errors) == 2 and not errors
    assert other["title"] == "AI CHIPS" and "heading_as_printed" not in other
    assert text["heading_as_printed"] == "SURVIVOR JUSTICE TAX PREVENTION ACT"
    for x in (rule, text):
        line = render.record_line(x, 2026, [new])
        assert "Survivor" not in line and "Bipartisan American Affordability and Jobs Act of 2026" in line
    assert "H.R. 2347" in render.record_line(rule, 2026, [new])
    # a former title that is another listed bill's current title is never used to repoint a heading
    swap = [bill(1, title="Survivor Justice Tax Prevention Act"), bill(2347, title=new)]
    monkeypatch.setattr(week.sources, "bill_title_rows", lambda k: rows.get(k, []))
    again = speech(4, title="SURVIVOR JUSTICE TAX PREVENTION ACT", speaker=None)
    assert week.retitle_record_headings(swap, [again], []) == 0 and again["title"] == "SURVIVOR JUSTICE TAX PREVENTION ACT"


# --- duplicates from the Dec 7, 2026 week (newsletter review, Dec 21) ---------------------------------------------

def test_amendment_to_a_listed_bill_with_the_same_description_is_not_a_second_line():
    """workforce, Dec 7 week: SA 7045 (the substitute S. 572 passed with) showed as 'Senate floor: Lets Shadow Wolves
    ...' under the S. 572 entry, and the TEXT OF AMENDMENTS set printing it came back once it was dropped. An amendment
    that adds something (SA 7059's FOIA exemption to H.R. 1520) stays."""
    shadow = "Lets Shadow Wolves who complete three years be converted noncompetitively to competitive service."
    b = bill(572, actions=PASSED, title="Shadow Wolves Improvement Act", summary=shadow)
    b["label"], b["id"] = "S. 572", "119-s-572"
    other = bill(1520, actions=PASSED, title="Appropriations Act", summary="Extends stopgap funding for agencies.")
    am = item("record", id="CREC-am", title="Text of Senate Amendment 7045", date="2026-12-07", chamber="SENATE",
              cite="172 Cong. Rec. S6024", url="https://www.govinfo.gov/a", summary="Lets Shadow Wolves be converted noncompetitively to competitive service after three years.",
              amendment={"number": "7045", "chamber": "SENATE", "name": "Bernie Moreno", "surname": "MORENO", "bill": "S. 572"})
    am2 = item("record", id="CREC-am2", title="Text of Senate Amendment 7059", date="2026-12-07", chamber="SENATE",
               cite="172 Cong. Rec. S6174", url="https://www.govinfo.gov/b", summary="Creates a FOIA exemption for agriculture information.",
               amendment={"number": "7059", "chamber": "SENATE", "name": "Joni Ernst", "surname": "ERNST", "bill": "H.R. 1520"})
    aset = item("record", id="CREC-set", title="TEXT OF AMENDMENTS", date="2026-12-07", chamber="SENATE", cite="172 Cong. Rec. S6022",
                url="https://www.govinfo.gov/c", summary="Amendments let Shadow Wolves convert to competitive service.", amendments_in=["7045"])
    featured, _, list_only = render.select({"bills": [b, other], "meetings": [], "record": [am, am2, aset]})
    ids = {x["id"] for x in featured}
    assert "CREC-am" not in ids and "CREC-set" not in ids, ids
    assert "CREC-am2" in ids
    assert {"CREC-am", "CREC-set"} <= {x["id"] for x in list_only}


def test_house_and_senate_versions_and_same_text_bills_get_one_line():
    """congress-ai, Dec 7 week: the CLAIM Act was listed twice (H.R. 11312 and S. 5886); congress-workforce listed
    S. 12 and H.R. 11321 with the same description word for word. One line each, naming the other bill."""
    h = bill(11312, section="new", title="CLAIM Act", summary="Makes AI developers liable for injuries to nonusers.")
    s_ = bill(5886, section="new", title="CLAIM Act", summary="Makes AI developers strictly liable for harms to nonusers.")
    s_.update(label="S. 5886", id="119-s-5886", url="https://www.congress.gov/bill/119th-congress/senate-bill/5886",
              sponsor="Sen. Richard Blumenthal (D-CT)")
    same = "Lets the HHS Secretary convert fellowship graduates to career-conditional appointments."
    a = bill(11321, section="new", title="Health Care Extenders and Improvement Act", summary=same)
    c = bill(12, section="new", title="Pandemic and All-Hazards Preparedness and Response Act", summary=same)
    c.update(label="S. 12", id="119-s-12", url="https://www.congress.gov/bill/119th-congress/senate-bill/12")
    twin = bill(11313, section="new", title="CLAIM Act", summary="Something else entirely about claims.")   # same chamber: two bills
    wk = {"bills": [h, s_, a, c, twin], "meetings": [], "record": []}
    for _ in range(2):                                   # select runs more than once on a week: still one note each
        featured, _, _ = render.select(wk)
    labels = [x["label"] for x in featured]
    assert labels.count("S. 5886") == 0 and labels.count("S. 12") == 0 and "H.R. 11313" in labels, labels
    body = render.body(START, wk)
    assert body.count("senate-bill/5886") == 1 and "Senate version: [S. 5886]" in body, body
    assert body.count("senate-bill/12)") == 1 and "Same provision in [S. 12]" in body, body
    assert body.count(same) == 1


def test_a_bill_printed_in_the_record_is_not_listed_again():
    """Workforce, Dec 23, 2026: H.R. 11467 and H.Res. 1697 each had a second line, "Rep. ... (printed in the Record)"."""
    summ = "Lets the Export-Import Bank's president appoint up to 25 scientific, engineering and professional staff for terms up to 4 years."
    b = bill(11467, section="new", title="To extend the authority of the Export-Import Bank of the United States.", summary=summ)
    text = speech(7, inserted=True, title="EXTENDING AUTHORITY OF THE EXPORT-IMPORT BANK", speaker={"label": "Rep. J. French Hill (R-AR)", "inserted": True},
                  summary="Lets the Export-Import Bank's president appoint up to 25 scientific, engineering and professional experts for terms up to 4 years.")
    featured, _, rest = render.select({"bills": [b], "meetings": [], "record": [text]})
    assert [x["id"] for x in featured] == [b["id"]] and text in rest


def test_a_resolution_sending_a_listed_bill_back_is_not_its_own_item():
    b = bill(2290, actions=PASSED, title="World War II Women's Memorial Location Act", summary="Converts fellowship graduates.")
    r = {**bill(1697, section="new", title="Providing for the concurrence by the House in the Senate amendments to H.R. 2290, with amendments.",
                summary="Adopts House amendments on fellowships."), "label": "H.Res. 1697", "id": "119-hres-1697"}
    featured, _, rest = render.select({"bills": [b, r], "meetings": [], "record": []})
    assert [x["label"] for x in featured] == ["H.R. 2290"] and r in rest
    featured, _, _ = render.select({"bills": [r], "meetings": [], "record": []})
    assert [x["label"] for x in featured] == ["H.Res. 1697"]          # the bill itself isn't listed: the resolution is the news


def test_two_moved_bills_with_the_same_title_and_text_are_one_line():
    """Permitting, Dec 23, 2026: H.R. 6703 and H.R. 9250, both the America the Beautiful Act, in the same words twice."""
    same = dict(title="America the Beautiful Act", summary="Creates new categorical exclusions for deferred maintenance projects.")
    a, b = bill(6703, actions=PASSED, **same), bill(9250, actions=REPORTED, **same)
    wk_ = {"bills": [a, b], "meetings": [], "record": []}
    body = render.body(START, wk_)
    featured, _, rest = render.select(wk_)
    assert len(featured) == 1 and len(rest) == 1
    other = featured[0]["versions"][0]
    line = render.version_text(other, 2026)
    assert line.startswith("Another bill with this title: [H.R. ") and "Nov " in line and body.count(same["summary"]) == 1


def test_printed_text_of_a_bill_the_email_does_not_show_is_kept():
    """Permitting, Dec 23, 2026: H.R. 11424 was a passing mention (full list only); its text in the Record had the one line on it."""
    b = bill(11424, section="new", centrality="passing mention", title="Water Resources Act",
             summary="Applies environmental document requirements to new Army Corps reviews.")
    text = speech(8, inserted=True, title="SAM GRAVES TEXT", speaker={"label": "Rep. Sam Graves (R-MO)", "inserted": True},
                  summary="Applies environmental document requirements to new Army Corps reviews and portal studies.")
    featured, _, _ = render.select({"bills": [b], "meetings": [], "record": [text]})
    assert [x["id"] for x in featured] == [text["id"]]


def test_a_bill_voted_down_says_so():
    """H.R. 11244, Dec 16, 2026: three emails said the House Rules Committee had set its floor debate, not that it lost."""
    acts = [{"date": "2026-11-16", "text": "Rules Committee Resolution H. Res. 1699 Reported to House. Rule provides for consideration of H.R. 11244."},
            {"date": "2026-11-18", "text": "DEBATE - The House resumed debate on H.R. 11244."},
            {"date": "2026-11-18", "text": "On motion to suspend the rules and pass the bill Failed by the Yeas and Nays: (2/3 required): 205 - 216 (Roll no. 366)."},
            {"date": "2026-11-18", "text": "Failed of passage/not agreed to in House On motion to suspend the rules and pass the bill Failed by the Yeas and Nays: (2/3 required): 205 - 216 (Roll no. 366)."}]
    b = bill(11244, actions=acts, title="Defense Act")
    assert render.plain_action(render.top_action(b), b) == "Failed in the House, 205–216"
    body = render.body(START, {"bills": [b], "meetings": [], "record": []})
    assert "ailed in the House, 205–216" in body and "saw" not in body.split("Defense Act")[1][:80]
