import pytest


@pytest.fixture(autouse=True)
def no_live_subject_call(monkeypatch):
    """Tests never call the model for the subject line (congress_common.subject.ask): the subject falls back to the
    top item's text unless a test passes its own ask_fn."""
    from congress_common import subject

    def refuse(*a, **k):
        raise RuntimeError("no model call in tests")
    monkeypatch.setattr(subject, "ask", refuse)


@pytest.fixture(autouse=True)
def pages_never_live(monkeypatch):
    """pages.collect reads the saved AOC, CDTF and Senate Democrats pages (tests/data) unless a test passes its own get:
    no test depends on the live sites, or on how far back a live list happens to reach."""
    import pathlib

    from congress_ai import pages
    d = pathlib.Path(__file__).parent / "data"
    aoc, cdtf, sdem, sgop, hdem, hmaj, spkr = [(d / n).read_text() for n in (
        "aoc_news_notices_2026-12-18.html", "cdtf_events_2026-12-18.html", "senate_dems_press_2026-12-19.html",
        "senate_gop_leader_press_2026-12-19.html", "house_dem_leader_press_2026-12-19.html",
        "house_majority_leader_press_2026-12-19.html", "speaker_press_2026-12-19.html")]
    first = {pages.AOC_URL: aoc, pages.CDTF_URL: cdtf, pages.SDEM_URL: sdem, pages.LEADERS["sgop"][2]: sgop,
             pages.LEADERS["hdem"][2]: hdem, pages.LEADERS["hmaj"][2]: hmaj, pages.LEADERS["spkr"][2]: spkr,
             pages.OCC_URL: (d / "occ_press_advisories_2026-12-19.html").read_text(),
             pages.USCP_URL: (d / "uscp_press_2026-12-19.html").read_text(),
             pages.CHA_URL: (d / "cha_modernization_2026-12-19.html").read_text()}
    real = pages.collect
    monkeypatch.setattr(pages, "ONE_PAGE", set())     # old weeks would otherwise hold on democraticleader (test_pages checks that rule itself)

    def saved_get(url, params=None, **kw):
        if url == pages.OCWR_API:
            return (d / "ocwr_posts_2026-12-19.json").read_text()
        if url == pages.OCWR_BOARD_API:
            return (d / "ocwr_board_2026-12-19.json").read_text()
        return first[url] if url in first and not params else "<html></html>"       # page 2 and later: empty, which ends the read

    monkeypatch.setattr(pages, "collect", lambda start, end, get=None: real(start, end, get or saved_get))
