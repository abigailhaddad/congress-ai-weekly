"""CRS reports and CBO estimates (crs.py, cbo.py, render.py), on recorded real data in tests/fixtures/crs_cbo/:

- crsreport_list_2026-11-29.json: api.congress.gov/v3/crsreport?limit=5, fetched 2026-11-29 (public DEMO_KEY);
- IF13349, IF13354, IN12759, LSB11500 .html.gz: the reports' HTML copies on congress.gov/crs_external_products, 2026-11-29;
- cbo_feed_2026-11-29.xml: CBO's publications feed (cbo.gov/publications/all/rss.xml), 2026-11-29;
- cbo_cost_estimates_billstatus.json: the cboCostEstimates of H.R. 2347 and S. 4448 from GPO's BILLSTATUS XML
  (govinfo.gov/bulkdata), the same fields Congress.gov's bill API returns.
"""
import datetime as dt
import gzip
import json
import re
from pathlib import Path

import pytest

from congress_ai import cbo, crs, render, run, screen, sources, topics

FIX = Path(__file__).resolve().parent / "fixtures" / "crs_cbo"
WEEK = dt.date(2026, 11, 16)
END = WEEK + dt.timedelta(days=6)


def html(rid):
    return gzip.decompress((FIX / f"{rid}.html.gz").read_bytes()).decode("utf-8")


def report(rid, title, date="2026-11-18", version=1):
    return {"id": rid, "title": title, "publishDate": f"{date}T05:00:00Z", "version": version, "contentType": "Resources"}


ESTIMATES = json.loads((FIX / "cbo_cost_estimates_billstatus.json").read_text())
FEED = (FIX / "cbo_feed_2026-11-29.xml").read_text()


# ---------------------------------------------------------------- CRS: the list and the week

def test_publish_date_is_the_eastern_day():
    assert crs.publish_date({"publishDate": "2026-11-27T05:00:00Z"}) == dt.date(2026, 11, 27)
    assert crs.publish_date({"publishDate": "2026-11-23T03:00:00Z"}) == dt.date(2026, 11, 22)   # still Sunday in DC
    assert crs.publish_date({"publishDate": None}) is None


def test_the_recorded_list_is_filtered_to_the_week():
    rows = json.loads((FIX / "crsreport_list_2026-11-29.json").read_text())["CRSReports"]
    got = [r["id"] for r in crs.in_week(rows, dt.date(2026, 11, 23), dt.date(2026, 11, 29))]
    assert got == ["LSB11504", "IF10483", "IF11235", "IN11532", "IN12759"]   # by date, then id
    assert crs.in_week(rows, WEEK, END) == []                                # all published after Nov 22
    assert len(crs.in_week(rows + rows, dt.date(2026, 11, 23), dt.date(2026, 11, 29))) == 5   # one row per id


def test_listing_stops_paging_at_records_older_than_the_week():
    calls = []

    def get(url, params, key=None):
        calls.append(params["offset"])
        upd = "2026-11-20T12:00:00Z" if params["offset"] == 0 else "2026-11-10T12:00:00Z"
        return {"CRSReports": [{"id": f"R{params['offset']}", "updateDate": upd}], "pagination": {"next": "more"}}

    rows = crs.listed(WEEK, dt.datetime(2026, 11, 24, tzinfo=dt.timezone.utc), get)
    assert calls == [0, 1] and len(rows) == 2


def test_html_copy_urls():
    assert crs.html_url("IN12759") == "https://www.congress.gov/crs_external_products/IN/HTML/IN12759.html"
    assert crs.html_url("LSB11500") == "https://www.congress.gov/crs_external_products/LSB/HTML/LSB11500.html"
    assert crs.READER_URL.format(id="R48123") == "https://www.congress.gov/crs-product/R48123"


