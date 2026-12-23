"""The Wednesday scheduled run (the Worker's dispatch) does every launched topic, each in its own concurrency queue; new topics run only by hand."""
import json
import re
from pathlib import Path

import yaml

from congress_ai import topics

WF = yaml.safe_load((Path(__file__).resolve().parents[1] / ".github" / "workflows" / "weekly.yml").read_text())
# built but not launched: they run only from a manual dispatch until Abigail adds them to the schedule list
NOT_SCHEDULED = ()


def test_the_scheduled_run_does_every_topic_in_separate_queues():
    on = WF[True] if True in WF else WF["on"]              # pyyaml reads the key 'on' as True
    # no schedule: trigger; the newsletter-cron Worker dispatches with scheduled: true, Wednesdays 7:00 am Eastern
    assert list(on) == ["workflow_dispatch"]
    job = WF["jobs"]["week"]
    matrix = job["strategy"]["matrix"]["topic"]
    schedule_list = re.search(r"\|\| inputs.scheduled\) && '(\[[^']*\])'", matrix).group(1)
    # every topic the code can run is on the schedule, except the ones not launched yet
    assert json.loads(schedule_list) == [s for s in topics.MODULES if s not in NOT_SCHEDULED]
    assert "github.event_name == 'schedule'" in matrix
    assert job["strategy"]["fail-fast"] is False
    assert job["concurrency"]["group"] == "weekly-${{ matrix.topic }}"
    assert job["env"]["TOPIC"] == "${{ matrix.topic }}"
    assert "concurrency" not in WF                          # no workflow-wide queue shared by both topics


PIN = "@afd5ffc1268f0646b2521dcafe2fdf4045a1b34c"   # GitHub needs the full commit in uses:


def step(name):
    steps = WF["jobs"]["week"]["steps"]
    return steps[[s.get("name") for s in steps].index(name)]


def test_held_send_commits_lists_then_fails_the_run():
    # run.main returns 3 when the send was held; send-mode (on-held: continue) turns that into held=true so the
    # commit step (success() only) still runs, and the last step fails the run so the notify job fires
    steps = WF["jobs"]["week"]["steps"]
    names = [s.get("name") for s in steps]
    build = step("Build the week")
    assert build["id"] == "build" and build["uses"] == "abigailhaddad/topic-mail/.github/actions/send-mode" + PIN
    assert build["with"]["on-held"] == "continue" and "held-exit" not in build["with"]   # 3, send-mode's default
    assert '"$@"' in build["with"]["run"] and "${{" not in build["with"]["run"]
    save = names.index("Save lists, state and sent editions")
    fail = names.index("Fail the run if the send was held")
    assert fail == len(steps) - 1 and save < fail
    assert steps[fail]["if"] == "steps.build.outputs.held == 'true'" and "exit 1" in steps[fail]["run"]
    src = (Path(__file__).resolve().parents[1] / "src" / "congress_ai" / "run.py").read_text()
    import topic_mail
    assert topic_mail.HELD_EXIT == 3 and "return 3" not in src
    # a quiet-looking week whose model calls failed, a quiet week with fetch errors, topic-mail's HeldSend (a model
    # call failed), held as a draft (fetch errors or unreviewed items), and a send Buttondown did not confirm
    assert src.count("return HELD_EXIT") == 5


def test_notify_opens_an_issue_when_a_real_run_fails():
    n = WF["jobs"]["notify"]
    assert n["needs"] == "week" and n["if"] == "always()"
    assert n["uses"] == "abigailhaddad/topic-mail/.github/workflows/notify.yml" + PIN
    assert n["permissions"] == {"issues": "write"}
    w = n["with"]
    assert w["result"] == "${{ needs.week.result }}" and w["title"] == "Weekly Congress topics run failed"
    assert w["example"] == "${{ inputs.example == true }}" and w["mode"] == "${{ inputs.mode || '' }}"
    assert w["test"] == "${{ inputs.publish_example == true }}"
    assert WF["permissions"]["issues"] == "write" and WF["permissions"]["contents"] == "write"   # week job keeps both


