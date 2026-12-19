"""GAO legal decisions and ethics committee releases (gao.py, ethics.py, render.py), on recorded real data in
tests/fixtures/gao_ethics/:

- gao_reportslegal_2026-11-30.xml: GAO's Legal Decisions feed (gao.gov/rss/reportslegal.xml), 2026-11-30;
- gao_reportslegal_2026-11-15_wayback.xml, gao_reportslegal_2026-10-19_wayback.xml: the same feed as the Internet
  Archive saved it on 2026-11-15 and 2026-10-19
  (web.archive.org/web/20261115161846id_/https://www.gao.gov/rss/reportslegal.xml);
- house_press_releases_feed_2026-11-30.xml, house_feed_2026-11-30.xml: ethics.house.gov/press-releases/feed/ and
  ethics.house.gov/feed/, 2026-11-30;
- senate_feed_2026-12-01.xml: ethics.senate.gov/feed/ (page 1, the newest 10 posts), 2026-12-01;
- senate_press_release_2024-08-21.pdf: the PDF the Senate committee's Aug 21, 2024 press release links to.
"""
import datetime as dt
import json
import re
from pathlib import Path

import pytest
from congress_common import http

from congress_ai import ethics, gao, render, run, screen, topics

FIX = Path(__file__).resolve().parent / "fixtures" / "gao_ethics"
GAO_NOW = (FIX / "gao_reportslegal_2026-11-30.xml").read_text()
GAO_NOV15 = (FIX / "gao_reportslegal_2026-11-15_wayback.xml").read_text()
HOUSE_PR = (FIX / "house_press_releases_feed_2026-11-30.xml").read_text()
HOUSE_POSTS = (FIX / "house_feed_2026-11-30.xml").read_text()
SENATE_FEED = (FIX / "senate_feed_2026-12-01.xml").read_text()
SENATE_PDF = (FIX / "senate_press_release_2024-08-21.pdf").read_bytes()
W9, W16, W23 = dt.date(2026, 11, 9), dt.date(2026, 11, 16), dt.date(2026, 11, 23)
END = lambda d: d + dt.timedelta(days=6)  # noqa: E731


# ---------------------------------------------------------------- GAO: what is kept out, and why

def test_bid_protests_and_major_rule_reports_are_left_out_everything_else_goes_to_claude():
    feed = gao.parse(GAO_NOW)
    kinds = {}
    for it in feed:
        kinds.setdefault(gao.kind(it), []).append(gao.b_number(it["link"]) or it["link"].rsplit("/", 1)[-1])
    assert len(feed) == 25 and sum(map(len, kinds.values())) == 25
    assert sorted(kinds["decision"]) == ["B-337988", "B-338606", "gao-27-900747"]
    assert all(b.startswith("B-42") for b in kinds["protest"]) and len(kinds["protest"]) == 9
    assert len(kinds["major rule"]) == 13 and all(b.startswith("B-338") for b in kinds["major rule"])


def test_older_feed_copy_has_one_decision_left_after_protests_and_major_rules():
    # the Nov 15 copy reaches back to Oct 21: one opinion on whether the Congressional Review Act applies (B-338536)
    d = [gao.b_number(i["link"]) for i in gao.parse(GAO_NOV15) if gao.kind(i) == "decision"]
    assert d == ["B-338536"]


def test_combined_protest_links_read_as_their_first_b_number():
    assert gao.b_number("https://www.gao.gov/products/b-424748%2Cb-424748.2%2Cb-424748.3") == "B-424748"
    assert gao.b_number("https://www.gao.gov/products/b-424262.2%2Cb-424262.3") == "B-424262.2"
    assert gao.kind({"link": "https://www.gao.gov/products/b-424262.2%2Cb-424262.3", "description": ""}) == "protest"


def test_gao_double_escaping_is_undone():
    t = [i for i in gao.parse(GAO_NOW) if gao.b_number(i["link"]) == "B-424739"][0]
    assert t["title"] == "Government Retirement & Benefits, Inc." and "&amp;" not in t["description"]


