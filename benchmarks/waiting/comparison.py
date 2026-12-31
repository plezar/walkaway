"""Run and export the blocked, randomized 27-trial comparison."""

import argparse
import json
import statistics
from pathlib import Path

from .environment import launch, retire
from .evidence import delegated_jobs, summarize_trial
from .hour_figures import hour_figures
from .native_trial import (
    EARLIER_COMPARISON_OBJECTIVE,
    OBJECTIVE,
    comparison_prompt,
)
from .outcomes import (
    JOB_STATES,
    count_outcomes,
    failure_reasons,
    handoffs,
    total_handoffs,
)
from .pilot import DURATIONS, STRATEGIES
from .report import (
    EFFORT_PATTERN,
    MODEL_PATTERN,
    flag,
    normalize,
    number,
    numeric_fields,
    repeated_comparison_figures,
    safe_setting,
)
from .stage import (
    BLOCKS,
    assignments,
    configuration,
    drift_stops,
    reconcile_run,
    run_stage,
    trial_directory,
)
from .storage import read_json

SETTING_PATTERNS = {
    "model": MODEL_PATTERN,
    "effort": EFFORT_PATTERN,
    "approval": r"never|on-request|on-failure|untrusted",
    "sandbox": r"danger-full-access|workspace-write|read-only",
    "revision": r"[0-9a-f]{40}",
    "codex_version": r"codex-cli \d+\.\d+\.\d+",
    "walkaway_version": r"walkaway \d+\.\d+\.\d+",
    "daemon_release": r"\d+\.\d+\.\d+-(aarch64|x86_64)-apple-darwin",
    "daemon_version": r"\d+\.\d+\.\d+",
}


USAGE_METRICS = (
    "total_tokens",
    "cached_input_tokens",
    "uncached_input_tokens",
    "output_tokens",
    "model_requests",
)
DELAY_METRICS = ("detection_seconds", "execution_seconds")
# Medians of every attempt keep the fields of the published cohorts.
ATTEMPT_METRICS = (*USAGE_METRICS, "workload_seconds", *DELAY_METRICS)
MATCHED_METRICS = (*USAGE_METRICS, *DELAY_METRICS, "end_to_end_seconds")


def end_to_end(row):
    """Seconds from publication to the answer, if both delays were measured."""
    timing = row.get("timing", {})
    parts = [timing.get(key) for key in DELAY_METRICS]
    return None if None in parts else sum(parts)


def measurement(row, metric):
    """Return one measure of an attempt, or None if it cannot be relied on."""
    if metric in USAGE_METRICS:
        usage = row.get("usage", {})
        return usage.get(metric) if usage.get("usage_missing") is False else None
    if metric == "end_to_end_seconds":
        return end_to_end(row)
    return row.get("timing", {}).get(metric)


def summary_median(values):
    known = [value for value in values if value is not None]
    return {"median": statistics.median(known) if known else None, "n": len(known)}


def metric_medians(rows, metrics):
    return {
        metric: summary_median([measurement(row, metric) for row in rows])
        for metric in metrics
    }


def matched_differences(baseline, walkaway, metric):
    """Subtract the baseline from Walkaway in each block where both succeeded."""

    def successful(rows, block):
        return next(
            (
                measurement(row, metric)
                for row in rows
                if row["block"] == block and row["status"] == "correct"
            ),
            None,
        )

    pairs = [
        (successful(walkaway, block), successful(baseline, block))
        for block in range(1, BLOCKS + 1)
    ]
    differences = [None if None in pair else pair[0] - pair[1] for pair in pairs]
    return {"differences": differences, **summary_median(differences)}


def group_summary(rows, scheduled):
    """Account for every attempt of one group, without comparing it to another."""
    count = sum(row["status"] == "correct" for row in rows)
    totals = [measurement(row, "total_tokens") for row in rows]
    return {
        **count_outcomes(rows, scheduled),
        "unsuccessful": [
            {
                "trial": row["trial"],
                "status": row["status"],
                "reasons": failure_reasons(row),
            }
            for row in rows
            if row["status"] != "correct"
        ],
        "handoffs": total_handoffs(rows),
        "inspected": sum(row.get("inspected") is True for row in rows),
        "wrong_answers": sum(
            row.get("outcome", {}).get("incorrect_result") is True for row in rows
        ),
        "early_stops": sum(
            row.get("outcome", {}).get("abandoned") is True for row in rows
        ),
        "other_failures": sum(row.get("failure") is True for row in rows),
        "medians": metric_medians(rows, ATTEMPT_METRICS),
        "tokens_per_correct": sum(totals) / count
        if count
        and len(rows) == scheduled
        and all(value is not None for value in totals)
        else None,
        "successful_medians": metric_medians(
            [row for row in rows if row["status"] == "correct"], MATCHED_METRICS
        ),
    }


