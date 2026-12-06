"""A floor line names a member only when everything it says comes from that member's own remarks.

The Senate's "Legislative Session" section of Nov 18, 2026 (CREC-2026-11-18-pt1-PgS5729-6, pages S5729-S5754) holds
speeches by nineteen senators. The Nov 16 example editions credited it to Sen. Schumer in the AI email ("Senators
discuss AI-enabled threats ..., blocking Chinese access to advanced AI chips, and data center energy costs"), to
Sen. Thune in the capacity email (now part of the transparency email; en bloc confirmations, which Thune said, and the filibuster, which Sen. Daines
said) and to Sen. Rick Scott in the transparency email. The fixtures are GovInfo's text and member list for that
section and for a two-speaker section where only Sen. Thune's remarks are behind the line.
"""
import gzip
import json
from pathlib import Path

from congress_ai import render, run, screen, topics

FIX = Path(__file__).parent / "fixtures" / "record"


def granule(gid):
    return json.loads(gzip.decompress((FIX / f"{gid}.json.gz").read_bytes()))


def item(gid, slug, quote, summary):
    g = granule(gid)
    topics.use(slug)
    x = {"id": gid, "kind": "record", "title": g["title"], "source": g["title"] + "\n\n" + g["text"],
         "date": g["date"], "chamber": g["granule_class"], "url": g["url"], "granule": g}
    assert screen.screen_item(x)
    x["verdict"] = {"status": "kept", "quote": quote, "summary": summary, "topics": [], "centrality": "main subject"}
    return x


def attributed(gid, slug, quote, summary):
    try:
        x = item(gid, slug, quote, summary)
        run.attribute(x)
        return x, render.record_line(x, 2026)
    finally:
        topics.use("congress-ai")


def test_a_section_with_many_speakers_names_none_of_them():
    gid = "CREC-2026-11-18-pt1-PgS5729-6"
    cases = [
        ("congress-transparency", "We also implemented reforms to restore the Senate's tradition of en bloc confirmations of "
         "largely uncontroversial nominees.", "Discusses Senate nomination confirmation reforms, en bloc confirmations, "
         "and debate over changing the filibuster and cloture rule."),
        ("congress-ai", "AI puts powerful tools in the hands of our adversaries to cause chaos and real damage across the "
         "country and critical infrastructure", "Senators discuss AI-enabled threats to critical infrastructure, blocking "
         "Chinese access to advanced AI chips, and data center energy costs."),
        ("congress-transparency", "stops this revolving door of people coming to the Senate, coming to the Congress, and "
         "then immediately leave and become lobbyists", "Floor debate on a bill limiting the revolving door of "
         "congressional staff becoming lobbyists, plus calls to declassify Crossfire Hurricane documents."),
    ]
    for slug, quote, summary in cases:
        x, line = attributed(gid, slug, quote, summary)
        assert "speaker" not in x and x.get("speakers_mixed"), slug
        assert line.startswith(topics.TEXT["lines"]["several_speakers"] + ", Senate floor, Nov 18"), line
        for name in ("Thune", "Schumer", "Scott", "Daines", "Grassley", "Barrasso"):
            assert name not in line


def test_one_speaker_behind_every_passage_is_named():
    # Sen. Durbin also speaks in this section, after Sen. Thune yields; the screened passages are all Thune's
    x, line = attributed("CREC-2026-11-16-pt1-PgS5672-2", "congress-transparency",
                         "That included taking action to restore the Senate's practice of confirming noncontroversial "
                         "nominees in batches, the way things have traditionally been done around here.",
                         "Discusses Senate confirmation delays and action to restore confirming noncontroversial nominees in batches.")
    assert x["speaker"]["label"] == "Sen. John Thune (R-SD)" and not x.get("speakers_mixed")
    assert line.startswith("Sen. John Thune (R-SD), Senate floor, Nov 16")


def test_a_passage_from_another_member_takes_the_name_away():
    x = item("CREC-2026-11-16-pt1-PgS5672-2", "congress-transparency",
             "That included taking action to restore the Senate's practice of confirming noncontroversial "
             "nominees in batches, the way things have traditionally been done around here.", "Discusses nominations.")
    topics.use("congress-ai")
    src = x["source"]
    i = src.index("Mr. DURBIN")
    x["passages"].append({"start": i, "end": i + 200, "text": src[i:i + 200], "groups": [], "hit": i})
    run.attribute(x)
    assert "speaker" not in x and x.get("speakers_mixed")


def test_a_list_of_reports_by_several_chairs_is_not_credited_to_the_one_listed_speaker():
    # GovInfo lists only Sen. Cruz as speaking in the Nov 18 "Executive Reports of Committees", but the section holds
    # reports "By Mr. RISCH", "By Mr. CASSIDY" and others: the Education inspector general came from Sen. Cassidy's
    # committee. The transparency example had credited the whole line to Sen. Cruz.
    x, line = attributed("CREC-2026-11-18-pt1-PgS5756-6", "congress-transparency",
                         "Mark Priebe, of Virginia, to be Inspector General, Department of Education",
                         "Reports committee approval of inspector general nominees for NASA and the Department of Education.")
    assert "speaker" not in x and "Cruz" not in line and line.startswith("Senate floor, Nov 18")