def test_old_numbered_reports_are_read_from_their_series():
    # week of Nov 16, 2026: 97-1011 and 97-615 were republished; their HTML copies are under RS/ and RL/ (checked
    # 2026-12-01), and the old URL (crs_external_products/97-1011/HTML/...) was a 404 that, now, would hold the send
    from congress_common import http
    assert crs.html_urls("97-1011") == ["https://www.congress.gov/crs_external_products/RL/HTML/97-1011.html",
                                        "https://www.congress.gov/crs_external_products/RS/HTML/97-1011.html"]
    tried = []

    def get(url, params=None, **k):
        tried.append(url.split("/")[4])
        if "/RS/" in url:
            return "<html><body>Salaries of Members of Congress: Recent Actions and Historical Tables</body></html>"
        raise http.NotFound("404 " + url)
    assert crs.text("97-1011", get).strip().startswith("Salaries of Members") and tried == ["RL", "RS"]

    def none(url, params=None, **k):
        raise http.NotFound("404 " + url)
    with pytest.raises(http.NotFound):
        crs.text("97-9999", none)
    tried.clear()
    assert crs.text("IF13349", lambda url, *a, **k: tried.append(url) or "<p>x</p>").strip() == "x" and len(tried) == 1


# ---------------------------------------------------------------- CRS: failures are logged (week.py holds the send on them)

def test_a_failed_list_call_leaves_the_section_out():
    def boom(*a, **k):
        raise RuntimeError("GET https://api.congress.gov/v3/crsreport failed: HTTP 503")
    items, info = crs.collect(WEEK, END, dt.datetime(2026, 11, 24, tzinfo=dt.timezone.utc), boom)
    assert items == [] and info["errors"] and "503" in info["errors"][0]


def test_a_missing_key_leaves_the_section_out():
    def nokey(*a, **k):
        raise SystemExit("CONGRESS_API_KEY is not set")
    items, info = crs.collect(WEEK, END, dt.datetime(2026, 11, 24, tzinfo=dt.timezone.utc), nokey)
    assert items == [] and "CONGRESS_API_KEY" in info["errors"][0]


def test_a_report_without_text_is_screened_on_its_title():
    def get(url, params=None, key=None):
        if key == "congress":
            return {"CRSReports": [report("IF13349", "The Role of Circular Finance in Funding AI Investment", "2026-11-16")]}
        raise RuntimeError("timeout")
    items, info = crs.collect(WEEK, END, dt.datetime(2026, 11, 24, tzinfo=dt.timezone.utc), get)
    assert info["no_text"] == 1 and items[0]["has_text"] is False
    assert items[0]["source"].startswith("The Role of Circular Finance")


# ---------------------------------------------------------------- CRS: screened like any item, both ways

@pytest.mark.parametrize("slug, rid, title, passes", [
    ("congress-ai", "IF13349", "The Role of Circular Finance in Funding AI Investment", True),
    ("congress-permitting", "IN12759", "The Bipartisan American Affordability and Jobs Act of 2026: Changes to When "
                                       "National Environmental Policy Act Reviews Are Required", True),
    ("congress-permitting", "IF13349", "The Role of Circular Finance in Funding AI Investment", False),
    ("congress-nuclear", "LSB11500", "Federal District Court Holds That 18 U.S.C. § 611, the Federal Bar on Alien "
                                     "Voting, Is Unconstitutional", False),
    ("congress-ai", "IN12759", "The Bipartisan American Affordability and Jobs Act of 2026: Changes to When "
                               "National Environmental Policy Act Reviews Are Required", False),
])
def test_crs_reports_go_through_the_topic_screen(slug, rid, title, passes):
    topics.use(slug)
    try:
        x = screen.screen_item(crs.item(report(rid, title), sources.strip_html(html(rid))))
        assert (x is not None) == passes
        if x:
            assert x["kind"] == "crs" and x["label"] == rid and x["passages"]
            assert all(p["text"] in re.sub(r"\s+", " ", x["source"]) for p in x["passages"])
    finally:
        topics.use("congress-ai")


