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
