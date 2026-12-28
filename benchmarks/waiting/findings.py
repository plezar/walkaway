"""Check the figures of the consolidated findings against the published records.

Every table and headline statement below is calculated from sanitized records.
The page must contain each one as calculated. Nothing is written or launched.
"""

import argparse
import json
import sys
from pathlib import Path

from .comparison import measurement, paired_analysis
from .pilot import DURATIONS, STRATEGIES
from .report import STRATEGY_LABELS

PAGE = Path(__file__).with_name("findings.md")
RESULTS = Path(__file__).with_name("results")
# Two halves of one comparison. They share no duration.
CURRENT = ("current-two-and-sixty-minutes", "current-quarter-hour")
HISTORICAL = (
    ("Pilot (#68)", "pilot-nine-trial"),
    ("27 trials (#70)", "comparison-27"),
    ("Pinned hour (#73)", "pinned-hour"),
    ("Parallel Native (#86)", "parallel-native-hour"),
)
BASELINES = ("native", "native-sleep")
TOKENS = ("cached_input_tokens", "uncached_input_tokens", "output_tokens")
UNAVAILABLE = "Unavailable"


def trials(results, cohort):
    return json.loads((results / cohort / "measurements.json").read_text())["trials"]


def group(rows, seconds, strategy):
    return [
        row
        for row in rows
        if row["target_seconds"] == seconds and row["assigned_strategy"] == strategy
    ]


def minutes(seconds):
    return f"{seconds // 60} min"


def number(value, digits=0):
    return UNAVAILABLE if value is None else f"{value:,.{digits}f}"


def exact(value):
    """Keep a half token, which the separate reports round in either direction."""
    return number(value, 1 if value is not None and value % 1 == 0.5 else 0)


def signed(value, digits=0):
    if value is None:
        return UNAVAILABLE
    return f"{value:+,.{digits}f}".replace("-", "−") if value else "0"


def table(header, rows, text_columns):
    """Align the first columns to the left and the numbers to the right."""
    rule = ["---"] * text_columns + ["---:"] * (len(header) - text_columns)
    return "\n".join(
        f"| {' | '.join(map(str, row))} |" for row in (header, rule, *rows)
    )


def listed(rows, value):
    return ", ".join(number(value(row)) for row in rows)


def tokens_per_correct(rows):
    correct = sum(row["status"] == "correct" for row in rows)
    totals = [measurement(row, "total_tokens") for row in rows]
    return None if not correct or None in totals else sum(totals) / correct


def current_comparison(analysis):
    rows = []
    for seconds in DURATIONS:
        for strategy in STRATEGIES:
            summary = analysis[str(seconds)][strategy]
            medians = summary["successful_medians"]
            rows.append(
                (
                    minutes(seconds),
                    STRATEGY_LABELS[strategy],
                    f"{summary['correct']}/{summary['scheduled']}",
                    number(summary["tokens_per_correct"]),
                    number(medians["model_requests"]["median"]),
                    number(medians["end_to_end_seconds"]["median"], 2),
                    medians["end_to_end_seconds"]["n"],
                )
            )
    header = (
        "Duration",
        "Assignment",
        "Correct",
        "Tokens per correct completion",
        "Median requests",
        "Median publication to answer (s)",
        "Attempts in medians",
    )
    return table(header, rows, 2)


def observed_waiting(rows):
    lines = []
    for seconds in DURATIONS:
        for strategy in STRATEGIES:
            attempts = group(rows, seconds, strategy)
            delegated = strategy == "walkaway"
            handoffs = sum(row["handoffs"]["accepted"] for row in attempts)
            compliant = sum(
                (row["delegation"] or {}).get("compliant") is True for row in attempts
            )
            recovered = sum(row["handoffs"]["recovered"] for row in attempts)
            lines.append(
                (
                    minutes(seconds),
                    STRATEGY_LABELS[strategy],
                    listed(attempts, lambda row: row["observed_waits"]["sleeps"]),
                    listed(
                        attempts, lambda row: row["observed_waits"]["terminal_polls"]
                    ),
                    f"{handoffs}/{len(attempts)}" if delegated else "—",
                    f"{compliant}/{len(attempts)}" if delegated else "—",
                    recovered if delegated else "—",
                )
            )
    header = (
        "Duration",
        "Assignment",
        "Sleep calls per trial",
        "Terminal polls per trial",
        "Handoffs accepted",
        "Left the wait to Walkaway",
        "Recovered from a failed handoff",
    )
    return table(header, lines, 2)


def paired_differences(analysis):
    rows = []
    for seconds in DURATIONS:
        for baseline in BASELINES:
            matched = analysis[str(seconds)][baseline]["matched"]
            for label, metric, digits in (
                ("Total tokens", "total_tokens", 0),
                ("Requests", "model_requests", 0),
                ("Publication to answer (s)", "end_to_end_seconds", 2),
            ):
                pairs = matched[metric]
                rows.append(
                    (
                        minutes(seconds),
                        STRATEGY_LABELS[baseline],
                        label,
                        *(signed(value, digits) for value in pairs["differences"]),
                        signed(pairs["median"], digits),
                        f"{pairs['n']}/{len(pairs['differences'])}",
                    )
                )
    header = ("Duration", "Baseline", "Walkaway minus baseline")
    header += ("Block 1", "Block 2", "Block 3", "Median", "Eligible")
    return table(header, rows, 3)


def api_equivalent(rows):
    """Dollars at the rates stored with each record."""
    return sum(row["usage"]["estimated_api_equivalent_usd"] for row in rows)


