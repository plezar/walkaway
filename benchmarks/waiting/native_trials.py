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
from .stage import (
    attempt_each,
    close_open_trials,
    configuration,
    freeze_attempts,
    save_failure,
    trial_directory,
)
from .storage import exclusive, read_json, write_json
from .workload import publication_record

DESIGN = "parallel-native"
STRATEGY = "native"
RESULTS = Path(__file__).with_name("results")
# The only cohort whose Native trials a batch is summarized with (#82).
SEQUENTIAL = "current-two-and-sixty-minutes"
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


def sequential_settings():
    """The settings published for #82, except the revision of the harness."""
    path = RESULTS / SEQUENTIAL / "measurements.json"
    settings = native_only(json.loads(path.read_text())["configuration"])
    del settings["revision"]
    return settings


def run(
    directory,
    trials,
    seconds,
    launch=launch,
    observe=configuration,
    match_sequential=False,
):
    """Freeze the batch, then attempt every trial once, side by side.

    Nothing is frozen or launched if the settings must match #82 and do not.
    """
    schedule = assignments(trials, seconds)
    directory = directory.resolve()
    settings = native_only(observe())
    if match_sequential:
        verify(sequential_settings(), settings)
    plan = {"design": DESIGN, "assignments": schedule, "configuration": settings}
    freeze_attempts(directory, plan)

    def attempt(trial):
        write_json(trial / "launched.json", {"launched_at_ns": time.time_ns()})
        failed = True
        try:
            verify(settings, native_only(observe(settings)))
            launch(trial, seconds, STRATEGY, literal=True, frozen=settings)
            failed = False
        except Exception as error:  # noqa: BLE001 - Kept with the trial.
            # Saved before the trial is closed, so that no reason is lost.
            save_failure(trial, error)
            if isinstance(error, EnvironmentDrift):
                write_json(
                    trial / "drift.json",
                    {"expected": error.expected, "observed": error.observed},
                )
        write_json(
            trial / "finished.json",
            {"failed": failed, "finished_at_ns": time.time_ns()},
        )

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


def windows(trial, row):
    """When an attempt, its Conversation and its workload began and ended."""
    launched = read_json(trial / "launched.json") or {}
    finished = read_json(trial / "finished.json") or {}
    events, _ = read_events(trial / "events.jsonl")
    published = publication_record(trial / "evidence.json")
    # The observer can outlast the agent by the rest of the workload, so its
    # last event is no ending. A lost or unconfirmed ending stays unknown.
    endings = [
        event["at_ns"]
        for event in events
        if event["message"].get("method") == "turn/completed"
    ]
    confirmed = row["event_stream_complete"] and row["observation_complete"]
    bounds = {
        "attempt": (launched.get("launched_at_ns"), finished.get("finished_at_ns")),
        "conversation": (
            events[0]["at_ns"] if events else None,
            endings[-1] if endings and confirmed else None,
        ),
        "workload": (published["started_at_ns"], published["available_at_ns"]),
    }
    return {
        kind: [value if type(value) is int else None for value in pair]
        for kind, pair in bounds.items()
    }


def overlap(rows, kind, scheduled):
    """Measure how far the known windows of one kind overlap.

    Only published times are used, so that a reader can repeat it. Whether all
    trials overlapped stays unknown while any window is missing.
    """
    pairs = [
        (row["windows"][kind]["start_seconds"], row["windows"][kind]["end_seconds"])
        for row in rows
    ]
    known = [pair for pair in pairs if None not in pair]
    shared = None
    if len(known) == scheduled:
        shared = max(0, min(end for _, end in known) - max(start for start, _ in known))
    return {
        "measured": len(known),
        "peak_concurrent": max(
            (sum(start <= at < end for start, end in known) for at, _ in known),
            default=None,
        ),
        "shared_seconds": None if shared is None else round(shared, 3),
        "all_overlapped": None if shared is None else shared > 0,
    }


