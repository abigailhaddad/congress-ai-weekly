"""Reaching the Claude spend cap fails the run and nothing is sent (Abigail, Dec 1, 2026): no partial email, no draft,
no note in the email. Both ways of reaching it count: the estimate before a call (refused up front) and the running
tally of what the calls cost. run.main exits CAP_EXIT (4, not the held-send 3), so the workflow step fails and the
failure alert fires."""
import datetime as dt
import json
from types import SimpleNamespace as NS

import pytest
import topic_mail

from congress_ai import classify, explore, gao, render, run, screen, topics

from test_gao_ethics import END, GAO_NOW, W16, fake, kept, wk_with
from test_run import STATE0

Q = "The Secretary shall establish a program on artificial intelligence safety evaluations for frontier models."


def item(i=1):
    return {"id": f"b{i}", "kind": "bill", "title": "AI Safety Act", "source": "Title. " + Q, "passages": [{"text": Q}]}


def answer(items, tokens_in=10, tokens_out=10):
    verdicts = [NS(id=x["id"], keep=False, centrality="passing mention", quote=Q, what_it_does="", topics=[]) for x in items]
    return NS(stop_reason="end_turn", parsed_output=NS(verdicts=verdicts),
              usage=NS(input_tokens=tokens_in, output_tokens=tokens_out, cache_read_input_tokens=0))


def test_estimate_over_the_cap_refuses_before_any_call(monkeypatch):
    calls = []
    monkeypatch.setattr(classify, "_call", lambda prompt: calls.append(prompt) or answer([item()]))
    with pytest.raises(classify.SpendCapReached, match="would take Claude spend"):
        classify.classify([item()], cap=0.01)     # one call's output alone is estimated at $0.06
    assert calls == []


def test_running_tally_over_the_cap_raises(monkeypatch):
    # the estimate lets the call through; what it really cost passes the cap
    monkeypatch.setattr(classify, "_call", lambda prompt: answer([item()], tokens_in=10, tokens_out=100_000))   # $2.00
    with pytest.raises(classify.SpendCapReached, match="passed the run's cap"):
        classify.classify([item()], cap=1.0)


def test_later_batch_over_the_cap_raises_instead_of_leaving_items_unreviewed(monkeypatch):
    items = [item(i) for i in range(20)]                    # batch_size 8: three calls
    monkeypatch.setattr(classify, "_call", lambda prompt: answer(items, tokens_out=20_000))   # $0.40 a call
    with pytest.raises(classify.SpendCapReached):
        classify.classify(items, cap=0.75)
    assert not any((x.get("verdict") or {}).get("status") == "unreviewed" for x in items)


def test_description_retry_over_the_cap_raises():
    spend = classify.Spend(0.01)
    x = {**item(), "verdict": {"summary_problem": "30 words, max 25", "summary_claude": "x"}}
    with pytest.raises(classify.SpendCapReached):
        classify.retry_descriptions([x], spend, [])


def test_no_cap_left_for_the_subject_raises_before_the_subject_call(monkeypatch):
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

        def classify_(items, cap, llm=None):
            for x in items:
                kept(x, "Reviews whether agencies obligated amounts designated as an emergency requirement.")
            return {"spend": {"usd": 0.995}, "problems": []}
        monkeypatch.setattr(run.classify, "classify", classify_)
        monkeypatch.setattr(render, "subject", lambda *a, **k: pytest.fail("subject call made past the cap"))
        with pytest.raises(classify.SpendCapReached, match="subject line"):
            run.build(W16, dt.datetime(2026, 11, 24, tzinfo=dt.timezone.utc), {}, use_llm=True, cap=1.0)
    finally:
        topics.use("congress-ai")


@pytest.mark.parametrize("mode", ["send", "draft"])
def test_cap_reached_sends_nothing_saves_nothing_and_fails(tmp_path, monkeypatch, capsys, mode):
    state = tmp_path / "state.json"
    state.write_text(json.dumps(STATE0))
    sent = []
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setattr(classify, "_call", lambda prompt: answer([item()], tokens_out=100_000))

    def build(start, as_of, state_, use_llm, cap, llm=None):   # the real classify, reached from build as in a real run
        classify.classify([item()], cap)
        pytest.fail("build went on past the cap")
    monkeypatch.setattr(run, "build", build)
    monkeypatch.setattr(render, "full_list", lambda start, wk: "list\n")
    monkeypatch.setattr(explore, "log_path", lambda: tmp_path / "log.csv")
    monkeypatch.setattr(run.posts, "write_post", lambda *a, **k: sent.append("post"))
    monkeypatch.setattr(topic_mail, "send", lambda *a, **k: sent.append(k.get("mode")) or {})
    args = ["--topic", "congress-ai", "--week", "2026-11-16", "--as-of", "2026-11-24T21:00:00Z", "--out",
            str(tmp_path / "out"), "--state", str(state), "--lists", str(tmp_path / "lists"), "--save-state",
            "--mode", mode, "--cap", "1.0"]
    assert run.main(args) == run.CAP_EXIT == 4
    assert sent == []                                    # no email, no draft, no post
    assert json.loads(state.read_text()) == STATE0       # a rerun finds the same items
    assert not list(tmp_path.rglob("*.md"))              # no email body written either
    assert "SPEND CAP REACHED, nothing sent" in capsys.readouterr().err


def test_caps_are_well_above_observed_spend():
    # Evidence in config/<slug>.yaml: the most any Actions build has cost is $1.27 (congress-ai, week of Nov 16)
    for slug in topics.MODULES:
        assert topics.use(slug).CAP_USD >= 5.0
    topics.use("congress-ai")


def test_opus_price_is_pinned():
    # Claude Opus 5.5 list price, $4 input / $20 output per million tokens (claude-api pricing table, 2026-11-03);
    # PRICES holds USD per token. Every topic's model must have a price.
    assert classify.PRICES["claude-opus-5-5"] == pytest.approx((4.00 / 1e6, 20.00 / 1e6))
    assert {topics.get(s).MODEL for s in topics.MODULES} <= set(classify.PRICES)
