"""A bill that moved, renamed since the text the email would describe it from (week.rename_check): screened and judged
on its current title alone, shown under that title with no description, never the top item. A bill whose text is
current is unchanged. Titles and text versions are Congress.gov's, from GovInfo's BILLSTATUS files of Dec 1, 2026
(fixtures/renamed-bills-2026-12-01.json, shaped like api.congress.gov's /titles and /text answers); the window between
a new version's titles reaching Congress.gov and its text being listed is played by leaving the newer text out."""
import datetime as dt
import json
from pathlib import Path

from congress_common import congress as cc

from congress_ai import classify, render, topics, week

FX = Path(__file__).parent / "fixtures"
BILLS = json.loads((FX / "renamed-bills-2026-12-01.json").read_text(encoding="utf-8"))
HR185_IH = (FX / "BILLS-119hr185ih-head.txt").read_text(encoding="utf-8")   # the 2025 Responsible Legislating Act
W30 = dt.date(2026, 11, 30)
W16 = dt.date(2026, 11, 16)


def rows(key):
    return [{"title": x["title"], "type": x.get("titleType") or "", "version": x.get("billTextVersionCode") or None}
            for x in BILLS[key]["titles"]["titles"]]


def versions(key, upto=None):
    vs = cc.text_versions(BILLS[key]["text"])
    return {c: d for c, d in vs.items() if d and d <= vs[upto]} if upto else vs


def fake_titles(monkeypatch, upto=None, extra=None):
    """sources.bill_title_rows / text_versions from the fixture; text versions only up to upto[key]."""
    monkeypatch.setattr(week.sources, "bill_title_rows", lambda k: (extra or {}).get(k, []) + rows(k))
    monkeypatch.setattr(week.sources, "text_versions", lambda k: versions(k, (upto or {}).get(k)))


def schedule_nov30():
    """The House floor schedule for the week of Nov 30, 2026, as it stood Nov 30 at 21:30 (H.R. 185 added at 17:54)."""
    xml = (FX / "house-floor-2026-11-30-2130.xml").read_text(encoding="utf-8")
    orig = cc.http.get
    cc.http.get = lambda u, *a, **k: xml
    try:
        return cc.house_floor_week(W30, dt.datetime(2026, 11, 30, 22), 119)
    finally:
        cc.http.get = orig


# ---------------------------------------------------------------- rename_check

def test_hr_2347_between_its_senate_passage_and_the_senate_text_is_renamed(monkeypatch):
    # passed the Senate with an amendment Nov 19, 2026 (EAS title dated Nov 21); the newest text listed until the
    # Senate's text is the Survivor Justice Tax Prevention Act as placed on the Senate calendar (PCS)
    fake_titles(monkeypatch, upto={"119-hr-2347": "PCS"})
    c = week.rename_check("119-hr-2347", "BILLS-119hr2347pcs", "SURVIVOR JUSTICE TAX PREVENTION ACT ...",
                          "Bipartisan American Affordability and Jobs Act of 2026")
    assert c == {"renamed": True, "title": "Bipartisan American Affordability and Jobs Act of 2026", "why": "titles",
                 "old": "Survivor Justice Tax Prevention Act"}


def test_hr_2347_with_its_senate_text_is_not_renamed(monkeypatch):
    fake_titles(monkeypatch)
    c = week.rename_check("119-hr-2347", "BILLS-119hr2347eas", "Bipartisan American Affordability and Jobs Act of 2026 ...",
                          "Bipartisan American Affordability and Jobs Act of 2026")
    assert not c["renamed"] and c["title"] == "Bipartisan American Affordability and Jobs Act of 2026"


