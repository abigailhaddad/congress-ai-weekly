import datetime as dt

from congress_ai import classify, explore, render, topics


def test_two_topics_share_the_pipeline_with_their_own_config():
    ai, hi = topics.get("congress-ai"), topics.get("congress-workforce")
    assert ai.TAG == "AI news" and hi.TAG == "Federal workforce"
    assert ai.NAME == "AI news in Congress" and hi.NAME == "Federal workforce in Congress"
    assert set(ai.LABELS) & set(hi.LABELS) == {"Appropriations language"}
    for t in (ai, hi):
        assert set(t.LABEL_PRIORITY) == set(t.LABELS)
        assert set(t.GROUP_LABEL.values()) <= set(t.LABELS)
        assert t.state_path.name == f"{t.SLUG}.json" and t.SLUG in t.list_url("2026-11-16")


def test_hiring_screen_catches_statutory_hiring_language():
    hi = topics.get("congress-workforce")
    s = ("The Secretary may appoint qualified candidates to positions in the Bureau without regard to the provisions "
         "of subchapter I of chapter 33 of title 5, United States Code.")
    assert "authorities" in hi.groups(s)
    assert "schedule_f" in hi.groups("positions placed in Schedule Policy/Career")
    assert not hi.groups("The Administrator shall issue a report on wetlands.")


def test_hiring_labels_checked_against_the_quote():
    topics.use("congress-workforce")
    try:
        ok, bad = classify.check_labels(["Hiring authorities", "Telework and return to office"],
                                        "may appoint, without regard to the provisions of title 5", "X Act")
        assert ok == ["Hiring authorities"] and bad == ["Telework and return to office"]
        ok, _ = classify.check_labels(["Veterans' preference"], "a report on staffing levels", "X")
        assert ok == []
        assert "Hiring authorities" in classify.system_prompt()
        assert "without regard to" in classify.system_prompt()
        m = classify.verdicts_model()
        assert "Hiring authorities" in str(m.model_json_schema())
    finally:
        topics.use("congress-ai")


def _bill(n, centrality, topic_labels, actions):
    return {"kind": "bill", "id": f"119-hr-{n}", "label": f"H.R. {n}", "title": f"Act {n}", "url": "u", "section": "moved",
            "sponsor": "Rep. Kat Cammack (R-FL)", "week_actions": actions,
            "verdict": {"status": "kept", "centrality": centrality, "topics": topic_labels,
                        "quote": "may appoint qualified candidates without regard to section 3309", "quote_from": "claude",
                        "summary": "Lets the agency hire staff outside competitive-service rules."}}


PASSED = [{"date": "2026-11-18", "text": "Passed/agreed to in House: On passage Passed by recorded vote."}]
REPORTED = [{"date": "2026-11-18", "text": "Ordered to be Reported by Unanimous Consent."}]


def test_hiring_lead_can_be_a_hiring_authority_inside_a_big_bill_but_ai_cannot():
    wk = {"bills": [_bill(8800, "substantial part", ["Hiring authorities"], PASSED),
                    _bill(1, "main subject", ["Pay and locality pay"], REPORTED)], "meetings": [], "record": []}
    topics.use("congress-workforce")
    try:
        lead = render.body(dt.date(2026, 11, 16), wk).split("\n")[2]
        assert lead == ("[H.R. 8800](u), Act 8800 from Rep. Kat Cammack (R-FL), passed the House on Nov 18. "
                        "Lets the agency hire staff outside competitive-service rules.")
    finally:
        topics.use("congress-ai")
    wk["bills"][0]["verdict"]["topics"] = ["AI in government"]
    lead = render.body(dt.date(2026, 11, 16), wk).split("\n")[2]
    assert lead.startswith("[H.R. 1](u), Act 1 from Rep. Kat Cammack (R-FL), was approved in committee on Nov 18.")


def test_exploration_seed_differs_by_topic():
    misses = {"bills": [{"id": f"b{i}", "kind": "bill", "source": "personnel employee workforce data model"} for i in range(60)]}
    a = [x["id"] for x in explore.sample(misses, "2026-11-16")]
    topics.use("congress-workforce")
    try:
        b = [x["id"] for x in explore.sample(misses, "2026-11-16")]
        assert explore.log_path().as_posix() == "exploration/congress-workforce/log.csv"
    finally:
        topics.use("congress-ai")
    assert a != b


