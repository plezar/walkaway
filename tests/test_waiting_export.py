"""Export run directories whose evidence is damaged, partial or private."""

import pytest
from waiting_cohort import (
    IDLE,
    read_events,
    write,
    write_answer,
    write_check,
    write_cohort,
    write_events,
)

from benchmarks.waiting.comparison import records


def exported(directory):
    return {row["trial"]: row for row in records(directory)}


def truncate(path):
    text = path.read_text()
    path.write_text(text[: len(text) - 40])


def drop_lines(path, start, end):
    """Lose whole events, which leaves every remaining line well formed."""
    lines = path.read_text().splitlines(keepends=True)
    path.write_text("".join(lines[:start] + lines[end:]))


def drop_middle_line(path):
    lines = path.read_text().splitlines(keepends=True)
    path.write_text("".join([*lines[:3], '{"at_ns": 17, "mess\n', *lines[4:]]))


@pytest.mark.parametrize(
    "damage",
    [
        lambda trial: (trial / "events.jsonl").write_text(""),
        lambda trial: truncate(trial / "events.jsonl"),
        lambda trial: drop_middle_line(trial / "events.jsonl"),
        lambda trial: (trial / "events.jsonl").write_bytes(b"\xff\xfe\x00"),
        lambda trial: (trial / "events.jsonl").write_text('[1]\n{"at_ns": 1}\n'),
        lambda trial: (trial / "events.jsonl").unlink(),
        lambda trial: write_events(trial, read_events(trial)[1:]),
        lambda trial: drop_lines(trial / "events.jsonl", -2, None),
        lambda trial: drop_lines(trial / "events.jsonl", 3, 4),
    ],
    ids=[
        "empty",
        "truncated",
        "gap",
        "binary",
        "shape",
        "absent",
        "no-start",
        "cut-between-lines",
        "lost-line",
    ],
)
def test_damaged_event_stream_leaves_other_trials_unaffected(tmp_path, damage):
    trials = write_cohort(tmp_path)
    before = exported(tmp_path)
    assert {row["status"] for row in before.values()} == {"correct"}
    damage(trials[3])
    after = exported(tmp_path)
    damaged = after.pop("04")
    before.pop("04")
    assert after == before
    assert damaged["status"] == "unresolved"
    assert damaged["event_stream_complete"] is False
    assert damaged["usage"]["usage_missing"] is True
    assert damaged["usage"]["model_requests"] is None
    assert damaged["turns_completed"] is None
    assert set(damaged["observed_choices"].values()) == {None}
    # The workload's own record survives the loss of the event stream.
    assert damaged["timing"]["workload_seconds"] == 120


@pytest.mark.parametrize(
    "name", ["observation.json", "check.json", "trial.json", "quota-before.json"]
)
@pytest.mark.parametrize("content", ["", "{", "[]", '{"idle": tr'])
def test_unreadable_private_file_never_stops_the_export(tmp_path, name, content):
    trials = write_cohort(tmp_path)
    before = exported(tmp_path)
    (trials[0] / name).write_text(content)
    after = exported(tmp_path)
    changed = after.pop("01")
    before.pop("01")
    assert after == before
    assert changed["launched"]
    if name == "observation.json":
        assert changed["status"] == "unresolved"
        # The Conversation may have continued after its last saved event.
        assert changed["usage"]["usage_missing"] is True
    else:
        # The answer check is repeated from the retained workspace.
        assert changed["status"] == "correct"


def test_unreadable_job_record_is_unresolved(tmp_path):
    trials = write_cohort(tmp_path)
    trial = next(path for path in trials if path.name.endswith("walkaway"))
    next((trial / "walkaway-state").glob("*.json")).write_text('{"id": "aaa')
    row = exported(tmp_path)[trial.name[:2]]
    assert row["status"] == "unresolved"
    assert row["outcome"]["unmatched_wake_up"] is True
    assert row["delegated_jobs"] == [
        {"state": None, "exit_code": None, "wake_up_delivered": False}
    ]


@pytest.mark.parametrize("damage", ["empty", "truncated"])
def test_artifacts_establish_the_same_failure_for_every_strategy(tmp_path, damage):
    """A wrong answer file is conclusive however little of the stream is left."""
    for trial in write_cohort(tmp_path):
        write_answer(trial, "one", "f" * 32, 1_700_000_125)
        write_check(trial)
        if damage == "empty":
            (trial / "events.jsonl").write_text("")
        else:
            truncate(trial / "events.jsonl")
    for row in exported(tmp_path).values():
        assert row["status"] == "failed"
        assert row["outcome"]["unmatched_wake_up"] is None
        assert set(row["failure_reasons"]) == {
            "incorrect_submission",
            "incomplete_event_stream",
        }


def test_missing_answer_with_a_damaged_stream_leaves_inspection_unknown(tmp_path):
    trials = write_cohort(tmp_path)
    (trials[0] / "workspace/answers/one.json").unlink()
    write_check(trials[0])
    (trials[0] / "events.jsonl").write_text("")
    row = exported(tmp_path)["01"]
    assert row["status"] == "failed"
    assert row["outcome"]["missed_outcome"] is True
    assert row["outcome"]["abandoned"] is None
    assert row["inspected"] is None


def test_interrupted_controller_leaves_the_result_unresolved(tmp_path):
    trials = write_cohort(tmp_path)
    (trials[0] / "check.json").unlink()
    (trials[0] / "evidence.json").write_text('{"started_at_ns": 17')
    write(trials[0] / "observation.json", IDLE)
    row = exported(tmp_path)["01"]
    assert row["status"] == "unresolved"
    assert row["timing"]["workload_seconds"] is None


@pytest.mark.parametrize(
    "evidence",
    [
        "[]",
        "null",
        '{"started_at_ns": "soon", "available_at_ns": [], "values": {}}',
        '{"available_at_ns": 5, "publication_started_at_ns": 4, "values": ["x"]}',
    ],
)
def test_misshapen_controller_evidence_never_stops_the_export(tmp_path, evidence):
    trials = write_cohort(tmp_path)
    before = exported(tmp_path)
    (trials[0] / "check.json").unlink()
    (trials[0] / "evidence.json").write_text(evidence)
    (trials[0] / "workspace/answers/unreadable.json").mkdir()
    after = exported(tmp_path)
    assert after.pop("01")["status"] != "correct"
    before.pop("01")
    assert after == before


def test_plan_assignment_outranks_the_trial_record(tmp_path):
    trials = write_cohort(tmp_path)
    before = exported(tmp_path)["01"]
    write(trials[0] / "trial.json", {"strategy": "unknown", "seconds": 1})
    row = exported(tmp_path)["01"]
    assert row["assigned_strategy"] == before["assigned_strategy"]
    assert row["target_seconds"] == 120
