from congress_ai import classify, patterns, screen, sources
from congress_ai.run import find_raw


def test_circia_style_text_passes():
    t = "A hearing on implementation of the Cyber Incident Reporting for Critical Infrastructure Act of 2022."
    assert {"cyber_ci"} <= patterns.groups(t)


def test_ai_is_case_sensitive():
    assert "ai" not in patterns.groups("the said aide went to Hawaii")
    assert "ai" in patterns.groups("rules for AI developers")
    assert "ai" in patterns.groups("use of A.I. by agencies")


def test_potato_chips_hit_but_that_is_claudes_call():
    assert "chips_compute" in patterns.groups("potato chips")


def test_passages_cover_each_group_first():
    text = ("Filler sentence. " * 50) + "The Secretary shall address ransomware. " + ("More filler. " * 80) + \
           "Funds for semiconductor export controls. " + ("End filler. " * 80)
    ps, gs = screen.passages(text)
    assert {"cyber_ci", "chips_compute"} <= gs
    assert any("ransomware" in p["text"] for p in ps) and any("semiconductor" in p["text"] for p in ps)


def test_quote_check_is_word_for_word():
    src = "The term ``covered entity''  means an\n   entity in a critical infrastructure sector."
    assert classify.quote_ok('The term "covered entity" means an entity in a critical infrastructure sector.', src)
    assert not classify.quote_ok("The term covered entity means an entity in a critical infrastructure sector.", src)
    assert not classify.quote_ok("critical infrastructure", src)   # too short to show anything


def test_find_raw_handles_gpo_quotes_and_wraps():
    text = "  Mr. CRUZ. Mr. President, the ``chip\n security'' provisions matter."
    assert find_raw('the "chip security" provisions matter', text) == text.index("the ``chip")


def test_speaker_at_needs_a_unique_member_and_no_break():
    g = {"text": "  Mr. CRUZ. Mr. President, export controls on chips matter.\n"
                 "       Dear Senator, a letter about ransomware.\n"
                 "                                 ______\n"
                 "  Text about data centers.",
         "members": [{"parsed": "Mr. CRUZ", "bioguide": "C001098", "name": "Ted Cruz", "party": "R", "state": "TX",
                      "chamber": "S"}]}
    m, inserted = sources.speaker_at(g, g["text"].index("export"))
    assert m["bioguide"] == "C001098" and not inserted
    assert sources.record_member_label(m) == "Sen. Ted Cruz (R-TX)"
    m, inserted = sources.speaker_at(g, g["text"].index("ransomware"))
    assert m and inserted
    assert sources.speaker_at(g, g["text"].index("data centers"))[0] is None   # after a section break


def test_member_label_from_congress_gov():
    m = {"fullName": "Rep. Cammack, Kat [R-FL-3]", "firstName": "Kat", "lastName": "Cammack", "party": "R", "state": "FL"}
    assert sources.member_label(m) == "Rep. Kat Cammack (R-FL)"


def test_bill_package_ids_parse():
    for pkg, key in [("BILLS-119hres12ih", "119-hres-12"), ("BILLS-119hr5079ih", "119-hr-5079"),
                     ("BILLS-119sconres30is", "119-sconres-30"), ("BILLS-119s4784rs", "119-s-4784")]:
        m = sources.PKG.match(pkg)
        assert sources.bill_key(m.group(1), m.group(2), m.group(3)) == key


def test_continued_section_takes_the_sole_speaking_member():
    g = {"text": "  AI Chips\n\n  Mr. President, now on AI chips to China.",
         "members": [{"parsed": "Mr. SCHUMER", "bioguide": "S000148", "name": "Charles E. Schumer", "party": "D",
                      "state": "NY", "chamber": "S", "role": "SPEAKING"}]}
    m, inserted = sources.speaker_at(g, g["text"].index("now on"))
    assert sources.record_member_label(m) == "Sen. Charles E. Schumer (D-NY)" and not inserted
    g["members"].append({"parsed": "Mr. THUNE", "bioguide": "T000250", "role": "SPEAKING"})
    assert sources.speaker_at(g, g["text"].index("now on"))[0] is None
