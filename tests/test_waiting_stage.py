"""Run and recover comparison stages offline, with a stand-in launcher."""

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from waiting_cohort import USAGE_LIMIT, write, write_correct_trial

from benchmarks.waiting.comparison import paired_analysis, records
from benchmarks.waiting.environment import EnvironmentDrift, launch
from benchmarks.waiting.stage import (
    UsageLimitReached,
    assignments,
    configuration,
    reconcile_run,
    run_stage,
    source_revision,
)
from benchmarks.waiting.storage import exclusive

FROZEN = {"codex_version": "codex-cli 0.179.0", "daemon_version": "0.179.0"}


class Stage:
    """A private run whose environment and trial outcomes the test controls."""

    def __init__(self, directory):
        directory.chmod(0o700)
        self.directory = directory
        self.environment = dict(FROZEN)
        self.launched = []
        self.retired = []
        self.outcome = lambda path, name: None

    def launch(self, path, seconds, strategy, frozen):
        assert frozen == FROZEN
        self.launched.append(path.name)
        self.outcome(path, path.name)

    def run(self, seconds=120, **options):
        run_stage(
            self.directory,
            7,
            seconds,
            self.launch,
            lambda frozen: dict(self.environment),
            **options,
        )

    def reconcile(self, note="Checked"):
        return reconcile_run(self.directory, note, self.retired.append)


@pytest.fixture
def stage(tmp_path):
    return Stage(tmp_path)


def names(first, last):
    return [
        f"{index:02d}-{row['strategy']}"
        for index, row in enumerate(assignments(7), 1)
        if first <= index <= last
    ]


def test_poor_scores_do_not_block_progression(stage):
    def fail(path, name):
        raise RuntimeError("The agent did badly")

    stage.outcome = fail
    for seconds in (120, 900, 3600):
        stage.run(seconds)
    assert stage.launched == names(1, 27)
    analysis = paired_analysis(records(stage.directory))
    assert all(
        group["failed"] == group["scheduled"] == 3
        for groups in analysis.values()
        for group in groups.values()
    )
    stage.run(3600)  # A repeated handoff of a finished stage launches nothing.
    assert len(stage.launched) == 27


def test_one_hour_cohort_can_run_alone(stage):
    stage.run(3600, durations=(3600,))
    assert len(stage.launched) == 9
    rows = records(stage.directory)
    assert {row["seconds"] for row in rows} == {3600}
    assert set(paired_analysis(rows, (3600,))) == {"3600"}
    with pytest.raises(ValueError, match="Frozen plan differs"):
        stage.run(3600)


def test_drift_stops_the_stage_before_the_next_trial(stage):
    def update_after_second(path, name):
        if name.startswith("02"):
            stage.environment["daemon_version"] = "0.180.0"

    stage.outcome = update_after_second
    with pytest.raises(EnvironmentDrift, match=r"daemon_version.*0\.179\.0.*0\.180\.0"):
        stage.run()
    assert stage.launched == names(1, 2)
    assert not (stage.directory / names(3, 3)[0]).exists()
    saved = json.loads((stage.directory / "drift-01/drift.json").read_text())
    assert saved["trial"] == "03"
    assert saved["expected"] == {"daemon_version": "0.179.0"}
    assert saved["observed"] == {"daemon_version": "0.180.0"}

    # Restoring the release is not enough. Someone has to review the stop.
    stage.environment = dict(FROZEN)
    with pytest.raises(ValueError, match="[Rr]econcile"):
        stage.run()
    assert stage.reconcile() == ["drift-01"]
    stage.run()
    assert stage.launched == names(1, 9)
    assert (stage.directory / "drift-01/drift.json").exists()


def test_reconciling_does_not_excuse_an_environment_that_still_differs(stage):
    stage.run(120)
    stage.environment["codex_version"] = "codex-cli 0.180.0"
    for count in (1, 2):
        with pytest.raises(EnvironmentDrift):
            stage.run(900)
        assert stage.reconcile() == [f"drift-0{count}"]
    assert stage.launched == names(1, 9)