def test_posting_day_is_us_eastern():
    assert gao.day({"pubDate": "Mon, 30 Nov 2026 01:30:00 +0000"}) == dt.date(2026, 11, 29)
    assert gao.day({"pubDate": "Tue, 17 Nov 2026 12:00:00 -0500"}) == dt.date(2026, 11, 17)
    assert gao.day({"pubDate": ""}) is None


def fake(text):
    return lambda url, params=None, **k: text


def test_week_of_nov_16_finds_the_antideficiency_act_decision_and_warns_the_feed_may_have_scrolled():
    items, info = gao.collect(W16, END(W16), fake(GAO_NOW))
    assert [(x["label"], x["date"]) for x in items] == [("B-337988", "2026-11-17")]
    x = items[0]
    assert x["url"] == "https://www.gao.gov/products/b-337988" and x["kind"] == "gao" and x["id"] == "gao-b-337988"
    assert x["title"] == "Application of the Antideficiency Act—Designation of Amounts as an Emergency Requirement"
    assert info["in_week"] == 11 and len(info["protests"]) == 4 and len(info["major_rules"]) == 6
    # the feed's oldest item is from Nov 16 itself, so it can't show nothing from earlier that day scrolled off
    assert info["errors"] and "2026-11-16" in info["errors"][0]


def test_week_of_nov_23_finds_the_cra_opinion_and_the_feed_covers_the_week():
    items, info = gao.collect(W23, END(W23), fake(GAO_NOW))
    assert [x["label"] for x in items] == ["B-338606", "GAO-27-900747"]
    assert info["errors"] == [] and len(info["protests"]) == 5 and len(info["major_rules"]) == 6


def test_week_of_nov_9_from_the_saved_copy_has_only_bid_protests():
    items, info = gao.collect(W9, END(W9), fake(GAO_NOV15))
    assert items == [] and info["in_week"] == 5 and len(info["protests"]) == 5 and info["errors"] == []


def test_a_failed_gao_feed_read_leaves_the_section_out():
    def boom(*a, **k):
        raise RuntimeError("GET https://www.gao.gov/rss/reportslegal.xml failed: HTTP 403")
    items, info = gao.collect(W16, END(W16), boom)
    assert items == [] and "403" in info["errors"][0]


# ---------------------------------------------------------------- House Ethics

def house_get(pages=None):
    pages = pages or {ethics.HOUSE_FEEDS["statement"]: [HOUSE_PR], ethics.HOUSE_FEEDS["post"]: [HOUSE_POSTS]}
    calls = []

    def get(url, params=None, **k):
        if url == ethics.SENATE_FEED:
            return SENATE_FEED                 # page 1 reaches back to Feb 2025: no page 2 for the weeks tested
        if url.startswith("https://www.ethics.senate.gov/wp-content/uploads/"):
            return SENATE_PDF
        n = (params or {}).get("paged", 1)
        calls.append((url, n))
        if n > len(pages[url]):
            raise http.NotFound(f"404 {url}")
        return pages[url][n - 1]
    get.calls = calls
    return get


def test_house_statements_for_each_week_and_reports_folded_into_their_statements():
    got = {}
    for w in (W9, W16, W23):
        items, info = ethics.collect(w, END(w), house_get())
        got[w] = [(x["date"], x["title"].rsplit(" Regarding ", 1)[-1]) for x in items if x["chamber"] == "house"]
        if w == W23:
            assert len(info["folded"]) == 4 and all("/committee-reports/" in u for u in info["folded"])
    assert got[W9] == [("2026-11-09", "Representative Lance Gooden")]
    assert got[W16] == [("2026-11-17", "Statement of the Committee on Ethics"), ("2026-11-20", "Statement of the Committee on Ethics")]
    assert sorted(t for _, t in got[W23]) == ["Brandon Phillips", "Representative Jimmy Gomez", "Representative Mike Collins",
                                              "Representative Troy Nehls"]