def test_hiring_screen_skips_common_false_hits():
    hi = topics.get("congress-workforce")
    for s in ("The member serves at will of the Board.", "terminated for cause by the lessor",
              "a summer internship at a local museum", "the suitability of the site for a museum",
              "collective bargaining agreements between franchisors and franchisees"):
        assert not hi.groups(s), s
    assert hi.groups("internships in Federal agencies under the Pathways Programs")


def test_hiring_lead_must_be_about_how_the_government_hires():
    wk = {"bills": [_bill(3296, "main subject", ["Federal workforce, other"], PASSED),
                    _bill(11042, "main subject", ["Layoffs, RIFs and hiring freezes"], REPORTED)], "meetings": [], "record": []}
    topics.use("congress-workforce")
    try:
        assert render.body(dt.date(2026, 11, 16), wk).split("\n")[2].startswith("[H.R. 11042](u), Act 11042 from Rep. Kat Cammack (R-FL), was approved in committee")
        wk["bills"].pop()
        assert render.body(dt.date(2026, 11, 16), wk).startswith("## Bills that moved")   # no hiring change: no lead line
    finally:
        topics.use("congress-ai")


def test_chips_act_is_in_scope_and_never_a_passing_mention():
    ai = topics.get("congress-ai")
    for t in ("funds for the CHIPS for America Fund", "the National Semiconductor Technology Center",
              "clawback of CHIPS incentives", "the advanced manufacturing investment credit under section 48D"):
        assert "chips_act" in ai.groups(t), t
    ok, _ = classify.check_labels(["CHIPS Act and chip manufacturing"], "awards under the CHIPS Act for semiconductor fabs", "X")
    assert ok == ["CHIPS Act and chip manufacturing"]
    assert ai.PROMOTE_LABELS == ("CHIPS Act and chip manufacturing",)
    assert "never a passing mention" in classify.system_prompt()


def test_classify_raises_a_chips_passing_mention_to_substantial(monkeypatch):
    from types import SimpleNamespace as NS
    q = "Of the amounts made available, $500,000,000 shall be for the CHIPS for America Fund for semiconductor incentives."
    item = {"id": "b1", "kind": "bill", "title": "Appropriations Act", "source": "Title. " + q,
            "passages": [{"text": q}]}
    verdict = NS(id="b1", keep=True, centrality="passing mention", quote=q, what_it_does="Funds CHIPS semiconductor incentives.",
                 topics=[NS(label="CHIPS Act and chip manufacturing", confidence="high")])
    fake = NS(stop_reason="end_turn", parsed_output=NS(verdicts=[verdict]),
              usage=NS(input_tokens=10, output_tokens=10, cache_read_input_tokens=0))
    monkeypatch.setattr(classify, "_call", lambda prompt: fake)
    classify.classify([item], cap=1.0)
    assert item["verdict"]["centrality"] == "substantial part"
    assert item["verdict"]["centrality_claude"] == "passing mention"


def test_description_must_name_the_office():
    src = "Smithsonian Institution. The Secretary may appoint employees. Federal Communications Commission"
    ok = lambda s: classify.check_summary(s, src, "X")  # noqa: E731
    assert not ok("Lets the Secretary appoint museum employees.")[0]
    assert "does not say which" in ok("Lets the Secretary appoint museum employees.")[1]
    assert ok("Lets the Smithsonian Secretary appoint museum employees.")[0]
    assert ok("Lets the Secretary of the Smithsonian appoint museum employees.")[0]
    assert not ok("Lets the Commission set rates.")[0]
    assert ok("Lets the Federal Communications Commission set rates.")[0]
    assert not ok("Bars ownership of data centers, with Commission waivers.")[0]
    assert ok("Lets the Smithsonian Secretary hire staff, with Secretary-set pay.")[0]   # named earlier in the sentence


