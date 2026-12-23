"""Run and export the blocked, randomized 27-trial comparison."""

import argparse
import json
import random
import statistics
import subprocess
import sys
from pathlib import Path

from walkaway.cli import WAKE_UP_INTERVAL

from .environment import daemon_package
from .measure import summarize
from .native_trial import comparison_prompt
from .pilot import DURATIONS, STRATEGIES
from .report import normalize, repeated_comparison_figures


def assignments(seed):
    rng = random.Random(seed)
    rows = []
    for seconds in DURATIONS:
        for block in range(1, 4):
            order = rng.sample(STRATEGIES, len(STRATEGIES))
            rows.extend(
                {"seconds": seconds, "block": block, "strategy": strategy}
                for strategy in order
            )
    return rows


def run_stage(directory, seed, seconds, launch, configuration):
    if directory.stat().st_mode & 0o077:
        raise ValueError("Use a private directory")
    plan = {
        "seed": seed,
        "assignments": assignments(seed),
        "configuration": configuration,
    }
    manifest = directory / "plan.json"
    if manifest.exists():
        if json.loads(manifest.read_text()) != plan:
            raise ValueError("Frozen plan differs")
    elif seconds == DURATIONS[0]:
        manifest.write_text(json.dumps(plan, indent=2) + "\n")
    else:
        raise ValueError("Previous stage missing")
    for index, row in enumerate(plan["assignments"], 1):
        trial = directory / f"{index:02d}-{row['strategy']}"
        finished = trial / "finished.json"
        if row["seconds"] < seconds:
            if not finished.exists():
                raise ValueError("Previous stage incomplete")
        elif row["seconds"] == seconds:
            if finished.exists():
                continue
            trial.mkdir(mode=0o700)
            try:
                launch(trial, seconds, row["strategy"])
            except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
                # Keep failure evidence in the private directory.
                (trial / "failure.txt").write_text(str(exc))
            finished.write_text(
                json.dumps({"failed": (trial / "failure.txt").exists()})
            )


def metric_medians(rows):
    results = {}
    for section, fields in (
        (
            "usage",
            (
                "total_tokens",
                "cached_input_tokens",
                "uncached_input_tokens",
                "output_tokens",
                "model_requests",
            ),
        ),
        ("timing", ("workload_seconds", "detection_seconds", "execution_seconds")),
    ):
        for field in fields:
            values = [
                row.get(section, {}).get(field)
                for row in rows
                if section != "usage"
                or row.get("usage", {}).get("usage_missing") is False
            ]
            values = [value for value in values if value is not None]
            results[field] = {
                "median": statistics.median(values) if values else None,
                "n": len(values),
            }
    return results


def paired_analysis(records):
    def tokens(row):
        usage = row["usage"]
        return (
            usage.get("total_tokens") if usage.get("usage_missing") is False else None
        )

    def eligible(row):
        return row["status"] == "correct" and tokens(row) is not None

    analysis = {}
    for seconds in DURATIONS:
        stage = [row for row in records if row["seconds"] == seconds]
        groups = {
            strategy: [row for row in stage if row["strategy"] == strategy]
            for strategy in STRATEGIES
        }
        result = analysis[str(seconds)] = {}
        for strategy, rows in groups.items():
            count = sum(row["status"] == "correct" for row in rows)
            totals = [tokens(row) for row in rows]
            differences = []
            if strategy != "walkaway":
                for block in range(1, 4):
                    pair = [
                        row
                        for row in rows + groups["walkaway"]
                        if row["block"] == block
                    ]
                    differences.append(
                        tokens(
                            next(row for row in pair if row["strategy"] == "walkaway")
                        )
                        - tokens(
                            next(row for row in pair if row["strategy"] == strategy)
                        )
                        if len(pair) == 2 and all(map(eligible, pair))
                        else None
                    )
            observed = [value for value in differences if value is not None]
            result[strategy] = {
                "correct": count,
                "launched": sum(row.get("launched") is True for row in rows),
                "inspected": sum(row.get("inspected") is True for row in rows),
                "wrong_answers": sum(
                    row.get("outcome", {}).get("incorrect_result") is True
                    for row in rows
                ),
                "early_stops": sum(
                    row.get("outcome", {}).get("abandoned") is True for row in rows
                ),
                "other_failures": sum(row.get("failure") is True for row in rows),
                "observed_attempts": len(rows),
                "medians": metric_medians(rows),
                "scheduled": 3,
                "unresolved": sum(row["status"] == "unresolved" for row in rows),
                "tokens_per_correct": sum(totals) / count
                if count
                and len(rows) == 3
                and all(value is not None for value in totals)
                else None,
                "paired_differences": differences,
                "paired_median": statistics.median(observed) if observed else None,
                "eligible_pairs": len(observed),
            }
    return analysis