def test_folding_is_on_shared_files_not_names():
    # Gomez: the report post links Committee-Report-Rep.-Gomez-1.pdf, the statement Committee-Report-Rep.-Gomez.pdf;
    # they share Appendix-A-Rep.-Gomez.pdf, so the report is folded in
    st = [r for r in ethics.parse_feed(HOUSE_PR) if r["title"].endswith("Jimmy Gomez")][0]
    rp = [r for r in ethics.parse_feed(HOUSE_POSTS) if r["title"].endswith("Jimmy Gomez")][0]
    assert st["uploads"] & rp["uploads"] == {"https://ethics.house.gov/wp-content/uploads/2026/11/Appendix-A-Rep.-Gomez.pdf"}


def test_house_text_has_no_wordpress_tail():
    r = ethics.parse_feed(HOUSE_PR)[0]
    assert "appeared first on" not in r["text"] and r["text"].startswith("Pursuant to Committee Rule 7")
    assert r["date"] == dt.date(2026, 11, 23)


def test_house_feeds_are_read_page_by_page_back_to_the_week():
    get = house_get()
    ethics.collect(W23, END(W23), get)
    # page 1 of the statements feed reaches back to August: no page 2; same for the posts feed
    assert sorted(get.calls) == sorted([(ethics.HOUSE_FEEDS["statement"], 1), (ethics.HOUSE_FEEDS["post"], 1)])
    # a feed whose first page is all inside the week asks for the next page, and stops at a 404
    get = house_get({ethics.HOUSE_FEEDS["statement"]: [HOUSE_PR], ethics.HOUSE_FEEDS["post"]: [HOUSE_POSTS]})
    ethics.collect(dt.date(2026, 11, 23), dt.date(2026, 11, 23), get)
    assert (ethics.HOUSE_FEEDS["statement"], 1) in get.calls


def test_a_house_page_all_in_the_week_reads_the_next_page():
    only_week = re.sub(r"<item>(?:(?!</item>).)*?Aug 2026(?:(?!</item>).)*?</item>", "", HOUSE_PR, flags=re.S)
    pages = {ethics.HOUSE_FEEDS["statement"]: [only_week], ethics.HOUSE_FEEDS["post"]: [HOUSE_POSTS]}
    get = house_get(pages)
    items, info = ethics.collect(W9, END(dt.date(2026, 11, 23)), get)
    assert (ethics.HOUSE_FEEDS["statement"], 2) in get.calls
    assert [e for e in info["errors"] if "house" in e] == []


# ---------------------------------------------------------------- Senate Ethics

def test_senate_feed_posts_dates_categories_and_pdfs():
    rows = ethics.parse_senate_feed(SENATE_FEED)
    r = rows[0]
    assert r["title"] == "Senator James C. Justice – Public Letter of Admonition" and r["date"] == dt.date(2026, 11, 10)
    assert r["link"] == "https://www.ethics.senate.gov/2026/11/10/senator-james-c-justice-public-letter-of-admonition-c0dc2584/"
    assert r["categories"] == ["Public Letters to Members"]
    assert r["pdfs"] == ["https://www.ethics.senate.gov/wp-content/uploads/2026/11/15357116-fc28-41a1-954d-a6e52167d7b8-"
                         "senator-james-c-justice-public-letter-of-admonition.pdf"]
    # carried over from the old site at midnight UTC: the date written (the old list's 6/16/26), not Jun 15 in Washington
    jun = [x for x in rows if x["title"] == "Dear Colleague – Guidance on Member Protection Funds"][0]
    assert jun["date"] == dt.date(2026, 6, 16) and jun["categories"] == ["Dear Colleague Letters"]
    assert len(rows) == 10 and all(x["pdfs"] for x in rows)
    assert not [x for x in rows if "appeared first on" in x["text"]]


def test_senate_day():
    utc = dt.timezone.utc
    assert ethics.senate_day(dt.datetime(2026, 6, 16, tzinfo=utc)) == dt.date(2026, 6, 16)
    assert ethics.senate_day(dt.datetime(2026, 11, 10, 5, tzinfo=utc)) == dt.date(2026, 11, 10)
    assert ethics.senate_day(dt.datetime(2026, 12, 3, 2, 30, tzinfo=utc)) == dt.date(2026, 12, 2)   # 9:30 pm Eastern


