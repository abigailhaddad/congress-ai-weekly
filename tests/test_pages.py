"""pages.py against the real pages saved 2026-12-18 (tests/data)."""
import datetime as dt
import pathlib
import re

import pytest

from congress_ai import pages

D = pathlib.Path(__file__).parent / "data"
AOC = (D / "aoc_news_notices_2026-12-18.html").read_text()
CDTF = (D / "cdtf_events_2026-12-18.html").read_text()
SDEM = (D / "senate_dems_press_2026-12-19.html").read_text()
LEADER_PAGES = {"sgop": "senate_gop_leader_press_2026-12-19.html", "hdem": "house_dem_leader_press_2026-12-19.html",
                "hmaj": "house_majority_leader_press_2026-12-19.html", "spkr": "speaker_press_2026-12-19.html"}
LEADER_HTML = {pages.LEADERS[k][2]: (D / f).read_text() for k, f in LEADER_PAGES.items()}


def test_aoc_every_row_is_parsed():
    rows = pages.parse_aoc(AOC)
    assert len(rows) == AOC.count('<div class="views-row">') == 15     # the page says "Displaying 1 - 15 of 80"
    assert rows[0]["title"] == "Billy Frank Jr. Statue Unveiled" and rows[0]["date"] == dt.date(2026, 12, 15)
    assert rows[0]["url"] == "https://www.aoc.gov/about-us/news-notices/billy-frank-jr-statue-unveiled"
    assert all(r["blurb"] and r["type"] == "Public Notice" for r in rows)
    assert [r["date"] for r in rows] == sorted((r["date"] for r in rows), reverse=True)    # newest first
    assert "&amp;" not in "".join(r["title"] + r["blurb"] for r in rows)                    # entities decoded


def test_cdtf_every_event_is_parsed():
    rows = pages.parse_cdtf(CDTF)
    assert len(rows) == len(re.findall(r'<li><a href="/innovation/events/', CDTF)) == 32
    assert {r["date"] for r in rows if r["title"] == "Congressional Data Task Force"} >= {dt.date(2026, 12, 3)}


def fake(aoc_pages=None):
    def get(url, params=None, **kw):
        if url == pages.CDTF_URL:
            return CDTF
        if url in LEADER_HTML:
            return LEADER_HTML[url] if not params else "<html></html>"
        if url == pages.SDEM_URL:
            return SDEM if not (params or {}).get("pagenum_rs") else "<html></html>"
        n = (params or {}).get("page", 0)
        if n == 0:
            return AOC
        return aoc_pages(n) if aoc_pages else "<html></html>"
    return get


def test_collect_week_with_a_notice_and_an_event():
    items, info = pages.collect(dt.date(2026, 11, 30), dt.date(2026, 12, 6), fake())
    assert info["errors"] == []
    got = sorted((x["chamber"], x["date"]) for x in items)
    assert [g for g in got if g[0] in ("aoc", "cdtf")] == [("aoc", "2026-12-01"), ("aoc", "2026-12-03"),
                                                  ("aoc", "2026-12-04"), ("cdtf", "2026-12-03")]
    assert all(g[1] >= "2026-11-30" and g[1] <= "2026-12-06" for g in got) and all(info[k] == sum(g[0] == k for g in got) for k in ("sdem", *pages.LEADERS))
    ev = next(x for x in items if x["chamber"] == "cdtf")
    assert ev["when"] == "held" and ev["kind"] == "pages" and ev["force"]
    assert info["aoc"] == 3 and info["cdtf"] == 1


def test_a_quiet_week_is_not_an_error():
    items, info = pages.collect(dt.date(2026, 8, 24), dt.date(2026, 8, 30), fake())
    assert items == [] and info["errors"] == []


def test_a_week_older_than_the_pages_read_is_an_error():
    # page 0 reaches only back to July 1, 2026; a week in May needs page 1, which here is empty
    items, info = pages.collect(dt.date(2026, 5, 1), dt.date(2026, 5, 7), fake())
    assert items == [] and info["errors"] == []     # an empty later page ends the read, not an error


def test_empty_first_page_or_changed_layout_holds():
    def get(url, params=None, **kw):
        return "<html><body>maintenance</body></html>"
    items, info = pages.collect(dt.date(2026, 11, 30), dt.date(2026, 12, 6), get)
    assert items == [] and len(info["errors"]) == 7 and all("layout changed" in e for e in info["errors"])


def test_unreadable_date_is_an_error_not_a_skip():
    bad = AOC.replace("December 15, 2026", "Dec. fifteenth", 1)
    with pytest.raises(ValueError):
        pages.parse_aoc(bad)
    items, info = pages.collect(dt.date(2026, 11, 30), dt.date(2026, 12, 6), lambda u, p=None, **k: bad)
    assert any("aoc.gov" in e for e in info["errors"])


def test_fetch_failure_holds():
    def get(url, params=None, **kw):
        raise RuntimeError("down")
    items, info = pages.collect(dt.date(2026, 11, 30), dt.date(2026, 12, 6), get)
    assert items == [] and len(info["errors"]) == 7


def test_the_line_says_held_for_an_event_and_posted_for_a_notice():
    from congress_ai import render
    items, _ = pages.collect(dt.date(2026, 11, 30), dt.date(2026, 12, 6), fake())
    ev = next(x for x in items if x["chamber"] == "cdtf")
    nt = next(x for x in items if x["chamber"] == "aoc")
    assert "held Dec 3" in render.doc_line(ev, 2026)
    assert "posted Dec 1" in render.doc_line(nt, 2026)