def test_a_continued_leader_speech_keeps_its_one_speaker():
    from congress_ai import sources
    g = {"text": "  AI Chips\n\n  Mr. President, now on AI chips. Senator Durbin spoke earlier.",
         "members": [{"parsed": "Mr. SCHUMER", "bioguide": "S000148", "role": "SPEAKING"}]}
    assert sources.speaker_at(g, g["text"].index("now on"))[0]["bioguide"] == "S000148"
    g["text"] += "\n  Mr. ARMSTRONG. Mr. President, I ask unanimous consent."
    assert sources.speaker_at(g, g["text"].index("now on"))[0] is None


def test_claude_is_told_when_several_members_speak():
    # the line for such a section names no one, so the description must read as an exchange, not one member's speech
    from congress_ai import classify
    try:
        many = item("CREC-2026-11-18-pt1-PgS5729-6", "congress-transparency", "", "")
        one = item("CREC-2026-11-16-pt1-PgS5672-2", "congress-transparency", "", "")
        run.mark_several_speakers([many, one])
        assert many.get("several_speakers") and not one.get("several_speakers")
        note = topics.active().SEVERAL_SPEAKERS_NOTE
        assert note in classify.item_prompt(many) and note not in classify.item_prompt(one)
        assert f'marked "{note}"' in classify.system_prompt()
    finally:
        topics.use("congress-ai")


def _schumer_continued():
    """Nov 20, 2026: S5829-2 opens "Mr. SCHUMER."; -3, -4 and -5 go on with no speaker tag. GovInfo lists Sen. Schumer
    and Sen. Armstrong for -5 (Armstrong speaks after a quorum call at its end), so -5 had no name in the email."""
    from congress_ai import sources
    g4, g5 = granule("CREC-2026-11-20-pt1-PgS5829-4"), granule("CREC-2026-11-20-pt1-PgS5829-5")
    sources.link_continuations([g5, g4])                    # any order: the Record's order comes from the page ids
    return g4, g5


def test_a_section_that_goes_on_from_the_one_before_credits_that_speaker():
    from congress_ai import sources
    g4, g5 = _schumer_continued()
    assert g5["previous_speaker"]["bioguide"] == "S000148" and "previous_speaker" not in g4
    topics.use("congress-transparency")
    try:
        x = item("CREC-2026-11-20-pt1-PgS5829-5", "congress-transparency",
                 "Miller sold his connections to the President and to top administration officials as a registered "
                 "foreign agent.", "Floor speech criticizing Jason Miller's foreign-agent lobbying and his return as a "
                 "special government employee.")
        x["granule"] = g5
        run.attribute(x)
        assert x["speaker"]["label"] == "Sen. Charles E. Schumer (D-NY)" and not x.get("speakers_mixed")
        assert render.record_line(x, 2026).startswith("Sen. Charles E. Schumer (D-NY), Senate floor, Nov 20")
        # Sen. Armstrong's remarks at the end are still his: a line drawing on them names no one
        y = item("CREC-2026-11-20-pt1-PgS5829-5", "congress-transparency",
                 "Miller sold his connections to the President and to top administration officials as a registered "
                 "foreign agent.", "x")
        y["granule"] = g5
        i = y["source"].index("Mr. ARMSTRONG")
        y["passages"].append({"start": i, "end": i + 120, "text": y["source"][i:i + 120], "groups": [], "hit": i})
        run.attribute(y)
        assert "speaker" not in y and y.get("speakers_mixed")
        # the same section without the link (the old reading): no name
        z = item("CREC-2026-11-20-pt1-PgS5829-5", "congress-transparency",
                 "Miller sold his connections to the President and to top administration officials as a registered "
                 "foreign agent.", "x")
        run.attribute(z)
        assert "speaker" not in z
    finally:
        topics.use("congress-ai")
    last_chair = g5["text"].rindex("  The PRESIDING OFFICER.")
    assert sources.speaker_at(g5, last_chair - 1)[0]["bioguide"] == "A000383"
    # the section's last line is the chair's ("Without objection, it is so ordered."): congress_common's chair check ends
    # his remarks there, so the end of the section names no one (2026-12-05: this used to credit Armstrong)
    assert sources.speaker_at(g5, len(g5["text"]))[0] is None


def test_a_section_that_opens_with_a_speaker_tag_is_not_a_continuation():
    # Nov 16, 2026: "Energy" (S5676) follows Sen. Wicker's section but opens "Mr. MARKEY."; its heading is no one's
    from congress_ai import sources
    head = "[ www.gpo.gov ]\n\n                                Energy\n\n"
    assert not sources.opens_untagged(head + "  Mr. MARKEY. Madam President, I rise.\n")
    assert not sources.opens_untagged(head + "  The PRESIDING OFFICER. The Senator from Ohio.\n")
    assert not sources.opens_untagged(head + "  The majority leader is recognized.\n")
    assert sources.opens_untagged(head + "  Mr. President, on Trump adviser corruption, every day.\n")
    prev = {"granule_id": "CREC-2026-11-16-pt1-PgS5675", "text": head + "  Mr. WICKER. Madam President, I yield.\n",
            "members": [{"parsed": "Mr. WICKER", "bioguide": "W000437", "role": "SPEAKING"}]}
    nxt = {"granule_id": "CREC-2026-11-16-pt1-PgS5676", "text": head + "  Mr. MARKEY. Madam President, I rise.\n",
           "members": [{"parsed": "Mr. MARKEY", "bioguide": "M000133", "role": "SPEAKING"},
                       {"parsed": "Mr. WICKER", "bioguide": "W000437", "role": "SPEAKING"}]}
    sources.link_continuations([prev, nxt])
    assert "previous_speaker" not in nxt
    assert sources.speakers_between(nxt, 0, len(nxt["text"])) == {"M000133"}