def test_hr_185_on_the_weeks_floor_schedule_is_renamed_before_congress_gov_lists_the_new_title(monkeypatch):
    # Dec 1, 2026: Congress.gov lists only the 2025 titles; the week's schedule names it "Epstein Files Transparency
    # Act II, as amended"; the newest text is the 2025 introduced bill
    fake_titles(monkeypatch)
    f = {x["key"]: x for x in schedule_nov30()}["119-hr-185"]
    c = week.rename_check("119-hr-185", "BILLS-119hr185ih", HR185_IH, "Responsible Legislating Act", f)
    assert c == {"renamed": True, "title": "Epstein Files Transparency Act II", "why": "floor",
                 "old": "Responsible Legislating Act"}
    # without the schedule (a later week) and once Congress.gov lists the passed title, the titles alone catch it
    passed = {"119-hr-185": [{"title": "Epstein Files Transparency Act II", "type": "Short Title(s) as Passed House",
                              "version": "EH"}]}
    fake_titles(monkeypatch, extra=passed)
    c = week.rename_check("119-hr-185", "BILLS-119hr185ih", HR185_IH, "Epstein Files Transparency Act II")
    assert c["renamed"] and c["title"] == "Epstein Files Transparency Act II" and c["why"] == "titles"


def test_a_floor_bill_whose_text_is_current_is_not_renamed(monkeypatch):
    # H.R. 2347 on the same schedule ("Senate amendment to H.R. 2347"), its Senate text held
    fake_titles(monkeypatch)
    f = {x["key"]: x for x in schedule_nov30()}["119-hr-2347"]
    c = week.rename_check("119-hr-2347", "BILLS-119hr2347eas",
                          "SECTION 1. SHORT TITLE. This Act may be cited as the ``Bipartisan American Affordability and "
                          "Jobs Act of 2026''.", "Bipartisan American Affordability and Jobs Act of 2026", f)
    assert not c["renamed"] and c["title"] == "Bipartisan American Affordability and Jobs Act of 2026"


def test_s_1383_is_shown_by_its_texts_title_not_the_stale_display_title(monkeypatch):
    # Congress.gov's display title is still the Senate bill's; the newest text (EAH, Feb 11, 2026) is the SAVE America Act
    fake_titles(monkeypatch)
    c = week.rename_check("119-s-1383", "BILLS-119s1383eah", "SAVE America Act ...", BILLS["119-s-1383"]["display"])
    assert not c["renamed"] and c["title"] == "SAVE America Act"


# ---------------------------------------------------------------- week.collect

def collect(monkeypatch, bills, texts, start, floor=(), topic="congress-transparency", details=None):
    """week.collect with every source faked: bills are Congress.gov's updated list, texts {key: (package, text)}."""
    s = monkeypatch.setattr
    screened = []
    s(week.sources, "published_versions", lambda lo, end, c: [])
    s(week.sources, "updated_bills", lambda c, a, b: bills)
    s(week.sources, "latest_text_package", lambda k: texts[k][0])
    s(week.sources, "bill_text", lambda pkg: next(t for p, t in texts.values() if p == pkg))
    listed_keys = {f"119-{b['type'].lower()}-{b['number']}": b for b in bills}
    # a floor-schedule bill not in the list (week.collect checks its own record): no action in the window
    s(week.sources, "bill_detail", lambda k: {"title": listed_keys[k]["title"], "introducedDate": "2025-01-03",
                                              "sponsors": [{"fullName": "Rep. X", "party": "D", "state": "MA"}]}
      if k in listed_keys else (details or {}).get(k) or {"title": "", "latestAction": {"actionDate": "2025-01-01", "text": "Introduced"}})
    s(week.sources, "bill_actions", lambda k: [{"actionDate": str(start + dt.timedelta(days=2)), "text": next(
        b["latestAction"]["text"] for b in bills if f"119-{b['type'].lower()}-{b['number']}" == k)}])
    s(week.sources, "member_label", lambda m: "Rep. X")
    s(week.sources, "house_floor_week", lambda monday, as_of_et, c: list(floor))
    s(week.sources, "meetings", lambda c, a, b: [])
    s(week.upcoming, "floor_entries", lambda as_of, c, errors, votes=None: [])
    s(week.sources, "record_days", lambda a, b: [])
    s(week.cbo, "collect", lambda bills: {"feed_items": 0, "added_from_feed": 0, "errors": []})
    s(week.crs, "collect", lambda start, end, as_of: ([], {"listed": 0, "in_week": 0, "errors": []}))
    # the transparency topic also reads GAO and ethics: faked empty, so no test reads the live feeds (a GAO feed that
    # no longer reaches the week is an error that holds the send)
    s(week.gao, "collect", lambda start, end: ([], {"feed_items": 25, "in_week": 0, "protests": [], "major_rules": [], "errors": []}))
    s(week.ethics, "collect", lambda start, end: ([], {"house": 0, "senate": 0, "folded": [], "no_text": [], "errors": []}))
    real = week.screen.screen_item
    s(week.screen, "screen_item", lambda x: screened.append(dict(x)) or real(x))
    topics.use(topic)
    try:
        return week.collect(start, dt.datetime.combine(start + dt.timedelta(days=8), dt.time(21), dt.timezone.utc),
                            {"seen_versions": {"x": "2026-11-01"}}), screened
    finally:
        topics.use("congress-ai")