def paired_analysis(records, durations=DURATIONS):
    analysis = {}
    for seconds in durations:
        stage = [row for row in records if row["seconds"] == seconds]
        groups = {
            strategy: [row for row in stage if row["strategy"] == strategy]
            for strategy in STRATEGIES
        }
        result = analysis[str(seconds)] = {}
        for strategy, rows in groups.items():
            matched = {}
            if strategy != "walkaway":
                matched = {
                    metric: matched_differences(rows, groups["walkaway"], metric)
                    for metric in MATCHED_METRICS
                }
            unpaired = {"differences": [], "median": None, "n": 0}
            paired = matched.get("total_tokens", unpaired)
            summary = group_summary(rows, BLOCKS)
            # Kept last, in the order of the published cohorts.
            successful = summary.pop("successful_medians")
            result[strategy] = {
                **summary,
                # Published cohorts have these three. They repeat `matched`.
                "paired_differences": paired["differences"],
                "paired_median": paired["median"],
                "eligible_pairs": paired["n"],
                "successful_medians": successful,
                **({"matched": matched} if matched else {}),
            }
    return analysis


def public_schedule(plan):
    """Rebuild the schedule from the seed instead of copying the saved rows."""
    durations = tuple(dict.fromkeys(row["seconds"] for row in plan["assignments"]))
    schedule = assignments(plan["seed"], durations)
    saved = [{key: row[key] for key in schedule[0]} for row in plan["assignments"]]
    if saved != schedule or not set(durations) <= set(DURATIONS):
        raise ValueError("The saved schedule does not follow from its seed")
    return schedule


def public_prompt(strategy, saved):
    """Return the saved prompt if some revision of the harness sent it."""
    known = (
        comparison_prompt(strategy, objective)
        for objective in (OBJECTIVE, EARLIER_COMPARISON_OBJECTIVE)
    )
    return next((prompt for prompt in known if prompt == saved), None)


def public_configuration(settings):
    """Keep recognized settings only, with None for an unexpected value."""
    public = {}
    if "prompts" in settings:
        prompts = settings["prompts"]
        public["prompts"] = {
            strategy: public_prompt(strategy, prompts.get(strategy))
            if isinstance(prompts, dict)
            else None
            for strategy in STRATEGIES
        }
    for key, pattern in SETTING_PATTERNS.items():
        if key in settings:
            public[key] = safe_setting(settings[key], pattern)
    if "subscription" in settings:
        public["subscription"] = flag(settings["subscription"])
    for key in ("observer_seconds", "monitor_seconds"):
        if key in settings:
            public[key] = number(settings[key])
    return public


def environment_stops(directory):
    """List the drift that stopped a stage before a Conversation could start."""
    stops = []
    for stop in drift_stops(directory):
        saved = read_json(stop / "drift.json") or {}
        versions = {
            key: value if isinstance(value, dict) else {}
            for key, value in ((k, saved.get(k)) for k in ("expected", "observed"))
        }
        stops.append(
            {
                "trial": safe_setting(saved.get("trial"), r"\d\d"),
                "expected": public_configuration(versions["expected"]),
                "observed": public_configuration(versions["observed"]),
                "reconciled": (stop / "reconciled.json").exists(),
            }
        )
    return stops


def record(trial, index, row):
    """Return the sanitized record of one attempt, given its scheduled row."""
    summary = summarize_trial(trial, literal=True)
    outcome = summary["outcome"]
    settings = read_json(trial / "trial.json") or {}
    # The frozen schedule decides the assignment, whatever the trial saved.
    sanitized = normalize({**summary, "assignment": {**settings, **row}}, index, {})
    sanitized["outcome"].update(
        {
            key: flag(outcome[key])
            for key in ("unmatched_wake_up", "misrouted_wake_up", "never_started")
        }
    )
    sanitized.update(
        seconds=row["seconds"],
        # Only the trials of a randomized cohort belong to a block.
        **({"block": row["block"]} if "block" in row else {}),
        strategy=row["strategy"],
        launched=(trial / "trial.json").exists(),
        event_stream_complete=summary["event_stream_complete"],
        inspected=outcome.get("inspected"),
        failure=(trial / "failure.txt").exists(),
        finished=(trial / "finished.json").exists(),
        reconciled="reconciled" in (read_json(trial / "finished.json") or {}),
        observation_complete=summary["observation_complete"],
        observed_waits=numeric_fields(
            summary["observed_waits"],
            ("sleeps", "requested_sleep_seconds", "slept_seconds", "terminal_polls"),
        ),
        delegation=summary["delegation"] if row["strategy"] == "walkaway" else None,
        delegated_jobs=[public_job(job) for job in delegated_jobs(trial)],
        verified_action_order=outcome.get("verified_action_order"),
        submission_timing=outcome.get("submission_timing"),
        interrupted=outcome.get("interrupted"),
        answer_attempts=outcome.get("answer_attempts"),
        quota_before=quota_reading(trial / "quota-before.json"),
        quota_after=quota_reading(trial / "quota-after.json"),
    )
    if summary["conversation_error"]:
        # Absent from every other record, as in the cohorts published before #83.
        sanitized["conversation_error"] = summary["conversation_error"]
    sanitized["timing"]["end_to_end_seconds"] = end_to_end(sanitized)
    if sanitized["finished"] and not sanitized["launched"]:
        # The prompt is only sent after trial.json is saved.
        sanitized["status"] = "failed"
        sanitized["outcome"].update(
            correct_continuation=False, unresolved_evidence=False
        )
    sanitized.update(
        failure_reasons=failure_reasons(sanitized), handoffs=handoffs(sanitized)
    )
    return sanitized


