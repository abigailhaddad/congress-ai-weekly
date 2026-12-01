"""The subject line (2026-12-01): the topic's readable name and a short, checked version of the top item, never a date
(congress_common.subject writes and checks it; here: that it is given the email's own top item)."""
import re

from congress_common import subject as S

from congress_ai import render, run, topics

from test_render import START, week


def top_paragraph(body: str) -> str:
    """The paragraph under "## Top item" in the email."""
    return body.split("## " + topics.TEXT["sections"]["top"] + "\n\n", 1)[1].split("\n\n", 1)[0]


def test_written_from_the_top_item_the_email_shows():
    body = render.body(START, week())
    assert render.top_text(START, week()) == S.plain(top_paragraph(body))
    assert render.top_text(START, week()).startswith("H.R. 3741, Biosecurity Act from Rep. Kat Cammack (R-FL)")


def test_a_checked_option_follows_the_readable_name():
    seen = []

    def fake(name, top, max_chars):
        seen.append(top)
        return ["Senate Commerce passes Biosecurity Act",                 # "passes": the top item says approved
                "Senate panel approves bill on reporting cyber attacks to CISA",   # 61 characters
                "Senate panel approves cyber attack reporting bill"], 0.001

    s, how = render.subject(START, week(), ask_fn=fake)
    assert s == "AI news in Congress: Senate panel approves cyber attack reporting bill"
    assert seen == [render.top_text(START, week())]
    assert [d["reason"] for d in how["turned_down"]] == ["says 'passes', which the top item does not",
                                                        "longer than 60 characters (61)"]


def test_no_date_and_no_week_in_any_subject():
    for use_model, fake in ((False, None), (True, lambda n, t, m: (["Bill approved Nov 18"], 0))):
        s, _ = render.subject(START, week(), use_model=use_model, ask_fn=fake)
        assert s.startswith("AI news in Congress: ")
        assert not re.search(r"week of|\b(?:Nov|November) \d", s), s


def test_no_top_item_is_the_readable_name_alone():
    wk = week()
    for k in ("bills", "meetings", "record"):
        for x in wk[k]:
            x["verdict"]["centrality"] = "passing mention"
    assert render.top_text(START, wk) is None
    assert render.subject(START, wk, ask_fn=lambda *a: (_ for _ in ()).throw(AssertionError("no call")))[0] == \
        "AI news in Congress"


def test_every_topic_starts_with_its_readable_name():
    try:
        for slug in topics.MODULES:
            t = topics.use(slug)
            s, how = render.subject(START, week(), use_model=False)   # the fixture's items lead only for some topics
            assert s == t.NAME + ": " + how["written"] if how["top"] else s == t.NAME
            assert not s.startswith(t.TAG + ": ") or slug == "congress-transparency"
    finally:
        topics.use("congress-ai")


def test_edition_identity_does_not_depend_on_the_subject():
    # Buttondown's edition key and the posts/ path come from the slug and the week, never from the subject
    assert run.edition("congress-ai", START) == "congress-ai-2026-11-16"
    assert run.edition("congress-ai", START, example=True) == "congress-ai-2026-11-16-example"


def test_subject_call_has_a_reserve_inside_the_cap():
    assert 0 < run.SUBJECT_RESERVE_USD <= 0.05


def test_fallback_has_no_ellipsis_and_ends_cleanly():
    s, how = render.subject(START, week(), use_model=False)
    assert s == "AI news in Congress: H.R. 3741 was approved by Senate Commerce with changes"
    assert how["how"] == "fallback: the top item's own words" and "…" not in s