def listed(key, title, action, date):
    c, t, n = key.split("-")
    return {"congress": int(c), "type": t.upper(), "number": n, "title": title,
            "latestAction": {"actionDate": date, "text": action}}


def test_hr_185_passed_under_its_floor_title_is_judged_on_that_title_alone(monkeypatch):
    # The week of Nov 30, 2026, once the House has passed H.R. 185 (the vote had not happened on Dec 1; the action
    # line is a stand-in, the titles, text and schedule are real). Congress.gov still lists the 2025 titles and the
    # 2025 text: the email must not describe the Responsible Legislating Act.
    fake_titles(monkeypatch)
    action = "On motion to suspend the rules and pass the bill, as amended Agreed to by the Yeas and Nays."
    wk, screened = collect(monkeypatch, [listed("119-hr-185", "Responsible Legislating Act", action, "2026-12-02")],
                           {"119-hr-185": ("BILLS-119hr185ih", HR185_IH)}, W30, floor=schedule_nov30())
    first = next(x for x in screened if x["id"] == "119-hr-185")
    assert first["source"] == "Epstein Files Transparency Act II" and not first["has_text"]   # the old text never screened
    [b] = wk["bills"]
    assert b["renamed"] and b["title"] == "Epstein Files Transparency Act II" and b["section"] == "moved"
    assert b["stale_text_title"] == "Responsible Legislating Act" and b["stale_text_package"] == "BILLS-119hr185ih"
    assert all("SelectUSA" not in p["text"] for p in b["passages"])
    assert "Judge from the title alone" in classify.item_prompt(b)
    assert wk["errors"] == []


def test_hr_2347_in_the_week_of_its_senate_vote(monkeypatch):
    # the week of Nov 16, 2026: passed the Senate Nov 19. With only the PCS text listed it is renamed and judged on
    # the new title; with the EAS text listed it is described from that text as before.
    text_pcs = "SURVIVOR JUSTICE TAX PREVENTION ACT. To amend the Internal Revenue Code of 1986 to exclude damages ..."
    text_eas = ("SECTION 1. SHORT TITLE. This Act may be cited as the ``Bipartisan American Affordability and Jobs Act of "
                "2026''. TITLE I--PERMITTING. Sec. 101. Freedom of Information Act requests for environmental documents.")
    bills = [listed("119-hr-2347", "Bipartisan American Affordability and Jobs Act of 2026",
                    "Passed Senate with an amendment by Yea-Nay Vote. 62 - 33. Record Vote Number: 270.", "2026-11-19")]
    fake_titles(monkeypatch, upto={"119-hr-2347": "PCS"})
    wk, screened = collect(monkeypatch, bills, {"119-hr-2347": ("BILLS-119hr2347pcs", text_pcs)}, W16)
    assert all(x["source"] == "Bipartisan American Affordability and Jobs Act of 2026"
               for x in screened if x["id"] == "119-hr-2347")
    # the transparency screen does not pass the new title alone: left out, and counted
    assert wk["bills"] == [] and wk["misses"]["bills"][0]["renamed"]
    fake_titles(monkeypatch)
    wk, screened = collect(monkeypatch, bills, {"119-hr-2347": ("BILLS-119hr2347eas", text_eas)}, W16)
    [b] = wk["bills"]
    assert not b.get("renamed") and b["has_text"] and "Freedom of Information Act" in b["source"]
    assert b["title"] == "Bipartisan American Affordability and Jobs Act of 2026"