# ---------------------------------------------------------------- CBO: matching and which estimate

def test_bill_numbers_in_cbo_titles():
    assert cbo.named_bills("H.R. 7495, a bill to authorize") == {"HR7495"}
    assert cbo.named_bills("Preliminary Estimate ... an Amendment in the Nature of a Substitute to H.R. 2347, the Survivor "
                           "Justice Tax Prevention Act") == {"HR2347"}
    assert cbo.named_bills("Estimated Budgetary Effects of S. 5526, the Agricultural Act of 2026") == {"S5526"}
    assert cbo.named_bills("S.J.Res. 12, x") == {"SJRES12"} and cbo.named_bills("H. Con. Res. 3") == {"HCONRES3"}
    for t in ("An Analysis of the Navy's Fiscal Year 2027 Shipbuilding Plan", "CBO's 2027 plan", "U.S. 2026 outlook"):
        assert cbo.named_bills(t) == set()
    assert cbo.bill_token("H.J.Res. 12") == "HJRES12"


def test_feed_estimates_attach_only_to_the_bill_they_name():
    items = cbo.feed(lambda url: FEED)
    assert len(items) == 30 and all(e["url"].startswith("https://www.cbo.gov/publication/") for e in items)
    bills = [{"label": "S. 2887"}, {"label": "H.R. 2887"}, {"label": "H.R. 7495"}, {"label": "S. 1"}]
    assert cbo.attach(bills, items) == 2
    assert [e["url"] for e in bills[0]["cbo_estimates"]] == ["https://www.cbo.gov/publication/62930"]
    assert bills[1]["cbo_estimates"] == [] and bills[3]["cbo_estimates"] == []
    assert bills[2]["cbo_estimates"][0]["description"].startswith("As ordered reported by the House Committee on Natural Resources")


def test_feed_does_not_duplicate_what_congress_gov_already_links():
    b = {"label": "H.R. 2347", "cbo_estimates": cbo.from_detail({"cboCostEstimates": ESTIMATES["119-hr-2347"]})}
    assert cbo.attach([b], cbo.feed(lambda url: FEED)) == 0     # the feed's 62908 is Congress.gov's 62908
    assert len(b["cbo_estimates"]) == 2


def test_a_failed_feed_read_is_logged_not_raised():
    info = cbo.collect([{"label": "H.R. 1"}], lambda url: (_ for _ in ()).throw(RuntimeError("HTTP 403")))
    assert info["errors"] and info["added_from_feed"] == 0


def bill_with(key, section="moved"):
    return {"kind": "bill", "id": key, "section": section,
            "cbo_estimates": cbo.from_detail({"cboCostEstimates": ESTIMATES[key]})}


def test_a_bill_that_moved_shows_its_newest_estimate_even_if_older_than_the_week():
    e = cbo.pick(bill_with("119-hr-2347"), WEEK, END)
    assert e["url"] == "https://www.cbo.gov/publication/62908" and cbo.day(e) == dt.date(2026, 11, 13)
    assert cbo.pick(bill_with("119-s-4448"), WEEK, END)["url"] == "https://www.cbo.gov/publication/62861"


def test_a_new_or_late_bill_shows_only_an_estimate_from_the_week():
    assert cbo.pick(bill_with("119-hr-2347", section="new"), WEEK, END) is None
    assert cbo.pick(bill_with("119-hr-2347", section="late"), dt.date(2026, 11, 9), dt.date(2026, 11, 15))["url"] \
        == "https://www.cbo.gov/publication/62908"


def test_an_estimate_after_the_week_is_not_shown():
    assert cbo.pick(bill_with("119-hr-2347"), dt.date(2026, 11, 2), dt.date(2026, 11, 8))["url"] \
        == "https://www.cbo.gov/publication/62383"                 # the Nov 13 letter came after that week


