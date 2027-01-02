"""Set the Sol and Luna waiting cohorts beside the historical Astra one (#108).

The page holds a passage between two markers that this module calculates from
the sanitized records of each cohort. Without `--write` it changes nothing and
fails if the page differs. It needs no private file, account or network.
"""

import argparse
import json
import statistics
import sys
from pathlib import Path

from .astra import STRATEGIES
from .astra_report import (
    END,
    NOTHING,
    ROOT,
    START,
    cohort_label,
    contradictions,
    correct,
    delay,
    group,
    median,
    notice,
    or_unknown,
    requests,
    seconds_text,
    show_difference,
    slots_and_rows,
    split,
    tokens_used,
)
from .astra_schedule import DURATIONS, PAIRS
from .comparison import summary_median
from .findings import exact, minutes, number, signed, table
from .report import STRATEGY_LABELS
from .transcript import WAITED_BY

RESULTS = ROOT / "benchmarks/waiting/results"
COHORTS = ("astra-persistent", "gpt-6.2-sol-low", "gpt-6-luna-low")
PAGE = RESULTS / "low-effort-replication.md"
TITLE = "# Waiting at Low effort: GPT-6.2 Sol and GPT-6 Luna"
WAITED_LABELS = {
    "single_poll": "one poll only",
    "poll_and_other_calls": "one poll and other calls",
    "repeated_polls": "repeated polls",
    "partial_poll": "a poll that ended early",
    "blocking_call": "blocking launch",
    "no_poll": "no poll",
    "no_wait": "stopped waiting",
    "unknown": "unknown",
}


def label(records):
    return cohort_label(records["configuration"])


def native(records):
    return [row for row in records["trials"] if row["strategy"] == "native"]


def waited_by(row):
    return (row.get("waiting") or {}).get("waited_by") or "unknown"


def one_poll(row):
    """Whether one invocation did the polling, as with Astra Persistent."""
    return waited_by(row) in ("single_poll", "poll_and_other_calls")


def cohort_table(cohorts):
    lines = []
    for records in cohorts:
        settings, rows = records["configuration"], records["trials"]
        lines.append(
            (
                label(records),
                or_unknown(settings.get("codex_version")),
                or_unknown(settings.get("walkaway_version")),
                or_unknown(settings.get("revision"))[:7],
                f"{len(rows)}/{records['reconciliation']['scheduled']}",
                correct(rows),
                sum(row["usage"]["usage_missing"] is not False for row in rows),
                len(records["environment_stops"]),
                len(records.get("deviations", ())),
            )
        )
    header = ("Cohort", "Codex", "Walkaway", "Harness", "Attempts made", "Correct")
    header += ("Incomplete usage", "Environment stops", "Deviations")
    return table(header, lines, 4)


def waited_by_table(cohorts):
    lines = []
    for records in cohorts:
        rows = native(records)
        counts = [sum(waited_by(row) == kind for row in rows) for kind in WAITED_BY]
        lines.append((label(records), len(rows), *counts))
    header = ["Cohort", "Native attempts"]
    header += [WAITED_LABELS[kind].capitalize() for kind in WAITED_BY]
    return table(header, lines, 1)


def calls(row):
    return (row.get("waiting") or {}).get("calls")


def one_poll_by_wait(cohorts):
    lines = []
    for records in cohorts:
        for seconds in DURATIONS:
            rows = group(records["trials"], seconds, "native")
            lines.append(
                (
                    label(records),
                    minutes(seconds),
                    f"{sum(map(one_poll, rows))}/{len(rows)}",
                    median(rows, calls, exact),
                )
            )
    header = ("Cohort", "Wait", "Used one polling call", "Median calls while waiting")
    return table(header, lines, 2)


def exceptions(cohorts):
    """Name what differed from the rest of its cohort.

    That is a failure, missing usage, or a native wait unlike the usual one.
    Where one script usually does the polling, the number of requests should not
    move with the wait, so an unusual count is named too.
    """
    lines = []
    for records in cohorts:
        rows = native(records)
        waits = [waited_by(row) for row in rows]
        usual_wait = max(WAITED_BY, key=waits.count)
        counts = [found for row in rows if (found := requests(row))]
        usual = None
        if counts and usual_wait == "single_poll":
            usual = statistics.median(counts)
        for lead, row in slots_and_rows(records):
            attempt, wait, _, assigned = lead
            name = f"- {label(records)}, attempt {attempt} ({wait})"
            if row is None:
                lines.append(f"{name}: not attempted.")
                continue
            if row["strategy"] == "native" and waited_by(row) != usual_wait:
                seen = row.get("waiting") or {}
                counts = (
                    f", {seen['calls']} calls while waiting, "
                    f"{seen['polling_calls']} of them or the launch polling"
                    if seen.get("calls") is not None
                    else ""
                )
                lines.append(f"{name}: {WAITED_LABELS[waited_by(row)]}{counts}.")
            if (
                row["strategy"] == "native"
                and usual is not None
                and requests(row) not in (None, usual)
            ):
                lines.append(
                    f"{name}: {requests(row)} model requests, against a median of "
                    f"{exact(usual)}."
                )
            if row["usage"]["usage_missing"] is not False:
                lines.append(f"{name}, {assigned}: incomplete usage record.")
            if row["status"] != "correct":
                reasons = ", ".join(row["failure_reasons"]).replace("_", " ")
                lines.append(
                    f"{name}, {assigned}: {row['status']}"
                    f"{f' ({reasons})' if reasons else ''}."
                )
    return "\n".join(lines) or "None."