def test_a_bill_checked_after_the_screen_is_rescreened_on_its_new_title(monkeypatch):
    # S. 1318 passed the House Apr 29, 2026 as the Foreign Intelligence Accountability Act (EAH). Its latest action
    # here is one the before-the-screen check does not look for (a stand-in), so the Senate text (ES) passes the screen
    # first and the titles are checked after; the new title then decides on its own.
    fake_titles(monkeypatch, upto={"119-s-1318": "ES"})
    es = ("Fallen Servicemembers Religious Heritage Restoration Act. The Commission shall make records public under the "
          "Freedom of Information Act and publish them on a public website.")
    bills = [listed("119-s-1318", "Fallen Servicemembers Religious Heritage Restoration Act",
                    "Considered by Senate.", "2026-04-30")]
    wk, screened = collect(monkeypatch, bills, {"119-s-1318": ("BILLS-119s1318es", es)}, dt.date(2026, 4, 27))
    srcs = [x["source"] for x in screened if x["id"] == "119-s-1318"]
    assert len(srcs) == 2 and "Freedom of Information Act" in srcs[0]
    assert srcs[1] == "Foreign Intelligence Accountability Act"
    # the new title alone does not pass the transparency screen: left out, counted, never described from the old text
    assert wk["bills"] == []
    assert wk["excluded"]["bill renamed since its stored text: its current title does not pass the screen"] == 1


def test_a_bill_checked_after_the_screen_keeps_only_its_new_title(monkeypatch):
    # H.R. 185 in a later week, off the floor schedule, once Congress.gov lists its passed title (the EH row is a
    # stand-in for it, as is the action): its 2025 text passes the screen first; after the titles are checked it is
    # screened, judged and shown on the new title alone
    passed = {"119-hr-185": [{"title": "Epstein Files Transparency Act II", "type": "Short Title(s) as Passed House",
                              "version": "EH"}]}
    fake_titles(monkeypatch, extra=passed)
    bills = [listed("119-hr-185", "Epstein Files Transparency Act II", "Considered by Senate.", "2026-12-09")]
    wk, screened = collect(monkeypatch, bills, {"119-hr-185": ("BILLS-119hr185ih", HR185_IH)}, dt.date(2026, 12, 7))
    srcs = [x["source"] for x in screened if x["id"] == "119-hr-185"]
    assert len(srcs) == 2 and srcs[0].startswith("Epstein Files Transparency Act II\n\n") and len(srcs[0]) > 1000
    assert srcs[1] == "Epstein Files Transparency Act II"
    [b] = wk["bills"]
    assert b["renamed"] and b["renamed_why"] == "titles" and b["source"] == "Epstein Files Transparency Act II"
    assert not b["has_text"] and b["stale_text_title"] == "Responsible Legislating Act"
    assert all(p["text"] in "Epstein Files Transparency Act II" for p in b["passages"])


def test_a_bill_whose_text_is_current_is_unchanged(monkeypatch):
    # S. 1383 in March 2026: the House's text (EAH, SAVE America Act) is the newest; it is described from that text,
    # under that text's title, not Congress.gov's stale display title
    fake_titles(monkeypatch)
    eah = ("SECTION 1. SHORT TITLE. This Act may be cited as the ``Safeguard American Voter Eligibility Act'' or the "
           "``SAVE America Act''. (m) Inapplicability of Paperwork Reduction Act. Records are public under the Freedom "
           "of Information Act.")
    bills = [listed("119-s-1383", "Veterans Accessibility Advisory Committee Act of 2025",
                    "Considered by Senate (Message from the House considered).", "2026-03-24")]
    wk, screened = collect(monkeypatch, bills, {"119-s-1383": ("BILLS-119s1383eah", eah)}, dt.date(2026, 3, 23))
    [b] = wk["bills"]
    assert not b.get("renamed") and b["has_text"] and b["title"] == "SAVE America Act"
    assert "Freedom of Information Act" in b["source"] and wk["errors"] == []