def public_windows(measured, origin):
    """Give times as seconds after the first launch."""

    def offset(value):
        if None in (value, origin):
            return None
        return round((value - origin) / SECOND, 3)

    return {
        kind: {"start_seconds": offset(start), "end_seconds": offset(end)}
        for kind, (start, end) in measured.items()
    }


def sequential_native(results, seconds):
    """Return the published sequential Native trials of one duration."""
    path = results / SEQUENTIAL / "measurements.json"
    rows = [
        row
        for row in json.loads(path.read_text())["trials"]
        if (row["strategy"], row["seconds"]) == (STRATEGY, seconds)
    ]
    if not rows:
        raise ValueError(f"No sequential Native trials of {seconds} seconds in {path}")
    return rows


def batch_analysis(rows, scheduled, sequential=()):
    """Summarize a batch from its published records.

    Sequential Native trials only add a secondary summary of both groups. They
    ran under other conditions and are not controls for the batch.
    """
    analysis = {
        "overlap": {kind: overlap(rows, kind, scheduled) for kind in WINDOWS},
        "summary": group_summary(rows, scheduled),
    }
    if sequential:
        analysis["with_sequential"] = group_summary(
            [*sequential, *rows], len(sequential) + scheduled
        )
    return analysis


def public_drift(trial):
    """Return the versions that kept a trial from launching, if they did."""
    drift = read_json(trial / "drift.json")
    if drift is None:
        return None
    return {
        key: public_configuration(drift[key])
        if isinstance(drift.get(key), dict)
        else None
        for key in ("expected", "observed")
    }


def export(directory, output, with_sequential=False):
    """Publish the allowlisted record of every attempt and how they overlapped.

    A secondary summary can add the sequential Native trials of #82 that had the
    same duration.
    """
    if output.exists():
        raise ValueError("Choose a new output file. Exports are never overwritten")
    directory = directory.resolve()
    plan = batch_plan(directory)
    schedule = plan["assignments"]
    sequential = (
        sequential_native(RESULTS, schedule[0]["seconds"]) if with_sequential else ()
    )
    rows = []
    measured = []
    for trial, assigned in zip(trial_directories(directory, plan), schedule):
        if trial.exists():
            row = record(trial, assigned["trial"], assigned)
            row["environment_drift"] = public_drift(trial)
            rows.append(row)
            measured.append(windows(trial, row))
    launches = [pairs["attempt"][0] for pairs in measured]
    origin = min((start for start in launches if start is not None), default=None)
    for row, pairs in zip(rows, measured):
        row["windows"] = public_windows(pairs, origin)
    public = {
        "design": DESIGN,
        "assignments": schedule,
        "configuration": native_only(public_configuration(plan["configuration"])),
        "trials": rows,
        "analysis": batch_analysis(rows, len(schedule), sequential),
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
    real.add_argument(
        "--match-sequential",
        action="store_true",
        help="Refuse to start unless all settings but the revision are those of #82",
    )
    closing = commands.add_parser(
        "close", help="Clean up and close trials that a killed runner left open"
    )
    closing.add_argument("directory", type=Path)
    closing.add_argument("note", help="What you found. It stays private.")
    publish = commands.add_parser("export", help="Export every attempt")
    publish.add_argument("directory", type=Path)
    publish.add_argument("output", type=Path)
    publish.add_argument(
        "--with-sequential",
        action="store_true",
        help="Also summarize the batch together with the Native trials of the same "
        "duration in #82",
    )
    args = parser.parse_args(argv)
    if args.command == "run":
        run(
            args.directory,
            args.trials,
            args.seconds,
            match_sequential=args.match_sequential,
        )
        for failure in sorted(args.directory.glob("*/failure.txt")):
            print(f"{failure.parent.name} failed: {failure.read_text().strip()}")
    elif args.command == "close":
        for name in close(args.directory, args.note):
            print(f"Closed {name}")
    else:
        public = export(args.directory, args.output, args.with_sequential)
        counts = public["analysis"]["summary"]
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
