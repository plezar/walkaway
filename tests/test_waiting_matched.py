"""Report how agents waited, and compare matched blocks on every measure."""

import pytest
from waiting_cohort import (
    START,
    message,
    read_events,
    rewrite,
    write_cohort,
    write_events,
)

from benchmarks.waiting.comparison import paired_analysis, records

DONE = START + 900
TOKENS = {
    "native": (600, 60, 40, 30),
    "native-sleep": (400, 50, 20, 20),
    "walkaway": (100, 40, 10, 8),
}
SECONDS = {"native": (2.0, 1.0), "native-sleep": (12.0, 1.5), "walkaway": (6.0, 2.0)}


def attempt(block, strategy, status="correct"):
    """Block 2 costs 10 more cached tokens and block 3 costs 30 more."""
    cached, uncached, output, requests = TOKENS[strategy]
    detection, execution = SECONDS[strategy]
    cached += {1: 0, 2: 10, 3: 30}[block] if strategy == "walkaway" else 0
    return {
        "trial": f"{block}{strategy}",
        "seconds": 900,
        "block": block,
        "strategy": strategy,
        "status": status,
        "usage": {
            "usage_missing": False,
            "total_tokens": cached + uncached + output,
            "cached_input_tokens": cached,
            "uncached_input_tokens": uncached,
            "output_tokens": output,
            "model_requests": requests,
        },
        "timing": {
            "workload_seconds": 900,
            "detection_seconds": detection,
            "execution_seconds": execution,
        },
    }


@pytest.fixture
def rows():
    return [attempt(block, strategy) for block in (1, 2, 3) for strategy in TOKENS]


def test_every_measure_is_compared_within_successful_blocks(rows):
    matched = paired_analysis(rows, (900,))["900"]["native"]["matched"]
    assert matched == {
        "total_tokens": {"differences": [-550, -540, -520], "median": -540, "n": 3},
        "cached_input_tokens": {
            "differences": [-500, -490, -470],
            "median": -490,
            "n": 3,
        },
        "uncached_input_tokens": {
            "differences": [-20, -20, -20],
            "median": -20,
            "n": 3,
        },
        "output_tokens": {"differences": [-30, -30, -30], "median": -30, "n": 3},
        "model_requests": {"differences": [-22, -22, -22], "median": -22, "n": 3},
        "detection_seconds": {"differences": [4, 4, 4], "median": 4, "n": 3},
        "execution_seconds": {"differences": [1, 1, 1], "median": 1, "n": 3},
        "end_to_end_seconds": {"differences": [5, 5, 5], "median": 5, "n": 3},
    }


def test_a_failed_attempt_leaves_only_its_own_block_unavailable(rows):
    rows[0]["status"] = "failed"  # Native, block 1.
    analysis = paired_analysis(rows, (900,))["900"]
    assert analysis["native"]["matched"]["total_tokens"] == {
        "differences": [None, -540, -520],
        "median": -530,
        "n": 2,
    }
    assert analysis["native-sleep"]["matched"]["total_tokens"]["n"] == 3
    assert "matched" not in analysis["walkaway"]


def test_incomplete_usage_leaves_the_delays_comparable(rows):
    rows[0]["usage"]["usage_missing"] = True
    matched = paired_analysis(rows, (900,))["900"]["native"]["matched"]
    assert matched["output_tokens"]["differences"] == [None, -30, -30]
    assert matched["end_to_end_seconds"]["differences"] == [5, 5, 5]


def test_no_eligible_block_is_unavailable_and_not_zero(rows):
    for row in rows:
        if row["strategy"] == "walkaway":
            row["status"] = "unresolved"
    analysis = paired_analysis(rows, (900,))["900"]
    for measure in analysis["native"]["matched"].values():
        assert measure == {"differences": [None] * 3, "median": None, "n": 0}
    assert analysis["walkaway"]["successful_medians"]["total_tokens"] == {
        "median": None,
        "n": 0,
    }


def test_successful_medians_leave_out_a_cheap_early_stop(rows):
    rows[0]["status"] = "failed"
    rows[0]["usage"]["total_tokens"] = 5
    native = paired_analysis(rows, (900,))["900"]["native"]
    assert native["successful_medians"]["total_tokens"] == {"median": 700, "n": 2}
    assert native["successful_medians"]["end_to_end_seconds"] == {"median": 3, "n": 2}
    assert native["medians"]["total_tokens"]["n"] == 3


def exported(trial):
    rows = {row["trial"]: row for row in records(trial.parent)}
    return rows[trial.name[:2]]


@pytest.fixture
def trial(tmp_path):
    trials = write_cohort(tmp_path, seconds=900, durations=(900,))
    return next(path for path in trials if path.name.endswith("native-sleep"))


def wait(trial):
    """Sleep twice, the second time cut short, poll the terminal twice and type into it once."""
    sleeps = [
        message(
            START + at,
            "item/completed",
            item={
                "type": "sleep",
                "id": f"sleep-{at}",
                "durationMs": requested,
                "startedAtMs": at * 1000,
                "completedAtMs": at * 1000 + slept,
            },
        )
        for at, requested, slept in ((10, 60_000, 60_000), (90, 240_500, 9_000))
    ]
    typed = [
        message(
            START + at,
            "item/commandExecution/terminalInteraction",
            itemId="start",
            stdin=text,
        )
        for at, text in ((80, ""), (400, ""), (401, "q"))
    ]
    events = [*read_events(trial), *sleeps, *typed]
    write_events(trial, sorted(events, key=lambda event: event["at_ns"]))


def test_observed_waits_are_exported_beside_the_assignment(trial):
    wait(trial)
    row = exported(trial)
    assert row["strategy"] == "native-sleep"
    assert row["status"] == "correct"
    assert row["observed_waits"] == {
        "sleeps": 2,
        "requested_sleep_seconds": 300.5,
        "slept_seconds": 69,
        "terminal_polls": 2,
    }
    # Published at 0, read from 2 and written at 5.
    assert row["timing"]["end_to_end_seconds"] == 5


def test_waits_are_unknown_when_events_were_lost(trial):
    wait(trial)
    rewrite(trial / "observation.json", lambda saved: saved.update(events=99))
    assert set(exported(trial)["observed_waits"].values()) == {None}


def test_a_sleep_of_unknown_length_leaves_the_requested_time_unknown(trial):
    sleep = {"type": "sleep", "id": "sleep"}
    events = [message(START + 10, "item/completed", item=sleep), *read_events(trial)]
    write_events(trial, sorted(events, key=lambda event: event["at_ns"]))
    waits = exported(trial)["observed_waits"]
    assert waits["sleeps"] == 1
    assert waits["requested_sleep_seconds"] is None
    assert waits["slept_seconds"] is None