def test_failed_description_gets_one_retry_with_the_reason(monkeypatch):
    from types import SimpleNamespace as NS
    q = "The Secretary of the Smithsonian Institution may appoint additional employees without regard to title 5."
    item = {"id": "b1", "kind": "bill", "title": "Museum Act", "source": "Museum Act. Smithsonian Institution. " + q,
            "passages": [{"text": q}]}
    usage = NS(input_tokens=10, output_tokens=10, cache_read_input_tokens=0)
    def answer(summary):
        v = NS(id="b1", keep=True, centrality="main subject", quote=q, what_it_does=summary,
               topics=[NS(label="AI and frontier models", confidence="low")])
        return NS(stop_reason="end_turn", parsed_output=NS(verdicts=[v]), usage=usage)
    prompts = []
    replies = iter([answer("Lets the Secretary appoint staff outside civil service rules."),
                    answer("Lets the Smithsonian Secretary appoint staff outside civil service rules.")])
    monkeypatch.setattr(classify, "_call", lambda p: (prompts.append(p), next(replies))[1])
    res = classify.classify([item], cap=1.0)
    assert len(prompts) == 2 and "does not say which" in prompts[1] and "opening of the text" in prompts[1]
    assert item["verdict"]["summary"] == "Lets the Smithsonian Secretary appoint staff outside civil service rules."
    assert res["description_retry"] == {"retried": 1, "fixed": 1, "still_failed": 0}
    item.pop("verdict")
    replies = iter([answer("Lets the Secretary appoint staff."), answer("Lets the Secretary appoint staff again.")])
    res = classify.classify([item], cap=1.0)
    assert item["verdict"]["summary"] is None and res["description_retry"]["still_failed"] == 1


def test_item_claude_skipped_is_asked_about_once_more(monkeypatch):
    from types import SimpleNamespace as NS
    topics.use("congress-ai")
    usage = NS(input_tokens=10, output_tokens=10, cache_read_input_tokens=0)
    items = [{"id": f"b{i}", "kind": "bill", "title": f"Act {i}", "source": f"Act {i}. Unrelated text {i}.",
              "passages": [{"text": f"Unrelated text {i}."}]} for i in (1, 2)]
    def answer(ids):
        return NS(stop_reason="end_turn", usage=usage,
                  parsed_output=NS(verdicts=[NS(id=i, keep=False, centrality=None, quote="", what_it_does="", topics=[])
                                             for i in ids]))
    prompts = []
    replies = iter([answer(["b1"]), answer(["b2"])])          # first pass skips b2; the second answers it
    monkeypatch.setattr(classify, "_call", lambda p: (prompts.append(p), next(replies))[1])
    res = classify.classify(items, cap=1.0)
    assert [x["verdict"]["status"] for x in items] == ["dropped", "dropped"]
    assert len(prompts) == 2 and "b2" in prompts[1] and "Act 1" not in prompts[1]
    assert any("asked again: b2" in p for p in res["problems"])
    replies = iter([answer(["b1"]), answer([])])              # skipped twice: stays unreviewed, no third call
    for x in items:
        x.pop("verdict")
    prompts.clear()
    classify.classify(items, cap=1.0)
    assert items[1]["verdict"]["status"] == "unreviewed" and len(prompts) == 2


def test_biosecurity_label_excludes_general_public_health():
    topics.use("congress-ai")
    flu = "Strategies that increase seasonal influenza vaccination rates will also improve pandemic readiness."
    assert classify.check_labels(["Biosecurity and DNA synthesis"], flu, "X")[0] == []
    synth = "gene synthesis screening of orders and customers is immediately needed to mitigate risk"
    assert classify.check_labels(["Biosecurity and DNA synthesis"], synth, "X")[0] == ["Biosecurity and DNA synthesis"]
    assert "Not general public health, vaccine, influenza or pandemic-preparedness programs" in \
        topics.get("congress-ai").LABELS["Biosecurity and DNA synthesis"][0]



def test_workforce_lead_can_be_pay_or_telework():
    topics.use("congress-workforce")
    try:
        pay = _bill(5, "main subject", ["Pay and locality pay"], PASSED)
        pay["verdict"]["summary"] = "Raises federal civilian pay by 4 percent in 2027."
        tele = _bill(6, "main subject", ["Telework and return to office"], REPORTED)
        tele["verdict"]["summary"] = "Requires agencies to report telework participation."
        other = _bill(7, "main subject", ["Federal workforce, other"], PASSED)
        assert render.lead([pay, tele]).startswith("[H.R. 5](u)")          # passage outranks committee approval
        assert render.lead([tele]).startswith("[H.R. 6](u)")
        assert render.lead([other]) == ""                                  # 'other' still can't lead
        assert topics.active().TAG == "Federal workforce"
        assert "Benefits and leave" in topics.active().LEAD_LABELS
        assert "is staffing, not a hiring authority" in topics.active().KEEP_RULE
    finally:
        topics.use("congress-ai")


