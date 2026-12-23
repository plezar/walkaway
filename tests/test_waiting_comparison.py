import json

import pytest

from benchmarks.waiting.comparison import assignments, paired_analysis, run_stage
from benchmarks.waiting.workload import check, publish


def test_fresh_literal(tmp_path):
    workspace = tmp_path / "work"
    workspace.mkdir()
    (workspace / "started").touch()
    evidence = tmp_path / "evidence"
    publish(workspace, evidence, 0, None, literal=True)
    value = json.loads((workspace / "result.json").read_text())
    assert isinstance(value, str) and len(value) == 32
    answers = workspace / "answers"
    answers.mkdir()
    (answers / "one.json").write_text(json.dumps(value))
    assert check(workspace, evidence)["passed"]
    (answers / "two.json").write_text(json.dumps(value))
    assert check(workspace, evidence)["repeated"]


def test_frozen_blocks_and_progression(tmp_path):
    tmp_path.chmod(0o700)
    plan = assignments(7)
    assert len(plan) == 27
    for block in range(0, 27, 3):
        assert {row["strategy"] for row in plan[block : block + 3]} == {
            "native",
            "native-sleep",
            "walkaway",
        }

    calls = []

    def launch(path, seconds, strategy):
        calls.append((seconds, strategy))
        (path / "check.json").write_text("{}")

    with pytest.raises(ValueError):
        run_stage(tmp_path, 7, 900, launch, {})
    run_stage(tmp_path, 7, 120, launch, {})
    run_stage(tmp_path, 7, 900, launch, {})
    run_stage(tmp_path, 7, 3600, launch, {})
    assert len(calls) == 27


def test_zero_success_and_paired_differences():
    records = [
        {
            **row,
            "status": "correct" if row["strategy"] == "walkaway" else "failed",
            "usage": {"total_tokens": 100, "usage_missing": False},
        }
        for row in assignments(1)
    ]
    outcome = paired_analysis(records)
    assert outcome["120"]["native"]["tokens_per_correct"] is None
    assert outcome["120"]["native"]["paired_median"] is None
    records[0]["status"] = "correct"
    outcome = paired_analysis(records)
    strategy = records[0]["strategy"]
    if strategy != "walkaway":
        assert outcome["120"][strategy]["paired_median"] == 0


def test_daemon_release_pinned_when_current_link_changes(tmp_path, monkeypatch):
    from benchmarks.waiting.environment import daemon_package

    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    packages = tmp_path / "packages/app-server-daemon"
    old = packages / "releases/old-release"
    new = packages / "releases/new-release"
    old.mkdir(parents=True)
    new.mkdir()
    current = packages / "current"
    current.symlink_to(old)
    pinned = daemon_package().name
    current.unlink()
    current.symlink_to(new)
    assert daemon_package(pinned) == old
    assert daemon_package() == new


def test_export_of_failed_attempts_sanitizes_private_evidence(tmp_path):
    from benchmarks.waiting.comparison import records

    tmp_path.chmod(0o700)
    private_value = "private-answer-test-only"

    def launch(path, seconds, strategy):
        state = path / "walkaway-state"
        state.mkdir()
        (state / "job.json").write_text(
            json.dumps(
                {
                    "id": private_value,
                    "thread": private_value,
                    "state": "failed",
                    "exit_code": 1,
                    "wake_up": {"id": private_value, "state": "delivered"},
                }
            )
        )
        (path / "quota-before.json").write_text(
            json.dumps(
                {"rateLimits": {"primary": {"usedPercent": 3, "secret": private_value}}}
            )
        )
        raise RuntimeError(private_value)

    run_stage(tmp_path, 7, 120, launch, {})
    exported = records(tmp_path)
    assert len(exported) == 9
    assert private_value not in json.dumps(exported)
    assert all(row["failure_reason"] == "launch_or_observer_error" for row in exported)
    assert all(
        row["delegated_jobs"]
        == [{"state": "failed", "exit_code": 1, "wake_up_delivered": True}]
        for row in exported
    )
    assert all(
        row["quota_before"] == {"primary": {"usedPercent": 3}} for row in exported
    )
    assert paired_analysis(exported)["120"]["native"]["tokens_per_correct"] is None


def test_literal_missing_wrong_and_premature_answers(tmp_path):
    import os

    workspace = tmp_path / "work"
    workspace.mkdir()
    (workspace / "started").touch()
    evidence = tmp_path / "evidence"
    publish(workspace, evidence, 0, None, literal=True)
    assert check(workspace, evidence)["missing"]
    answers = workspace / "answers"
    answers.mkdir()
    answer = answers / "one.json"
    answer.write_text(json.dumps("wrong"))
    assert check(workspace, evidence)["incorrect"]
    value = json.loads((workspace / "result.json").read_text())
    answer.write_text(json.dumps(value))
    when = json.loads(evidence.read_text())["publication_started_at_ns"] - 1000
    os.utime(answer, ns=(when, when))
    checked = check(workspace, evidence)
    assert checked["premature"]
    assert not checked["passed"]