def test_senate_pdf_text():
    t = ethics.senate_text("x", lambda url, binary=False, **k: SENATE_PDF)
    assert "STATEMENT OF THE SELECT COMMITTEE ON ETHICS" in t and "Menendez" in t


def test_senate_letter_in_its_week_with_text_and_its_post_as_link():
    items, info = ethics.collect(W9, END(W9), house_get())
    s = [x for x in items if x["chamber"] == "senate"]
    assert [x["title"] for x in s] == ["Senator James C. Justice – Public Letter of Admonition"] and s[0]["has_text"]
    assert s[0]["url"].startswith("https://www.ethics.senate.gov/2026/11/10/") and "index.cfm" not in s[0]["url"]
    assert info["errors"] == [] and info["senate"] == 1


def test_senate_notices_are_counted_not_kept():
    # Mar 2, 2026: two copies of a training-deadline notice ("Notices", "Featured"), never on the old three lists
    w = dt.date(2026, 3, 2)
    items, info = ethics.collect(w, END(w), house_get())
    assert [x for x in items if x["chamber"] == "senate"] == [] and len(info["senate_other"]) == 2


def test_a_failed_senate_feed_read_is_an_error():
    hg = house_get()

    def get(url, params=None, **k):
        if url == ethics.SENATE_FEED:
            raise RuntimeError("HTTP 503")
        return hg(url, params, **k)
    items, info = ethics.collect(W9, END(W9), get)
    assert info["errors"] == ["ethics.senate.gov feed: RuntimeError: HTTP 503"] and info["senate"] == 0


# ---------------------------------------------------------------- screen, prompt, email

def test_every_document_goes_to_claude_with_hit_passages_or_its_opening():
    # whatever the topic's screen: a hit gives passages around it, no hit gives the opening; nothing is dropped
    from congress_ai import patterns
    topics.use("congress-transparency")
    try:
        for d in gao.collect(W16, END(W16), fake(GAO_NOW))[0] + gao.collect(W23, END(W23), fake(GAO_NOW))[0]:
            x = screen.screen_doc(dict(d))
            assert x["screen_hit"] == bool(patterns.hits(d["source"])) and x["passages"]
            if not x["screen_hit"]:
                assert x["passages"][0]["text"].startswith(d["title"][:40])
    finally:
        topics.use("congress-ai")


def test_sources_are_switched_on_per_topic_in_yaml():
    assert topics.get("congress-transparency").SOURCES == ("gao", "ethics", "pages")
    for slug in ("congress-ai", "congress-workforce", "congress-permitting", "congress-nuclear"):
        assert topics.get(slug).SOURCES == ()


def test_prompts_name_the_new_items():
    from congress_ai import classify
    for slug, words in (("congress-transparency", "GAO legal decision"), ("congress-transparency", "Committee on Ethics")):
        topics.use(slug)
        try:
            assert words in classify.system_prompt()
        finally:
            topics.use("congress-ai")
    assert classify.item_prompt({"id": "g", "kind": "gao", "title": "T"}).splitlines()[1] == "GAO legal decision: T"
    assert classify.item_prompt({"id": "e", "kind": "ethics", "chamber": "senate", "title": "T"}).splitlines()[1] == \
        "Senate Ethics Committee release: T"


def kept(x, summary, centrality="main subject", label="Power of the purse"):
    x["verdict"] = {"status": "kept", "topics": [label], "centrality": centrality, "quote_from": "claude",
                    "quote": "quote", "summary": summary}
    return x


def wk_with(**kw):
    return {"bills": [], "meetings": [], "record": [], "upcoming": [], "as_of": None, **kw}


