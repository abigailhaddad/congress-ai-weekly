"""Any model call that still fails after its retries holds the send (owner's rule, 2026-12-06; topic_mail.LLMCheck),
and so does a missing ANTHROPIC_API_KEY. A week that looks quiet because classification failed is held too: exit 3,
nothing sent, state not saved. A quote or description the checks turn down is not a failure. No network: Claude and
Buttondown are faked."""
import json
from types import SimpleNamespace as NS

import pytest
import topic_mail
import topic_mail.core

from congress_ai import classify, run

from test_run import STATE0, env, saved  # noqa: F401 - env is a fixture
from test_spend_cap import Q, answer, item


def build_with(quiet=False, fail=None, items=()):
    """A build that records `fail` in the run's LLMCheck (as classify/subject would) and returns a quiet or busy week."""
    def build(start, as_of, state, use_llm, cap, llm=None):
        if fail:
            llm.failed(*fail)
        wk = {"versions": [{"package_id": "BILLS-119hr2ih", "date_issued": "2026-11-17"}],
              "bills": [{"id": "119-hr-2", "verdict": {"status": "dropped" if quiet else "kept"}}], "upcoming": []}
        meta = {"quiet": quiet, "fetch_errors": [], "llm": None, "llm_explore": None, "explore": {},
                "screen": {k: {"screened": 1, "kept": 0 if quiet else 1, "dropped": 0, "unreviewed": 0}
                           for k in ("bills", "meetings", "record")}}
        return {"meta": meta, "subject": None if quiet else "AI news in Congress: H.R. 2", "body": None if quiet else "Body.",
                "week": wk, "items": list(items), "explored": []}
    return build


@pytest.fixture
def buttondown(monkeypatch):
    """topic-mail's real send(), with the Buttondown draft it saves on a held send intercepted."""
    calls = []
    monkeypatch.delenv("BUTTONDOWN_API_KEY", raising=False)     # a real send could never reach Buttondown
    real = topic_mail.core.send

    def draft_only(topic, subject, body, edition, *, mode="draft", **k):
        if mode != "draft":
            return real(topic, subject, body, edition, mode=mode, **k)
        calls.append(mode)
        return {"action": "created draft", "id": "d1", "status": "draft"}
    monkeypatch.setattr(topic_mail.core, "send", draft_only)       # what send() calls for the held draft
    monkeypatch.setattr(topic_mail, "send", draft_only)            # what run.main calls: mode send goes to the real one
    return calls


def test_failed_call_in_a_send_saves_a_draft_and_holds(env, monkeypatch, buttondown, capsys):
    monkeypatch.setattr(run, "build", build_with(fail=("subject", RuntimeError("overloaded"))))
    assert run.main(env["args"] + ["--mode", "send"]) == topic_mail.HELD_EXIT == 3
    assert buttondown == ["draft"]                                   # the draft is saved; nothing is sent
    assert saved(env) == STATE0 and not (env["tmp"] / "log.csv").exists()
    assert "HELD" in capsys.readouterr().err
    meta = json.loads((env["tmp"] / "out" / "congress-ai" / "2026-11-16.json").read_text())
    assert meta["llm_check"]["failures"] == ["subject: RuntimeError: overloaded"]


def test_failed_call_in_a_draft_run_saves_the_draft_but_not_state(env, monkeypatch):
    monkeypatch.setattr(run, "build", build_with(fail=("subject", RuntimeError("overloaded"))))
    assert run.main(env["args"] + ["--mode", "draft"]) == 0
    assert env["sent"] == ["draft"] and saved(env) == STATE0


