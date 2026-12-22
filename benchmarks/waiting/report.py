"""Regenerate descriptive reports from sanitized waiting trial records offline."""

import argparse
import json
import math
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

if __package__:
    from .pilot import STRATEGIES
else:
    from pilot import STRATEGIES

OUTCOMES = (
    "correct_continuation",
    "incorrect_result",
    "premature_action",
    "duplicate_actions",
    "missed_outcome",
    "abandoned",
    "human_intervention",
    "unresolved_evidence",
    "pending",
)
USAGE_FIELDS = (
    "total_tokens",
    "cached_input_tokens",
    "uncached_input_tokens",
    "cache_write_input_tokens",
    "output_tokens",
    "model_requests",
    "observed_usage_increments",
    "context_growth_tokens",
    "estimated_api_equivalent_usd",
)
TIMING_FIELDS = ("workload_seconds", "detection_seconds", "execution_seconds")
PRICING_FIELDS = ("uncached_input", "cached_input", "cache_write_input", "output")
COLORS = dict(zip(STRATEGIES, ("#0072B2", "#009E73", "#D55E00")))
MARKERS = {"correct": "o", "failed": "X", "unresolved": "^"}


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def flag(value):
    return value if isinstance(value, bool) else None


def numeric_fields(source, fields):
    return {key: number(source.get(key)) for key in fields}


def safe_setting(value, pattern):
    return value if isinstance(value, str) and re.fullmatch(pattern, value) else None


def normalize(record, index, environment):
    assignment = record.get("assignment", record.get("environment_metadata", {}))
    assignment = {**environment, **assignment}
    strategy = assignment.get("strategy", record.get("assigned_strategy"))
    if strategy not in STRATEGIES:
        raise ValueError(f"Trial {index}: unknown assigned strategy")
    usage = record.get("usage", {})
    outcome = record.get("outcome")
    if outcome is None:
        # Initially published demonstrations contain manually verified outcome flags.
        check = record.get("answer_check", {})
        outcome = {
            "correct_continuation": record.get("autonomous_continuation"),
            "incorrect_result": check.get("incorrect"),
            "premature_action": check.get("premature"),
            "duplicate_actions": check.get("repeated"),
            "abandoned": record.get("abandoned"),
            "human_intervention": record.get(
                "human_intervention", record.get("human_intervention_required")
            ),
            "unresolved_evidence": record.get("unresolved"),
        }
    flags = {key: flag(outcome.get(key)) for key in OUTCOMES}
    if flags["unresolved_evidence"] or flags["pending"]:
        status = "unresolved"
    elif flags["correct_continuation"] is True:
        status = "correct"
    elif flags["correct_continuation"] is False:
        status = "failed"
    else:
        status = "unresolved"
    return {
        "trial": f"{index:02d}",
        "assigned_strategy": strategy,
        "target_seconds": number(
            assignment.get(
                "seconds",
                record.get("target_seconds", record.get("planned_workload_seconds")),
            )
        ),
        "subscription": flag(
            assignment.get(
                "subscription",
                record.get(
                    "subscription",
                    assignment.get("authentication") == "chatgpt"
                    if "authentication" in assignment
                    else None,
                ),
            )
        ),
        "model": safe_setting(
            assignment.get("model", record.get("resolved_model")),
            r"gpt-[a-z0-9.-]{1,40}",
        ),
        "reasoning_effort": safe_setting(
            assignment.get("reasoning_effort", record.get("reasoning_effort")),
            r"none|minimal|low|medium|high|xhigh",
        ),
        "codex_version": safe_setting(
            assignment.get("codex_version") or assignment.get("cli_version"),
            r"\d+\.\d+\.\d+",
        ),
        "app_server_version": safe_setting(
            assignment.get("app_server_version"), r"\d+\.\d+\.\d+"
        ),
        "walkaway_version": safe_setting(
            assignment.get("walkaway_version"), r"walkaway \d+\.\d+\.\d+"
        ),
        "sandbox": safe_setting(
            assignment.get("sandbox", record.get("sandbox")),
            r"dangerFullAccess|workspaceWrite|workspace-write|danger-full-access",
        ),
        "usage": {
            **numeric_fields(usage, USAGE_FIELDS),
            "usage_missing": flag(usage.get("usage_missing")),
            "pricing_usd_per_million_tokens": numeric_fields(
                usage.get("pricing_usd_per_million_tokens", {}), PRICING_FIELDS
            ),
        },
        "timing": numeric_fields(record.get("timing", {}), TIMING_FIELDS),
        "observed_choices": numeric_fields(
            record.get("observed_choices", {}),
            (
                "sleep",
                "walkaway_run",
                "walkaway_status",
                "command_execution",
                "wake_up",
            ),
        ),
        "turns_completed": number(record.get("turns_completed")),
        "outcome": flags,
        "status": status,
    }