def test_gao_section_lists_kept_decisions_with_the_b_number_as_link():
    topics.use("congress-transparency")
    try:
        d = gao.collect(W16, END(W16), fake(GAO_NOW))[0][0]
        kept(d, "Reviews whether agencies obligated amounts designated as an emergency requirement before they were available.")
        body = render.body(W16, wk_with(gao=[d]))
        assert "## GAO legal decisions" in body
        assert ("- [B-337988](https://www.gao.gov/products/b-337988) Application of the Antideficiency Act—Designation of "
                "Amounts as an Emergency Requirement · posted Nov 17") in body
        assert "Reviews whether agencies" in body
        e = gao.collect(W23, END(W23), fake(GAO_NOW))[0][1]
        kept(e, None)                                       # no checked description: the line alone, never dropped
        body = render.body(W23, wk_with(gao=[e]))
        assert "- [GAO-27-900747](https://www.gao.gov/products/gao-27-900747) GAO Bid Protest Annual Report to Congress " \
               "for Fiscal Year 2026 · posted Nov 24\n" in body
        kept(e, None, centrality="passing mention")         # a passing mention is only in the full list
        assert "GAO-27-900747" not in render.body(W23, wk_with(gao=[e]))
        assert "GAO-27-900747" in render.full_list(W23, wk_with(gao=[e]))
    finally:
        topics.use("congress-ai")


def test_ethics_section_shortens_statement_titles_and_names_the_committee():
    topics.use("congress-transparency")
    try:
        items, _ = ethics.collect(W23, END(W23), house_get())
        x = [i for i in items if i["title"].endswith("Mike Collins")][0]
        kept(x, "Releases the Committee's report on allegations relating to Representative Mike Collins.",
             label="Ethics, financial disclosure and stock trading")
        body = render.body(W23, wk_with(ethics=[x]))
        assert "## Ethics committees" in body
        assert re.search(r"- \[House Ethics\]\(https://ethics\.house\.gov/press-releases/[^)]+\) Statement regarding "
                         r"Representative Mike Collins · posted Nov 23", body)
        passing = kept(dict(items[0]), "Releases a report.", centrality="passing mention")
        assert render.docs_shown(wk_with(ethics=[passing]), "ethics") == []
    finally:
        topics.use("congress-ai")


def test_a_week_with_only_a_gao_decision_is_not_quiet(monkeypatch):
    topics.use("congress-transparency")
    try:
        d = gao.collect(W16, END(W16), fake(GAO_NOW))[0][0]
        screen.screen_doc(d)
        wk = {**wk_with(gao=[d]), "start": W16, "end": END(W16), "congress": 119,
              "misses": {"bills": [], "meetings": [], "record": []}, "record_days": [], "versions": [], "first_run": False,
              "excluded": {}, "errors": [], "counts": {}, "crs": [], "crs_info": {}, "cbo_info": {},
              "gao_info": {"feed_items": 25, "in_week": 11, "protests": [], "major_rules": [], "errors": []}}
        monkeypatch.setattr(run.week, "collect", lambda start, as_of, state: wk)
        monkeypatch.setattr(run.explore, "sample", lambda misses, seed: [])

        def classify(items, cap, llm=None):
            for x in items:
                kept(x, "Reviews whether agencies obligated amounts designated as an emergency requirement.")
            return {"spend": {"usd": 0.01}, "problems": []}
        monkeypatch.setattr(run.classify, "classify", classify)
        e = run.build(W16, dt.datetime(2026, 11, 24, tzinfo=dt.timezone.utc), {}, use_llm=True, cap=1.0)
        m = e["meta"]
        assert not m["quiet"] and m["gao"]["in_email"] == ["gao-b-337988"] and "B-337988" in e["body"]
        assert "gao" not in m["screen"] and m["fetch_errors"] == [] and m["gao"]["errors"] == []
    finally:
        topics.use("congress-ai")


def test_impoundment_and_vacancies_act_work_counts_as_decisions():
    # the feed as saved on Oct 19, 2026 (web.archive.org/web/20261019090343id_/...): three Impoundment Control Act
    # decisions of Oct 7, a Vacancies Act letter and a review of the President's special message of Sep 25
    feed = gao.parse((FIX / "gao_reportslegal_2026-10-19_wayback.xml").read_text())
    d = sorted(gao.b_number(i["link"]) for i in feed if gao.kind(i) == "decision")
    assert d == ["B-337485", "B-337813", "B-337872", "B-338094", "B-338788"]


