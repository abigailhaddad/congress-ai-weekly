"""run.main: state/<topic>.json is written only after the email went out as asked, so a run that fails or is
held before sending can be rerun and still finds the same items."""
import json

import pytest
import topic_mail

from congress_ai import explore, render, run

STATE0 = {"seen_versions": {"BILLS-119hr1ih": "2026-11-01"}, "reported": {}}


def fake_build(fetch_errors=(), quiet=False, bills_updated=843, record_days=("2026-11-17",), errors=()):
    def build(start, as_of, state, use_llm, cap, llm=None):
        wk = {"versions": [{"package_id": "BILLS-119hr2ih", "date_issued": "2026-11-17"}],
              "bills": [{"id": "119-hr-2", "verdict": {"status": "kept"}}], "upcoming": [],
              "counts": {"bills_updated": bills_updated}, "record_days": list(record_days), "errors": list(errors)}   # 843: Thanksgiving week 2026, the lowest real week seen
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
    monkeypatch.setattr(run.grouped, "regroup", lambda start, wk, body: (body, {}))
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


def test_quiet_week_from_an_empty_200_fails_in_every_mode_and_saves_no_state(env, monkeypatch, capsys):
    # Congress.gov answered 200 with an empty list: not an error to http.get, so it used to be a quiet or recess week
    monkeypatch.setattr(run, "build", fake_build(quiet=True, bills_updated=0))
    assert run.main(env["args"] + ["--mode", "send"]) == 3
    err = capsys.readouterr().err
    assert "HELD: congress-ai: the week looks quiet" in err and "listed 0 updated bills for a week in session" in err
    assert env["sent"] == [] and saved(env) == STATE0
    assert run.main(env["args"] + ["--mode", "dry-run"]) == 3 and saved(env) == STATE0


def test_a_genuinely_quiet_week_still_passes(env, monkeypatch, capsys):
    monkeypatch.setattr(run, "build", fake_build(quiet=True, bills_updated=843))
    assert run.main(env["args"] + ["--mode", "send"]) == 0
    assert "quiet week: nothing to send (data checks passed)" in capsys.readouterr().err
    assert "BILLS-119hr2ih" in saved(env)["seen_versions"]


def test_api_problems_floor():
    from congress_ai import week
    assert week.api_problems({"counts": {"bills_updated": week.MIN_BILLS_UPDATED}}) == []
    assert len(week.api_problems({"counts": {"bills_updated": week.MIN_BILLS_UPDATED - 1}})) == 1
    assert week.api_problems({}) == []                        # a build that records no count is not judged


def test_a_rerun_after_a_sent_edition_posts_what_buttondown_sent(env, monkeypatch):
    written = []
    monkeypatch.setattr(run.posts, "write_post", lambda *a, **k: written.append((a, k)) or env["tmp"] / "post.md")
    monkeypatch.setattr(topic_mail, "send", lambda *a, **k: {"action": "skipped: already sent", "status": "sent",
                        "subject": "Sent subject", "body": "Sent body.", "publish_date": "2026-11-25T12:00:05Z"})
    assert run.main(env["args"] + ["--mode", "send"]) == 0
    args, kw = written[0]
    assert args[-2:] == ("Sent subject", "Sent body.") and kw["sent_at"] == "2026-11-25T12:00:05Z"


def test_recess_week_with_no_record_issue_is_quiet_and_passes(env, monkeypatch):
    # neither chamber sat: GovInfo lists no daily Record issue, so a near-empty updated-bills list is believable
    monkeypatch.setattr(run, "build", fake_build(quiet=True, bills_updated=3, record_days=()))
    assert run.main(env["args"] + ["--mode", "send"]) == 0
    assert "BILLS-119hr2ih" in saved(env)["seen_versions"]


def test_session_week_below_the_floor_holds(env, monkeypatch):
    from congress_ai import week
    monkeypatch.setattr(run, "build", fake_build(quiet=True, bills_updated=week.MIN_BILLS_UPDATED - 1))
    assert run.main(env["args"] + ["--mode", "send"]) == 3 and saved(env) == STATE0
    monkeypatch.setattr(run, "build", fake_build(quiet=True, bills_updated=week.MIN_BILLS_UPDATED))
    assert run.main(env["args"] + ["--mode", "send"]) == 0


def test_a_failed_record_fetch_is_not_a_recess_and_holds(env, monkeypatch, capsys):
    err = ["record listing 2026-11-16..2026-11-22: HTTP 503"]
    monkeypatch.setattr(run, "build", fake_build(quiet=True, bills_updated=3, record_days=(), errors=err))
    assert run.main(env["args"] + ["--mode", "send"]) == 3 and saved(env) == STATE0
    assert "Record could not be read" in capsys.readouterr().err


@pytest.mark.parametrize("quiet, claude_failed, code, sent", [
    (False, False, 0, ["send"]),    # only a source is down: sent as asked, once
    (False, True, 3, ["send"]),     # a Claude call failed too: topic-mail still holds it
    (True, False, 3, []),           # the missing source may be why the week looks quiet
])
def test_send_anyway_lifts_only_that_hold(env, monkeypatch, quiet, claude_failed, code, sent):
    inner = fake_build(fetch_errors=["pages: ocwr.gov posts: HTTP 403"], quiet=quiet)

    def build(*a, llm=None, **k):
        if claude_failed:
            llm.failed("classify", "overloaded")
        return inner(*a, llm=llm, **k)

    def send(tag, subj, body, edition, mode, preview_to=None, llm=None):
        env["sent"].append(mode)
        if mode == "send" and llm.problems:   # what topic_mail.send does
            raise topic_mail.HeldSend("; ".join(llm.problems), {})
        return {"action": mode, "id": "e1", "status": "about_to_send"}
    monkeypatch.setattr(run, "build", build)
    monkeypatch.setattr(topic_mail, "send", send)
    assert run.main(env["args"] + ["--mode", "send", "--send-anyway"]) == code
    assert env["sent"] == sent and (saved(env) == STATE0) == (code == 3)


@pytest.mark.parametrize("exc, args, code, sent", [
    (run.grouped.GroupedError("cut off"), [], 3, ["draft"]),                # readers expect the grouping: held
    (run.grouped.GroupedError("cut off"), ["--send-anyway"], 0, ["send"]),  # looked at and released
    (run.grouped.GroupedSkipped("3 items"), [], 0, ["send"]),               # too short to group: normal
])
def test_a_failed_grouping_holds_the_send(env, monkeypatch, capsys, exc, args, code, sent):
    def regroup(*a):
        raise exc
    monkeypatch.setattr(run.grouped, "regroup", regroup)
    assert run.main(env["args"] + ["--mode", "send"] + args) == code
    assert env["sent"] == sent and (saved(env) == STATE0) == (code == 3)
    assert ("grouped layout failed (cut off)" in capsys.readouterr().err) == (code == 3)
