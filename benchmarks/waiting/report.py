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
from matplotlib.ticker import FuncFormatter, MaxNLocator, StrMethodFormatter

if __package__:
    from .pilot import DURATIONS, STRATEGIES
else:
    from pilot import DURATIONS, STRATEGIES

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
MODEL_PATTERN = r"gpt-[a-z0-9.-]{1,40}"
EFFORT_PATTERN = r"none|minimal|low|medium|high|xhigh|persistent"
PRICING_FIELDS = ("uncached_input", "cached_input", "cache_write_input", "output")
COLORS = dict(zip(STRATEGIES, ("#0072B2", "#009E73", "#D55E00")))
MARKERS = {"correct": "o", "failed": "X", "unresolved": "^"}
STRATEGY_LABELS = {
    "native": "Native",
    "native-sleep": "Native sleep",
    "walkaway": "Walkaway",
}
COMPARISON_COLORS = {
    "native": "#66758a",
    "native-sleep": "#7656a4",
    "walkaway": "#087e8b",
}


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
            MODEL_PATTERN,
        ),
        "reasoning_effort": safe_setting(
            assignment.get("reasoning_effort", record.get("reasoning_effort")),
            EFFORT_PATTERN,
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


def outcome_label(trial):
    if trial["status"] == "correct":
        return "Completed"
    if trial["status"] == "unresolved":
        return "Unresolved"
    if trial["outcome"]["incorrect_result"]:
        return "Incorrect answer"
    if trial["outcome"]["missed_outcome"]:
        return "No answer"
    return "Failed"


def duration_label(seconds):
    return f"{seconds / 60:g} min"


def comparison_duration_plot(trials, output, field, title, subtitle, axis_label):
    fig, axes = plt.subplots(3, 1, figsize=(11, 7.4), sharex=True)
    fig.subplots_adjust(left=0.18, right=0.96, top=0.82, bottom=0.14, hspace=0.72)
    fig.text(0.055, 0.94, title, fontsize=19, fontweight="bold")
    fig.text(0.055, 0.89, subtitle, fontsize=11, color="#475569")
    values = [t[field[0]][field[1]] for t in trials]
    maximum = max((v for v in values if v is not None), default=1) or 1
    is_tokens = field == ("usage", "total_tokens")
    for ax, seconds in zip(axes, DURATIONS):
        ax.set_title(
            duration_label(seconds), loc="left", fontsize=13, fontweight="bold"
        )
        ax.set_yticks(range(3), [STRATEGY_LABELS[s] for s in STRATEGIES])
        ax.set_ylim(2.6, -0.6)
        ax.set_xlim(0, maximum * 1.65)
        ax.grid(axis="x", alpha=0.16)
        ax.set_axisbelow(True)
        ax.tick_params(axis="both", length=0, labelsize=10)
        for spine in ax.spines.values():
            spine.set_visible(False)
        for index, strategy in enumerate(STRATEGIES):
            trial = next(
                t
                for t in trials
                if t["target_seconds"] == seconds and t["assigned_strategy"] == strategy
            )
            value = trial[field[0]][field[1]]
            outcome = outcome_label(trial)
            if value is None:
                missing = "No detection recorded" if not is_tokens else "Not measured"
                label = f"{missing}  ·  {outcome}"
                x = maximum * 0.018
            else:
                ax.barh(index, value, height=0.48, color=COMPARISON_COLORS[strategy])
                formatted = f"{value:,.0f}" if is_tokens else f"{value:.2f} s"
                if is_tokens and trial["usage"]["usage_missing"] is not False:
                    formatted += "*"
                label = f"{formatted}  ·  {outcome}"
                x = value + maximum * 0.018
            ax.text(x, index, label, va="center", fontsize=10, color="#18212e")
    if is_tokens:
        axes[-1].xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    axes[-1].set_xlabel(axis_label, fontsize=11, labelpad=10)
    fig.text(
        0.055,
        0.035,
        "Each row is one attempted trial. No answer indicates a missed outcome."
        if is_tokens
        else "A row without a bar has no measured detection latency.",
        fontsize=10,
        color="#475569",
    )
    if is_tokens and any(t["usage"]["usage_missing"] is not False for t in trials):
        fig.text(0.055, 0.012, "* Token usage incomplete or unverified.", fontsize=9)
    fig.savefig(output, metadata={"Date": None})
    plt.close(fig)


def comparison_tradeoff_plot(trials, output):
    fig, ax = plt.subplots(figsize=(11, 6.6))
    fig.subplots_adjust(left=0.12, right=0.95, top=0.77, bottom=0.20)
    fig.text(
        0.055,
        0.94,
        "Token consumption and detection latency",
        fontsize=19,
        fontweight="bold",
    )
    fig.text(
        0.055,
        0.89,
        "Lower and farther left is better, provided the task was completed.",
        fontsize=11,
        color="#475569",
    )
    missing = []
    for trial in trials:
        strategy = trial["assigned_strategy"]
        duration = duration_label(trial["target_seconds"])
        name = f"{STRATEGY_LABELS[strategy]} · {duration}"
        x = trial["timing"]["detection_seconds"]
        y = trial["usage"]["total_tokens"]
        status = trial["status"]
        if x is None or y is None:
            missing.append(f"{name} ({outcome_label(trial)})")
            continue
        ax.scatter(
            x,
            y,
            color=COMPARISON_COLORS[strategy],
            marker=MARKERS[status],
            s=105,
            zorder=3,
        )
        if trial["usage"]["usage_missing"] is not False:
            name += "*"
        if status != "correct":
            name += f"\n{outcome_label(trial)}"
        below = status != "correct"
        align_left = strategy != "native-sleep"
        ax.annotate(
            name,
            (x, y),
            xytext=(8 if align_left else -8, -10 if below else 9),
            ha="left" if align_left else "right",
            va="top" if below else "bottom",
            textcoords="offset points",
            fontsize=10,
            color="#18212e",
        )
    ax.set(xlabel="Detection latency (seconds)", ylabel="Total tokens")
    ax.margins(x=0.16, y=0.17)
    ax.set_xlim(left=0)
    ax.set_ylim(bottom=0)
    ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.grid(alpha=0.2)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    handles = [
        Line2D([], [], color="#475569", marker=marker, linestyle="none", label=label)
        for marker, label in (("o", "Completed"), ("X", "Failed"), ("^", "Unresolved"))
        if any(MARKERS[t["status"]] == marker for t in trials)
    ]
    ax.legend(handles=handles, loc="upper right", frameon=False)
    if missing:
        missing_lines = [
            "  |  ".join(missing[index : index + 2])
            for index in range(0, len(missing), 2)
        ]
        footer_height = 0.067 + 0.019 * len(missing_lines)
        fig.subplots_adjust(bottom=footer_height + 0.09)
        fig.text(
            0.055,
            footer_height,
            "Trials without both measurements",
            fontsize=10,
            fontweight="bold",
            color="#475569",
        )
        fig.text(
            0.055,
            footer_height - 0.03,
            "\n".join(missing_lines),
            fontsize=9,
            color="#475569",
            va="top",
        )
    fig.savefig(output, metadata={"Date": None})
    plt.close(fig)


def repeated_comparison_figures(trials, output, durations=DURATIONS):
    """Show each scheduled attempt on its own row or in its duration panel."""
    count = len(durations)
    height = 2.5 + 3 * count
    # Margins are fractions of the height, set for the three-duration figure.
    margin = 11.5 / height
    plt.rcParams.update({"svg.hashsalt": "walkaway-waiting", "svg.fonttype": "none"})
    for filename, section, metric, title, xlabel in (
        (
            "tokens-vs-duration.svg",
            "usage",
            "total_tokens",
            "Token consumption by duration",
            "Total tokens",
        ),
        (
            "detection-vs-duration.svg",
            "timing",
            "detection_seconds",
            "Detection latency by duration",
            "Seconds after publication",
        ),
    ):
        fig, axes = plt.subplots(
            count, 1, figsize=(10, height), sharex=True, squeeze=False
        )
        fig.subplots_adjust(
            left=0.20,
            right=0.96,
            top=1 - 0.13 * margin,
            bottom=0.085 * margin,
            hspace=0.65,
        )
        fig.suptitle(title, fontsize=19, fontweight="bold", y=1 - 0.03 * margin)
        fig.text(
            0.5,
            1 - 0.07 * margin,
            "Each row is one attempt, grouped by randomized block",
            ha="center",
            fontsize=11,
        )
        maximum = max((t[section][metric] or 0 for t in trials), default=1) or 1
        for ax, duration in zip(axes[:, 0], durations):
            rows = sorted(
                (t for t in trials if t["target_seconds"] == duration),
                key=lambda t: (t["block"], STRATEGIES.index(t["assigned_strategy"])),
            )
            ax.set(
                title=duration_label(duration), xlim=(0, maximum * 1.32), xlabel=xlabel
            )
            ax.set_yticks(
                range(len(rows)),
                [
                    f"{t['trial']}  {STRATEGY_LABELS[t['assigned_strategy']]}"
                    for t in rows
                ],
            )
            ax.set_ylim(8.5, -0.5)
            ax.grid(axis="x", alpha=0.18)
            ax.set_axisbelow(True)
            for spine in ax.spines.values():
                spine.set_visible(False)
            ax.tick_params(axis="both", length=0, labelsize=9)
            for index, t in enumerate(rows):
                if index in (3, 6):
                    ax.axhline(index - 0.5, color="#d1d5db", linewidth=0.8)
                value = t[section][metric]
                if value is None:
                    ax.text(
                        maximum * 0.02,
                        index,
                        outcome_label(t) + " · unavailable",
                        va="center",
                        fontsize=8,
                    )
                    continue
                color = COLORS[t["assigned_strategy"]]
                status = t["status"]
                ax.barh(
                    index,
                    value,
                    height=0.56,
                    color=color,
                    alpha=1 if status == "correct" else 0.48,
                )
                ax.scatter(
                    value, index, color=color, marker=MARKERS[status], s=35, zorder=3
                )
                label = f"{value:,.0f}" if section == "usage" else f"{value:.2f}"
                if section == "usage" and t["usage"]["usage_missing"] is not False:
                    label += "*"
                ax.text(value + maximum * 0.025, index, label, va="center", fontsize=8)
            ax.tick_params(axis="x", labelbottom=True)
            ax.xaxis.set_major_locator(MaxNLocator(nbins=5))
            if section == "usage":
                ax.xaxis.set_major_formatter(
                    FuncFormatter(
                        lambda value, _pos: f"{value / 1e6:g}M" if value else "0"
                    )
                )
        handles = [
            Line2D(
                [], [], color="#475569", marker=marker, linestyle="none", label=status
            )
            for status, marker in MARKERS.items()
        ]
        fig.legend(
            handles=handles,
            loc="lower center",
            ncols=3,
            frameon=False,
            # The published three-duration figure keeps its original layout.
            bbox_to_anchor=(0.5, 0.045 if count == len(DURATIONS) else 0),
        )
        fig.savefig(output / filename, metadata={"Date": None})
        plt.close(fig)

    fig, axes = plt.subplots(
        1, count, figsize=(5 + 2.5 * count, 5.2), sharey=True, squeeze=False
    )
    fig.subplots_adjust(left=0.10, right=0.98, top=0.78, bottom=0.24, wspace=0.17)
    fig.suptitle(
        "Token consumption and detection latency",
        fontsize=19,
        fontweight="bold",
        y=0.96,
    )
    fig.text(
        0.5,
        0.88,
        "Each point is a measured attempt. Token axis is logarithmic; horizontal scales vary.",
        ha="center",
        fontsize=11,
    )
    for ax, duration in zip(axes[0], durations):
        missing = []
        ax.set(title=duration_label(duration), xlabel="Detection (s)", yscale="log")
        ax.grid(alpha=0.2)
        for t in (t for t in trials if t["target_seconds"] == duration):
            x, y = t["timing"]["detection_seconds"], t["usage"]["total_tokens"]
            if x is None or y is None:
                missing.append(
                    f"{t['trial']} {STRATEGY_LABELS[t['assigned_strategy']]}"
                )
                continue
            ax.scatter(
                x,
                y,
                color=COLORS[t["assigned_strategy"]],
                marker=MARKERS[t["status"]],
                s=55,
                edgecolors="white",
            )
            if t["status"] == "correct" and any(
                job["state"] == "failed" for job in t.get("delegated_jobs", [])
            ):
                ax.annotate(
                    f"{t['trial']}: recovered",
                    (x, y),
                    xytext=(9, -10),
                    textcoords="offset points",
                    fontsize=8,
                )
        if missing:
            ax.text(
                0.02,
                0.02,
                "Missing: " + ", ".join(missing),
                transform=ax.transAxes,
                fontsize=8,
                color="#475569",
            )
        ax.set_xlim(left=0)
    axes[0, 0].set_ylabel("Total tokens")
    handles = [
        Line2D(
            [],
            [],
            color=COLORS[s],
            marker="o",
            linestyle="none",
            label=STRATEGY_LABELS[s],
        )
        for s in STRATEGIES
    ] + [
        Line2D([], [], color="#475569", marker=marker, linestyle="none", label=status)
        for status, marker in MARKERS.items()
    ]
    fig.legend(
        handles=handles,
        loc="lower center",
        ncols=3,
        frameon=False,
        bbox_to_anchor=(0.5, 0.01),
    )
    fig.savefig(output / "tokens-vs-detection.svg", metadata={"Date": None})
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
    comparison = {(t["target_seconds"], t["assigned_strategy"]) for t in trials}
    expected = {(seconds, strategy) for seconds in DURATIONS for strategy in STRATEGIES}
    if len(trials) == len(expected) and comparison == expected:
        comparison_duration_plot(
            trials,
            args.output / "tokens-vs-duration.svg",
            ("usage", "total_tokens"),
            "How many tokens did each strategy use?",
            "Total model tokens, including handoff, waiting and follow-up.",
            "Total tokens",
        )
        comparison_duration_plot(
            trials,
            args.output / "detection-vs-duration.svg",
            ("timing", "detection_seconds"),
            "How quickly did each strategy detect completion?",
            "Seconds from result publication to the first outcome-driven action.",
            "Detection latency (seconds)",
        )
        comparison_tradeoff_plot(trials, args.output / "tokens-vs-detection.svg")
        return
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