def test_drift_found_after_the_daemon_starts_keeps_its_evidence(stage):
    def start_wrong_daemon(path, name):
        if name.startswith("02") and len(stage.launched) == 2:
            (path / "daemon.log").write_text("started 0.180.0")
            raise EnvironmentDrift(
                {"daemon_version": "0.179.0"}, {"daemon_version": "0.180.0"}
            )

    stage.outcome = start_wrong_daemon
    with pytest.raises(EnvironmentDrift):
        stage.run()
    second = names(2, 2)[0]
    evidence = stage.directory / "drift-01" / second / "daemon.log"
    assert evidence.read_text() == "started 0.180.0"
    # No Conversation started, so the schedule slot is still open.
    assert not (stage.directory / second).exists()
    stage.reconcile()
    stage.run()
    assert stage.launched == [*names(1, 2), *names(2, 9)]


def test_partial_trial_requires_reconciliation_and_is_never_relaunched(stage):
    schedule = assignments(7)

    def interrupt(path, name):
        path.rmdir()
        write_correct_trial(path, int(name[:2]), schedule[int(name[:2]) - 1])
        (path / "finished.json").unlink()
        if name.startswith("04"):
            (path / "observation.json").unlink()
            raise KeyboardInterrupt

    stage.outcome = interrupt
    with pytest.raises(KeyboardInterrupt):
        stage.run()
    fourth = names(4, 4)[0]
    for _ in range(2):
        with pytest.raises(ValueError, match=f"[Rr]econcile.*{fourth}"):
            stage.run()
    assert len(stage.launched) == 4
    assert stage.reconcile("Power failure") == [fourth]
    assert [path.name for path in stage.retired] == [fourth]
    assert (stage.directory / fourth / "events.jsonl").exists()
    stage.outcome = lambda path, name: None
    stage.run()
    assert stage.launched == names(1, 9)
    row = records(stage.directory)[3]
    assert row["status"] == "unresolved"
    assert "interrupted_attempt" in row["failure_reasons"]


def end_in_error(trial, *, usage_limit):
    write(trial / "observation.json", {**USAGE_LIMIT, "usage_limit": usage_limit})


@pytest.mark.parametrize("launcher_failed", [False, True])
def test_usage_limit_stops_the_stage_until_it_is_reconciled(stage, launcher_failed):
    fourth, fifth = names(4, 5)

    def limit(path, name):
        if name == fourth:
            end_in_error(path, usage_limit=True)
            if launcher_failed:
                raise RuntimeError("Shutdown failed after the trial")

    stage.outcome = limit
    with pytest.raises(UsageLimitReached, match=f"{fourth}.*usage limit"):
        stage.run()
    assert stage.launched == names(1, 4)
    assert not (stage.directory / fifth).exists()
    with pytest.raises(ValueError, match=f"[Rr]econcile.*{fourth}"):
        stage.run()
    assert stage.reconcile("The limit has reset") == [fourth]
    stage.run()
    assert stage.launched == names(1, 9)


def test_other_conversation_errors_do_not_stop_the_stage(stage):
    stage.outcome = lambda path, name: end_in_error(path, usage_limit=False)
    stage.run()
    assert stage.launched == names(1, 9)


def test_partial_stage_blocks_the_next_one(stage):
    def interrupt(path, name):
        if name.startswith("09"):
            raise KeyboardInterrupt

    stage.outcome = interrupt
    with pytest.raises(KeyboardInterrupt):
        stage.run()
    with pytest.raises(ValueError, match="Previous stage incomplete"):
        stage.run(900)
    stage.reconcile()
    stage.run(900)
    assert stage.launched == names(1, 18)


def test_uncertain_handoff_cannot_launch_a_stage_twice(stage):
    """A supervisor that retries an accepted handoff finds the stage held."""
    entered, release = threading.Event(), threading.Event()

    def hold(path, name):
        entered.set()
        assert release.wait(10)

    stage.outcome = hold
    first = threading.Thread(target=stage.run)
    first.start()
    assert entered.wait(10)
    try:
        with pytest.raises(RuntimeError, match="already"):
            stage.run()
        with pytest.raises(RuntimeError, match="already"):
            stage.reconcile()
        assert len(stage.launched) == 1
    finally:
        release.set()
        first.join()
    stage.run()
    assert stage.launched == names(1, 9)