def test_feed_dates_and_congress_gov_dates_read_the_same_way():
    assert cbo.day({"pubDate": "Tue, 24 Nov 2026 14:37:00 -0500"}) == dt.date(2026, 11, 24)
    assert cbo.day({"pubDate": "2026-11-13T14:40:00Z"}) == dt.date(2026, 11, 13)
    assert cbo.day({"pubDate": "soon"}) is None


# ---------------------------------------------------------------- the email

def kept(x, centrality="main subject", summary=None, labels=("AI and frontier models",)):
    x["verdict"] = {"status": "kept", "topics": list(labels), "centrality": centrality, "quote_from": "claude",
                    "quote": "AI companies view this funding as critical to refine their models and secure market share",
                    "summary": summary}
    return x


def crs_item(rid="IF13349", title="The Role of Circular Finance in Funding AI Investment", **kw):
    return kept(crs.item(report(rid, title, "2026-11-16"), sources.strip_html(html(rid))), **kw)


def moved_bill(key, label, n):
    actions = [{"date": "2026-11-19", "text": "Passed Senate with an amendment by Yea-Nay Vote. 62 - 33. Record Vote Number: 270."}]
    return kept({**bill_with(key), "label": label, "url": f"https://www.congress.gov/bill/119th-congress/x/{n}",
                 "title": "Sample Act", "sponsor": "Sen. A B (R-XX)", "week_actions": actions, "groups": []},
                summary="Requires agencies to use artificial intelligence for comment analysis.")


def week(**kw):
    return {"bills": [], "meetings": [], "record": [], "upcoming": [], "as_of": None, **kw}


def test_crs_section_lists_kept_reports_with_short_linked_ids():
    summ = "Explains how circular financing among AI companies funds data centers, chips and cloud infrastructure."
    wk = week(crs=[crs_item(summary=summ), crs_item("IF13354", "The White House Office of Science and Technology Policy: "
                                                    "Overview and Considerations for Congress", centrality="passing mention",
                                                    summary="Describes the Office of Science and Technology Policy.")])
    body = render.body(WEEK, wk)
    head = "## " + topics.TEXT["sections"]["crs"]
    assert head in body and head == "## CRS reports"                                  # no count in the heading
    assert "[IF13349](https://www.congress.gov/crs-product/IF13349) The Role of Circular Finance in Funding AI " \
           "Investment · published Nov 16  \n  " + summ in body
    assert "IF13354" not in body                                                       # a passing mention: full list only
    assert "IF13354" in render.full_list(WEEK, wk)
    assert "Top item" not in body                                                      # a CRS report never leads


def test_crs_report_without_a_checked_description_is_not_in_the_email():
    wk = week(crs=[crs_item(summary=None)])
    assert "IF13349" not in render.body(WEEK, wk) and "IF13349" in render.full_list(WEEK, wk)


def test_an_updated_report_says_updated():
    x = crs_item(summary="Explains how circular financing among AI companies funds data centers.")
    x["version"] = 3
    assert "· updated Nov 16" in render.body(WEEK, week(crs=[x]))


def test_unreviewed_crs_reports_hold_the_send_and_are_not_noted():
    # Abigail, Dec 1, 2026: a run with an error does not send, so the email never explains a missing review.
    x = crs_item()
    x["verdict"] = {"status": "unreviewed", "topics": [], "quote": None, "quote_from": None, "centrality": None,
                    "why": "model error"}
    wk = week(crs=[x, crs_item("IF13354")])
    assert render.unreviewed(wk) == 1
    assert "not reviewed" not in render.body(WEEK, wk)