def test_a_new_bill_is_not_checked(monkeypatch):
    called = []
    monkeypatch.setattr(week.sources, "bill_title_rows", lambda k: called.append(k) or [])
    bills = [listed("119-hr-11157", "RSI Safety Act of 2026", "Referred to the House Committee on Science.", "2026-11-24")]
    monkeypatch.setattr(week, "complete_bill", lambda item, *a: item.update(section="new", title=item["title"]) or True)
    wk, _ = collect(monkeypatch, bills, {"119-hr-11157": ("BILLS-119hr11157ih", "Freedom of Information Act exemption")},
                    dt.date(2026, 11, 23))
    assert called == [] and [b["id"] for b in wk["bills"]] == ["119-hr-11157"]


def test_a_titles_lookup_that_fails_holds_the_send(monkeypatch):
    def boom(k):
        raise RuntimeError("HTTP 500")
    monkeypatch.setattr(week.sources, "bill_title_rows", boom)
    monkeypatch.setattr(week.sources, "text_versions", lambda k: {})
    bills = [listed("119-hr-2347", "Bipartisan American Affordability and Jobs Act of 2026",
                    "Passed Senate with an amendment by Yea-Nay Vote. 62 - 33.", "2026-11-19")]
    wk, _ = collect(monkeypatch, bills, {"119-hr-2347": ("BILLS-119hr2347eas", "Freedom of Information Act")}, W16)
    assert wk["bills"] == [] and wk["errors"] == ["titles 119-hr-2347: HTTP 500"]


# ---------------------------------------------------------------- the email

def _bill(n, **kw):
    v = {"status": "kept", "topics": ["FOIA"], "centrality": "main subject", "quote": "Freedom of Information Act",
         "quote_from": "claude", "summary": kw.pop("summary", "Makes agency records public under FOIA.")}
    b = {"kind": "bill", "id": f"119-hr-{n}", "label": f"H.R. {n}", "url": f"https://www.congress.gov/bill/119th-congress/house-bill/{n}",
         "section": "moved", "sponsor": "Rep. James P. McGovern (D-MA)", "introduced": "2025-01-03", "groups": [],
         "week_actions": [{"date": "2026-12-02", "text": "On motion to suspend the rules and pass the bill, as amended Agreed to by the Yeas and Nays: 400 - 20 (Roll no. 300)."}],
         "verdict": v, "cbo_estimates": [{"url": "https://www.cbo.gov/publication/1", "title": "H.R. 185, Responsible Legislating Act",
                                          "date": "2026-12-01", "description": "As introduced on January 3, 2025"}]}
    b.update(kw)
    return b


def renamed_185(**kw):
    b = _bill(185, title="Epstein Files Transparency Act II", renamed=True, renamed_why="floor",
              stale_text_title="Responsible Legislating Act", stale_text_package="BILLS-119hr185ih",
              summary="Bars members from disclosing whistleblowers' identities.", **kw)
    b["verdict"].update({"topics": [], "quote_from": "screen"})                 # judged on the title: nothing to check
    return b


