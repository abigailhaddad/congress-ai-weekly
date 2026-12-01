"""House floor items in Coming up: a vote on the Senate's changes to a House bill keeps that fact."""
import datetime as dt

from congress_ai import week


def test_a_senate_amendment_entry_is_marked_on_its_item(monkeypatch):
    # week of Nov 30, 2026: "Senate amendment to H.R. 2347" (congress-common reads it; it used to be skipped)
    s = monkeypatch.setattr
    s(week.upcoming, "floor_entries", lambda as_of, c, errors, votes=None: [
        {"key": "119-hr-2347", "floor_text": "Bipartisan American Affordability and Jobs Act of 2026", "week": "2026-11-30",
         "category": "rule", "senate_changes": True},
        {"key": "119-s-3296", "floor_text": "Workers Act", "week": "2026-11-30", "category": "suspension",
         "senate_changes": False}])
    s(week.sources, "latest_text_package", lambda key: None)
    s(week.screen, "screen_item", lambda x: dict(x))
    s(week.sources, "bill_detail", lambda key: {"title": {"119-hr-2347": "Bipartisan American Affordability and Jobs Act of 2026",
                                                          "119-s-3296": "Workers Act"}[key], "sponsors": []})
    s(week, "congress_titles", lambda key: [])
    out = week.collect_upcoming([], dt.datetime(2026, 11, 29, 12, tzinfo=dt.timezone.utc), 119, {}, False, [], {})
    assert {x["bill_key"]: x["senate_changes"] for x in out} == {"119-hr-2347": True, "119-s-3296": False}


def test_a_bill_renamed_on_the_floor_is_judged_on_its_floor_title_only(monkeypatch):
    # H.R. 185 on the schedule for the week of Nov 30, 2026 as "Epstein Files Transparency Act II, as amended"; on
    # Congress.gov it is McGovern's 2025 "Responsible Legislating Act" (257k characters of text). The old text must not
    # be read: it is not what the House votes on.
    s = monkeypatch.setattr
    s(week.upcoming, "floor_entries", lambda as_of, c, errors, votes=None: [
        {"key": "119-hr-185", "floor_text": "Epstein Files Transparency Act II, as amended",
         "floor_title": "Epstein Files Transparency Act II", "week": "2026-11-30", "category": "suspension",
         "senate_changes": False, "files": ["http://docs.house.gov/billsthisweek/20261130/H185_SUS_xml (1).pdf"]}])
    read = []
    s(week.sources, "latest_text_package", lambda key: read.append(key) or "BILLS-119hr185ih")
    s(week.sources, "bill_text", lambda pkg: "SelectUSA semiconductor whistleblower " * 100)
    s(week.sources, "bill_detail", lambda key: {"title": "Responsible Legislating Act", "sponsors": []})
    s(week, "congress_titles", lambda key: ["Responsible Legislating Act", "To advance responsible policies."])
    seen = []
    s(week.screen, "screen_item", lambda x: seen.append(dict(x)) or dict(x))
    out = week.collect_upcoming([], dt.datetime(2026, 12, 1, 3, tzinfo=dt.timezone.utc), 119, {}, False, [], {})
    assert read == [] and seen[0]["source"] == "Epstein Files Transparency Act II" and not seen[0]["has_text"]
    x = out[0]
    assert x["renamed_on_floor"] and x["title"] == "Epstein Files Transparency Act II"
    assert x["congress_gov_title"] == "Responsible Legislating Act"


def _complete(monkeypatch, acts):
    s = monkeypatch.setattr
    s(week.sources, "bill_detail", lambda key: {"title": "Jobs Act", "introducedDate": "2025-03-26", "sponsors": []})
    s(week.sources, "bill_actions", lambda key: acts)
    s(week.cbo, "from_detail", lambda d: [])
    item, excluded = {"id": "119-hr-2347", "title": "Jobs Act"}, {}
    ok = week.complete_bill(item, dt.date(2026, 11, 23), dt.date(2026, 11, 29), {"reported": {}}, False, [], excluded)
    return ok, item, excluded


def test_only_bookkeeping_in_the_week_is_not_a_bill_that_moved(monkeypatch):
    # an action the email never shows (a motion to reconsider, "Held at the desk", a markup session with no vote) used
    # to put the bill under "Bills that moved" with nothing under it
    ok, item, excluded = _complete(monkeypatch, [{"actionDate": "2026-11-24", "text": "Motion to reconsider laid on the table Agreed to without objection."},
                                                 {"actionDate": "2026-11-25", "text": "Committee Consideration and Mark-up Session Held"}])
    assert not ok and item.get("section") is None and sum(excluded.values()) == 1
    # the Senate's message to the House has a line of its own (H.R. 2347, Nov 24, 2026), so it still moved
    ok, item, _ = _complete(monkeypatch, [{"actionDate": "2026-11-24", "text": "Message on Senate action sent to the House."}])
    assert ok and item["section"] == "moved"