def records(directory):
    plan = json.loads((directory / "plan.json").read_text())
    rows = []
    for index, row in enumerate(plan["assignments"], 1):
        trial = directory / f"{index:02d}-{row['strategy']}"
        if not trial.exists():
            continue
        raw = {"assignment": dict(row)}
        if (trial / "trial.json").exists():
            raw["assignment"].update(json.loads((trial / "trial.json").read_text()))
        if all(
            (trial / filename).exists()
            for filename in (
                "check.json",
                "observation.json",
                "events.jsonl",
                "trial.json",
            )
        ):
            events = [
                json.loads(line)
                for line in (trial / "events.jsonl").read_text().splitlines()
            ]
            raw.update(
                summarize(
                    events,
                    json.loads((trial / "check.json").read_text()),
                    observation=json.loads((trial / "observation.json").read_text()),
                )
            )
        sanitized = normalize(raw, index, {})
        jobs = [
            json.loads(path.read_text())
            for path in (trial / "walkaway-state").glob("*.json")
        ]
        sanitized.update(
            seconds=row["seconds"],
            block=row["block"],
            strategy=row["strategy"],
            launched=(trial / "trial.json").exists(),
            inspected=raw.get("outcome", {}).get("inspected"),
            failure=(trial / "failure.txt").exists(),
            failure_reason=(
                "launch_or_observer_error"
                if (trial / "failure.txt").exists()
                else "incomplete_record"
                if not (trial / "finished.json").exists()
                else "early_stop"
                if raw.get("outcome", {}).get("abandoned") is True
                else None
            ),
            delegated_jobs=[
                {
                    "state": job.get("state")
                    if job.get("state") in ("succeeded", "failed", "running")
                    else None,
                    "exit_code": job.get("exit_code")
                    if type(job.get("exit_code")) is int
                    else None,
                    "wake_up_delivered": (job.get("wake_up") or {}).get("state")
                    == "delivered",
                }
                for job in jobs
            ],
            verified_action_order=raw.get("outcome", {}).get("verified_action_order"),
            interrupted=raw.get("outcome", {}).get("interrupted"),
            answer_attempts=raw.get("outcome", {}).get("answer_attempts"),
            quota_before=quota_reading(trial / "quota-before.json"),
            quota_after=quota_reading(trial / "quota-after.json"),
        )
        rows.append(sanitized)
    return rows


def quota_reading(path):
    if not path.exists():
        return None
    data = json.loads(path.read_text()).get("rateLimits", {})
    return {
        key: {
            field: data[key].get(field)
            for field in ("usedPercent", "windowDurationMins", "resetsAt")
            if type(data[key].get(field)) in (int, float)
        }
        for key in ("primary", "secondary")
        if isinstance(data.get(key), dict)
    }


def configuration(daemon_release=None):
    return {
        "prompts": {strategy: comparison_prompt(strategy) for strategy in STRATEGIES},
        "model": "gpt-6-luna",
        "effort": "low",
        "approval": "never",
        "sandbox": "danger-full-access",
        "subscription": True,
        "revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "codex_version": subprocess.check_output(
            ["codex", "--version"], text=True
        ).strip(),
        "walkaway_version": subprocess.check_output(
            [
                str(Path(sys.executable).with_name("walkaway")),
                "--version",
            ],
            text=True,
        ).strip(),
        "daemon_release": daemon_package(daemon_release).name,
        "observer_seconds": 2,
        "monitor_seconds": WAKE_UP_INTERVAL,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--stage", type=int, choices=DURATIONS)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    if args.stage:
        from .environment import launch

        manifest = args.directory / "plan.json"
        frozen = (
            json.loads(manifest.read_text())["configuration"]
            if manifest.exists()
            else {}
        )
        settings = configuration(frozen.get("daemon_release"))
        run_stage(
            args.directory,
            args.seed,
            args.stage,
            lambda path, seconds, strategy: launch(
                path,
                seconds,
                strategy,
                literal=True,
                daemon_release=settings["daemon_release"],
            ),
            settings,
        )
    if args.export:
        plan = json.loads((args.directory / "plan.json").read_text())
        if plan["seed"] != args.seed:
            parser.error("Export seed differs from frozen plan")
        rows = records(args.directory)
        args.export.parent.mkdir(parents=True, exist_ok=True)
        repeated_comparison_figures(rows, args.export.parent)
        args.export.write_text(
            json.dumps(
                {
                    "seed": plan["seed"],
                    "configuration": plan["configuration"],
                    "assignments": plan["assignments"],
                    "trials": rows,
                    "analysis": paired_analysis(rows),
                },
                indent=2,
            )
            + "\n"
        )


if __name__ == "__main__":
    main()
