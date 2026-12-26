"""Score retained trials again and compare them with their published outcomes.

The published records are only read. The output holds trial numbers, fixed
outcome words and aggregate counts, never transcripts, answers or paths.
"""

import argparse
import json
from pathlib import Path

from .comparison import paired_analysis
from .evidence import summarize_trial
from .pilot import STRATEGIES
from .report import normalize
from .stage import trial_directory
from .storage import read_json
from .transcript import transcripts

# Without these the order of actions cannot be judged at all.
REQUIRED = ("events.jsonl", "evidence.json", "check.json", "observation.json")
COMPARISONS = (
    "correct",
    "tokens_per_correct",
    "paired_differences",
    "paired_median",
)


def _strategy(row):
    return row.get("strategy") or row["assigned_strategy"]


def _missing(trial):
    return [name for name in REQUIRED if not (trial / name).is_file()]


def _score(trial, row):
    literal = (read_json(trial / "check.json") or {}).get("literal") is True
    summary = summarize_trial(trial, literal=literal)
    scored = normalize(
        {**summary, "assignment": {"strategy": _strategy(row)}}, int(row["trial"]), {}
    )
    return {
        "status": scored["status"],
        "verified_action_order": summary["outcome"]["verified_action_order"],
        "submission_timing": summary["outcome"]["submission_timing"],
    }


def _changed_comparisons(rows, statuses):
    """Compare the published analysis with one that uses the new statuses."""
    if (
        not set(STRATEGIES) <= {_strategy(row) for row in rows}
        or "block" not in rows[0]
    ):
        return None
    durations = tuple(dict.fromkeys(row["seconds"] for row in rows))
    before = paired_analysis(rows, durations)
    after = paired_analysis(
        [{**row, "status": statuses[row["trial"]]} for row in rows], durations
    )
    changes = {}
    for seconds, strategies in before.items():
        for strategy, old in strategies.items():
            new = after[seconds][strategy]
            changed = {
                key: {"before": old[key], "after": new[key]}
                for key in COMPARISONS
                if old[key] != new[key]
            }
            if changed:
                changes.setdefault(seconds, {})[strategy] = changed
    return changes


def recheck(published, directory):
    """Return sanitized outcomes before and after for one published cohort."""
    rows = published["trials"]
    missing = []
    scores = {}
    for row in rows:
        trial = trial_directory(directory, int(row["trial"]), _strategy(row))
        absent = _missing(trial)
        if not absent:
            score = _score(trial, row)
            if score["submission_timing"] != "ambiguous" or transcripts(trial):
                scores[row["trial"]] = score
                continue
            absent = ["transcript"]
        missing.append({"trial": row["trial"], "missing": absent})
    # A trial that cannot be rechecked keeps its published status.
    statuses = {row["trial"]: scores.get(row["trial"], row)["status"] for row in rows}
    return {
        "rechecked": len(scores),
        "changed_trials": [
            row["trial"] for row in rows if statuses[row["trial"]] != row["status"]
        ],
        # A status can also differ because its cohort was reviewed by hand.
        "unsupported_timing": [
            row["trial"]
            for row in rows
            if row["status"] == "correct"
            and row["trial"] in scores
            and scores[row["trial"]]["submission_timing"] != "consistent"
        ],
        "missing_evidence": missing,
        # None for a cohort that published no paired comparison.
        "changed_comparisons": _changed_comparisons(rows, statuses),
        "trials": [
            {
                "trial": row["trial"],
                "strategy": _strategy(row),
                "before": {
                    "status": row["status"],
                    "verified_action_order": row.get("verified_action_order"),
                },
                "after": scores.get(row["trial"]),
            }
            for row in rows
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--cohort",
        nargs=3,
        action="append",
        required=True,
        metavar=("NAME", "MEASUREMENTS", "DIRECTORY"),
        help="A name, its published measurements and its private run directory.",
    )
    args = parser.parse_args(argv)
    public = {
        name: recheck(json.loads(Path(source).read_text()), Path(directory))
        for name, source, directory in args.cohort
    }
    args.output.write_text(json.dumps(public, indent=2) + "\n")


if __name__ == "__main__":
    main()
