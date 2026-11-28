"""The Tuesday schedule runs both topics, each in its own concurrency queue."""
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