def test_manual_send_saves_state_so_a_held_week_can_be_resent():
    # a held scheduled run leaves state/ unchanged; the manual send that follows must record it
    w = step("Build the week")["with"]
    assert w["scheduled-args"] == "--save-state" and w["manual-send-args"] == "--save-state"
    assert "--save-state" not in step("Publish the approved example")["run"]   # never example or publish-example


def test_publish_example_stays_outside_send_mode():
    assert step("Publish the approved example")["if"] == "${{ inputs.publish_example }}"
    assert step("Build the week")["if"] == "${{ !inputs.publish_example }}"
    assert "--publish-example" in step("Publish the approved example")["run"]


def test_every_topic_can_be_run_by_hand():
    # SEND_ENABLED is one repository variable for every topic: each scheduled topic sends when it is "true"
    on = WF[True] if True in WF else WF["on"]
    options = on["workflow_dispatch"]["inputs"]["topic"]["options"]
    assert options == list(topics.MODULES)


def test_new_topics_run_only_by_hand_until_added_to_the_schedule():
    # SEND_ENABLED is one repository variable for every topic, so a slug in the schedule list would send
    matrix = WF["jobs"]["week"]["strategy"]["matrix"]["topic"]
    schedule_list = json.loads(re.search(r"\|\| inputs.scheduled\) && '(\[[^']*\])'", matrix).group(1))
    on = WF[True] if True in WF else WF["on"]
    options = on["workflow_dispatch"]["inputs"]["topic"]["options"]
    for slug in NOT_SCHEDULED:
        assert slug in topics.MODULES and slug in options and slug not in schedule_list


def test_a_scheduled_dispatch_acts_as_the_scheduled_run():
    # The newsletter-cron Worker (abigailhaddad/topic-mail cron-trigger/) starts the Wednesday run with a dispatch,
    # scheduled: true, because GitHub's schedule fired hours late or not at all. It must run every topic, send and
    # save state like the scheduled run (send-mode), propose screen additions, and notify like a real run.
    on = WF[True] if True in WF else WF["on"]
    assert on["workflow_dispatch"]["inputs"]["scheduled"] == {
        "description": "Act as the scheduled run (used by the newsletter-cron Worker)", "type": "boolean", "default": False}
    text = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "weekly.yml").read_text()
    both = "(github.event_name == 'schedule' || inputs.scheduled)"
    assert text.count(both) == 2                                    # the topic matrix and the proposals step
    assert "event_name == 'schedule'" not in text.replace(both, "")
    assert WF["jobs"]["week"]["strategy"]["matrix"]["topic"].startswith("${{ fromJSON(" + both + " && '[")
    assert step("Propose screen additions from exploration")["if"] == "success() && " + both
    assert step("Build the week")["with"]["scheduled"] == "${{ inputs.scheduled }}"
    assert WF["jobs"]["notify"]["with"]["scheduled"] == "${{ inputs.scheduled == true }}"


def test_the_push_retry_waits_between_its_five_attempts():
    step = next(s for s in WF["jobs"]["week"]["steps"] if s.get("name", "").startswith("Save lists"))
    assert "for attempt in 1 2 3 4 5" in step["run"] and "sleep $((attempt * 3 + RANDOM % 5))" in step["run"]
    assert step["run"].index("git push") < step["run"].index("sleep") < step["run"].index("git rebase origin/main")


def test_every_topic_mail_pin_is_the_same_commit():
    text = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "weekly.yml").read_text() \
        + (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text()
    pins = set(re.findall(r"topic-mail[^@\s]*@([0-9a-f]{40})", text))
    assert pins == {"afd5ffc1268f0646b2521dcafe2fdf4045a1b34c"}, pins


def test_ocwr_is_asked_from_several_machines_and_never_stops_the_emails():
    ask, week = WF["jobs"]["ocwr"], WF["jobs"]["week"]
    assert len(ask["strategy"]["matrix"]["machine"]) == 8 and ask["strategy"]["fail-fast"] is False
    assert week["needs"] == "ocwr" and week["if"] == "${{ !cancelled() }}"
    got = next(s for s in week["steps"] if "download-artifact" in s.get("uses", ""))
    assert got["with"]["path"] == week["env"]["OCWR_DIR"]
