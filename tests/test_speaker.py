from congress_ai import sources

MEMBERS = [{"surname": "McClain Delaney", "name": "April McClain Delaney", "party": "D", "state": "MD", "chamber": "H",
            "bioguide": "M001232"},
           {"surname": "McClain", "name": "Lisa C. McClain", "party": "R", "state": "MI", "chamber": "H", "bioguide": "M001136"},
           {"surname": "Smith", "name": "Adam Smith", "party": "D", "state": "WA", "chamber": "H", "bioguide": "S000510"},
           {"surname": "Smith", "name": "Jason Smith", "party": "R", "state": "MO", "chamber": "H", "bioguide": "S001195"}]


def test_mixed_case_surnames_are_speaker_markers():
    for line, name in [("  Mrs. McCLAIN DELANEY. Mr. Speaker,", "McCLAIN DELANEY"), ("  Ms. DeLAURO. I", "DeLAURO"),
                       ("  Mr. LaHOOD. I", "LaHOOD"), ("  Mr. DesJARLAIS. I", "DesJARLAIS"), ("  Ms. DelBENE. I", "DelBENE"),
                       ("  Mr. SMITH of Texas. I", "SMITH")]:
        assert sources.SPEAKER.search(line).group(2) == name, line
    for line in ("  Mr. Speaker. I", "  Mr. President. I", "  Mr. Smith. I"):
        assert sources.SPEAKER.search(line) is None, line


def test_speaker_govinfo_lists_without_bioguide_is_filled_from_congress_gov():
    # CREC-2026-11-17-pt1-PgH6253-2: GovInfo's MODS has only <name type="parsed">Mrs. McCLAIN DELANEY</name>
    g = {"text": "  Mrs. McCLAIN DELANEY. Mr. Speaker, the FAA's nationwide ground stop ...",
         "members": [{"bioguide": None, "party": None, "state": None, "chamber": "H", "role": "SPEAKING",
                      "parsed": "Mrs. McCLAIN DELANEY", "name": None}]}
    m, inserted = sources.speaker_at(g, g["text"].index("FAA"))
    assert m["parsed"] == "Mrs. McCLAIN DELANEY" and not inserted
    m = sources.fill_member(m, MEMBERS)
    assert sources.record_member_label(m) == "Rep. April McClain Delaney (D-MD)" and m["bioguide"] == "M001232"


def test_member_fill_needs_exactly_one_match():
    two = {"parsed": "Mr. SMITH", "chamber": "H"}
    assert sources.fill_member(two, MEMBERS) == two                       # two House Smiths: left unnamed
    one = sources.fill_member({"parsed": "Mr. SMITH of Washington", "chamber": "H"}, MEMBERS)
    assert one["name"] == "Adam Smith"
    assert sources.fill_member({"parsed": "Mrs. McCLAIN", "chamber": "H"}, MEMBERS)["name"] == "Lisa C. McClain"
    assert sources.fill_member({"parsed": "Mrs. McCLAIN", "chamber": "S"}, MEMBERS).get("name") is None
    named = {"name": "X", "party": "D", "state": "MD", "parsed": "Mr. X"}
    assert sources.fill_member(named, []) is named