def test_a_renamed_bill_that_moved_has_its_current_title_and_no_description():
    topics.use("congress-transparency")
    try:
        wk = {"bills": [renamed_185()], "meetings": [], "record": [], "upcoming": [], "as_of": None}
        body = render.body(dt.date(2026, 11, 30), wk)
        moved = body.split("## Bills that moved")[1].split("\n\n")[1]
        assert moved == ("- [H.R. 185](https://www.congress.gov/bill/119th-congress/house-bill/185) Epstein Files "
                         "Transparency Act II  \n  Dec 2: Passed the House, 400–20")
        assert "whistleblower" not in body and "McGovern" not in body and "CBO" not in body
        assert "## Top item" not in body                                       # never the top item: no description
        full = render.full_list(dt.date(2026, 11, 30), wk)
        assert ("Congress.gov now names it “Epstein Files Transparency Act II”; the newest text on hand "
                "(BILLS-119hr185ih) is the earlier bill, “Responsible Legislating Act”") in full
        assert "whistleblower" not in full
        # a passing mention by its title is not shown, as for any bill
        x = renamed_185()
        x["verdict"]["centrality"] = "passing mention"
        assert "Bills that moved" not in render.body(dt.date(2026, 11, 30), {**wk, "bills": [x]})
    finally:
        topics.use("congress-ai")


def test_a_normal_bill_that_moved_is_unchanged():
    topics.use("congress-transparency")
    try:
        b = _bill(2347, title="Bipartisan American Affordability and Jobs Act of 2026")
        wk = {"bills": [b], "meetings": [], "record": [], "upcoming": [], "as_of": None}
        body = render.body(dt.date(2026, 11, 30), wk)
        assert "## Top item" in body and "Makes agency records public under FOIA." in body
        assert "Rep. James P. McGovern (D-MA)" in body
    finally:
        topics.use("congress-ai")


def test_an_explored_bill_renamed_since_its_text_is_not_explored(monkeypatch):
    # the exploration sample reads a bill's stored text; H.R. 2347 with only its PCS text listed is not that bill
    fake_titles(monkeypatch, upto={"119-hr-2347": "PCS"})
    x = {"id": "119-hr-2347", "kind": "bill", "section": "moved", "title": "Bipartisan American Affordability and Jobs Act of 2026",
         "source": "Bipartisan American Affordability and Jobs Act of 2026\n\nSURVIVOR JUSTICE TAX PREVENTION ACT ...",
         "text_package": "BILLS-119hr2347pcs"}
    errors = []
    assert not week.check_explored_bill(x, errors) and errors == []
    fake_titles(monkeypatch)
    x["text_package"] = "BILLS-119hr2347eas"
    x["source"] = "Bipartisan American Affordability and Jobs Act of 2026\n\nThis Act may be cited as the Bipartisan ..."
    assert week.check_explored_bill(x, errors) and x["title"] == "Bipartisan American Affordability and Jobs Act of 2026"
    # already checked before the screen, or new in the week: left as it is
    assert week.check_explored_bill({"id": "119-hr-1", "section": "moved", "rename_checked": True}, errors)
    assert week.check_explored_bill({"id": "119-hr-2", "section": "new"}, errors)


def test_a_floor_bill_the_updated_list_shows_stale_is_checked_against_its_record(monkeypatch):
    # Dec 2, 2026: the House cleared H.R. 2347 on Dec 1 (it was on the Nov 30 floor schedule), but when the preview read
    # Congress.gov's updated-bills list its latest action there was older, so the Nov 30-Dec 1 read never saw the vote
    fake_titles(monkeypatch)
    sched = schedule_nov30()
    assert "119-hr-2347" in {f["key"] for f in sched}
    vote = "On motion that the House agree to the Senate amendment Agreed to by the Yeas and Nays: 249 - 176 (Roll no. 332)."
    detail = {"title": "Bipartisan American Affordability and Jobs Act of 2026", "introducedDate": "2025-03-26",
              "sponsors": [{"fullName": "Rep. X", "party": "R", "state": "PA"}],
              "latestAction": {"actionDate": "2026-12-01", "text": vote}}
    monkeypatch.setattr(week.sources, "bill_actions", lambda k: [{"actionDate": "2026-12-01", "text": vote}])
    wk, screened = collect(monkeypatch, [], {"119-hr-2347": ("BILLS-119hr2347eas", "environmental review permitting NEPA " * 50)},
                           W30, floor=sched, topic="congress-permitting", details={"119-hr-2347": detail})
    assert "119-hr-2347" in {x["id"] for x in screened}