def test_cbo_line_sits_under_the_bill_with_cbos_own_words():
    wk = week(bills=[moved_bill("119-s-4448", "S. 4448", 4448), moved_bill("119-hr-2347", "H.R. 2347", 2347)])
    for b in wk["bills"]:            # named as the estimates name them: one of another Act is not shown (cbo.scores_another_act)
        b["title"] = next(re.search(r"(?:S\. 4448, |Effects of the )(.+?Act(?: of \d{4})?)", e["title"]).group(1)
                          for e in b["cbo_estimates"] if re.search(r"S\. 4448, .+Act|Effects of the .+Act", e["title"]))
    body = render.body(WEEK, wk)
    # 2026-11-30: the line says whose estimate it is and what version it covers, in plain words from CBO's line
    s4448 = ("[CBO cost estimate](https://www.cbo.gov/publication/62861) for S. 4448, published Oct 16, covering the "
             "version the Senate Committee on Commerce, Science, and Transportation approved on July 22, 2026")
    assert s4448 in body                                                   # CBO's version line is never cut
    # a letter (2026-12-01): never its quoted title; "Preliminary" and "an Amendment ... to H.R. 2347" from the title
    hr = ("[CBO preliminary estimate](https://www.cbo.gov/publication/62908) for H.R. 2347, published Nov 13, of an "
          "amendment to the bill")
    assert re.search(re.escape(hr) + r"(?:  )?\n", body)
    assert "titled" not in body and "Survivor Justice" not in body
    assert "62383" not in body                                             # only the newest estimate
    assert not re.search(r"\$\s?\d", body)                                 # no cost figure: CBO's text can't be read
    assert s4448 in render.full_list(WEEK, wk)


def test_links_stay_short_identifiers():
    wk = week(bills=[moved_bill("119-s-4448", "S. 4448", 4448)],
              crs=[crs_item(summary="Explains how circular financing among AI companies funds data centers.")])
    texts = re.findall(r"\[([^\]]+)\]\(", render.body(WEEK, wk))
    assert texts and all(re.fullmatch(r"S\. \d+|IF\d+|CBO (?:cost|preliminary) estimate|How this is made|Code", t)
                         for t in texts), texts


def test_crs_and_cbo_failures_reach_fetch_errors(monkeypatch):
    """CRS items are counted in meta['crs'], not meta['screen']; CRS and CBO failures are in meta['crs']['errors'] and
    meta['cbo']['errors'], and (copied there by week.collect) in fetch_errors, which hold a scheduled send."""
    x = crs_item()
    del x["verdict"]
    wk = {**week(crs=[x]), "start": WEEK, "end": END, "congress": 119, "misses": {"bills": [], "meetings": [], "record": []},
          "record_days": [], "versions": [], "first_run": False, "excluded": {},
          "errors": ["crs: CRS text IF1: timeout", "cbo: CBO feed: HTTP 403"], "counts": {},
          "crs_info": {"listed": 1, "in_week": 1, "no_text": 0, "errors": ["CRS text IF1: timeout"], "screened": 1},
          "cbo_info": {"feed_items": 0, "added_from_feed": 0, "errors": ["CBO feed: HTTP 403"]}}
    monkeypatch.setattr(run.week, "collect", lambda start, as_of, state: wk)
    monkeypatch.setattr(run.explore, "sample", lambda misses, seed: [])
    e = run.build(WEEK, dt.datetime(2026, 11, 24, tzinfo=dt.timezone.utc), {}, use_llm=False, cap=1.0)
    m = e["meta"]
    assert "crs" not in m["screen"] and m["fetch_errors"] == ["crs: CRS text IF1: timeout", "cbo: CBO feed: HTTP 403"]
    assert m["crs"]["unreviewed"] == 1 and m["crs"]["errors"] == ["CRS text IF1: timeout"]
    assert m["cbo"]["errors"] == ["CBO feed: HTTP 403"]