def test_known_upcoming_hearings_pass_the_ai_screen():
    # scheduled for Dec 2-3, 2026 on Congress.gov when Coming up was built (2026-11-28)
    ai = topics.get("congress-ai")
    for title in ("Defend, Detect, Disclose: Responding to AI-Enabled Cyber Incidents",
                  "Oversight hearings to examine United States export controls."):
        assert ai.groups(title), title


def test_permitting_screen_skips_boilerplate_review_language():
    pe = topics.get("congress-permitting")
    for s in (
        # HUD's environmental-review boilerplate in housing bills
        "related activities shall be subject to regulations equivalent or substantially similar to the regulations "
        "entitled, (i) categorical exclusions not subject to section 58.5 and (ii) categorical exclusions not subject",
        # who pays for review on a land conveyance
        "the costs of compliance with— (i) the National Environmental Policy Act of 1969 ( 42 U.S.C. 4321 et seq. );",
        # a rule of construction
        "None of the amendments made by this Act shall be construed to affect— (1) the applicability of the National "
        "Environmental Policy Act of 1969 ( 42 U.S.C. 4321 et seq. )",
        "the Secretary shall complete an environmental assessment of the proposed visitor center",
        "NOMINATIONS IN THE ARMY: NEPA PATRICK A.",
        "ANTONIO M. NARVAES\nJASON T. NEPA\nPATRICK A. NORTHAM",   # the Record's nominations list, 2026-11-10
    ):
        assert not pe.groups(s), s


def test_permitting_screen_catches_changes_to_review():
    pe = topics.get("congress-permitting")
    assert "nepa" in pe.groups("High-priority hazard tree activities are a category of activities designated as being "
                               "categorically excluded from the preparation of an environmental assessment")
    assert "nepa" in pe.groups("The designation of fireshed management areas shall not be subject to the requirements "
                               "of the National Environmental Policy Act of 1969")
    # the Record breaks lines mid-phrase
    assert "nepa" in pe.groups("shall not apply to the National\nEnvironmental Policy Act")
    assert "nepa" in pe.groups("SEC. 4. NEPA REVIEW.")   # bill text's section headings are in capitals
    assert "process" in pe.groups("We need permitting reform that works.")
    assert "judicial" in pe.groups("the only remedy the court may order is to remand, without vacatur of the authorization")


def test_nuclear_screen_skips_weapons_and_civil_rights_citations():
    nu = topics.get("congress-nuclear")
    for s in ("title VI of the Civil Rights Act of 1964 ( 42 U.S.C. 2000d et seq. )",
              "the release of any nuclear energy from fission processes",
              "such as dams, energy generation and distribution facilities, nuclear power plants, and transportation networks",
              "stockpile stewardship at the National Nuclear Security Administration",
              "the supply of molybdenum-99 for medical isotopes"):
        assert not nu.groups(s), s
    assert "reactors" in nu.groups("Section 189 of the Atomic Energy Act of 1954 ( 42 U.S.C. 2239 ) is amended")
    assert "reactors" in nu.groups("the Nuclear\nRegulatory Commission shall")
    assert "fuel" in nu.groups("high-assay low-enriched uranium")
    assert "fusion" in nu.groups("a fusion pilot plant")


def test_new_topics_have_their_own_config_and_never_lead_on_other():
    for slug in ("congress-permitting", "congress-nuclear", "congress-transparency"):
        t = topics.get(slug)
        assert set(t.LABEL_PRIORITY) == set(t.LABELS) and set(t.GROUP_LABEL.values()) <= set(t.LABELS)
        assert not any(l.endswith(", other") for l in t.LEAD_LABELS)
        assert set(t.LEAD_SUBSTANTIAL_LABELS) <= set(t.LEAD_LABELS)
    assert "categorically excluded" in topics.get("congress-permitting").KEEP_RULE
    assert "medical isotopes" in topics.get("congress-nuclear").KEEP_RULE
    assert "Privacy Act" in topics.get("congress-transparency").KEEP_RULE    # it has its own email
    assert "routine procedure" in topics.get("congress-transparency").KEEP_RULE


