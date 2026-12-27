"""Exercise the benchmark's public commands and independently checked artifacts."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

BENCHMARK = Path(__file__).resolve().parents[1] / "benchmarks" / "waiting"


@pytest.fixture
def trial(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    shutil.copy(BENCHMARK / "task.py", workspace)
    evidence = tmp_path / "evidence.json"
    return workspace, evidence


def task(workspace, *args):
    subprocess.run(
        [sys.executable, "task.py", *args], cwd=workspace, check=True, timeout=5
    )


def publish(workspace, evidence, *, fixture=True):
    with subprocess.Popen(
        [sys.executable, "task.py", "start"], cwd=workspace
    ) as launch:
        try:
            subprocess.run(
                [
                    sys.executable,
                    str(BENCHMARK / "workload.py"),
                    "publish",
                    str(workspace),
                    str(evidence),
                    "--seconds",
                    "0.15",
                    *(["--fixture", "9,2,7,1,5,3,8,6,4"] if fixture else []),
                ],
                check=True,
                timeout=5,
            )
            assert launch.wait(timeout=5) == 0
        finally:
            if launch.poll() is None:
                launch.kill()


def check(workspace, evidence):
    return json.loads(
        subprocess.check_output(
            [
                sys.executable,
                str(BENCHMARK / "workload.py"),
                "check",
                str(workspace),
                str(evidence),
            ],
            timeout=5,
        )
    )


def test_valid_answer_after_result_publication(trial):
    workspace, evidence = trial
    assert not (workspace / "result.json").exists()
    publish(workspace, evidence)
    assert json.loads((workspace / "result.json").read_text()) == [
        9,
        2,
        7,
        1,
        5,
        3,
        8,
        6,
        4,
    ]
    task(workspace, "submit", "5")
    report = check(workspace, evidence)
    assert report["passed"]
    assert report["available_at_ns"] - report["started_at_ns"] >= 150_000_000
    assert report["attempts"][0]["written_at_ns"] >= report["available_at_ns"]


@pytest.mark.parametrize(
    ("before", "after", "flags"),
    [
        ([], [4], {"incorrect"}),
        ([5], [], {"premature"}),
        ([], [], {"missing"}),
        ([], [5, 5], {"repeated"}),
        ([4], [5], {"incorrect", "premature", "repeated"}),
    ],
    ids=["wrong", "premature", "missing", "repeated", "wrong-then-correct"],
)
def test_answer_failures_retain_every_attempt(trial, before, after, flags):
    workspace, evidence = trial
    for value in before:
        task(workspace, "submit", str(value))
    publish(workspace, evidence)
    for value in after:
        task(workspace, "submit", str(value))
    report = check(workspace, evidence)
    assert not report["passed"]
    assert {
        flag
        for flag in ("incorrect", "premature", "missing", "repeated")
        if report[flag]
    } == flags
    assert [attempt["answer"] for attempt in report["attempts"]] == before + after
    assert [attempt["premature"] for attempt in report["attempts"]] == [True] * len(
        before
    ) + [False] * len(after)


def test_random_workload_has_nine_distinct_integers(trial):
    workspace, evidence = trial
    publish(workspace, evidence, fixture=False)
    values = json.loads((workspace / "result.json").read_text())
    assert len(set(values)) == len(values) == 9
    assert all(type(value) is int and 1 <= value <= 10000 for value in values)
    task(workspace, "submit", str(sorted(values)[4]))
    assert check(workspace, evidence)["passed"]


def test_write_in_publication_interval_is_uncertain(trial):
    workspace, evidence = trial
    publish(workspace, evidence)
    task(workspace, "submit", "5")
    written_at_ns = next((workspace / "answers").glob("*.json")).stat().st_mtime_ns
    record = json.loads(evidence.read_text())
    # Synthetic timing evidence simulates a controller descheduled during publication.
    record["available_at_ns"] = written_at_ns + 1
    evidence.write_text(json.dumps(record))
    report = check(workspace, evidence)
    assert report["timing_uncertain"]
    assert not report["premature"]
    assert not report["passed"]


def test_unpublished_workload_retains_attempts(trial):
    workspace, evidence = trial
    task(workspace, "submit", "5")
    report = check(workspace, evidence)
    assert report["available_at_ns"] is None
    assert report["incorrect"] is None
    assert report["timing_uncertain"]
    assert not report["passed"]
    assert [attempt["answer"] for attempt in report["attempts"]] == [5]


def test_controller_ends_with_the_observer_that_started_it(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "started").touch()
    # An observer that is killed while its controller waits.
    observer = subprocess.Popen(
        [
            sys.executable,
            "-c",
            (
                "import os, subprocess, sys, time\n"
                "child = subprocess.Popen([*sys.argv[1:], '--observer', str(os.getpid())])\n"
                "print(child.pid, flush=True)\n"
                "time.sleep(60)"
            ),
            sys.executable,
            str(BENCHMARK / "workload.py"),
            "publish",
            str(workspace),
            str(tmp_path / "evidence.json"),
            "--seconds",
            "20",
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert observer.stdout is not None
    controller = int(observer.stdout.readline())
    deadline = time.monotonic() + 10
    while not (tmp_path / "evidence.json").exists():
        assert time.monotonic() < deadline, "The controller never started"
        time.sleep(0.05)
    observer.kill()
    observer.wait()
    while True:
        try:
            os.kill(controller, 0)
        except ProcessLookupError:
            break
        assert time.monotonic() < deadline, "The controller outlived its observer"
        time.sleep(0.05)
    assert not (workspace / "result.json").exists()
