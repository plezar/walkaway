"""Run the scheduled trials of one stage under a frozen plan."""

import json
import random
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from walkaway.cli import WAKE_UP_INTERVAL

from .environment import EnvironmentDrift, installed_versions, verify
from .native_trial import (
    APPROVAL,
    EFFORT,
    MODEL,
    OBSERVER_SECONDS,
    SANDBOX,
    comparison_prompt,
)
from .pilot import DURATIONS, STRATEGIES
from .score import conversation_error
from .storage import exclusive, read_json, write_json

BLOCKS = 3
REPOSITORY = Path(__file__).resolve().parents[2]


class UsageLimitReached(RuntimeError):
    """The account's usage limit ended a trial, and would end the next ones."""

    def __init__(self, trial):
        super().__init__(
            f"{trial} ended because the account reached its usage limit. "
            "No further trial was launched. Reconcile it before resuming"
        )


def assignments(seed, durations=DURATIONS):
    rng = random.Random(seed)
    rows = []
    for seconds in durations:
        for block in range(1, BLOCKS + 1):
            order = rng.sample(STRATEGIES, len(STRATEGIES))
            rows.extend(
                {"seconds": seconds, "block": block, "strategy": strategy}
                for strategy in order
            )
    return rows


def source_revision(root=REPOSITORY, suite="benchmarks/waiting"):
    """The commit that a trial runs, or None if its files have been changed.

    Each trial loads the harness, Walkaway and its skill from the checkout.
    """

    def git(*command):
        return subprocess.check_output(["git", *command], text=True, cwd=root).strip()

    changed = git(
        "status",
        "--porcelain",
        "--",
        "benchmarks/waiting",
        suite,
        ":!benchmarks/waiting/results",
        f":!{suite}/results",
        "src",
        "skills",
    )
    return None if changed else git("rev-parse", "HEAD")


def configuration(frozen=None):
    """Observe the current settings, using the release a frozen plan pinned."""
    release = frozen.get("daemon_release") if frozen else None
    return {
        "prompts": {strategy: comparison_prompt(strategy) for strategy in STRATEGIES},
        "model": MODEL,
        "effort": EFFORT,
        "approval": APPROVAL,
        "sandbox": SANDBOX,
        "subscription": True,
        "revision": source_revision(),
        **installed_versions(release),
        "observer_seconds": OBSERVER_SECONDS,
        "monitor_seconds": WAKE_UP_INTERVAL,
    }


def attempt_each(directory, trials, launch):
    """Attempt every new trial directory once, side by side.

    A failure is kept with its trial and does not stop the others.
    """
    if directory.stat().st_mode & 0o077:
        raise ValueError("Use a private directory")

    def attempt(trial):
        trial.mkdir(mode=0o700)  # Refuse to repeat or overwrite an attempt.
        try:
            launch(trial)
        except Exception as error:  # noqa: BLE001 - Keep every other trial running.
            (trial / "failure.txt").write_text(f"{type(error).__name__}: {error}\n")

    with (
        exclusive(directory / "trials.lock", "Trials are already running here"),
        ThreadPoolExecutor(len(trials)) as pool,
    ):
        list(pool.map(attempt, trials))


def freeze_attempts(directory, plan):
    """Save the plan of a run whose attempts are never repeated."""
    if directory.stat().st_mode & 0o077:
        raise ValueError("Use a private directory")
    settings = plan["configuration"]
    if missing := [key for key, value in settings.items() if value is None]:
        raise RuntimeError(f"Missing or modified: {', '.join(missing)}")
    try:
        # Created exclusively, so that a second runner cannot replace the plan.
        with (directory / "plan.json").open("x") as file:
            file.write(json.dumps(plan, indent=2) + "\n")
    except FileExistsError as error:
        raise ValueError("Use a new directory. Attempts are never repeated") from error


def trial_directory(directory, index, strategy):
    return directory / f"{index:02d}-{strategy}"


def drift_stops(directory):
    return sorted(directory.glob("drift-[0-9][0-9]"))