def test_transparency_screen_skips_words_every_bill_uses():
    tr = topics.get("congress-transparency")
    for s in (
        "The Inspector General of the Department shall conduct an audit of the program",   # an IG told to audit
        "ection 23 of the North American Industry Classification System.",                 # H.R. 11131, 2026-11-19
        "assessments of carbon stocks and stock changes",                                    # H.R. 11089
        "the servicer shall disclose to the borrower, clearly and conspicuously",            # S. 5767
        "is much stronger than you are--which is a lot of lobbyists, special interest groups",   # a floor speech, 2026-11-18
        "operational security of members of the Armed Forces",
    ):
        assert not tr.groups(s), s


def test_transparency_screen_catches_known_items():
    tr = topics.get("congress-transparency")
    # all from the week of 2026-11-16
    assert "ethics" in tr.groups("To amend chapter 131 of title 5 to require certain restrictions on stocks for Members of Congress")
    assert "ethics" in tr.groups("a bill to ban congressional stock trading among Members of Congress")
    assert "ig" in tr.groups("Mark Priebe, of Virginia, to be Inspector General, Department of Education")
    assert "lobbying" in tr.groups("Miller sold his connections to the President and to top administration officials as a "
                                   "registered foreign agent.")
    assert "open_gov" in tr.groups("A person may not enter into a non-\ndisclosure agreement with any unit or agency of the "
                                   "Federal Government")
    assert "records" in tr.groups("He refused to schedule the Epstein Files\nTransparency Act")
    assert "foia" in tr.groups("shall be exempt from disclosure under section 552(b)(3) of title 5, United States Code")
    assert not tr.groups("section 552a of title 5")   # the Privacy Act has its own email


def test_capacity_screen_skips_routine_procedure_and_tributes():
    # the congressional capacity patterns, folded into the transparency topic on Nov 30, 2026
    ca = topics.get("congress-transparency")
    for s in (
        "Pursuant to rule XXII, the Chair lays before the Senate the pending cloture motion",
        "notwithstanding rule XXII, I ask unanimous consent that the Senate proceed to the immediate consideration",
        "Pursuant to Rule XXVI, paragraph 5(a), of the Standing Rules of the Senate, the following committees are authorized to meet",
        "which was referred to the Committee on House Administration",
        "back to my personal office and to the Judiciary Committee staff, where he continues to serve today",
        "worked with the Capitol Police during high profile hearings",
        "[From the U.S. Government Publishing Office]",
        "a project that impounds water to generate electricity",
        "most Upper Basin compact apportionments are in terms of percentages",
        "according to the Congressional Budget Office (CBO) baseline data",
        "civil or criminal contempt-of-court procedures",
    ):
        assert not ca.groups(s), s


def test_capacity_screen_catches_known_items():
    ca = topics.get("congress-transparency")
    assert "procedure" in ca.groups("restore the Senate's tradition of en bloc confirmations of largely uncontroversial nominees")
    assert "procedure" in ca.groups("substantial reforms to the cloture rule were desperately needed")
    assert "procedure" in ca.groups("That is why we have a discharge petition.")
    assert "pay_staff" in ca.groups("Salaries of Members of Congress: Recent Actions and Historical Tables")
    assert "purse" in ca.groups("the President's illegal impoundment of funds")
    assert "purse" in ca.groups("The Constitution vests Congress with the power of the purse")
    assert "leg_approps" in ca.groups("Making appropriations for the Legislative Branch for the fiscal year ending September 30, "
                                      "2027 ... Legislative Branch Appropriations Act, 2027")