def collect_with_crs_and_cbo(monkeypatch, cbo_get, crs_get=None):
    from congress_ai import week
    s = monkeypatch.setattr
    s(week.sources, "published_versions", lambda lo, end, c: [])
    s(week.sources, "updated_bills", lambda c, a, b: [{"congress": 119, "type": "HR", "number": "2347",
                                                       "title": "Bipartisan American Affordability and Jobs Act of 2026",
                                                       "latestAction": {"actionDate": "2026-11-19"}}])
    s(week.sources, "latest_text_package", lambda k: "BILLS-119hr2347eas")
    s(week.sources, "bill_text", lambda pkg: "Sec. 1. Artificial intelligence tools for comment analysis.")
    s(week.sources, "bill_detail", lambda k: {"title": "Bipartisan American Affordability and Jobs Act of 2026",
                                              "introducedDate": "2025-03-25", "sponsors": [],
                                              "cboCostEstimates": ESTIMATES["119-hr-2347"]})
    s(week.sources, "bill_actions", lambda k: [{"actionDate": "2026-11-19", "text": "Passed Senate with an amendment."}])
    s(week.sources, "meetings", lambda c, a, b: [])
    s(week.upcoming, "floor_entries", lambda as_of, c, errors, votes=None: [])
    s(week.sources, "house_floor_week", lambda monday, as_of_et, c: [])
    s(week.sources, "bill_title_rows", lambda k: [])
    s(week.sources, "text_versions", lambda k: {"EAS": "2026-11-19"})
    s(week.sources, "record_days", lambda a, b: [])
    s(week.cbo.http, "get", cbo_get)

    def two_reports(url, params=None, key=None):
        if key == "congress":
            return {"CRSReports": [report("IF13349", "The Role of Circular Finance in Funding AI Investment", "2026-11-16"),
                                   report("LSB11500", "Federal District Court Holds That 18 U.S.C. § 611 ...", "2026-11-18")]}
        return html(url.rsplit("/", 1)[1][:-5])
    real = week.crs.collect
    s(week.crs, "collect", lambda start, end, as_of: real(start, end, as_of, crs_get or two_reports))
    topics.use("congress-ai")
    return week.collect(WEEK, dt.datetime(2026, 11, 24, 21, tzinfo=dt.timezone.utc), {"seen_versions": {"x": "2026-11-01"}})


def test_collect_carries_crs_reports_and_cbo_estimates_and_a_cbo_failure_holds(monkeypatch, capsys):
    """week.collect end to end with every source faked: Congress.gov's CBO links reach the bill, CRS reports are
    screened, and a failed CBO feed read lands in errors (fetch_errors, which hold a send)."""
    wk = collect_with_crs_and_cbo(monkeypatch, lambda url, *a, **k: (_ for _ in ()).throw(RuntimeError("HTTP 403")))
    assert [b["id"] for b in wk["bills"]] == ["119-hr-2347"]
    assert [e["url"] for e in wk["bills"][0]["cbo_estimates"]] == ["https://www.cbo.gov/publication/62383",
                                                                   "https://www.cbo.gov/publication/62908"]
    # the AI screen is broad on purpose: the legal sidebar passes on "preemption"; Claude, not the screen, drops it
    assert [x["label"] for x in wk["crs"]] == ["IF13349", "LSB11500"]
    assert wk["crs_info"]["in_week"] == 2 and wk["crs_info"]["screened"] == 2
    assert wk["cbo_info"]["errors"] == ["CBO feed: RuntimeError: HTTP 403"]
    assert wk["errors"] == ["cbo: CBO feed: RuntimeError: HTTP 403"]
    assert "::error::cbo: CBO feed: RuntimeError: HTTP 403" in capsys.readouterr().out


def test_collect_with_cbo_and_crs_read_has_no_errors(monkeypatch):
    wk = collect_with_crs_and_cbo(monkeypatch, lambda url, *a, **k: FEED)
    assert wk["cbo_info"]["errors"] == [] and wk["crs_info"]["errors"] == [] and wk["errors"] == []
    assert wk["cbo_info"]["feed_items"] > 0