def test_quiet_looking_week_with_failed_classification_holds(env, monkeypatch, capsys):
    # the 12/6 audit: every classify call failed, so nothing was kept and the week looked quiet; it exited 0 and saved
    # state, and the week's items were never reviewed. The real classify, with the call failing.
    def boom(prompt):
        raise RuntimeError("529 overloaded")
    monkeypatch.setattr(classify, "_call", boom)
    x = item()

    def build(start, as_of, state, use_llm, cap, llm=None):
        classify.classify([x], cap, llm=llm)
        assert x["verdict"]["status"] == "unreviewed"
        return build_with(quiet=True, items=[x])(start, as_of, state, use_llm, cap)
    monkeypatch.setattr(run, "build", build)
    assert run.main(env["args"] + ["--mode", "send"]) == 3
    assert "the week looks quiet, but the model calls did not all work" in capsys.readouterr().err
    assert env["sent"] == [] and saved(env) == STATE0 and not (env["tmp"] / "log.csv").exists()
    # a dry run with --save-state doesn't fail, but saves no state either
    assert run.main(env["args"] + ["--mode", "dry-run"]) == 0 and saved(env) == STATE0


def test_missing_key_holds_a_quiet_week_and_a_busy_one(env, monkeypatch, buttondown):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.setattr(run, "build", build_with(quiet=True))
    assert run.main(env["args"] + ["--mode", "send"]) == 3 and saved(env) == STATE0
    monkeypatch.setattr(run, "build", build_with())
    assert run.main(env["args"] + ["--mode", "send"]) == 3 and saved(env) == STATE0
    assert buttondown == ["draft"]


def test_quiet_week_whose_calls_worked_still_passes_and_saves_state(env, monkeypatch):
    monkeypatch.setattr(run, "build", build_with(quiet=True))
    assert run.main(env["args"] + ["--mode", "send"]) == 0 and "BILLS-119hr2ih" in saved(env)["seen_versions"]


def test_classify_records_failures_not_check_rejections(monkeypatch):
    llm = topic_mail.LLMCheck(env=None)
    # a batch that raises: recorded once
    monkeypatch.setattr(classify, "_call", lambda p: (_ for _ in ()).throw(RuntimeError("timeout")))
    classify.classify([item(1), item(2)], cap=5.0, llm=llm)
    assert len(llm.failures) == 1 and "timeout" in llm.failures[0]

    # an item still without a verdict after it was asked again: recorded per item
    llm = topic_mail.LLMCheck(env=None)
    monkeypatch.setattr(classify, "_call", lambda p: answer([]))
    classify.classify([item(1)], cap=5.0, llm=llm)
    assert llm.failures == ["classify b1: no verdict returned, after asking again"]

    # every call answers and the item is dropped: no failure
    llm = topic_mail.LLMCheck(env=None)
    monkeypatch.setattr(classify, "_call", lambda p: answer([item(1)]))
    classify.classify([item(1)], cap=5.0, llm=llm)
    assert llm.problems == [] and llm.calls == 1


def test_description_retry_failures_are_recorded(monkeypatch):
    def x():
        return {**item(), "verdict": {"summary_problem": "names no agency", "summary_claude": "Does a thing."}}

    llm = topic_mail.LLMCheck(env=None)
    monkeypatch.setattr(classify, "_call", lambda p: (_ for _ in ()).throw(RuntimeError("500")))
    classify.retry_descriptions([x()], classify.Spend(5.0), [], llm=llm)
    assert len(llm.failures) == 1 and llm.failures[0].startswith("description retry")

    llm = topic_mail.LLMCheck(env=None)
    refusal = NS(stop_reason="refusal", parsed_output=None, usage=NS(input_tokens=1, output_tokens=1))
    monkeypatch.setattr(classify, "_call", lambda p: refusal)
    classify.retry_descriptions([x()], classify.Spend(5.0), [], llm=llm)
    assert len(llm.failures) == 1 and "no usable answer" in llm.failures[0]

    # the retry answers, and its description fails the checks again: the checks working, not a failure
    llm = topic_mail.LLMCheck(env=None)
    bad = NS(stop_reason="end_turn", usage=NS(input_tokens=1, output_tokens=1, cache_read_input_tokens=0),
             parsed_output=NS(verdicts=[NS(id="b1", keep=True, centrality="central", quote=Q, what_it_does="", topics=[])]))
    monkeypatch.setattr(classify, "_call", lambda p: bad)
    out = classify.retry_descriptions([x()], classify.Spend(5.0), [], llm=llm)
    assert out["still_failed"] == 1 and llm.problems == []
