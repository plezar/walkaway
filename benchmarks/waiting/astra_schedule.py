"""Run the 30 Astra Persistent trials in order, and resume them from saved state.

Everything a coordinator needs is in the run directory. `status` reads it and
changes nothing. `run` recovers an open trial if its evidence allows, and then
continues at the next slot of the frozen order.
"""

import argparse
import json
import os
import secrets
import shlex
import subprocess
import sys
import time
from pathlib import Path

from . import astra
from .environment import being_observed, retire, wait_for_observer
from .evidence import delegated_jobs, read_events
from .measure import original_conversation
from .native_trial import ASTRA, PERSISTENT
from .outcomes import ACCEPTED_STATES, STATUSES
from .score import conversation_error, exhausted, invocations
from .stage import (
    close_open_trials,
    drift_stops,
    reconcile_run,
    run_stage,
    trial_directory,
)
from .storage import exclusive, is_held, read_json, require_private, write_json
from .transcript import contexts_for

DURATIONS = (120, 300, 900, 1800, 3600)
PAIRS = 3
MODULE = "benchmarks.waiting.astra_schedule"
REVIEWED = "reviewed"
INTERRUPTED = "interrupted"
USAGE_LIMIT = "usage limit"


class Held(RuntimeError):
    """Saved evidence cannot settle what happened, so nothing more is launched."""


def schedule(seed):
    return astra.schedule(seed, *DURATIONS, pairs=PAIRS)


def saved_plan(directory):
    """Return the frozen plan, or None before the first launch."""
    if not (directory / "plan.json").exists():
        return None
    plan = json.loads((directory / "plan.json").read_text())
    if schedule(plan["seed"]) != plan["assignments"]:
        raise ValueError("The directory holds no intact 30-trial schedule")
    return plan


def slots(directory, plan):
    return [
        trial_directory(directory, index, row["strategy"])
        for index, row in enumerate(plan["assignments"], 1)
    ]


def is_finished(trial):
    return (trial / "finished.json").exists()


def open_trial(trials):
    """The attempt that was started and never closed, if there is one."""
    return next((t for t in trials if t.exists() and not is_finished(t)), None)


def unreviewed_drift(directory):
    return next(
        (s for s in drift_stops(directory) if not (s / "reconciled.json").exists()),
        None,
    )


def reached_usage_limit(trial):
    observation = read_json(trial / "observation.json") or {}
    return conversation_error(observation) == "usage_limit"


def _settings_changed(trial, events):
    """Whether the evidence that was saved contradicts the intended settings."""
    if any(event["message"].get("method") == "model/rerouted" for event in events):
        return True
    try:
        contexts = contexts_for(trial, original_conversation(events))
    except (json.JSONDecodeError, StopIteration, KeyError, TypeError, AttributeError):
        return False  # Cut off. The missing part settles nothing.
    except ValueError:
        return True
    return any(mode != (ASTRA, PERSISTENT) for mode in contexts.values())


def _uncertain_handoff(trial, events, complete):
    """Whether the agent may have handed off work that nothing accounts for."""
    jobs = delegated_jobs(trial)
    if any(job.get("state") not in ACCEPTED_STATES for job in jobs):
        return True
    handoffs = {}
    for event in events:
        item = event["message"].get("params", {}).get("item", {})
        if item.get("type") == "commandExecution" and any(
            Path(words[0]).name == "walkaway" and words[1:2] == ["run"]
            for words in invocations(item)
        ):
            handoffs[item.get("id")] = item.get("exitCode")
    unanswered = sum(code is None for code in handoffs.values())
    accepted = sum(code == 0 for code in handoffs.values())
    # A damaged stream can have lost the handoff itself.
    lost = (
        trial.name.endswith("-walkaway")
        and (trial / "trial.json").exists()
        and not complete
        and not jobs
    )
    return lost or unanswered + accepted > len(jobs)


def hold_reason(trial):
    """Say why an open trial needs a review, or None if its evidence suffices."""
    events, complete = read_events(trial / "events.jsonl")
    if _settings_changed(trial, events):
        return "its model settings changed"
    if _uncertain_handoff(trial, events, complete):
        return "a Walkaway handoff is uncertain"
    if exhausted(read_json(trial / "observation.json") or {}):
        verified, _, _ = astra.turn_evidence(trial)
        if not verified:
            return "its model settings cannot be verified"
    if (trial / "failure.txt").exists() and not reached_usage_limit(trial):
        return "its launch or observer failed"
    return None