def records(directory):
    plan = json.loads((directory / "plan.json").read_text())
    rows = []
    for index, row in enumerate(public_schedule(plan), 1):
        trial = trial_directory(directory, index, row["strategy"])
        if trial.exists():
            rows.append(record(trial, index, row))
    return rows


def public_job(job):
    wake = job.get("wake_up")
    return {
        "state": job.get("state") if job.get("state") in JOB_STATES else None,
        "exit_code": number(job.get("exit_code")),
        "wake_up_delivered": isinstance(wake, dict)
        and wake.get("state") == "delivered",
    }


def quota_reading(path):
    return reported_limits(read_json(path))


def reported_limits(reading):
    """Keep the numbers of a rate-limit reply, without any account details."""
    limits = reading.get("rateLimits") if isinstance(reading, dict) else None
    if not isinstance(limits, dict):
        return None
    return {
        key: {
            field: number(limits[key][field])
            for field in ("usedPercent", "windowDurationMins", "resetsAt")
            if number(limits[key].get(field)) is not None
        }
        for key in ("primary", "secondary")
        if isinstance(limits.get(key), dict)
    }


def export(directory, seed, output, original_path=None):
    """Publish the allowlisted records, analysis and figures of one cohort.

    The published records of the original cohort add the figures that compare
    its one-hour waits with this cohort.
    """
    plan = json.loads((directory / "plan.json").read_text())
    if plan["seed"] != seed:
        raise ValueError("Export seed differs from frozen plan")
    schedule = public_schedule(plan)
    durations = tuple(dict.fromkeys(row["seconds"] for row in schedule))
    if original_path and durations != (3600,):
        raise ValueError("Only a one-hour cohort can be compared with the original")
    rows = records(directory)
    output.parent.mkdir(parents=True, exist_ok=True)
    repeated_comparison_figures(rows, output.parent, durations)
    public = {
        "seed": number(plan["seed"]),
        "configuration": public_configuration(plan["configuration"]),
        "assignments": schedule,
        "environment_stops": environment_stops(directory),
        "reconciliation": count_outcomes(rows, len(schedule)),
        "trials": rows,
        "analysis": paired_analysis(rows, durations),
    }
    output.write_text(json.dumps(public, indent=2) + "\n")
    if original_path:
        original_rows = json.loads(original_path.read_text())["trials"]
        hour_figures(rows, original_rows, output.parent)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument(
        "--durations",
        type=int,
        nargs="+",
        choices=DURATIONS,
        default=DURATIONS,
        help="Stages in the cohort. Frozen with the plan by its first stage.",
    )
    parser.add_argument("--stage", type=int, choices=DURATIONS)
    parser.add_argument(
        "--reconcile",
        metavar="NOTE",
        help="Close reviewed drift stops and interrupted trials. The note is private.",
    )
    parser.add_argument("--export", type=Path)
    parser.add_argument(
        "--original",
        type=Path,
        metavar="MEASUREMENTS",
        help="Also export the figures comparing a one-hour cohort with these records.",
    )
    args = parser.parse_args(argv)
    if args.original and not args.export:
        parser.error("--original requires --export")
    if args.reconcile:
        for name in reconcile_run(args.directory, args.reconcile, retire):
            print(f"Reconciled {name}")
    if args.stage:
        run_stage(
            args.directory,
            args.seed,
            args.stage,
            lambda trial, seconds, strategy, frozen: launch(
                trial, seconds, strategy, literal=True, frozen=frozen
            ),
            configuration,
            tuple(sorted(set(args.durations))),
        )
    if args.export:
        export(args.directory, args.seed, args.export, args.original)


if __name__ == "__main__":
    main()