def test_a_week_with_no_crs_reports_is_not_an_error(monkeypatch):
    wk = collect_with_crs_and_cbo(monkeypatch, lambda url, *a, **k: FEED, crs_get=lambda url, params=None, key=None:
                                  {"CRSReports": []})
    assert wk["crs"] == [] and wk["crs_info"]["in_week"] == 0 and wk["errors"] == []


def test_a_failed_crs_list_holds(monkeypatch):
    def list_fails(url, params=None, key=None):
        raise RuntimeError("GET https://api.congress.gov/v3/crsreport failed: HTTP 503")
    wk = collect_with_crs_and_cbo(monkeypatch, lambda url, *a, **k: FEED, crs_get=list_fails)
    assert wk["errors"] == ["crs: CRS list: RuntimeError: GET https://api.congress.gov/v3/crsreport failed: HTTP 503"]


def test_a_crs_report_whose_text_cant_be_read_holds(monkeypatch):
    def text_fails(url, params=None, key=None):
        if key == "congress":
            return {"CRSReports": [report("IF13349", "The Role of Circular Finance in Funding AI Investment", "2026-11-16")]}
        raise RuntimeError("timeout")
    wk = collect_with_crs_and_cbo(monkeypatch, lambda url, *a, **k: FEED, crs_get=text_fails)
    assert wk["crs_info"]["no_text"] == 1 and wk["errors"] == ["crs: CRS text IF13349: RuntimeError: timeout"]


def test_a_report_whose_header_says_updated_is_labelled_updated():
    # IF13151 (Nov 18, 2026): the API listed version 1, the report's header says "Updated November 18, 2026"
    from congress_ai import crs
    r = {"id": "IF13151", "title": "Agentic Artificial Intelligence and Cyberattacks", "version": 1,
         "publishDate": "2026-11-18T05:00:00Z"}
    assert crs.item(r, "Agentic Artificial Intelligence and Cyberattacks Updated November 18, 2026 (IF13151) ...")["updated"]
    assert not crs.item(r, "Agentic Artificial Intelligence and Cyberattacks November 18, 2026 (IF13151) ...")["updated"]



def test_cbo_versions_in_plain_words():
    from congress_ai import render as r
    e = lambda d: {"description": d, "title": "H.R. 7934, Settlement Agreement Information Database Act of 2026"}
    assert r.cbo_what(e("As ordered reported by the House Committee on Oversight and Government Reform on March 18, "
                        "2026")) == ("covering the version the House Committee on Oversight and Government Reform "
                                     "approved on March 18, 2026")
    assert r.cbo_what(e("As passed by the Senate on November 19, 2026")) == ("covering the version the Senate passed on "
                                                                            "November 19, 2026")
    assert r.cbo_what(e("As introduced on May 2, 2026")) == "covering the bill as introduced on May 2, 2026"
    assert r.cbo_what(e("As enacted in Public Law 119-60")) == "as enacted in Public Law 119-60"   # other forms: CBO's words


LETTER = ("Preliminary Estimate of the Budgetary Effects of the Bipartisan American Affordability and Jobs Act of 2026, "
          "an Amendment in the Nature of a Substitute to H.R. 2347, the Survivor Justice Tax Prevention Act")


def _line(title, bill="H.R. 2347", description="Letter to the Honorable Ron Johnson and the Honorable Jeff Merkley"):
    from congress_ai import render as r
    return r.cbo_line({"title": title, "description": description, "url": "https://www.cbo.gov/publication/62908",
                       "pubDate": "2026-11-13T14:40:00Z"}, 2026, bill)


def test_a_cbo_letter_is_named_by_what_its_title_says_never_by_the_quoted_title():
    """2026-12-01: the Nov 13 letter on H.R. 2347 (Congress.gov's cboCostEstimates, its line 'Letter to ...') had its
    whole 192-character title quoted. Now: 'preliminary' and 'an amendment to the bill', each in the title; no
    'Senate' (the title does not say whose amendment)."""
    assert _line(LETTER) == ("[CBO preliminary estimate](https://www.cbo.gov/publication/62908) for H.R. 2347, "
                             "published Nov 13, of an amendment to the bill")
    assert "Senate" not in _line(LETTER)