def test_an_ethics_release_label_counts_the_committee_as_context():
    # Nov 23, 2026 dry run: "On November 23, 2026, the Committee released the attached Report regarding allegations
    # relating to Representative Mike Collins." never says "ethics", so the label was rejected and the line lost
    from congress_ai import classify
    topics.use("congress-transparency")
    try:
        q = "On November 23, 2026, the Committee released the attached Report regarding allegations relating to Representative Mike Collins."
        lab = ["Ethics, financial disclosure and stock trading"]
        assert classify.check_labels(lab, q, "T")[0] == []
        x = {"kind": "ethics", "chamber": "house"}
        assert classify.check_labels(lab, q, "T", classify.label_context(x))[0] == lab
        assert classify.label_context({"kind": "gao", "title": "T"}) == "GAO legal decision: T"
        assert classify.label_context({"kind": "bill"}) == ""
    finally:
        topics.use("congress-ai")


W26 = dt.date(2026, 10, 26)   # a quiet week: no GAO decision (6 protests and a major-rule report), no ethics post


def senate_ok(url, params=None, binary=False, **k):
    return house_get()(url, params)


def transparency_week(monkeypatch, start, gao_get, ethics_get):
    """week.collect for congress-transparency with Congress.gov, CRS and CBO faked empty and GAO and ethics read
    through the given gets."""
    from congress_ai import week
    s = monkeypatch.setattr
    s(week.sources, "published_versions", lambda lo, end, c: [])
    # a real week lists hundreds of updated bills (week.MIN_BILLS_UPDATED); none of these has an action in the week
    s(week.sources, "updated_bills", lambda c, a, b: [{"congress": 119, "type": "HR", "number": str(n)} for n in range(150)])
    s(week.sources, "meetings", lambda c, a, b: [])
    s(week.sources, "record_days", lambda a, b: [])
    s(week.upcoming, "floor_entries", lambda as_of, c, errors, votes=None: [])
    s(week.sources, "house_floor_week", lambda monday, as_of_et, c: [])
    s(week.crs, "collect", lambda start, end, as_of: ([], {"listed": 0, "in_week": 0, "no_text": 0, "errors": []}))
    s(week.cbo, "collect", lambda bills: {"feed_items": 30, "added_from_feed": 0, "errors": []})
    s(week.pages, "collect", lambda start, end, get=None: ([], {"errors": [], "aoc": 0, "cdtf": 0, "sdem": 0}))   # pages.py has its own tests
    s(week.gao, "collect", lambda start, end, real=week.gao.collect: real(start, end, gao_get))
    s(week.ethics, "collect", lambda start, end, real=week.ethics.collect: real(start, end, ethics_get))
    if start is None:
        return None
    topics.use("congress-transparency")
    try:
        return week.collect(start, dt.datetime.combine(start + dt.timedelta(days=9), dt.time(12), dt.timezone.utc),
                            {"seen_versions": {"x": "2026-11-01"}})
    finally:
        topics.use("congress-ai")


def test_gao_and_ethics_failures_hold_the_send(monkeypatch, capsys):
    def boom(*a, **k):
        raise RuntimeError("GET https://www.gao.gov/rss/reportslegal.xml failed: HTTP 403")
    hg = house_get()

    def senate_down(url, params=None, **k):
        if url == ethics.SENATE_FEED:
            raise RuntimeError("HTTP 503")
        return hg(url, params, **k)
    wk = transparency_week(monkeypatch, W16, boom, senate_down)
    out = capsys.readouterr().out
    assert "::error::gao: GAO feed: RuntimeError: GET https://www.gao.gov/rss/reportslegal.xml failed: HTTP 403" in out
    assert "::error::ethics: ethics.senate.gov feed: RuntimeError: HTTP 503" in out
    assert wk["gao"] == [] and wk["errors"] == [
        "gao: GAO feed: RuntimeError: GET https://www.gao.gov/rss/reportslegal.xml failed: HTTP 403",
        "ethics: ethics.senate.gov feed: RuntimeError: HTTP 503"]


def test_a_quiet_gao_and_ethics_week_holds_nothing(monkeypatch, capsys):
    wk = transparency_week(monkeypatch, W26, fake(GAO_NOV15), senate_ok)
    assert wk["gao"] == [] and wk["ethics"] == [] and wk["gao_info"]["in_week"] == 6
    assert wk["errors"] == [] and "::error::" not in capsys.readouterr().out


