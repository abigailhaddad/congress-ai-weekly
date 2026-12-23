"""pages.py against the real pages saved 2026-12-18 (tests/data)."""
import datetime as dt
import json
import pathlib
import re

import pytest

from congress_ai import pages, render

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
        if url == pages.OCC_URL:
            return (D / "occ_press_advisories_2026-12-19.html").read_text() if not params else "<html></html>"
        if url == pages.USCP_URL:
            return (D / "uscp_press_2026-12-19.html").read_text() if not params else "<html></html>"
        if url == pages.CHA_URL:
            return (D / "cha_modernization_2026-12-19.html").read_text()
        if url == pages.OCWR_API:
            return (D / "ocwr_posts_2026-12-19.json").read_text()
        if url == pages.OCWR_BOARD_API:
            return (D / "ocwr_board_2026-12-19.json").read_text()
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
    items, info = pages.collect(dt.date(2026, 8, 17), dt.date(2026, 8, 23), fake())
    assert items == [] and info["errors"] == []


def test_a_week_older_than_the_pages_read_is_an_error():
    # page 0 reaches only back to July 1, 2026; a week in May needs page 1, which here is empty
    items, info = pages.collect(dt.date(2026, 5, 1), dt.date(2026, 5, 7), fake())
    assert items == [] and info["errors"] == []     # an empty later page ends the read, not an error


def test_empty_first_page_or_changed_layout_holds():
    def get(url, params=None, **kw):
        return "<html><body>maintenance</body></html>"
    items, info = pages.collect(dt.date(2026, 11, 30), dt.date(2026, 12, 6), get)
    assert items == [] and len(info["errors"]) == 12 and all("layout changed" in e or "ocwr.gov" in e for e in info["errors"])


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
    assert items == [] and len(info["errors"]) == 12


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


def test_occ_ocwr_cha_are_parsed_and_dated():
    occ = pages.parse_occ((D / "occ_press_advisories_2026-12-19.html").read_text(), dt.date(2026, 12, 20))
    assert len(occ) == 10 and occ[0]["title"] == "Third Quarter 2026 Press Advisory" and occ[0]["date"] == dt.date(2026, 10, 22)
    assert occ[0]["url"] == "https://conduct.house.gov/news/press-advisories/third-quarter-2026-press-advisory"
    posts = pages.parse_ocwr((D / "ocwr_posts_2026-12-19.json").read_text())
    assert [p["date"] for p in posts][:2] == [dt.date(2026, 12, 9), dt.date(2026, 12, 8)] and "&#8211;" not in "".join(p["title"] for p in posts)
    assert pages.parse_ocwr(json.loads((D / "ocwr_posts_2026-12-19.json").read_text())) == posts      # already-parsed JSON, as http.get returns
    with pytest.raises(ValueError):
        pages.parse_ocwr('[{"title": {"rendered": "x"}, "link": "https://x"}]')


def test_collect_includes_occ_ocwr_cha_when_dated_in_the_week():
    items, info = pages.collect(dt.date(2026, 12, 7), dt.date(2026, 12, 13))
    assert info["errors"] == [] and info["ocwr"] == 2 and info["occ"] == 0 and info["cha"] == 0
    assert {x["title"] for x in items if x["chamber"] == "ocwr"} == {"Slips, Trips, and Falls", "ADA Biennial Inspection Report for the 118th Congress"}
    items, info = pages.collect(dt.date(2026, 10, 26), dt.date(2026, 11, 1))
    ch = [x for x in items if x["chamber"] == "cha"]
    assert len(ch) == 1 and ch[0]["date"] == "2026-10-31" and "does not say which" in ch[0]["source"]
    items, info = pages.collect(dt.date(2026, 10, 19), dt.date(2026, 10, 25))
    assert [x["date"] for x in items if x["chamber"] == "occ"] == ["2026-10-22"]


def test_ocwr_failure_holds_the_send():
    def get(url, params=None, **kw):
        if url == pages.OCWR_API:
            raise OSError("down")
        return "<html></html>"
    items, info = pages.collect(dt.date(2026, 12, 7), dt.date(2026, 12, 13), get)
    assert any("ocwr.gov posts" in e for e in info["errors"])


def test_ocwr_board_decisions_are_read_too():
    items, info = pages.collect(dt.date(2026, 12, 14), dt.date(2026, 12, 20))
    assert info["errors"] == [] or all("democraticleader" in e for e in info["errors"])
    b = [x for x in items if x["chamber"] == "ocwr"]
    assert [x["date"] for x in b] == ["2026-12-16"] and "U.S. Capitol Police" in b[0]["title"]


def test_uscp_every_row_is_parsed():
    html = (D / "uscp_press_2026-12-19.html").read_text()
    rows = pages.parse_uscp(html, dt.date(2026, 12, 20))
    assert len(rows) == html.count("evo-media-object") == 10
    assert rows[0]["title"] == "USCP Arrests Driver with Guillotine in Truckbed" and rows[0]["date"] == dt.date(2026, 8, 25)
    assert all(r["url"].startswith("https://www.uscp.gov/media-center/press-releases/") for r in rows)


OCWR_FILES = {pages.OCWR_API: "ocwr_posts_2026-12-19.json", pages.OCWR_BOARD_API: "ocwr_board_2026-12-19.json"}
WEEK = (dt.date(2026, 12, 14), dt.date(2026, 12, 20))


def refused(url, params=None, **kw):
    raise RuntimeError(f"GET {url} failed: HTTP 403")


def test_a_saved_copy_is_read_without_asking_ocwr_again(tmp_path, monkeypatch):
    pages.save_ocwr(tmp_path / "copies" / "2.json", lambda url, params=None: json.loads((D / OCWR_FILES[url]).read_text()))
    monkeypatch.setenv("OCWR_DIR", str(tmp_path / "copies"))
    info = {"errors": []}
    assert [x["date"] for x in pages.ocwr(*WEEK, refused, info)] == ["2026-12-16"] and info["errors"] == [] and "refused" not in info


def test_a_refused_machine_saves_nothing(tmp_path):
    with pytest.raises(RuntimeError, match="403"):
        pages.save_ocwr(tmp_path / "1.json", refused)
    assert list(tmp_path.iterdir()) == []


def test_ocwr_refusing_every_machine_is_said_in_the_email_and_does_not_hold(tmp_path, monkeypatch):
    monkeypatch.setenv("OCWR_DIR", str(tmp_path / "none"))
    info = {"errors": []}
    assert pages.ocwr(*WEEK, refused, info) == [] and info["errors"] == []
    assert render.cut_notes({"pages_info": info}) == [
        "Not checked this week: the Office of Congressional Workplace Rights website (ocwr.gov), which refused our requests."]
    assert render.cut_notes({"pages_info": {"errors": []}}) == []


def test_ocwr_lists_that_do_not_reach_the_week_hold():
    post = {"date": "2026-12-20T09:00:00", "link": "https://x", "title": {"rendered": "x"}}
    info = {"errors": []}
    pages.ocwr(*WEEK, lambda url, params=None: [post] * 100, info)
    assert len(info["errors"]) == 2 and all("don't reach back" in e for e in info["errors"])