def token_breakdown(rows):
    lines = []
    for seconds in DURATIONS:
        for strategy in STRATEGIES:
            attempts = group(rows, seconds, strategy)
            # A trial that the usage limit cut off has only a lower bound.
            bound = "≥ " * any(row["usage"]["usage_missing"] for row in attempts)
            counts = [sum(row["usage"][kind] for row in attempts) for kind in TOKENS]
            correct = sum(row["status"] == "correct" for row in attempts)
            cost = None if bound else api_equivalent(attempts) / correct * 1000
            lines.append(
                (
                    minutes(seconds),
                    STRATEGY_LABELS[strategy],
                    *(f"{bound}{number(count)}" for count in counts),
                    number(cost, 2),
                )
            )
    header = (
        "Duration",
        "Assignment",
        "Cached input",
        "Uncached input",
        "Output",
        "API-equivalent USD per 1,000 correct completions",
    )
    return table(header, lines, 2)


def historical_cell(rows):
    if not rows:
        return "—"
    correct = sum(row["status"] == "correct" for row in rows)
    wrong = sum(row["outcome"]["incorrect_result"] for row in rows)
    # The scorer also flags a wrong answer as abandoned.
    early = sum(
        row["outcome"]["abandoned"] and not row["outcome"]["incorrect_result"]
        for row in rows
    )
    notes = [
        f"{count} {label}"
        for count, label in ((early, "early stop"), (wrong, "wrong answer"))
        if count
    ]
    parts = [f"{correct}/{len(rows)}", exact(tokens_per_correct(rows)), *notes]
    return " · ".join(parts)


def historical_cohorts(results):
    lines = []
    for label, cohort in HISTORICAL:
        rows = trials(results, cohort)
        for seconds in sorted({int(row["target_seconds"]) for row in rows}):
            cells = [
                historical_cell(group(rows, seconds, strategy))
                for strategy in STRATEGIES
            ]
            lines.append((label, minutes(seconds), *cells))
    header = ("Cohort", "Duration", *(STRATEGY_LABELS[key] for key in STRATEGIES))
    return table(header, lines, 5)


def statements(rows, analysis):
    """Return the headline sentences that quote a calculated figure."""

    def total(seconds, strategy):
        attempts = group(rows, seconds, strategy)
        return sum(row["usage"]["total_tokens"] for row in attempts)

    def fewer(seconds, baseline):
        saved = 1 - total(seconds, "walkaway") / total(seconds, baseline)
        return (
            f"{saved:.1%} fewer total tokens than {STRATEGY_LABELS[baseline]}".replace(
                "Native", "native"
            )
        )

    def slower(seconds):
        pairs = analysis[str(seconds)]["native"]["matched"]["end_to_end_seconds"]
        return f"{pairs['median']:.1f} s at {seconds // 60} minutes"

    more = total(120, "walkaway") / total(120, "native") - 1
    costs = {
        strategy: api_equivalent(group(rows, 120, strategy)) for strategy in STRATEGIES
    }
    dearer = costs["walkaway"] / costs["native"] - 1
    long_walkaway = group(rows, 3600, "walkaway")
    # Trial 10 counts as correct only by a scoring rule added after the run.
    watched = next(row for row in long_walkaway if row["trial"] == "10")
    correct = sum(row["status"] == "correct" for row in long_walkaway) - 1
    without_rule = total(3600, "walkaway") / correct
    # The quota reading moved most during trial 15, which itself used little.
    quota = next(row for row in long_walkaway if row["trial"] == "15")
    before, after = (
        quota[key]["primary"]["usedPercent"] for key in ("quota_before", "quota_after")
    )
    return (
        f"{more:.1%} more total tokens than native at 2 minutes",
        f"**{fewer(900, 'native')}**",
        f"{fewer(900, 'native-sleep')}",
        f"**{fewer(3600, 'native-sleep')}**",
        f"{slower(120)}, {slower(900)}",
        f"{dearer:.0%} more than native at 2 minutes",
        f"{correct}/{len(long_walkaway)} and {number(without_rule)} tokens per correct completion",
        (
            f"{number(watched['usage']['total_tokens'])} tokens and"
            f" {watched['usage']['model_requests']} requests"
        ),
        (
            f"from {before}% to {after}% while the trial itself used"
            f" {number(quota['usage']['total_tokens'])} tokens"
        ),
    )


def calculated(results):
    """Return every passage that the page must contain, by name."""
    rows = sorted(
        (row for cohort in CURRENT for row in trials(results, cohort)),
        key=lambda row: (row["target_seconds"], row["trial"]),
    )
    analysis = paired_analysis(rows)
    return [
        ("current comparison", current_comparison(analysis)),
        ("observed waiting", observed_waiting(rows)),
        ("paired differences", paired_differences(analysis)),
        ("token breakdown", token_breakdown(rows)),
        ("historical cohorts", historical_cohorts(results)),
        *(("statement", text) for text in statements(rows, analysis)),
    ]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--page", type=Path, default=PAGE)
    parser.add_argument("--results", type=Path, default=RESULTS)
    args = parser.parse_args(argv)
    page = args.page.read_text()
    failed = False
    for name, passage in calculated(args.results):
        missing = passage not in page
        failed = failed or missing
        detail = f": {passage}" if name == "statement" else ""
        print(f"{'FAILED' if missing else 'ok':6}  {name}{detail}")
        if missing and not detail:
            print(f"\nThe records give:\n\n{passage}\n")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