def recover(directory, trials, retire):
    """Settle what an earlier runner left open, without launching it again."""
    if drift := unreviewed_drift(directory):
        raise Held(f"Review {drift.name}, then reconcile it")
    trial = open_trial(trials)
    if trial is None:
        return
    # The observer of a killed runner carries on, and its evidence still counts.
    wait_for_observer(trial)
    # Nothing in the trial can add evidence from here on.
    retire(trial)
    if reason := hold_reason(trial):
        raise Held(f"Review {trial.name}, then reconcile it: {reason}")
    record = {
        "note": "Closed by the runner with the evidence it had",
        "cause": USAGE_LIMIT if reached_usage_limit(trial) else INTERRUPTED,
        "reconciled_at_ns": time.time_ns(),
    }
    close_open_trials([trial], record, lambda trial: None)


def runner_jobs(directory):
    """List Walkaway's jobs for this run, or None if Walkaway cannot say.

    They are recognized by their command, so that a handoff whose reply was
    lost is found as well.
    """

    def concerns_this_run(job):
        words = job.get("argv") or []
        if MODULE not in words:
            return False
        command = words[words.index(MODULE) + 1 :]
        return command[:1] == ["run"] and any(
            Path(word).resolve() == directory.resolve() for word in command[1:]
        )

    try:
        listed = json.loads(
            subprocess.check_output(["walkaway", "status"], timeout=30, text=True)
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return [
        {key: job.get(key) for key in ("id", "state", "exit_code")}
        for job in listed
        if concerns_this_run(job)
    ]


def runner_command(directory):
    command = [sys.executable, "-m", MODULE, "run", str(directory.resolve())]
    return shlex.join(
        ["walkaway", "run", "--label", "Astra waiting comparison", "--", *command]
    )


def count_statuses(directory, plan):
    counts = dict.fromkeys(STATUSES, 0)
    rows = enumerate(zip(slots(directory, plan), plan["assignments"]), 1)
    for index, (trial, row) in rows:
        if is_finished(trial):
            counts[astra.measurement(trial, index, row)["status"]] += 1
    return counts


def deviations(directory, trials):
    """List every departure from an uninterrupted run that was settled."""
    settled = [
        (stop.name, "environment drift", read_json(stop / "reconciled.json"))
        for stop in drift_stops(directory)
    ]
    for trial in trials:
        record = (read_json(trial / "finished.json") or {}).get("reconciled")
        settled.append((trial.name, REVIEWED, record))
    return [
        {"trial": name, "cause": record.get("cause", cause), "note": record["note"]}
        for name, cause, record in settled
        if record
    ]


def _state(directory, trials, running):
    """Name the state of a run and what stands in the way of its next slot."""
    trial = open_trial(trials)
    if running:
        return "running", None
    if not trials:
        return "not started", None
    if trial and being_observed(trial):
        return "observing", None
    if drift := unreviewed_drift(directory):
        return "held", f"the environment differed, see {drift.name}"
    if trial and (reason := hold_reason(trial)):
        return "held", reason
    if trial:
        limited = reached_usage_limit(trial)
        return (USAGE_LIMIT if limited else INTERRUPTED), None
    return ("complete" if all(map(is_finished, trials)) else "ready"), None


def summary(directory, find_jobs=runner_jobs, running=None):
    """Describe the run and its next safe action from saved state alone."""
    plan = saved_plan(directory)
    trials = slots(directory, plan) if plan else []
    jobs = find_jobs(directory)
    if running is None:
        # A job can be running shortly before and after it holds the lock.
        running = is_held(directory / "runner.lock") or any(
            job["state"] == "running" for job in jobs or ()
        )
    state, reason = _state(directory, trials, running)
    trial = open_trial(trials)
    upcoming = next((t.name for t in trials if not t.exists()), None)
    name = trial.name if trial else None
    then = f"continues at {upcoming}" if upcoming else "finishes the run"
    action = {
        "running": "Wait for the runner's Wake-up. Launch nothing.",
        "not started": "Hand off the runner.",
        "observing": f"Hand off the runner. It waits for {name}, closes it and {then}.",
        "held": f"Review what stopped the run ({reason}). Record the finding with "
        "`reconcile`, then hand off the runner.",
        USAGE_LIMIT: "Wait until the usage limit has reset, then hand off the "
        f"runner. It closes {name} and {then}.",
        INTERRUPTED: f"Hand off the runner. It closes {name} with its evidence "
        f"and {then}.",
        "ready": f"Hand off the runner. It {then}.",
        "complete": "Export the records. There is nothing left to launch.",
    }[state]
    if jobs is None:
        action = (
            "`walkaway status` failed. Check that no runner job is active. " + action
        )
    return {
        "state": state,
        "next_action": action,
        "open": {"trial": name, "reason": reason} if trial else None,
        "next_slot": upcoming,
        "finished": count_statuses(directory, plan)
        if plan
        else dict.fromkeys(STATUSES, 0),
        "scheduled": len(trials) or len(DURATIONS) * PAIRS * 2,
        "deviations": deviations(directory, trials),
        "runner_jobs": jobs,
        "runner_command": runner_command(directory),
    }


def _hold_runner(directory):
    return exclusive(
        directory / "runner.lock", "A runner is already active in this directory"
    )


def _record_runner(directory, find_jobs):
    """Append this runner and its Walkaway job to the private history."""
    path = directory / "runners.json"
    saved = (read_json(path) or {}).get("runners", [])
    active = [j["id"] for j in find_jobs(directory) or () if j["state"] == "running"]
    runner = {
        "pid": os.getpid(),
        "job": active[-1] if active else None,
        "started_at_ns": time.time_ns(),
    }
    write_json(path, {"runners": [*saved, runner]})


def run(
    directory,
    seed=None,
    launch=astra.attempt,
    observe=astra.settings,
    retire=retire,
    find_jobs=runner_jobs,
):
    """Attempt every remaining slot once, in the frozen order.

    The first call freezes the order. A later one needs only the directory.
    """
    directory = directory.resolve()
    require_private(directory)

    def save_progress(running):
        write_json(directory / "progress.json", summary(directory, find_jobs, running))

    def attempt(trial, seconds, strategy, frozen):
        save_progress(True)
        launch(trial, seconds, strategy, frozen)

    with _hold_runner(directory):
        plan = saved_plan(directory)
        if plan and seed not in (None, plan["seed"]):
            raise ValueError("The saved schedule has another seed")
        if plan:
            seed = plan["seed"]
        elif seed is None:
            seed = secrets.randbelow(2**32)
        rows = schedule(seed)
        _record_runner(directory, find_jobs)
        try:
            if plan:
                recover(directory, slots(directory, plan), retire)
            for seconds in DURATIONS:
                run_stage(
                    directory,
                    seed,
                    seconds,
                    attempt,
                    observe,
                    DURATIONS,
                    schedule=rows,
                )
        except Exception:
            save_progress(False)
            raise
        save_progress(False)


def reconcile(directory, note, retire=retire):
    """Close what was held, after a review. A closed trial keeps its slot."""
    directory = directory.resolve()
    with _hold_runner(directory):
        plan = saved_plan(directory)
        if plan is None:
            raise ValueError("The run has not started")
        trial = open_trial(slots(directory, plan))
        if trial and being_observed(trial):
            raise RuntimeError(f"{trial.name} is still being observed")
        return reconcile_run(directory, note, retire)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    running = commands.add_parser("run", help="Attempt the remaining slots in order")
    running.add_argument("directory", type=Path)
    running.add_argument("--seed", type=int, help="Freeze this order on the first run")
    status = commands.add_parser("status", help="Show the state and the next action")
    status.add_argument("directory", type=Path)
    closing = commands.add_parser("reconcile", help="Close what a review settled")
    closing.add_argument("directory", type=Path)
    closing.add_argument("note", help="What you found. It stays private.")
    publish = commands.add_parser("export", help="Export every attempt")
    publish.add_argument("directory", type=Path)
    publish.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    if args.command == "run":
        try:
            run(args.directory, args.seed)
        except (OSError, RuntimeError, ValueError) as error:
            print(f"Stopped: {error}", file=sys.stderr)
            print(json.dumps(summary(args.directory, running=False), indent=2))
            return 1
        print(json.dumps(summary(args.directory, running=False), indent=2))
    elif args.command == "status":
        print(json.dumps(summary(args.directory), indent=2))
    elif args.command == "reconcile":
        for name in reconcile(args.directory, args.note):
            print(f"Closed {name}")
    else:
        astra.export(args.directory, args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