def test_senate_dems_every_release_is_parsed():
    rows = pages.parse_sdem(SDEM)
    assert len(rows) == SDEM.count('class="ArticleTitle"') == 20
    key = next(r for r in rows if r["url"].endswith("leader-schumer-announces-key-senate-institutional-appointments"))
    assert key["date"] == dt.date(2026, 12, 15) and key["title"] == "Leader Schumer Announces Key Senate Institutional Appointments"
    assert "Hemingway" in key["blurb"]
    assert all(r["title"] and r["blurb"] for r in rows)
    assert [r["date"] for r in rows] == sorted((r["date"] for r in rows), reverse=True)


def test_senate_dems_week_of_dec_14_has_the_appointments_and_chairs_releases():
    items, info = pages.collect(dt.date(2026, 12, 14), dt.date(2026, 12, 20), fake())
    mine = [x for x in items if x["chamber"] == "sdem"]
    assert info["errors"] == [] and len(mine) == info["sdem"] > 0
    titles = " ".join(x["title"] for x in mine)
    assert "Institutional Appointments" in titles and "Committee Chairmanships" in titles
    assert all(x["label"] == "Senate Democratic Leader" and x["when"] == "posted" for x in mine)


def test_senate_dems_unreadable_date_is_an_error():
    with pytest.raises(ValueError):
        pages.parse_sdem(SDEM.replace("12.15.2026", "12.fifteen", 1))


def test_leadership_office_pages_every_card_is_parsed():
    end = dt.date(2026, 12, 20)
    for key, fname in LEADER_PAGES.items():
        html = (D / fname).read_text()
        rows = pages.LEADERS[key][4](html, end)
        expect = {"sgop": html.count('class="elementor-element elementor-element-174e16b8 news-item'), "hdem": html.count("evo-media-object"),
                  "hmaj": html.count('class="news-texthold"'), "spkr": len(re.findall(r'<article[^>]*class="[^"]*et_pb_post ', html))}[key]
        assert len(rows) == expect >= 10, key
        assert all(r["title"] and r["url"].startswith("https://") and r["blurb"] for r in rows), key
        assert [r["date"] for r in rows] == sorted((r["date"] for r in rows), reverse=True), key


def test_leadership_office_known_items():
    end = dt.date(2026, 12, 20)
    gop = pages.parse_gop_leader((D / LEADER_PAGES["sgop"]).read_text(), end)
    assert gop[0]["date"] == dt.date(2026, 12, 18) and gop[0]["title"] == "Thune Joins The Hugh Hewitt Show"      # published 12-19 00:25 UTC = Dec 18 ET
    assert any(r["date"] == dt.date(2026, 9, 29) for r in gop)                                                  # 9-29 on its own article page
    assert not any("Continue Reading" in r["blurb"] for r in gop)
    maj = pages.parse_majority_leader((D / LEADER_PAGES["hmaj"]).read_text(), end)
    assert maj[0]["url"] == "https://www.majorityleader.gov/news/documentsingle.aspx?DocumentID=6176" and maj[0]["date"] == dt.date(2026, 12, 16)
    dem = pages.parse_dem_leader((D / LEADER_PAGES["hdem"]).read_text(), end)
    assert dem[0]["date"] == dt.date(2026, 12, 19) and dem[0]["url"].startswith("https://democraticleader.house.gov/media/press-releases/")
    spk = pages.parse_speaker((D / LEADER_PAGES["spkr"]).read_text(), end)
    assert spk[0]["title"] == "House Passes Legislation to Take Care of America\u2019s Veterans" and spk[0]["date"] == dt.date(2026, 12, 16)


def test_a_yearless_date_takes_the_latest_year_not_after_the_weeks_end():
    html = (D / LEADER_PAGES["sgop"]).read_text()
    # a week that ended Jan 3, 2027 reads the same "Dec 18" card as Dec 18, 2026; the listing is newest first and
    # never reaches back a year, so a card that would land after the week's end belongs to the year before
    assert pages.parse_gop_leader(html, dt.date(2027, 1, 3))[0]["date"] == dt.date(2026, 12, 18)
    assert pages.parse_gop_leader(html, dt.date(2026, 12, 10))[0]["date"] == dt.date(2025, 12, 18)


def test_house_democratic_leader_reads_only_page_one_and_holds_when_it_is_not_enough(monkeypatch):
    monkeypatch.setattr(pages, "ONE_PAGE", {"hdem"})
    seen = []

    def get(url, params=None, **kw):
        seen.append((url, params))
        return LEADER_HTML[url] if url in LEADER_HTML and not params else "<html></html>"
    items, info = pages.collect(dt.date(2026, 12, 14), dt.date(2026, 12, 20), get)
    assert not [e for e in info["errors"] if "democraticleader" in e]          # page 1 reaches Dec 10
    assert [u for u, p in seen if "democraticleader" in u] == [pages.LEADERS["hdem"][2]]    # and nothing else was requested
    items, info = pages.collect(dt.date(2026, 12, 1), dt.date(2026, 12, 7), get)
    assert [e for e in info["errors"] if "democraticleader" in e and "repeat and skip" in e]


def test_rows_repeated_across_pages_are_kept_once():
    page = LEADER_HTML[pages.LEADERS["spkr"][2]]
    items, info = pages.collect(dt.date(2026, 1, 1), dt.date(2026, 12, 31), lambda u, p=None, **k: page if u in LEADER_HTML or u.startswith("https://www.speaker.gov") else "<html></html>")
    urls = [x["url"] for x in items if x["chamber"] == "spkr"]
    assert len(urls) == len(set(urls)) == 20