def _record_drift(directory, index, trial, drift):
    """Keep the evidence of a stop, and leave the schedule slot open."""
    stop = directory / f"drift-{len(drift_stops(directory)) + 1:02d}"
    stop.mkdir(mode=0o700)
    if trial.exists():
        # The daemon check precedes the Conversation, so this is no attempt.
        trial.rename(stop / trial.name)
    write_json(
        stop / "drift.json",
        {
            "trial": f"{index:02d}",
            "expected": drift.expected,
            "observed": drift.observed,
            "detected_at_ns": time.time_ns(),
        },
    )


def _frozen_plan(directory, seed, seconds, observe, durations):
    manifest = directory / "plan.json"
    schedule = assignments(seed, durations)
    if manifest.exists():
        plan = json.loads(manifest.read_text())
        if plan["seed"] != seed or plan["assignments"] != schedule:
            raise ValueError("Frozen plan differs")
        return plan
    if seconds != durations[0]:
        raise ValueError("Previous stage missing")
    settings = observe(None)
    if missing := [key for key, value in settings.items() if value is None]:
        raise RuntimeError(f"Cannot freeze a missing or modified {', '.join(missing)}")
    plan = {"seed": seed, "assignments": schedule, "configuration": settings}
    write_json(manifest, plan)
    return plan


def _hold(directory):
    return exclusive(
        directory / "stage.lock", "A stage is already running in this directory"
    )


def run_stage(directory, seed, seconds, launch, observe, durations=DURATIONS):
    """Launch each unattempted trial of a stage once, in the frozen order.

    `observe` returns the current configuration, given the frozen one or None.
    Every trial is preceded by a comparison of the two. A difference stops the
    stage, and so does a trial that the account's usage limit ended. Such a
    trial stays open and, like an interrupted one, blocks the stage until
    `reconcile_run`.
    """
    if directory.stat().st_mode & 0o077:
        raise ValueError("Use a private directory")
    with _hold(directory):
        for stop in drift_stops(directory):
            if not (stop / "reconciled.json").exists():
                raise ValueError(f"Reconcile {stop.name} before resuming")
        plan = _frozen_plan(directory, seed, seconds, observe, durations)
        frozen = plan["configuration"]
        for index, row in enumerate(plan["assignments"], 1):
            trial = trial_directory(directory, index, row["strategy"])
            finished = trial / "finished.json"
            if row["seconds"] < seconds and not finished.exists():
                raise ValueError("Previous stage incomplete")
            if row["seconds"] != seconds or finished.exists():
                continue
            if trial.exists():
                raise ValueError(f"Reconcile {trial.name} first. It was never closed")
            try:
                verify(frozen, observe(frozen))
                trial.mkdir(mode=0o700)
                try:
                    launch(trial, seconds, row["strategy"], frozen)
                except EnvironmentDrift:
                    raise
                except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
                    # Keep failure evidence in the private directory.
                    (trial / "failure.txt").write_text(str(exc))
            except EnvironmentDrift as drift:
                _record_drift(directory, index, trial, drift)
                raise
            observation = read_json(trial / "observation.json") or {}
            if conversation_error(observation) == "usage_limit":
                raise UsageLimitReached(trial.name)
            write_json(finished, {"failed": (trial / "failure.txt").exists()})


def close_open_trials(trials, record, retire):
    """Close each trial that never finished, with the evidence it has.

    `retire` stops what the trial left running.
    """
    names = []
    for trial in trials:
        if not trial.exists() or (trial / "finished.json").exists():
            continue
        with exclusive(
            trial / "observer.lock", f"{trial.name} is still being observed"
        ):
            retire(trial)
            write_json(
                trial / "finished.json",
                {"failed": (trial / "failure.txt").exists(), "reconciled": record},
            )
        names.append(trial.name)
    return names


def reconcile_run(directory, note, retire):
    """Accept reviewed stops and open trials so that the run can resume.

    An interrupted trial, or one that the usage limit ended, is closed with the
    evidence it has. It keeps its slot and is never launched again. `retire`
    stops what the trial left running.
    """
    record = {"note": note, "reconciled_at_ns": time.time_ns()}
    names = []
    with _hold(directory):
        for stop in drift_stops(directory):
            if not (stop / "reconciled.json").exists():
                write_json(stop / "reconciled.json", record)
                names.append(stop.name)
        plan = json.loads((directory / "plan.json").read_text())
        trials = [
            trial_directory(directory, index, row["strategy"])
            for index, row in enumerate(plan["assignments"], 1)
        ]
        names += close_open_trials(trials, record, retire)
    return names