def test_trial_that_is_still_observed_cannot_be_reconciled(stage):
    def interrupt(path, name):
        raise KeyboardInterrupt

    stage.outcome = interrupt
    with pytest.raises(KeyboardInterrupt):
        stage.run()
    trial = stage.directory / names(1, 1)[0]
    with (
        exclusive(trial / "observer.lock", "busy"),
        pytest.raises(RuntimeError, match="still being observed"),
    ):
        stage.reconcile()
    assert not stage.retired
    assert not (trial / "finished.json").exists()


@pytest.fixture
def host(tmp_path, monkeypatch):
    """A Codex installation made of stubs, with a daemon that reports a version."""
    home = tmp_path / "host"
    packages = home / "packages/app-server-daemon"
    for version in ("0.179.0", "0.180.0"):
        release = packages / f"releases/{version}-aarch64-apple-darwin"
        release.mkdir(parents=True)
        (release / "codex-package.json").write_text(json.dumps({"version": version}))
    (packages / "current").symlink_to(
        packages / "releases/0.179.0-aarch64-apple-darwin"
    )
    (home / "auth.json").write_text("{}")
    binaries = tmp_path / "bin"
    binaries.mkdir()
    codex = binaries / "codex"
    codex.write_text(
        f"""#!/bin/sh
echo "$*" >> {tmp_path}/codex.log
case "$*" in
  "app-server daemon start") [ ! -e {tmp_path}/broken-start ] ;;
  --version) echo "codex-cli $(cat {tmp_path}/cli)" ;;
  "app-server daemon version") [ ! -e {tmp_path}/broken-version ] || {{ cat {tmp_path}/broken-version; exit; }}; printf '{{"status":"%s","cliVersion":"%s","appServerVersion":"%s","socketPath":"%s"}}' "$([ -e {tmp_path}/broken-start ] && echo stopped || echo running)" "$(cat {tmp_path}/cli)" "$(cat {tmp_path}/daemon)" "$(cat "$CODEX_HOME/../socket" 2>/dev/null)" ;;
esac
"""
    )
    codex.chmod(0o700)
    (tmp_path / "cli").write_text("0.179.0")
    (tmp_path / "daemon").write_text("0.179.0")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setattr(
        "benchmarks.waiting.environment.BASE_PATH", f"{binaries}:/usr/bin:/bin"
    )
    # The checkout under test may hold uncommitted work.
    monkeypatch.setattr("benchmarks.waiting.stage.source_revision", lambda: "a" * 40)
    return tmp_path


def test_configuration_pins_the_release_and_reports_the_actual_versions(host):
    frozen = configuration()
    assert frozen["codex_version"] == "codex-cli 0.179.0"
    assert frozen["daemon_release"] == "0.179.0-aarch64-apple-darwin"
    assert frozen["daemon_version"] == "0.179.0"
    packages = host / "host/packages/app-server-daemon"
    (packages / "current").unlink()
    (packages / "current").symlink_to(
        packages / "releases/0.180.0-aarch64-apple-darwin"
    )
    assert configuration(frozen) == frozen
    (host / "cli").write_text("0.180.0")
    assert configuration(frozen)["codex_version"] == "codex-cli 0.180.0"


def test_missing_release_is_drift_and_launches_nothing(host, stage):
    run = host / "run"
    run.mkdir(mode=0o700)
    calls = []

    def go(seconds):
        run_stage(run, 7, seconds, lambda *trial: calls.append(trial), configuration)

    go(120)
    release = host / "host/packages/app-server-daemon/releases"
    (release / "0.179.0-aarch64-apple-darwin").rename(release / "pruned")
    with pytest.raises(EnvironmentDrift, match="daemon_release"):
        go(900)
    assert len(calls) == 9
    assert (run / "drift-01/drift.json").exists()