def usage_table(cohorts):
    lines = []
    for records in cohorts:
        for seconds in DURATIONS:
            groups = [group(records["trials"], seconds, key) for key in STRATEGIES]
            lines.append(
                (
                    label(records),
                    minutes(seconds),
                    *(f"{correct(rows)}/{len(rows)}" for rows in groups),
                    *(median(rows, requests, exact) for rows in groups),
                    *(median(rows, tokens_used, exact) for rows in groups),
                    *(median(rows, delay, seconds_text) for rows in groups),
                )
            )
    header = ["Cohort", "Wait"]
    for name in ("correct", "requests", "tokens", "delay, s"):
        header += [f"{STRATEGY_LABELS[key]} {name}" for key in STRATEGIES]
    return table(header, lines, 2)


def spread(rows, value):
    known = [found for row in rows if (found := value(row)) is not None]
    if not known:
        return "unknown"
    return f"{number(min(known))} to {number(max(known))}"


def ranges(cohorts):
    """Say how far usage moved over all durations, attempt by attempt."""
    return "\n".join(
        f"- {label(records)}, {STRATEGY_LABELS[strategy]}: "
        f"{spread(rows, tokens_used)} tokens and {spread(rows, requests)} requests."
        for records in cohorts
        for strategy in STRATEGIES
        if (rows := [r for r in records["trials"] if r["strategy"] == strategy])
    )


def differences(records, seconds, value, show):
    """Take the median of Walkaway minus native over the pairs with both."""
    found = []
    for block in range(1, PAIRS + 1):
        measured = {
            row["strategy"]: value(row)
            for key in STRATEGIES
            for row in group(records["trials"], seconds, key)
            if row["block"] == block
        }
        native_, walkaway = measured.get("native"), measured.get("walkaway")
        missing = native_ is None or walkaway is None
        found.append(None if missing else walkaway - native_)
    summary = summary_median(found)
    middle = summary["median"]
    return f"{NOTHING if middle is None else show(middle)} ({summary['n']})"


def paired_table(cohorts):
    lines = [
        (
            label(records),
            minutes(seconds),
            differences(records, seconds, requests, signed),
            differences(records, seconds, tokens_used, signed),
            differences(records, seconds, delay, lambda value: signed(value, 2)),
        )
        for records in cohorts
        for seconds in DURATIONS
    ]
    header = ("Cohort", "Wait", "Requests", "Tokens", "Delay (s)")
    return table(header, lines, 2)


def passage(cohorts):
    return "\n\n".join(
        [
            *next(filter(None, map(notice, cohorts)), []),
            (
                "Sol and Luna ran at effort low and the historical Astra run at effort"
                " persistent, so model and reasoning effort both differ from Astra. A"
                " difference below cannot be put down to either alone. Every cohort had"
                " the same prompts, durations and pairs, each in its own random order, on"
                " its own date and harness revision."
            ),
            "## Cohorts",
            cohort_table(cohorts),
            "## Did native Codex wait with one polling call?",
            (
                "Each tool call after the launch is a separate model request. One script"
                " that polls in a loop is one call, however often it looks. Astra"
                " Persistent waited that way. A blocking launch is one invocation too,"
                " but does not poll."
            ),
            waited_by_table(cohorts),
            one_poll_by_wait(cohorts),
            "## Exceptions",
            (
                "Failed or unresolved attempts, incomplete usage, slots not made and"
                " native waits unlike the cohort's most common one. Where that is one"
                " poll only, a request count away from the median is listed too."
            ),
            exceptions(cohorts),
            "## Usage by wait",
            (
                "Medians, with the number of attempts behind each in parentheses."
                " Requests and tokens cover attempts with complete usage, whatever their"
                " outcome. Delay covers correct attempts, from publication of the result"
                f" to its submission. {NOTHING} means there was none."
            ),
            usage_table(cohorts),
            "Smallest and largest attempt over all durations:",
            ranges(cohorts),
            "## Paired results",
            (
                "Median of Walkaway minus native over the pairs of one duration, with the"
                " number of pairs in parentheses. A negative number means that Walkaway"
                " used less or answered sooner."
            ),
            paired_table(cohorts),
        ]
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--records",
        type=Path,
        nargs="+",
        default=[RESULTS / name / "measurements.json" for name in COHORTS],
    )
    parser.add_argument("--page", type=Path, default=PAGE)
    parser.add_argument(
        "--write",
        action="store_true",
        help="Replace the passage between the markers. A missing page is created.",
    )
    args = parser.parse_args(argv)
    try:
        cohorts = [json.loads(path.read_text()) for path in args.records]
        problems = [
            f"{path}: {problem}"
            for path, records in zip(args.records, cohorts)
            for problem in contradictions(records)
        ]
        prompts = [records["configuration"]["prompts"] for records in cohorts]
        if any(found != prompts[0] for found in prompts):
            problems.append("configuration: the prompts differ between the cohorts")
        if problems:
            print("\n".join(f"FAILED  {problem}" for problem in problems))
            return 1
        calculated = passage(cohorts)
        if args.write and not args.page.exists():
            text = f"{TITLE}\n\n{START}\n{END}\n"
        else:
            text = args.page.read_text()
        before, published, after = split(text)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"Could not check: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    if args.write:
        args.page.write_text(f"{before}{START}\n\n{calculated}\n\n{END}{after}")
        print(f"wrote   {args.page}")
        return 0
    changed = published != calculated
    print(f"{'FAILED' if changed else 'ok':6}  {args.page}")
    if changed:
        show_difference(published, calculated)
    return int(changed)


if __name__ == "__main__":
    sys.exit(main())