def test_a_week_with_gao_and_ethics_items_and_no_failures_holds_nothing(monkeypatch):
    wk = transparency_week(monkeypatch, W23, fake(GAO_NOW), senate_ok)
    assert [x["label"] for x in wk["gao"]] == ["B-338606", "GAO-27-900747"] and wk["ethics"]
    assert wk["errors"] == []


def test_the_gao_feed_not_reaching_the_week_holds(monkeypatch):
    # kept from before: the Nov 30 copy starts on Nov 16 itself, so decisions from earlier that day may have scrolled off
    wk = transparency_week(monkeypatch, W16, fake(GAO_NOW), senate_ok)
    assert [e for e in wk["errors"] if e.startswith("gao: GAO feed reaches back only to 2026-11-16")]


def test_an_ethics_house_feed_read_max_pages_deep_holds(monkeypatch):
    only_week = re.sub(r"<item>(?:(?!</item>).)*?Aug 2026(?:(?!</item>).)*?</item>", "", HOUSE_PR, flags=re.S)
    pages = {ethics.HOUSE_FEEDS["statement"]: [only_week] * (ethics.MAX_PAGES + 2), ethics.HOUSE_FEEDS["post"]: [HOUSE_POSTS]}
    hg = house_get(pages)

    def get(url, params=None, binary=False, **k):
        return senate_ok(url, params, binary) if url.startswith("https://www.ethics.senate.gov/") else hg(url, params)
    wk = transparency_week(monkeypatch, W9, fake(GAO_NOV15), get)
    assert [e for e in wk["errors"] if e.startswith("ethics: ethics.house.gov statement feed") and "pages read" in e]


@pytest.mark.parametrize("gao_fails", [True, False])
def test_scheduled_send_of_a_quiet_week_fails_only_when_a_source_failed(monkeypatch, tmp_path, capsys, gao_fails):
    """run.main end to end (week.collect with its sources faked, no model): week of Oct 26 has nothing to send. A failed
    GAO read could be why, so the run exits 3 (held) and state is not saved; with every source read, the quiet week
    is a normal week: exit 0, state saved, nothing sent."""
    import topic_mail
    from congress_ai import explore

    def boom(*a, **k):
        raise RuntimeError("GET https://www.gao.gov/rss/reportslegal.xml failed: HTTP 503")
    transparency_week(monkeypatch, None, boom if gao_fails else fake(GAO_NOV15), senate_ok)
    sent = []
    monkeypatch.setattr(topic_mail, "send", lambda *a, **k: sent.append(a) or {})
    monkeypatch.setattr(explore, "log_path", lambda: tmp_path / "log.csv")
    monkeypatch.setattr(explore, "inscope_path", lambda: tmp_path / "inscope.csv")
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"seen_versions": {"x": "2026-11-01"}, "reported": {}}))
    try:
        code = run.main(["--topic", "congress-transparency", "--week", str(W26), "--as-of", "2026-11-04T12:00:00Z",
                         "--mode", "send", "--no-llm", "--save-state", "--state", str(state),
                         "--out", str(tmp_path / "out"), "--lists", str(tmp_path / "lists")])
    finally:
        topics.use("congress-ai")
    meta = json.loads((tmp_path / "out" / "congress-transparency" / f"{W26}.json").read_text())
    assert meta["quiet"] and sent == []
    if gao_fails:
        assert code == 3 and "HELD: a quiet week with 1 fetch errors" in capsys.readouterr().err
        assert meta["fetch_errors"] == ["gao: GAO feed: RuntimeError: GET https://www.gao.gov/rss/reportslegal.xml "
                                        "failed: HTTP 503"]
        assert json.loads(state.read_text())["seen_versions"] == {"x": "2026-11-01"} and not (tmp_path / "log.csv").exists()
    else:
        assert code == 0 and meta["fetch_errors"] == [] and (tmp_path / "log.csv").exists()


