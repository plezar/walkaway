"""Run and export the short trials that check delegation compliance."""

import json

import pytest
from test_waiting_privacy import CONFIGURATION
from waiting_cohort import (
    START,
    command,
    read_events,
    write_correct_trial,
    write_events,
)

from benchmarks.waiting.delegation_trials import export, run


@pytest.fixture
def private(tmp_path):
    directory = tmp_path / "run"
    directory.mkdir(mode=0o700)
    return directory


def launching(change=lambda trial, index: None):
    def launch(trial, seconds, strategy, *, literal, frozen):
        assert literal
        assert frozen == CONFIGURATION
        index = int(trial.name[:2])
        trial.rmdir()
        write_correct_trial(trial, index, {"seconds": seconds, "strategy": strategy})
        change(trial, index)

    return launch


def attempt(private, change=lambda trial, index: None):
    run(private, launching(change), lambda: dict(CONFIGURATION))
    return export(private, private.parent / "public.json")


def test_every_compliant_and_correct_trial_passes(private):
    public = attempt(private)
    assert public["scheduled"] == public["attempted"] == public["passed"] == 5
    assert public["all_passed"] is True
    assert list(public["configuration"]["prompts"]) == ["walkaway"]
    text = (private.parent / "public.json").read_text()
    assert json.loads(text) == public
    assert not [
        secret for secret in ("a" * 32, "task.py s") if secret in str(public["trials"])
    ]


def test_one_polling_trial_stops_the_gate_but_keeps_its_correct_outcome(private):
    def poll(trial, index):
        if index == 3:
            events = read_events(trial)
            # Between the accepted handoff and the end of the turn.
            events[4:4] = command(START, START + 1, "poll", "walkaway status")
            write_events(trial, events)

    public = attempt(private, poll)
    row = public["trials"][2]
    assert row["status"] == "correct"
    assert row["delegation"]["status_checks"] == 1
    assert row["passed"] is False
    assert public["passed"] == 4
    assert public["all_passed"] is False


def test_a_failed_launch_is_reported_and_never_repeated(private):
    def fail(trial, index):
        if index == 1:
            for path in ("trial.json", "events.jsonl", "check.json"):
                (trial / path).unlink()
            raise RuntimeError("daemon did not start")

    public = attempt(private, fail)
    assert public["attempted"] == 5
    assert public["trials"][0]["status"] == "failed"
    assert public["trials"][0]["passed"] is False
    with pytest.raises(ValueError, match="never repeated"):
        run(private, launching(), lambda: dict(CONFIGURATION))


def test_a_modified_checkout_is_refused(private):
    with pytest.raises(RuntimeError, match="revision"):
        run(private, launching(), lambda: {**CONFIGURATION, "revision": None})
    assert not (private / "plan.json").exists()
