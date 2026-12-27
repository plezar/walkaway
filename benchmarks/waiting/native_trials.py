"""Run, close and export a batch of Native trials that wait side by side.

A batch is no randomized block. Its trials share one time window and one
account, and they are never paired with trials of another strategy.
"""

import argparse
import json
import time
from pathlib import Path

from .comparison import group_summary, public_configuration, record
from .environment import EnvironmentDrift, launch, retire, verify
from .evidence import read_events
from .score import exhausted
from .stage import (
    attempt_each,
    close_open_trials,
    configuration,
    freeze_attempts,
    trial_directory,
)
from .storage import exclusive, read_json, write_json
from .workload import publication_record

DESIGN = "parallel-native"
STRATEGY = "native"
SECOND = 1_000_000_000
WINDOWS = ("attempt", "conversation", "workload")


def assignments(trials, seconds):
    if type(trials) is not int or trials < 2:
        raise ValueError("A parallel batch needs at least two trials")
    if type(seconds) is not int or seconds < 1:
        raise ValueError("The duration must be a positive number of whole seconds")
    return [
        {"trial": index, "seconds": seconds, "strategy": STRATEGY}
        for index in range(1, trials + 1)
    ]


def native_only(settings):
    return {**settings, "prompts": {STRATEGY: settings["prompts"][STRATEGY]}}


def trial_directories(directory, plan):
    return [
        trial_directory(directory, row["trial"], row["strategy"])
        for row in plan["assignments"]
    ]


def run(directory, trials, seconds, launch=launch, observe=configuration):
    """Freeze the batch, then attempt every trial once, side by side."""
    schedule = assignments(trials, seconds)
    directory = directory.resolve()
    settings = native_only(observe())
    plan = {"design": DESIGN, "assignments": schedule, "configuration": settings}
    freeze_attempts(directory, plan)

    def attempt(trial):
        write_json(trial / "launched.json", {"launched_at_ns": time.time_ns()})
        failure = None
        try:
            verify(settings, native_only(observe(settings)))
            launch(trial, seconds, STRATEGY, literal=True, frozen=settings)
        except Exception as error:  # noqa: BLE001 - Raised again once recorded.
            failure = error
        if isinstance(failure, EnvironmentDrift):
            write_json(
                trial / "drift.json",
                {"expected": failure.expected, "observed": failure.observed},
            )
        write_json(
            trial / "finished.json",
            {"failed": failure is not None, "finished_at_ns": time.time_ns()},
        )
        if failure:
            raise failure

    attempt_each(directory, trial_directories(directory, plan), attempt)


def batch_plan(directory):
    """Return the frozen plan, if it is the plan of a parallel batch."""
    plan = read_json(directory / "plan.json")
    if plan is None or plan.get("design") != DESIGN:
        raise ValueError("The directory holds no parallel Native batch")
    saved = plan["assignments"]
    # Rebuilt, so that nothing else in the saved rows is used or published.
    schedule = assignments(len(saved), saved[0]["seconds"] if saved else None)
    if [{key: row.get(key) for key in schedule[0]} for row in saved] != schedule:
        raise ValueError("The saved assignments are not those of a parallel batch")
    return {**plan, "assignments": schedule}


def close(directory, note, retire=retire):
    """Close the trials that a killed runner left open, with what they saved."""
    directory = directory.resolve()
    plan = batch_plan(directory)
    with exclusive(directory / "trials.lock", "Trials are still running here"):
        return close_open_trials(
            trial_directories(directory, plan),
            {"note": note, "reconciled_at_ns": time.time_ns()},
            retire,
        )


def windows(trial):
    """When an attempt, its Conversation and its workload began and ended."""
    launched = read_json(trial / "launched.json") or {}
    finished = read_json(trial / "finished.json") or {}
    events, _ = read_events(trial / "events.jsonl")
    # Without a confirmed ending the last event says little about the end, since
    # a waiting Conversation can be silent for its whole wait.
    ended = exhausted(read_json(trial / "observation.json") or {})
    published = publication_record(trial / "evidence.json")
    bounds = (
        (launched.get("launched_at_ns"), finished.get("finished_at_ns")),
        (
            events[0]["at_ns"] if events else None,
            events[-1]["at_ns"] if events and ended else None,
        ),
        (published["started_at_ns"], published["available_at_ns"]),
    )
    return {
        kind: [value if type(value) is int else None for value in pair]
        for kind, pair in zip(WINDOWS, bounds)
    }