def test_other_cbo_title_shapes():
    base = "https://www.cbo.gov/publication/62908"
    # an amendment, not called preliminary
    assert _line("Estimated Budgetary Effects of an Amendment in the Nature of a Substitute to H.R. 2347") == (
        f"[CBO cost estimate]({base}) for H.R. 2347, published Nov 13, of an amendment to the bill")
    # preliminary, no amendment
    assert _line("Preliminary Estimate of the Budgetary Effects of H.R. 2347") == (
        f"[CBO preliminary estimate]({base}) for H.R. 2347, published Nov 13")
    # an amendment to another bill: not "to the bill"
    assert _line("Estimate of an Amendment in the Nature of a Substitute to S. 12", bill="H.R. 2347") == (
        f"[CBO cost estimate]({base}) for H.R. 2347, published Nov 13")
    # anything else: the bare line, never a quoted title
    for t in ("CBO's Estimates of the Budgetary Effects of Increasing Funding for the Health Care Fraud and Abuse "
              "Control Account", "H.R. 2347, Survivor Justice Tax Prevention Act", ""):
        assert _line(t) == f"[CBO cost estimate]({base}) for H.R. 2347, published Nov 13", t
    # lower-case "s 12" in prose is not a bill number
    assert _line("Estimate of an amendment to sections 12 and 13") == (
        f"[CBO cost estimate]({base}) for H.R. 2347, published Nov 13")
    # a version line still wins over the title
    assert _line(LETTER, description="As passed by the Senate on November 19, 2026") == (
        f"[CBO cost estimate]({base}) for H.R. 2347, published Nov 13, covering the version the Senate passed on "
        "November 19, 2026")


def test_listing_sends_no_end_time():
    # 2026-12-01: Congress.gov's toDateTime dropped 16 of 61 products whose updateDate was inside the window
    seen = []

    def get(url, params, key=None):
        seen.append(params)
        return {"CRSReports": [], "pagination": {}}
    crs.listed(WEEK, dt.datetime(2026, 11, 24, tzinfo=dt.timezone.utc), get)
    assert seen and "toDateTime" not in seen[0] and seen[0]["fromDateTime"] == "2026-11-15T05:00:00Z"   # a day early


@pytest.mark.parametrize("title, estimate, other", [
    # the Dec 14 and Dec 21, 2026 weeks, as Congress.gov and CBO name them
    ("America the Beautiful Act", "Estimated Budgetary Effects of H.R. 6703, the Lower Health Care Premiums for All Americans Act", True),
    ("ROTOR Act", "H.R. 7613, ALERT Act", True),
    ("World War II Women's Memorial Location Act (now includes the Pandemic and All-Hazards Preparedness and Response Act of 2026)",
     "H.R. 2290, World War II Women’s Memorial Location Act", True),
    ("USCP Empowerment Act of 2026", "H.R. 3334, USCP Empowerment Act of 2025", False),
    ("GOOD Act", "S. 252, Guidance Out Of Darkness Act", False),
    ("Chip EQUIP Act", "H.R. 6207, Chip Equipment Quality, Usefulness, and Integrity Protection Act of 2026", False),
    ("To make revisions in title 51, United States Code", "H.R. 5174, a bill to make revisions in title 51, United States Code", False),
])
def test_an_estimate_of_another_act_is_not_shown(title, estimate, other):
    e = {"title": estimate, "pubDate": "2026-10-01T12:00:00Z", "url": "https://www.cbo.gov/publication/1"}
    assert cbo.scores_another_act(e, title) is other
    got = cbo.pick({"title": title, "section": "moved", "cbo_estimates": [e]}, dt.date(2026, 12, 14), dt.date(2026, 12, 20))
    assert (got is None) is other