def outcome_matrix(trials):
    matrix = {}
    for strategy in STRATEGIES:
        assigned = [trial for trial in trials if trial["assigned_strategy"] == strategy]
        matrix[strategy] = {
            "attempts": len(assigned),
            "correct": sum(trial["status"] == "correct" for trial in assigned),
            "failed": sum(trial["status"] == "failed" for trial in assigned),
            "unresolved": sum(trial["status"] == "unresolved" for trial in assigned),
            **{
                key: sum(trial["outcome"][key] is True for trial in assigned)
                for key in OUTCOMES
            },
            "unknown_flags": {
                key: sum(trial["outcome"][key] is None for trial in assigned)
                for key in OUTCOMES
            },
        }
    return matrix


def plot(trials, output, x_field, y_field, x_label, y_label):
    missing = []
    noncorrect = []
    shows_tokens = ("usage", "total_tokens") in (x_field, y_field)
    fig, ax = plt.subplots(figsize=(10, max(5, 2 + len(trials) * 0.19)))
    for trial in trials:
        x = trial[x_field[0]][x_field[1]]
        y = trial[y_field[0]][y_field[1]]
        strategy = trial["assigned_strategy"]
        status = trial["status"]
        label = f"{trial['trial']} {strategy} ({status})"
        incomplete_usage = shows_tokens and trial["usage"]["usage_missing"] is not False
        if x is None or y is None:
            missing.append(label)
            continue
        if status != "correct":
            noncorrect.append(label)
        ax.scatter(
            x,
            y,
            color=COLORS[strategy],
            marker=MARKERS[status],
            s=65,
            zorder=2 if status == "correct" else 3,
        )
        point_label = trial["trial"] + ("*" if incomplete_usage else "")
        native = strategy == "native"
        ax.annotate(
            point_label,
            (x, y),
            xytext=(-5 if native else 5, 5),
            textcoords="offset points",
            ha="right" if native else "left",
        )

    ax.set(xlabel=x_label, ylabel=y_label)
    ax.grid(alpha=0.25)
    handles = [
        Line2D([], [], marker="o", linestyle="none", color=color, label=strategy)
        for strategy, color in COLORS.items()
    ] + [
        Line2D([], [], marker=marker, linestyle="none", color="#444444", label=status)
        for status, marker in MARKERS.items()
    ]
    ax.legend(handles=handles, loc="best", ncols=2)
    # Keep a dedicated list of all trials that cannot be located on these axes.
    if missing or noncorrect:
        fig.subplots_adjust(bottom=0.18, right=0.63)
        sections = []
        if missing:
            sections.append("\n".join(["Missing coordinates", *missing]))
        if noncorrect:
            sections.append("\n".join(["Plotted failures / unresolved", *noncorrect]))
        fig.text(0.67, 0.86, "\n\n".join(sections), va="top", fontsize=9)
    else:
        fig.tight_layout()
    if shows_tokens:
        fig.text(0.02, 0.015, "* Token usage incomplete or unverified", fontsize=9)
        if not (missing or noncorrect):
            fig.subplots_adjust(bottom=0.17)
    fig.savefig(output, metadata={"Date": None})
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "records", type=Path, help="One cohort of sanitized trial summaries"
    )
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    source = json.loads(args.records.read_text())
    if isinstance(source, list):
        source = {"trials": source}
    records = source.get("trials", source.get("records"))
    if not isinstance(records, list):
        parser.error("Expected an ordered trials or records array")
    environment = {
        "codex_version": source.get("codex_version"),
        **source.get("environment", {}),
    }
    trials = [normalize(record, i, environment) for i, record in enumerate(records, 1)]
    report = {
        "seed": number(source.get("seed")),
        "cost_basis": "Estimated API-equivalent USD using recorded rates; subscription quota or charges are unavailable.",
        "trials": trials,
        "outcome_matrix": outcome_matrix(trials),
    }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "measurements.json").write_text(json.dumps(report, indent=2) + "\n")
    plt.rcParams.update({"svg.hashsalt": "walkaway-waiting", "svg.fonttype": "none"})
    for filename, x_field, y_field, x_label, y_label in (
        (
            "tokens-vs-duration.svg",
            ("timing", "workload_seconds"),
            ("usage", "total_tokens"),
            "Workload duration (s)",
            "Total tokens",
        ),
        (
            "detection-vs-duration.svg",
            ("timing", "workload_seconds"),
            ("timing", "detection_seconds"),
            "Workload duration (s)",
            "Detection latency (s)",
        ),
        (
            "tokens-vs-detection.svg",
            ("timing", "detection_seconds"),
            ("usage", "total_tokens"),
            "Detection latency (s)",
            "Total tokens",
        ),
    ):
        plot(trials, args.output / filename, x_field, y_field, x_label, y_label)


if __name__ == "__main__":
    main()
