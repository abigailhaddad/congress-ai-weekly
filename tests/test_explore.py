from congress_ai import explore


def misses():
    mk = lambda i, src, kind="record": {"id": f"{kind}-{i:03d}", "kind": kind, "title": f"T{i}", "source": src}  # noqa: E731
    return {"bills": [mk(i, "A bill on automated toll collection", "bill") for i in range(40)],
            "meetings": [mk(i, "Hearing on rural broadband networks", "meeting") for i in range(10)],
            "record": [mk(i, "Tribute to a retiring postmaster") for i in range(30)]}


def test_sample_is_seeded_reproducible_and_capped():
    a = [x["id"] for x in explore.sample(misses(), "2026-11-16")]
    b = [x["id"] for x in explore.sample(misses(), "2026-11-16")]
    c = [x["id"] for x in explore.sample(misses(), "2026-11-23")]
    assert a == b and a != c
    s = explore.sample(misses(), "2026-11-16")
    assert sum(x["pool"] == "broad" for x in s) == explore.N_BROAD
    assert sum(x["pool"] == "control" for x in s) == explore.N_CONTROL
    assert all(x["broad_terms"] for x in s if x["pool"] == "broad")
    assert all(not x["broad_terms"] for x in s if x["pool"] == "control")


def test_sample_with_small_pools_takes_what_there_is():
    s = explore.sample({"bills": [{"id": "b", "kind": "bill", "source": "network"}]}, "2026-11-16")
    assert [x["id"] for x in s] == ["b"]


def row(week, terms, verdict, i=0):
    return {"week": week, "item_id": f"x{week}{i}", "kind": "bill", "pool": "broad", "broad_terms": terms,
            "verdict": verdict, "topics": "Deepfakes" if verdict == "kept" else "", "quote": "a quote long enough to show",
            "title": "Some Act", "url": "https://www.congress.gov/bill/119th-congress/house-bill/1", "emailed": "no"}


def test_threshold_needs_three_hits_and_thirty_percent():
    rows = [row("2026-11-02", "synthetic", "kept", 1), row("2026-11-09", "synthetic", "kept", 2),
            row("2026-11-16", "synthetic", "kept", 3)] + [row("2026-11-16", "synthetic", "dropped", i) for i in range(4, 11)]
    st = explore.term_stats(rows)
    assert st["synthetic"]["in_scope"] == 3 and st["synthetic"]["explored"] == 10
    assert explore.promotable(st) == ["synthetic"]              # 3 of 10 = 30%
    rows.append(row("2026-11-16", "synthetic", "dropped", 99))  # 3 of 11 < 30%
    assert explore.promotable(explore.term_stats(rows)) == []
    two = [row("2026-11-16", "model", "kept", i) for i in range(2)]
    assert explore.promotable(explore.term_stats(two)) == []    # 100% but only 2 hits
    assert explore.promotable(explore.term_stats(rows[:3]), declined={"synthetic"}) == []


def test_unreviewed_rows_do_not_count():
    rows = [row("2026-11-16", "model", "kept", i) for i in range(3)] + \
           [row("2026-11-16", "model", "unreviewed", i) for i in range(3, 20)]
    assert explore.term_stats(rows)["model"]["explored"] == 3


def test_window_is_last_eight_weeks_present():
    weeks = [f"2026-{m:02d}-01" for m in range(1, 11)]
    rows = [row(w, "model", "kept") for w in weeks]
    assert {r["week"] for r in explore.recent(rows)} == set(weeks[-8:])


def test_new_phrases_skip_anything_a_pattern_already_matches():
    q = lambda w, i, t: {"week": w, "item_id": f"{w}{i}", "found_by": "screen", "topics": "", "quote": t}  # noqa: E731
    rows = [q("2026-11-09", 1, "voluntary commitments by frontier developers and cybersecurity"),
            q("2026-11-16", 2, "voluntary commitments were made"),
            q("2026-11-16", 3, "new voluntary commitments")]
    got = {p for p, _, _ in explore.new_phrases(rows)}
    assert "voluntary commitments" in got and "voluntary" in got
    assert not any("cyber" in p for p in got)


def test_proposal_text_has_rate_examples_and_no_auto_change():
    rows = [row("2026-11-16", "synthetic", "kept", i) for i in range(3)]
    st = explore.term_stats(rows)
    t = explore.proposal_text(st, ["synthetic"], [("voluntary commitments", 3, 2)])
    assert "### `synthetic`: 3 of 3 explored items in scope (100%)" in t
    assert "Pattern: `synthetic`" in t
    assert "[Some Act](https://www.congress.gov/bill/119th-congress/house-bill/1)" in t and "“a quote long enough to show”" in t
    assert "| voluntary commitments | 3 | 2 |" in t
    assert "Nothing has been changed" in t
    assert explore.proposal_text(st, [], []) == ""


def test_append_replaces_a_rerun_week(tmp_path):
    p = tmp_path / "log.csv"
    explore.append(p, explore.LOG_FIELDS, "2026-11-09", [row("2026-11-09", "model", "kept")])
    explore.append(p, explore.LOG_FIELDS, "2026-11-16", [row("2026-11-16", "model", "kept")])
    explore.append(p, explore.LOG_FIELDS, "2026-11-16", [row("2026-11-16", "model", "dropped")])
    rows = explore._read(p)
    assert [(r["week"], r["verdict"]) for r in rows] == [("2026-11-09", "kept"), ("2026-11-16", "dropped")]


def test_email_gets_at_most_two():
    xs = [{"id": str(i), "kind": "record", "verdict": {"status": "kept", "topics": ["Deepfakes"], "centrality": "main subject"}}
          for i in range(5)]
    assert len(explore.pick_for_email(xs, lambda x: 10)) == explore.MAX_IN_EMAIL
    xs[0]["verdict"]["topics"] = []                       # no checked label: never in the email
    xs[1]["verdict"]["centrality"] = "passing mention"   # passing mention: never in the email
    assert {x["id"] for x in explore.pick_for_email(xs, lambda x: 10)} == {"2", "3"}