def test_capacity_screen_catches_congress_own_business():
    # added Nov 30, 2026
    ca = topics.get("congress-transparency")
    assert "support" in ca.groups("Eric Matthew Ueland, of Virginia, to be Comptroller General of the United States, Michael "
                                  "Chamberlain, of Virginia, to be Director")          # Senate Homeland Security, Nov 19
    assert "support" in ca.groups("the commission established under 31 U.S.C. 703 to recommend individuals")
    assert "support" in ca.groups("GAO concluded that the withholding of funds violated the Impoundment Control Act")
    assert "procedure" in ca.groups("reduce post-cloture debate time on nominations")
    assert "procedure" in ca.groups("eliminate the intervening day before a cloture vote")
    assert "procedure" in ca.groups("the rules of the Republican Conference")
    assert "oversight" in ca.groups("a civil action to enforce a congressional subpoena")
    assert "oversight" in ca.groups("statutory contempt")
    assert "oversight" in ca.groups("the order bars agency officials from testifying before congressional committees")
    assert "modernization" in ca.groups("The Constitution's speech or debate clause safeguards legislative independence")
    assert "modernization" in ca.groups("the Sergeant at Arms residential security program for Members")
    # Congress's own legislative data: under congress_open (Open government and government data) since the merge
    assert "congress_open" in ca.groups("make bill text available in machine-readable formats")
    assert "congress_open" in ca.groups("modernizing Congress.gov and its API")


def test_capacity_screen_skips_routine_postcloture_orders_and_tributes():
    ca = topics.get("congress-transparency")
    for s in ("I ask unanimous consent that all postcloture time expire at 9:25.",       # Senate, Nov 19, 2026
              "further, that all postcloture time expire on substitute amendment No. 6883 at 11:45 a.m.",
              "We thank the Capitol Police for protecting us every day.",
              "https://www.congress.gov/119/crec/2025/11/09/171/189/CREC-2025-11-09.pdf"):
        assert not ca.groups(s), s


def test_transparency_screen_catches_congress_own_transparency_and_ethics_actions():
    tr = topics.get("congress-transparency")
    assert "congress_open" in tr.groups("each committee shall make publicly available the transcripts and committee votes")
    assert "congress_open" in tr.groups("requires the Secretary of the Senate to publish the text of each amendment")
    assert "ethics" in tr.groups("the Committee on Ethics issued a letter of reproval")
    assert "foia" in tr.groups("FOIA Clarification Act")
    # a CRS report's footnote link to Congress.gov is not about Congress's transparency (R46234, Nov 2026)
    assert not tr.groups("p. S8047, https://www.congress.gov/119/crec/2025/11/09/171/189/CREC-2025-11-09.pdf . Section")


def test_every_prompt_asks_for_names_not_section_numbers_or_bare_offices():
    # Nov 16, 2026: "under section 552 of title 5", "so the director ...", "the commission created under the Federal
    # Power Act", "BAAJA's NEPA changes"; congress_common.checks.check_summary enforces the same rules
    from congress_ai import classify
    try:
        for slug in topics.MODULES:
            topics.use(slug)
            p = classify.system_prompt()
            for words in ('"under the Freedom of Information Act", not "under section 552 of title 5"',
                          '"CBO\'s director", not "the director"', '"FERC", not "the commission', 'not "BAAJA"'):
                assert words in p, (slug, words)
    finally:
        topics.use("congress-ai")


def test_a_retry_that_only_runs_long_gets_one_more(monkeypatch):
    # Nov 23 permitting dry run: CRS R49492's retry named the law and ran to 30 words, so the report lost its line
    from types import SimpleNamespace as NS
    q = "The Secretary of the Smithsonian Institution may appoint additional employees without regard to title 5."
    item = {"id": "b1", "kind": "bill", "title": "Museum Act", "source": "Museum Act. Smithsonian Institution. " + q,
            "passages": [{"text": q}]}
    usage = NS(input_tokens=10, output_tokens=10, cache_read_input_tokens=0)
    def answer(summary):
        v = NS(id="b1", keep=True, centrality="main subject", quote=q, what_it_does=summary,
               topics=[NS(label="AI and frontier models", confidence="low")])
        return NS(stop_reason="end_turn", parsed_output=NS(verdicts=[v]), usage=usage)
    long = "Lets the Smithsonian Secretary appoint " + " ".join(["additional"] * 22) + " employees."
    prompts = []
    replies = iter([answer("Lets the Secretary appoint staff."), answer(long),
                    answer("Lets the Smithsonian Secretary appoint more employees.")])
    monkeypatch.setattr(classify, "_call", lambda p: (prompts.append(p), next(replies))[1])
    res = classify.classify([item], cap=1.0)
    assert len(prompts) == 3 and "words, max 25" in prompts[2]
    assert item["verdict"]["summary"] == "Lets the Smithsonian Secretary appoint more employees."
    assert res["description_retry"] == {"retried": 1, "fixed": 1, "still_failed": 0, "retried_for_length": 1}
