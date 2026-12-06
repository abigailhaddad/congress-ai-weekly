"""run.main: state/<topic>.json is written only after the email went out as asked, so a run that fails or is
held before sending can be rerun and still finds the same items."""
import json

import pytest
import topic_mail

from congress_ai import explore, render, run

STATE0 = {"seen_versions": {"BILLS-119hr1ih": "2026-11-01"}, "reported": {}}


def fake_build(fetch_errors=(), quiet=False):
    def build(start, as_of, state, use_llm, cap, llm=None):
        wk = {"versions": [{"package_id": "BILLS-119hr2ih", "date_issued": "2026-11-17"}],
              "bills": [{"id": "119-hr-2", "verdict": {"status": "kept"}}], "upcoming": []}
        meta = {"quiet": quiet, "fetch_errors": list(fetch_errors), "llm": None, "llm_explore": None, "explore": {},
                "screen": {k: {"screened": 1, "kept": 1, "dropped": 0, "unreviewed": 0} for k in ("bills", "meetings", "record")}}
        return {"meta": meta, "subject": "AI news in Congress: week of Nov 16", "body": "Body.", "week": wk, "items": [],
                "explored": []}
    return build


@pytest.fixture
def env(tmp_path, monkeypatch):
    state = tmp_path / "state.json"
    state.write_text(json.dumps(STATE0))
    sent = []
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")   # build is faked: nothing calls Claude
    monkeypatch.setattr(run, "build", fake_build())
    monkeypatch.setattr(render, "full_list", lambda start, wk: "list\n")
    monkeypatch.setattr(explore, "log_path", lambda: tmp_path / "log.csv")
    monkeypatch.setattr(explore, "inscope_path", lambda: tmp_path / "inscope.csv")
    monkeypatch.setattr(run.posts, "write_post", lambda *a, **k: tmp_path / "post.md")
    monkeypatch.setattr(topic_mail, "send", lambda tag, subj, body, edition, mode, preview_to=None, llm=None:
                        sent.append(mode) or {"action": mode, "id": "e1", "status": "about_to_send" if mode == "send" else "draft"})
    args = ["--topic", "congress-ai", "--week", "2026-11-16", "--as-of", "2026-11-24T21:00:00Z", "--out", str(tmp_path / "out"),
            "--state", str(state), "--lists", str(tmp_path / "lists"), "--save-state"]
    return {"state": state, "sent": sent, "args": args, "tmp": tmp_path}


def saved(env):
    return json.loads(env["state"].read_text())


def test_confirmed_send_saves_state(env):
    assert run.main(env["args"] + ["--mode", "send"]) == 0
    assert env["sent"] == ["send"]
    assert "BILLS-119hr2ih" in saved(env)["seen_versions"] and "119-hr-2" in saved(env)["reported"]
    assert (env["tmp"] / "log.csv").exists()


def test_requested_draft_saves_state(env):
    # a scheduled run with SEND_ENABLED off saves a draft, and that draft is the week's record
    assert run.main(env["args"] + ["--mode", "draft"]) == 0
    assert env["sent"] == ["draft"] and "BILLS-119hr2ih" in saved(env)["seen_versions"]


def test_send_that_fails_leaves_state_unchanged(env, monkeypatch):
    def boom(*a, **k):
        raise topic_mail.TopicMailError("Buttondown POST refused")
    monkeypatch.setattr(topic_mail, "send", boom)
    with pytest.raises(topic_mail.TopicMailError):
        run.main(env["args"] + ["--mode", "send"])
    assert saved(env) == STATE0
    assert not (env["tmp"] / "log.csv").exists()


def test_send_buttondown_does_not_confirm_leaves_state_unchanged(env, monkeypatch):
    monkeypatch.setattr(topic_mail, "send", lambda *a, **k: {"action": "created draft", "id": "e1", "status": "draft"})
    assert run.main(env["args"] + ["--mode", "send"]) == 3
    assert saved(env) == STATE0


def test_held_send_saves_draft_fails_and_leaves_state_unchanged(env, monkeypatch, capsys):
    # held -> red: exit 3 (the workflow commits lists/, then fails the run, so the notify job opens an issue)
    monkeypatch.setattr(run, "build", fake_build(fetch_errors=["congress.gov timeout"]))
    assert run.main(env["args"] + ["--mode", "send"]) == 3
    err = capsys.readouterr().err
    assert "HELD" in err and "1 fetch errors" in err
    assert env["sent"] == ["draft"]                  # the draft is still saved
    assert saved(env) == STATE0
    assert not (env["tmp"] / "log.csv").exists()


def test_example_and_dry_run_never_fail(env, monkeypatch):
    monkeypatch.setattr(run, "build", fake_build(fetch_errors=["congress.gov timeout"]))
    args = [x for x in env["args"] if x != "--save-state"]
    assert run.main(args + ["--mode", "draft", "--example", "--preview-to", "me@example.com"]) == 0
    assert run.main(args + ["--mode", "dry-run"]) == 0
    assert env["sent"] == ["draft"] and saved(env) == STATE0


def test_send_uses_the_slugged_edition(env, monkeypatch):
    got = []
    monkeypatch.setattr(topic_mail, "send", lambda tag, subj, body, edition, mode, preview_to=None, llm=None:
                        got.append((tag, edition)) or {"action": mode, "id": "e1", "status": "draft"})
    assert run.main(env["args"] + ["--mode", "draft"]) == 0
    assert run.main(env["args"] + ["--mode", "draft", "--example", "--preview-to", "a@b.c"]) == 0
    assert got == [("AI news", "congress-ai-2026-11-16"), ("AI news", "congress-ai-2026-11-16-example")]


def test_quiet_week_with_fetch_errors_fails_the_scheduled_send_and_leaves_state_unchanged(env, monkeypatch, capsys):
    # nothing to send, but a source that couldn't be read may be why: exit 3 (the workflow fails the run), no state
    monkeypatch.setattr(run, "build", fake_build(fetch_errors=["gao: GAO feed: HTTP 403"], quiet=True))
    assert run.main(env["args"] + ["--mode", "send"]) == 3
    assert "HELD: a quiet week with 1 fetch errors" in capsys.readouterr().err
    assert env["sent"] == [] and saved(env) == STATE0 and not (env["tmp"] / "log.csv").exists()


def test_quiet_week_without_fetch_errors_passes_and_saves_state(env, monkeypatch):
    monkeypatch.setattr(run, "build", fake_build(quiet=True))
    assert run.main(env["args"] + ["--mode", "send"]) == 0
    assert env["sent"] == [] and "BILLS-119hr2ih" in saved(env)["seen_versions"]


def test_quiet_week_with_fetch_errors_in_a_dry_run_passes(env, monkeypatch):
    monkeypatch.setattr(run, "build", fake_build(fetch_errors=["gao: GAO feed: HTTP 403"], quiet=True))
    args = [x for x in env["args"] if x != "--save-state"]
    assert run.main(args + ["--mode", "dry-run"]) == 0 and saved(env) == STATE0
