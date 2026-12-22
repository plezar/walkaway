"""Run a seeded, staged waiting comparison with fresh isolated Conversations."""

import argparse
import json
import random
from pathlib import Path

if __package__:
    from .score import exhausted
else:
    from score import exhausted

STRATEGIES = ("native", "native-sleep", "walkaway")
DURATIONS = (120, 900, 3600)


def assignments(seed):
    rng = random.Random(seed)
    for seconds in DURATIONS:
        order = list(STRATEGIES)
        rng.shuffle(order)
        yield from ((seconds, strategy) for strategy in order)


def run(directory, seed, launch, *, reviewed=False, final_reviewed=False):
    """Serialize trials, preserving assignment even on an interrupted run."""
    plan = {"seed": seed, "assignments": list(map(list, assignments(seed)))}
    if directory.stat().st_mode & 0o077:
        raise ValueError("Pilot directory must be private")
    manifest = directory / "plan.json"

    def complete(trial):
        observation = trial / "observation.json"
        return (trial / "check.json").is_file() and (
            not observation.exists() or exhausted(json.loads(observation.read_text()))
        )

    if final_reviewed and not reviewed:
        raise ValueError("Complete and review each preceding stage before continuing")
    reviewed_count = 6 if final_reviewed else 3 if reviewed else 0
    if reviewed_count and not all(
        complete(directory / f"{index:02d}-{strategy}")
        for index, (_, strategy) in enumerate(plan["assignments"][:reviewed_count], 1)
    ):
        raise ValueError("Complete and review each preceding stage before continuing")
    if manifest.exists():
        if json.loads(manifest.read_text()) != plan:
            raise ValueError("Existing pilot plan differs")
    else:
        manifest.write_text(json.dumps(plan, indent=2) + "\n")
    for index, (seconds, strategy) in enumerate(plan["assignments"], 1):
        if index > reviewed_count + 3:
            break
        trial = directory / f"{index:02d}-{strategy}"
        if complete(trial):
            continue
        trial.mkdir(mode=0o700)  # Refuse to overwrite incomplete attempts.
        launch(trial, seconds, strategy)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument(
        "--reviewed",
        action="store_true",
        help="User reviewed shortest trials and authorized the 15-minute stage",
    )
    parser.add_argument(
        "--final-reviewed",
        action="store_true",
        help="User reviewed the 15-minute stage and authorized the 60-minute stage",
    )
    args = parser.parse_args()
    from environment import launch

    run(
        args.directory.resolve(),
        args.seed,
        launch,
        reviewed=args.reviewed,
        final_reviewed=args.final_reviewed,
    )