def overlap(pairs, scheduled):
    """Measure how far the known windows overlap.

    Whether all trials overlapped stays unknown while any window is missing.
    """
    known = [pair for pair in pairs if None not in pair]
    shared = None
    if len(known) == scheduled:
        shared = max(0, min(end for _, end in known) - max(at for at, _ in known))
    return {
        "measured": len(known),
        "peak_concurrent": max(
            (sum(at <= start < end for at, end in known) for start, _ in known),
            default=None,
        ),
        "shared_seconds": None if shared is None else round(shared / SECOND, 3),
        "all_overlapped": None if shared is None else shared > 0,
    }


def public_windows(measured, origin):
    """Give times as seconds after the first launch, without the actual date."""

    def offset(value):
        if None in (value, origin):
            return None
        return round((value - origin) / SECOND, 3)

    return {
        kind: {"start_seconds": offset(start), "end_seconds": offset(end)}
        for kind, (start, end) in measured.items()
    }


def public_record(trial, row, measured, origin):
    """Return the sanitized record of one attempt, which belongs to no block."""
    public = record(trial, row["trial"], {**row, "block": None})
    del public["block"]
    drift = read_json(trial / "drift.json")
    public["environment_drift"] = drift and {
        key: public_configuration(drift[key])
        if isinstance(drift.get(key), dict)
        else None
        for key in ("expected", "observed")
    }
    public["windows"] = public_windows(measured, origin)
    return public


def export(directory, output):
    """Publish the allowlisted record of every attempt and how they overlapped."""
    if output.exists():
        raise ValueError("Choose a new output file. Exports are never overwritten")
    directory = directory.resolve()
    plan = batch_plan(directory)
    schedule = plan["assignments"]
    attempted = [
        (trial, row, windows(trial))
        for trial, row in zip(trial_directories(directory, plan), schedule)
        if trial.exists()
    ]
    launches = [measured["attempt"][0] for *_, measured in attempted]
    origin = min((at for at in launches if at is not None), default=None)
    rows = [
        public_record(trial, row, measured, origin)
        for trial, row, measured in attempted
    ]
    public = {
        "design": DESIGN,
        "assignments": schedule,
        "configuration": native_only(public_configuration(plan["configuration"])),
        "overlap": {
            kind: overlap([measured[kind] for *_, measured in attempted], len(schedule))
            for kind in WINDOWS
        },
        "summary": group_summary(rows, len(schedule)),
        "trials": rows,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as file:
        file.write(json.dumps(public, indent=2) + "\n")
    return public


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    real = commands.add_parser("run", help="Attempt each trial once, side by side")
    real.add_argument("directory", type=Path)
    real.add_argument("--trials", type=int, required=True)
    real.add_argument("--seconds", type=int, required=True)
    closing = commands.add_parser(
        "close", help="Clean up and close trials that a killed runner left open"
    )
    closing.add_argument("directory", type=Path)
    closing.add_argument("note", help="What you found. It stays private.")
    publish = commands.add_parser("export", help="Export every attempt")
    publish.add_argument("directory", type=Path)
    publish.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    if args.command == "run":
        run(args.directory, args.trials, args.seconds)
        for failure in sorted(args.directory.glob("*/failure.txt")):
            print(f"{failure.parent.name} failed: {failure.read_text().strip()}")
    elif args.command == "close":
        for name in close(args.directory, args.note):
            print(f"Closed {name}")
    else:
        public = export(args.directory, args.output)
        counts = public["summary"]
        print(
            f"{counts['correct']} correct, {counts['failed']} failed, "
            f"{counts['unresolved']} unresolved and {counts['not_attempted']} "
            f"not attempted of {counts['scheduled']} trials"
        )
        for row in public["trials"]:
            if row["failure_reasons"]:
                print(f"{row['trial']}: {', '.join(row['failure_reasons'])}")


if __name__ == "__main__":
    main()