def test_a_new_title_on_congress_gov_with_the_old_text_still_stored_is_judged_on_the_title(monkeypatch):
    # after the House passes H.R. 185, Congress.gov adds "Epstein Files Transparency Act II" within a day; GovInfo's
    # newest text can stay the 2025 introduced bill for days
    s = monkeypatch.setattr
    s(week.upcoming, "floor_entries", lambda as_of, c, errors, votes=None: [
        {"key": "119-hr-185", "floor_text": "Epstein Files Transparency Act II, as amended",
         "floor_title": "Epstein Files Transparency Act II", "week": "2026-12-07", "category": "suspension",
         "senate_changes": False, "files": []}])
    s(week.sources, "latest_text_package", lambda key: "BILLS-119hr185ih")
    s(week.sources, "bill_text", lambda pkg: "H. R. 185 To advance responsible policies. SECTION 1. SHORT TITLE. This Act "
                                             "may be cited as the Responsible Legislating Act. TITLE II SELECTUSA " * 3)
    s(week.sources, "bill_detail", lambda key: {"title": "Epstein Files Transparency Act II", "sponsors": []})
    s(week, "congress_titles", lambda key: ["Epstein Files Transparency Act II", "Responsible Legislating Act"])
    s(week.screen, "screen_item", lambda x: dict(x))
    x = week.collect_upcoming([], dt.datetime(2026, 12, 2, 12, tzinfo=dt.timezone.utc), 119, {}, False, [], {})[0]
    assert x["renamed_on_floor"] and x["source"] == "Epstein Files Transparency Act II" and not x["has_text"]


def test_a_rule_not_yet_on_congress_gov_is_left_out_and_holds_nothing(monkeypatch):
    # Nov 30, 2026 schedule: H.Res. 1678 and 1679, the rules for H.R. 2347 and H.R. 11142, were 404 on Congress.gov on
    # Dec 1, and each 404 went into errors, which holds every topic's send. Both bills are entries of their own.
    s = monkeypatch.setattr
    s(week.upcoming, "floor_entries", lambda as_of, c, errors, votes=None: [
        {"key": "119-hres-1678", "floor_text": "Providing for consideration of the Senate amendment to the bill (H.R. "
         "2347) to amend the Internal Revenue Code of 1986", "week": "2026-11-30", "category": "rule",
         "senate_changes": False},
        {"key": "119-hr-11142", "floor_text": "Stop Insider Trading Act", "week": "2026-11-30", "category": "rule",
         "senate_changes": False}])

    def detail(key):
        if key == "119-hres-1678":
            raise RuntimeError("404 https://api.congress.gov/v3/bill/119/hres/1678")
        return {"title": "Stop Insider Trading Act", "sponsors": []}
    s(week.sources, "bill_detail", detail)
    s(week.sources, "latest_text_package", lambda key: None)
    s(week.screen, "screen_item", lambda x: dict(x))
    s(week, "congress_titles", lambda key: [])
    errors, excluded = [], {}
    out = week.collect_upcoming([], dt.datetime(2026, 12, 1, 14, tzinfo=dt.timezone.utc), 119, {}, False, errors, excluded)
    assert errors == [] and [x["bill_key"] for x in out] == ["119-hr-11142"]
    assert excluded == {week.FLOOR_RULE: 1}


def test_only_a_house_resolution_providing_for_consideration_is_a_rule():
    assert week.is_rule({"key": "119-hres-1679", "floor_text": "Providing for consideration of the bill (H.R. 11142)"})
    assert not week.is_rule({"key": "119-hres-1672", "floor_text": "Condemning the attack on ..."})
    assert not week.is_rule({"key": "119-hr-2347", "floor_text": "Providing for consideration of nothing in particular"})


def test_a_stale_display_title_gives_way_to_the_floor_schedules_title(monkeypatch):
    # Congress.gov's display title can lag: H.R. 5334's stayed "SEED Act" (Aug 7 - Sep 19, 2026) though its text had
    # changed. The schedule entry here is made up to play that window: the floor title is one Congress.gov lists for
    # the bill (so not renamed on the floor) and the stored text names it, but the display title is the old one.
    new = "Lindsey O. Graham Sanctioning Russia and Iran Act of 2026"
    s = monkeypatch.setattr
    s(week.upcoming, "floor_entries", lambda as_of, c, errors, votes=None: [
        {"key": "119-hr-5334", "floor_text": new, "floor_title": new, "week": "2026-11-30", "category": "suspension",
         "senate_changes": False},
        {"key": "119-s-921", "floor_text": "Tyler’s Law, as amended", "floor_title": "Tyler’s Law", "week": "2026-11-30",
         "category": "suspension", "senate_changes": False}])
    s(week.sources, "latest_text_package", lambda key: "BILLS-x")
    s(week.sources, "bill_text", lambda pkg: f"This Act may be cited as the {new}. Tyler's Law.")
    s(week.sources, "bill_detail", lambda key: {"title": {"119-hr-5334": "SEED Act", "119-s-921": "Tyler's Law"}[key],
                                                "sponsors": []})
    s(week, "congress_titles", lambda key: {"119-hr-5334": ["SEED Act", new], "119-s-921": ["Tyler's Law"]}[key])
    s(week.screen, "screen_item", lambda x: dict(x))
    out = week.collect_upcoming([], dt.datetime(2026, 11, 29, 12, tzinfo=dt.timezone.utc), 119, {}, False, [], {})
    got = {x["bill_key"]: x for x in out}
    assert got["119-hr-5334"]["title"] == new and not got["119-hr-5334"].get("renamed_on_floor")
    assert got["119-s-921"]["title"] == "Tyler's Law"        # same title (title_key): Congress.gov's display title kept