def test_a_senate_letter_whose_pdf_cant_be_read_holds(monkeypatch):
    # the Nov 10 letter to Senator Justice with its PDF a 404: screened on its title only, and the send is held
    def get(url, params=None, binary=False, **k):
        if "/wp-content/uploads/" in url:
            raise http.NotFound("404 " + url)
        return senate_ok(url, params, binary)
    wk = transparency_week(monkeypatch, W9, fake(GAO_NOV15), get)
    assert [x["title"] for x in wk["ethics"] if x["chamber"] == "senate"] == [
        "Senator James C. Justice – Public Letter of Admonition"]
    assert [e for e in wk["errors"] if e.startswith("ethics: ethics.senate.gov text")] and len(wk["errors"]) == 1


B338606 = json.loads((FIX / "b-338606_dry_run_2026-11-23.json").read_text())


def test_a_kept_gao_decision_whose_label_failed_its_check_still_has_its_line():
    """Full dry run, week of Nov 23, 2026 (fixture: the item as that run's items.json recorded it): Claude kept
    B-338606 as the main subject with "Oversight tools (low)"; the quote, cut from GAO's 150-character summary, failed
    the label regex, so the item had no label and was in no section of the email."""
    x = json.loads(json.dumps(B338606))
    assert x["verdict"]["status"] == "kept" and x["verdict"]["topics"] == [] and x["verdict"]["labels_dropped"] == ["Oversight tools"]
    topics.use("congress-transparency")
    try:
        body = render.body(W23, wk_with(gao=[x]))
        assert "## GAO legal decisions" in body and "[B-338606](https://www.gao.gov/products/b-338606)" in body
        # its checked description mostly restates the title (render.adds_to), so the line stands alone; the full list
        # has it
        assert "Reviews whether the Congressional Review Act applies" in render.full_list(W23, wk_with(gao=[x]))
    finally:
        topics.use("congress-ai")


def test_a_gao_decisions_title_counts_toward_its_label_check():
    from congress_ai import classify
    x = json.loads(json.dumps(B338606))
    q = x["verdict"]["quote"]
    topics.use("congress-transparency")
    try:
        assert classify.check_labels(["Oversight tools"], q, x["title"])[0] == []          # the quote alone: rejected
        assert classify.check_labels(["Oversight tools"], q, x["title"], classify.label_context(x))[0] == ["Oversight tools"]
        # the words GAO's titles use reach the labels that cover them
        for title, label in (("Application of the Antideficiency Act—Designation of Amounts", "Power of the purse"),
                             ("U.S. Environmental Protection Agency—Application of Impoundment Control Act", "Power of the purse"),
                             ("Violation of the Time Limit Imposed by the Federal Vacancies Reform Act of 1998", "Rules and procedure"),
                             ("Applicability of the Congressional Review Act to an Order", "Rules and procedure"),
                             ("Applicability of the Congressional Review Act to an Order", "Oversight tools")):
            ctx = classify.label_context({"kind": "gao", "title": title})
            assert classify.check_labels([label], "In May the agency acted.", title, ctx)[0] == [label], (title, label)
    finally:
        topics.use("congress-ai")


def test_a_house_feed_that_never_reaches_the_week_is_an_error_not_a_short_list():
    # every page all inside the week: after MAX_PAGES the rest of the week is unread, so the feed is reported as failed
    only_week = re.sub(r"<item>(?:(?!</item>).)*?Aug 2026(?:(?!</item>).)*?</item>", "", HOUSE_PR, flags=re.S)
    pages = {ethics.HOUSE_FEEDS["statement"]: [only_week] * (ethics.MAX_PAGES + 2), ethics.HOUSE_FEEDS["post"]: [HOUSE_POSTS]}
    get = house_get(pages)
    items, info = ethics.collect(W9, END(dt.date(2026, 11, 23)), get)
    assert len([c for c in get.calls if c[0] == ethics.HOUSE_FEEDS["statement"]]) == ethics.MAX_PAGES
    assert any("statement feed" in e and "pages read without reaching" in e for e in info["errors"])
    assert not [x for x in items if x["chamber"] == "house" and x["url"] in {r["link"] for r in ethics.parse_feed(only_week)}]
