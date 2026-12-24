"""Run and export five short Walkaway trials that check delegation compliance.

Every trial must leave the wait to Walkaway and continue correctly on Wake-up
before any disruption is run again (#75). They count towards no comparison.
"""

import argparse
import json
from pathlib import Path

from .comparison import public_configuration, record
from .environment import launch
from .stage import attempt_each, configuration, freeze_attempts, trial_directory
from .storage import read_json, write_json

TRIALS = 5
SECONDS = 120
STRATEGY = "walkaway"


def run(directory, launch=launch, observe=configuration):
    """Attempt every trial once, side by side in isolated directories."""
    directory = directory.resolve()
    settings = observe()
    freeze_attempts(directory, {"trials": TRIALS, "configuration": settings})

    def attempt(trial):
        try:
            launch(trial, SECONDS, STRATEGY, literal=True, frozen=settings)
        finally:
            write_json(trial / "finished.json", {})

    trials = [trial_directory(directory, i, STRATEGY) for i in range(1, TRIALS + 1)]
    attempt_each(directory, trials, attempt)


def passes(row):
    """Whether a trial delegated its wait and then continued correctly."""
    delegation = row["delegation"]
    return (
        row["status"] == "correct"
        and delegation["compliant"] is True
        and delegation["turn_ended_before_wake_up"] is True
        and delegation["turn_ended_before_release"] is True
    )


def export(directory, output):
    """Publish the allowlisted record of every attempt."""
    plan = read_json(directory / "plan.json")
    if plan is None:
        raise ValueError("The directory holds no plan")
    rows = []
    for index in range(1, plan["trials"] + 1):
        trial = trial_directory(directory, index, STRATEGY)
        if trial.exists():
            assigned = {"seconds": SECONDS, "block": index, "strategy": STRATEGY}
            row = record(trial, index, assigned)
            rows.append({**row, "passed": passes(row)})
    settings = public_configuration(plan["configuration"])
    settings["prompts"] = {STRATEGY: settings["prompts"][STRATEGY]}
    passed = sum(row["passed"] for row in rows)
    public = {
        "configuration": settings,
        "scheduled": plan["trials"],
        "attempted": len(rows),
        "passed": passed,
        "all_passed": passed == plan["trials"],
        "trials": rows,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(public, indent=2) + "\n")
    return public


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    real = commands.add_parser("run", help="Attempt each trial once")
    real.add_argument("directory", type=Path)
    publish = commands.add_parser("export", help="Export a finished run")
    publish.add_argument("directory", type=Path)
    publish.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    if args.command == "run":
        run(args.directory)
    else:
        public = export(args.directory, args.output)
        print(f"{public['passed']} of {public['scheduled']} trials passed")


if __name__ == "__main__":
    main()