def test_incomplete_environment_cannot_be_frozen(host):
    run = host / "run"
    run.mkdir(mode=0o700)
    (host / "host/packages/app-server-daemon/current").unlink()
    with pytest.raises(RuntimeError, match="daemon_release"):
        run_stage(run, 7, 120, lambda *trial: None, configuration)
    assert not (run / "plan.json").exists()


@pytest.mark.parametrize("changed", ["cli", "daemon"])
def test_running_daemon_is_checked_before_the_conversation(host, monkeypatch, changed):
    frozen = configuration()
    (host / changed).write_text("0.180.0")
    trial = host / "trial"
    trial.mkdir(mode=0o700)
    started = []
    run = subprocess.run

    def spy(command, **options):
        started.append(command)
        return run(command, **options)

    monkeypatch.setattr(subprocess, "run", spy)
    with pytest.raises(EnvironmentDrift, match=r"0\.180\.0"):
        launch(trial, 120, "native", literal=True, frozen=frozen)
    assert not any("native_trial.py" in str(command) for command in started)
    assert not (trial / "codex/auth.json").exists()
    assert "app-server daemon stop" in (host / "codex.log").read_text()
    assert os.readlink(trial / "codex/packages/app-server-daemon/current").endswith(
        frozen["daemon_release"]
    )


@pytest.mark.parametrize("broken", ["start", "silent", "garbled", "misshapen"])
def test_unverifiable_daemon_stops_the_stage_instead_of_using_its_slots(host, broken):
    run = host / "run"
    run.mkdir(mode=0o700)
    name = "broken-start" if broken == "start" else "broken-version"
    (host / name).write_text({"garbled": "not json", "misshapen": "[]"}.get(broken, ""))

    def go():
        run_stage(
            run,
            7,
            120,
            lambda trial, seconds, strategy, frozen: launch(
                trial, seconds, "native", literal=True, frozen=frozen
            ),
            configuration,
        )

    with pytest.raises(EnvironmentDrift, match="daemon_version"):
        go()
    assert not list(run.glob("[0-9]*"))  # Every slot is still open.
    assert list((run / "drift-01").glob("01-*/codex/config.toml"))
    assert not list(run.rglob("auth.json"))
    with pytest.raises(ValueError, match="[Rr]econcile"):
        go()


def test_uncommitted_harness_changes_have_no_revision(tmp_path):
    def git(*command):
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *command],
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )

    skill = tmp_path / "skills/walkaway/SKILL.md"
    results = tmp_path / "benchmarks/waiting/results"
    for path in (skill, results / "old.json"):
        path.parent.mkdir(parents=True)
        path.write_text("committed")
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "x")
    revision = source_revision(tmp_path)
    assert revision is not None and len(revision) == 40
    # New results and unrelated files do not change what a trial runs.
    (results / "new.json").write_text("{}")
    (tmp_path / "notes.md").write_text("x")
    assert source_revision(tmp_path) == revision
    skill.write_text("edited")
    assert source_revision(tmp_path) is None
    git("checkout", "-q", "--", ".")
    (tmp_path / "skills/walkaway/extra.md").write_text("untracked")
    assert source_revision(tmp_path) is None


def test_a_machine_can_name_the_directory_of_the_codex_to_run(tmp_path):
    """For a host whose usual `codex` cannot run (#108)."""
    codex = tmp_path / "codex"
    codex.write_text('#!/bin/sh\necho "codex-cli 9.9.9"\n')
    codex.chmod(0o700)
    script = (
        "from pathlib import Path\n"
        "from benchmarks.waiting import environment\n"
        "print(environment.installed_versions()['codex_version'])\n"
        "print(environment.trial_environment(Path('/trial'))['PATH'])\n"
    )
    version, path = subprocess.check_output(
        [sys.executable, "-c", script],
        env={**os.environ, "WAITING_BENCHMARK_CODEX_DIR": str(tmp_path)},
        cwd=Path(__file__).resolve().parents[1],
        text=True,
    ).splitlines()
    assert version == "codex-cli 9.9.9"
    assert path.startswith(f"/trial/tools:{tmp_path}:/usr/bin:")
