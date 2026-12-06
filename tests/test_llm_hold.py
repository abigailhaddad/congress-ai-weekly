"""Any model call that still fails after its retries holds the send (owner's rule, 2026-12-05; topic_mail.LLMCheck),
and so does a missing ANTHROPIC_API_KEY, a source that can't be read, and more than half the items failing one by one.
One item that breaks (a bill text that won't fetch, one the model gave no usable answer for) does not hold. A week that looks quiet because classification failed is held too: exit 3,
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
    assert llm.failures == [] and llm.item_failures == ["classify b1: no verdict returned, after asking again"]
    assert llm.n_items == 1 and llm.problems         # the only item: more than half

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
    assert llm.failures == [] and len(llm.item_failures) == 1 and "no usable answer" in llm.item_failures[0]

    # the retry answers, and its description fails the checks again: the checks working, not a failure
    llm = topic_mail.LLMCheck(env=None)
    bad = NS(stop_reason="end_turn", usage=NS(input_tokens=1, output_tokens=1, cache_read_input_tokens=0),
             parsed_output=NS(verdicts=[NS(id="b1", keep=True, centrality="central", quote=Q, what_it_does="", topics=[])]))
    monkeypatch.setattr(classify, "_call", lambda p: bad)
    out = classify.retry_descriptions([x()], classify.Spend(5.0), [], llm=llm)
    assert out["still_failed"] == 1 and llm.problems == []


def test_one_unread_item_does_not_hold_but_a_down_source_or_a_majority_does():
    from congress_ai import week
    llm = topic_mail.LLMCheck(env=None)
    llm.items(10)                                    # classified items
    src = week.route_errors(["text BILLS-119hr1ih: HTTP 404", "bill hr-5: timeout",
                             "crs: CRS text R1: timeout", "days since the week (a..b): bill hr-6: HTTP 500"], llm)
    assert src == [] and llm.problems == [] and len(llm.notes) == 4 and llm.n_items == 14   # one failure each: not held

    llm = topic_mail.LLMCheck(env=None)
    src = week.route_errors(["record listing a..b: HTTP 503"], llm)
    assert src and llm.problems and llm.sources_down  # a whole source: held

    llm = topic_mail.LLMCheck(env=None)
    llm.items(3)
    week.route_errors(["text a: x", "text b: x"], llm)  # 2 of 3 + 2 never classified = 2 of 5
    assert llm.n_items == 5 and llm.problems == []
    week.route_errors(["text c: x", "text d: x"], llm)  # 4 of 7: more than half
    assert llm.problems


def test_a_refused_item_in_a_send_goes_out_but_a_failed_call_holds(env, monkeypatch, buttondown):
    def build(start, as_of, state, use_llm, cap, llm=None):
        llm.items(10)
        llm.refused("classify b1", "no verdict returned, after asking again")
        return build_with()(start, as_of, state, use_llm, cap, llm=llm)
    monkeypatch.setattr(run, "build", build)
    def fake_send(*a, llm=None, **k):
        if llm.problems:
            raise topic_mail.HeldSend(llm.problems, {})
        return {"action": "sent", "id": "e1", "status": "sent"}
    monkeypatch.setattr(topic_mail, "send", fake_send)
    monkeypatch.setattr(run, "posts_sent", lambda r: True)
    assert run.main(env["args"] + ["--mode", "send"]) == 0     # one refused item: out as a plain line, logged
    monkeypatch.setattr(run, "build", build_with(fail=("subject", RuntimeError("credit balance too low"))))
    assert run.main(env["args"] + ["--mode", "send"]) == 3


def test_client_is_built_through_topic_mail_anthropic_client(monkeypatch):
    """The classifier's client is topic_mail.anthropic_client (long retry schedule), not anthropic.Anthropic."""
    made = []
    monkeypatch.setattr(topic_mail, "anthropic_client", lambda **kw: made.append(kw) or "client")
    monkeypatch.setattr(classify, "_client", None)
    assert classify.client() == "client" and classify.client() == "client" and made == [{}]


def test_retry_after_a_sent_week_stops_before_any_fetch_or_model_call(env, monkeypatch, capsys):
    """The scheduled retry dispatch reruns with the same inputs: a week whose post exists is not rebuilt (state/ would
    make it a different email, lists/<week>.md would be overwritten, the model calls paid for again)."""
    monkeypatch.chdir(env["tmp"])
    post = env["tmp"] / "posts" / "congress-ai" / "2026-11-16.md"
    post.parent.mkdir(parents=True)
    post.write_text(topic_mail.posts.format_post("AI", "congress-ai", "2026-11-16", "S", "Body.", "2026-11-25T12:00:00Z"))
    def boom(*a, **k):
        raise AssertionError("rebuilt a sent week")
    monkeypatch.setattr(run, "build", boom)
    assert run.main(env["args"] + ["--mode", "send"]) == 0
    assert "already sent" in capsys.readouterr().out and env["sent"] == [] and saved(env) == STATE0
    # an example post is not a sent week; a draft run is not skipped
    post.write_text(topic_mail.posts.format_post("AI", "congress-ai", "2026-11-16", "S", "Body.", "2026-11-25T12:00:00Z", True))
    monkeypatch.setattr(run, "build", build_with())
    assert run.main(env["args"] + ["--mode", "send"]) == 0 and env["sent"] == ["send"]


def test_retry_after_a_sent_week_asks_buttondown_when_no_post_was_committed(env, monkeypatch):
    monkeypatch.chdir(env["tmp"])
    monkeypatch.setenv("BUTTONDOWN_API_KEY", "k")
    monkeypatch.setattr(run, "build", lambda *a, **k: (_ for _ in ()).throw(AssertionError("rebuilt a sent week")))
    monkeypatch.setattr(topic_mail.core, "find_edition", lambda tag, ed: [{"status": "sent"}])
    assert run.main(env["args"] + ["--mode", "send"]) == 0 and env["sent"] == []
    monkeypatch.setattr(topic_mail.core, "find_edition", lambda tag, ed: [{"status": "draft"}])   # a held draft: go on
    monkeypatch.setattr(run, "build", build_with())
    assert run.main(env["args"] + ["--mode", "send"]) == 0 and env["sent"] == ["send"]
