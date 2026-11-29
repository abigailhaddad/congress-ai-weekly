"""The Tuesday schedule runs both topics, each in its own concurrency queue."""
import re
from pathlib import Path

import yaml

WF = yaml.safe_load((Path(__file__).resolve().parents[1] / ".github" / "workflows" / "weekly.yml").read_text())


def test_one_tuesday_schedule_runs_both_topics_in_separate_queues():
    on = WF[True] if True in WF else WF["on"]              # pyyaml reads the key 'on' as True
    assert [c["cron"] for c in on["schedule"]] == ["0 21 * * 2"]
    job = WF["jobs"]["week"]
    matrix = job["strategy"]["matrix"]["topic"]
    assert '["congress-ai","congress-workforce"]' in matrix and "github.event_name == 'schedule'" in matrix
    assert job["strategy"]["fail-fast"] is False
    assert job["concurrency"]["group"] == "weekly-${{ matrix.topic }}"
    assert job["env"]["TOPIC"] == "${{ matrix.topic }}"
    assert "concurrency" not in WF                          # no workflow-wide queue shared by both topics


def test_held_send_commits_lists_then_fails_the_run():
    # run.main returns 3 when the send was held; the build step turns that into held=true so the commit step
    # (success() only) still runs, and the last step fails the run so the notify job fires
    steps = WF["jobs"]["week"]["steps"]
    names = [s.get("name") for s in steps]
    build = steps[names.index("Build the week")]
    assert build["id"] == "build"
    assert '|| rc=$?' in build["run"] and 'if [ "$rc" = 3 ]; then echo "held=true" >> "$GITHUB_OUTPUT"; exit 0; fi' in build["run"]
    assert 'exit "$rc"' in build["run"]
    save = names.index("Save lists, state and sent editions")
    fail = names.index("Fail the run if the send was held")
    assert fail == len(steps) - 1 and save < fail
    assert steps[fail]["if"] == "steps.build.outputs.held == 'true'" and "exit 1" in steps[fail]["run"]
    src = (Path(__file__).resolve().parents[1] / "src" / "congress_ai" / "run.py").read_text()
    assert src.count("return 3") == 2      # held, and a send Buttondown did not confirm


def test_notify_opens_an_issue_when_a_real_run_fails():
    n = WF["jobs"]["notify"]
    assert n["needs"] == "week"
    cond = n["if"]
    assert "always()" in cond and "needs.week.result == 'failure'" in cond and "needs.week.result == 'cancelled'" in cond
    assert "github.event_name == 'schedule'" in cond
    assert "!inputs.example" in cond and "!inputs.publish_example" in cond and "inputs.mode != 'dry-run'" in cond
    assert n["permissions"] == {"issues": "write"}
    run = n["steps"][0]["run"]
    assert "gh issue list" in run and "gh issue comment" in run and "gh issue create" in run
    assert WF["permissions"]["issues"] == "write" and WF["permissions"]["contents"] == "write"   # week job keeps both


def test_manual_send_saves_state_so_a_held_week_can_be_resent():
    # a held scheduled run leaves state/ unchanged; the manual send that follows must record it
    run = WF["jobs"]["week"]["steps"][[s.get("name") for s in WF["jobs"]["week"]["steps"]].index("Build the week")]["run"]
    assert 'if [ "${{ inputs.mode }}" = "send" ]; then ARGS+=(--save-state); fi' in run
    assert run.count("--save-state") == 2   # scheduled runs, manual sends; never example or publish-example


def test_new_topics_run_only_by_hand_until_added_to_the_schedule():
    # SEND_ENABLED is one repository variable for every topic, so a slug in the schedule list would send
    job = WF["jobs"]["week"]
    matrix = job["strategy"]["matrix"]["topic"]
    schedule_list = re.search(r"== 'schedule' && '(\[[^']*\])'", matrix).group(1)
    assert schedule_list == '["congress-ai","congress-workforce"]'
    on = WF[True] if True in WF else WF["on"]
    options = on["workflow_dispatch"]["inputs"]["topic"]["options"]
    for slug in ("congress-permitting", "congress-nuclear"):
        assert slug not in schedule_list and slug in options
