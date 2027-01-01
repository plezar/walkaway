"""Rebuild a waiting comparison's table and report from its public records.

The records of the Astra Persistent run are the default. Name other files for a
Sol or Luna cohort (#108).

Both pages hold a passage between two markers that this module calculates.
Without `--write` it changes nothing and fails if either passage differs from
what the records give. It needs no private file, account or network.
"""

import argparse
import difflib
import json
import math
import os
import re
import sys
from pathlib import Path

from .astra import STRATEGIES, comparison_prompt
from .astra_schedule import (
    DRIFT,
    DURATIONS,
    INTERRUPTED,
    PAIRS,
    REVIEWED,
    UNSTARTED,
    USAGE_LIMIT,
)
from .comparison import SETTING_PATTERNS, measurement, summary_median
from .delegation import COUNTS
from .findings import exact, minutes, number, signed, table
from .native_trial import ASTRA, SCHEDULE_EFFORT
from .outcomes import (
    JOB_STATES,
    STATUSES,
    UNVERIFIED_CONFIGURATION,
    count_outcomes,
    failure_reasons,
)
from .report import EFFORT_PATTERN, MODEL_PATTERN, STRATEGY_LABELS
from .transcript import WAITED_BY

ROOT = Path(__file__).resolve().parents[2]
COHORT = ROOT / "benchmarks/waiting/results/astra-persistent"
START = "<!-- astra-comparison -->"
END = "<!-- /astra-comparison -->"
CHECK = "```sh\nuv run --locked python -m benchmarks.waiting.astra_report\n```"
NOTHING = "—"
UNKNOWN = "Unknown"
TOKENS = (
    "cached_input_tokens",
    "uncached_input_tokens",
    "input_tokens",
    "output_tokens",
)
WINDOWS = {"Five-hour window": 300, "Weekly window": 10080}


def one_of(*values):
    return "|".join(map(re.escape, values))


STRATEGY = one_of(*STRATEGIES)
VERSION = r"\d+\.\d+\.\d+"
FIELD_NAME = r"[a-z][A-Za-z_]*"
ATTEMPT_REASON = r"records\.trials\[\d+\]\.failure_reasons\[\d+\]"
# The only text that sanitized records may hold, by the name of its field.
PUBLIC_TEXT = {
    **SETTING_PATTERNS,
    "codex_version": rf"(codex-cli )?{VERSION}",
    "app_server_version": VERSION,
    "sandbox": rf"dangerFullAccess|{SETTING_PATTERNS['sandbox']}",
    "model": MODEL_PATTERN,
    "reasoning_effort": EFFORT_PATTERN,
    "native": re.escape(comparison_prompt("native")),
    "walkaway": re.escape(comparison_prompt("walkaway")),
    "strategy": STRATEGY,
    "assigned_strategy": STRATEGY,
    "trial": rf"\d\d(-({STRATEGY}))?|drift-\d\d",
    "status": one_of(*STATUSES),
    "state": one_of(*JOB_STATES),
    "cause": one_of(DRIFT, REVIEWED, UNSTARTED, INTERRUPTED, USAGE_LIMIT),
    "submission_timing": "consistent|ambiguous|contradicted",
    "conversation_error": "usage_limit|other",
    "waited_by": one_of(*WAITED_BY),
}


def slot_key(row):
    return row["seconds"], row["block"], row["strategy"]


def unexpected_text(value, field="", path="records"):
    """Name every place with text that no sanitized record holds, not the text."""
    if isinstance(value, dict):
        if not all(re.fullmatch(FIELD_NAME, key) for key in value):
            return [f"{path}: a field name"]
        return [
            place
            for key, item in value.items()
            for place in unexpected_text(item, key, f"{path}.{key}")
        ]
    if isinstance(value, list):
        return [
            place
            for index, item in enumerate(value)
            for place in unexpected_text(item, field, f"{path}[{index}]")
        ]
    # An attempt's reasons are compared with its outcome in `contradictions`.
    if not isinstance(value, str) or re.fullmatch(ATTEMPT_REASON, path):
        return []
    pattern = PUBLIC_TEXT.get(field)
    return [] if pattern and re.fullmatch(pattern, value) else [path]


def _attempt_contradictions(row, slot, mode):
    """Say what in one attempt cannot be true, whatever happened in it."""
    usage = row["usage"]
    cached, uncached, total_input, output = (usage[key] for key in TOKENS)
    tokens = usage["total_tokens"]
    succeeded = row["status"] == "correct"
    outcome = row["outcome"]
    seconds, parts = row["response_seconds"], row["timing"]["end_to_end_seconds"]
    incomplete = usage["usage_missing"] is not False
    reasons = failure_reasons(row)
    unverified = [] if row["verified"] is True else [UNVERIFIED_CONFIGURATION]
    # An unverified attempt that was otherwise correct has this reason alone.
    allowed = [reasons + unverified, *([unverified] if unverified else [])]
    tests = (
        (
            "its assignment differs from the schedule",
            slot is None or slot_key(row) != slot_key(slot),
        ),
        (
            "total input is not cached plus uncached input",
            total_input != (None if None in (cached, uncached) else cached + uncached),
        ),
        (
            "total tokens are not input plus output",
            None not in (total_input, output, tokens)
            and total_input + output != tokens,
        ),
        (
            "model requests and complete usage disagree",
            (usage["model_requests"] is None) != incomplete,
        ),
        (
            "complete usage lacks a token count",
            not incomplete and None in (total_input, output, tokens),
        ),
        ("only a correct attempt has a delay", (seconds is not None) != succeeded),
        ("its delay is negative", seconds is not None and seconds < 0),
        (
            "its delay differs from its parts",
            None not in (seconds, parts)
            and not math.isclose(seconds, parts, abs_tol=0.001),
        ),
        (
            "its status differs from its outcome",
            succeeded
            and (
                outcome["correct_continuation"] is not True
                or outcome["unresolved_evidence"] is True
                or outcome["pending"] is True
            ),
        ),
        ("a correct attempt is unverified", succeeded and row["verified"] is not True),
        (
            "a verified attempt had other settings",
            row["verified"] is True
            and any((turn["model"], turn["effort"]) != mode for turn in row["turns"]),
        ),
        ("its failure reasons do not follow", row["failure_reasons"] not in allowed),
    )
    return [f"attempt {row['trial']}: {text}" for text, wrong in tests if wrong]


def contradictions(records):
    """Say why the records cannot be a sanitized export of this comparison."""
    if places := unexpected_text(records):
        # Name the place only. The text may be private.
        return [f"{place}: unexpected text" for place in places]
    settings = records["configuration"]
    mode = (settings.get("model"), settings.get("effort"))
    if mode not in SCHEDULE_EFFORT.items():
        return ["configuration: no model and effort of these comparisons"]
    slots = records["assignments"]
    expected = {
        (seconds, block, strategy)
        for seconds in DURATIONS
        for block in range(1, PAIRS + 1)
        for strategy in STRATEGIES
    }
    scheduled = [slot_key(row) for row in slots]
    if len(scheduled) != len(expected) or set(scheduled) != expected:
        return ["assignments: not three pairs at each of the five durations"]
    by_number = {f"{index:02d}": row for index, row in enumerate(slots, 1)}
    rows = records["trials"]
    problems = [
        problem
        for row in rows
        for problem in _attempt_contradictions(row, by_number.get(row["trial"]), mode)
    ]
    if len({row["trial"] for row in rows}) != len(rows):
        problems.append("trials: an attempt is listed twice")
    if records["reconciliation"] != count_outcomes(rows, len(slots)):
        problems.append("reconciliation: does not count the listed attempts")
    return problems


def group(rows, seconds, strategy):
    return [
        row for row in rows if (row["seconds"], row["strategy"]) == (seconds, strategy)
    ]


def requests(row):
    return measurement(row, "model_requests")


def tokens_used(row):
    return measurement(row, "total_tokens")


def delay(row):
    return row["response_seconds"]


def correct(rows):
    return sum(row["status"] == "correct" for row in rows)


def median(rows, value, show):
    """Show a median with the number of attempts behind it."""
    summary = summary_median([value(row) for row in rows])
    middle = summary["median"]
    return f"{NOTHING if middle is None else show(middle)} ({summary['n']})"


def seconds_text(value):
    return number(value, 2)


def comparison_table(rows):
    lines = []
    for seconds in DURATIONS:
        groups = [group(rows, seconds, strategy) for strategy in STRATEGIES]
        lines.append(
            (
                minutes(seconds),
                *(f"{correct(attempts)}/{len(attempts)}" for attempts in groups),
                *(median(attempts, requests, exact) for attempts in groups),
                *(median(attempts, delay, seconds_text) for attempts in groups),
            )
        )
    header = ["Wait"]
    for label in ("correct", "median requests", "median delay, s"):
        header += [f"{STRATEGY_LABELS[strategy]}: {label}" for strategy in STRATEGIES]
    return table(header, lines, 1)


def or_unknown(value):
    return UNKNOWN if value is None else value


def number_or_unknown(value):
    return UNKNOWN if value is None else number(value)


def configuration_text(records):
    """Name the model and host as the run's configuration has them."""
    settings = records["configuration"]
    return (
        f"Model {or_unknown(settings.get('model'))}, effort"
        f" {or_unknown(settings.get('effort'))}, {or_unknown(settings.get('codex_version'))}"
        f" with app server {or_unknown(settings.get('daemon_version'))},"
        f" {or_unknown(settings.get('walkaway_version'))}"
    )


def cohort_label(settings):
    return (
        f"{or_unknown(settings.get('model'))} at {or_unknown(settings.get('effort'))}"
    )


def title(records):
    settings = records["configuration"]
    model = settings["model"]
    name = (
        "Astra Persistent"
        if model == ASTRA
        else f"{model} at effort {settings['effort']}"
    )
    return f"# Native Codex and Walkaway on {name}"


def notice(records):
    if records.get("controlled") is not True:
        return []
    return ["**Controlled example.** These numbers are made up. No trial was run."]


def readme_passage(records, link):
    count = records["reconciliation"]
    pending = count["not_attempted"]
    return "\n\n".join(
        [
            *notice(records),
            comparison_table(records["trials"]),
            (
                "Correct follow-ups are out of all attempts. Median model requests cover"
                " every attempt with complete usage, whatever its outcome. Median delay"
                " runs from publication of the result to the correct submission and covers"
                " correct attempts only. Parentheses give the number of attempts in each"
                f" median. {NOTHING} means that there was none."
            ),
            (
                f"{configuration_text(records)}. {PAIRS} pairs per duration of one small"
                f" follow-up task, {count['observed_attempts']} of {count['scheduled']}"
                f" scheduled attempts made{f' and {pending} not made' * bool(pending)}."
                f" [Every attempt and how to check these numbers]({link})."
            ),
        ]
    )


def bounded(row, key):
    """Show a count, or the part of it that incomplete evidence still proves."""
    usage = row["usage"]
    if usage["usage_missing"] is False:
        return number(usage[key])
    if key == "model_requests":
        key = "observed_usage_increments"
    return UNKNOWN if usage[key] is None else f"≥ {number(usage[key])}"


def outcome_text(row):
    reasons = ", ".join(row["failure_reasons"]).replace("_", " ")
    if reasons:
        return f"{row['status'].capitalize()}: {reasons}"
    later = [
        text
        for text, happened in (
            ("usage limit reached", row.get("conversation_error") == "usage_limit"),
            ("conversation error", row.get("conversation_error") == "other"),
            ("observer failed", row["failure"] is True),
            ("record never closed", row["finished"] is not True),
            ("closed by recovery", row["reconciled"] is True),
        )
        if happened
    ]
    return f"Correct{f' ({", ".join(later)} afterwards)' * bool(later)}"


def yes_no(value):
    return {True: "Yes", False: "No"}.get(value, UNKNOWN)


def after_handoff(row):
    """Describe what the agent did between an accepted handoff and Wake-up."""
    conduct = row["delegation"]
    if row["strategy"] != "walkaway":
        return NOTHING
    damaged = row["event_stream_complete"] is not True
    if not conduct or not conduct["accepted_jobs"]:
        return UNKNOWN if damaged else "No accepted handoff seen"
    counts = [
        f"{conduct[key]} {key.replace('_', ' ')}" for key in COUNTS if conduct[key]
    ]
    ended = {True: "ended its turn", False: "kept its turn open"}
    turn = ended.get(conduct["turn_ended_before_wake_up"], "end of turn unknown")
    lost = ["later activity may be missing"] if damaged else []
    return ", ".join([turn, *counts, *lost])


def slots_and_rows(records):
    """Pair every scheduled slot with its attempt, or None, in launch order."""
    attempts = {row["trial"]: row for row in records["trials"]}
    for index, slot in enumerate(records["assignments"], 1):
        name = f"{index:02d}"
        lead = (
            name,
            minutes(slot["seconds"]),
            slot["block"],
            STRATEGY_LABELS[slot["strategy"]],
        )
        yield lead, attempts.get(name)


SLOT_HEADER = ("Attempt", "Wait", "Pair", "Assigned")


def usage_table(records):
    keys = ("model_requests", *TOKENS)
    lines = [
        (*lead, "Not attempted", *[NOTHING] * (len(keys) + 1))
        if row is None
        else (
            *lead,
            outcome_text(row),
            NOTHING if delay(row) is None else seconds_text(delay(row)),
            *(bounded(row, key) for key in keys),
        )
        for lead, row in slots_and_rows(records)
    ]
    header = (*SLOT_HEADER, "Outcome", "Delay (s)", "Requests")
    header += ("Cached input", "Uncached input", "Total input", "Output")
    return table(header, lines, 5)


def waiting_table(records):
    lines = []
    for lead, row in slots_and_rows(records):
        if row is None:
            continue
        waits, handoffs = row["observed_waits"], row["handoffs"]
        delegated = row["strategy"] == "walkaway"
        attempted = or_unknown(handoffs["attempted"])
        lines.append(
            (
                *lead,
                f"{handoffs['accepted']}/{attempted}" if delegated else NOTHING,
                after_handoff(row),
                yes_no(row["wake_up_observed"]) if delegated else NOTHING,
                yes_no(handoffs["recovered"]) if delegated else NOTHING,
                or_unknown(waits["sleeps"]),
                number_or_unknown(waits["slept_seconds"]),
                or_unknown(waits["terminal_polls"]),
                or_unknown(row["observed_choices"]["command_execution"]),
            )
        )
    header = (*SLOT_HEADER, "Handoffs accepted/tried", "Between handoff and Wake-up")
    header += ("Wake-up seen", "Recovered from a failed handoff")
    header += ("Sleep calls", "Slept (s)", "Terminal polls", "Shell commands")
    return table(header, lines, 8)


def difference(pair, value, show):
    """Subtract native from Walkaway if both attempts have the measure."""
    native, walkaway = (None if row is None else value(row) for row in pair)
    if native is None or walkaway is None:
        return NOTHING
    return show(walkaway - native)


def paired_table(records):
    rows = records["trials"]
    order = [slot_key(slot) for slot in records["assignments"]]
    lines = []
    for seconds in DURATIONS:
        for block in range(1, PAIRS + 1):
            pair = [
                next(
                    (r for r in group(rows, seconds, key) if r["block"] == block), None
                )
                for key in STRATEGIES
            ]
            first = min(STRATEGIES, key=lambda key: order.index((seconds, block, key)))
            lines.append(
                (
                    minutes(seconds),
                    block,
                    STRATEGY_LABELS[first],
                    *(
                        "Not attempted" if row is None else row["status"].capitalize()
                        for row in pair
                    ),
                    *(
                        NOTHING if row is None else bounded(row, "model_requests")
                        for row in pair
                    ),
                    difference(pair, requests, signed),
                    *(
                        NOTHING
                        if row is None or delay(row) is None
                        else seconds_text(delay(row))
                        for row in pair
                    ),
                    difference(pair, delay, lambda value: signed(value, 2)),
                )
            )
    header = ("Wait", "Pair", "First", "Native", "Walkaway")
    header += ("Native requests", "Walkaway requests", "Difference")
    header += ("Native delay (s)", "Walkaway delay (s)", "Difference (s)")
    return table(header, lines, 5)


def total(rows, key):
    """Sum what is known, and say whether that is only a lower bound."""
    parts = [row["usage"][key] for row in rows]
    partial = None in parts or any(
        row["usage"]["usage_missing"] is not False for row in rows
    )
    values = [part for part in parts if part is not None]
    return (sum(values) if values else None), "≥ " * partial


def group_table(records):
    lines = []
    for seconds in DURATIONS:
        for strategy in STRATEGIES:
            rows = group(records["trials"], seconds, strategy)
            count = correct(rows)
            sums = [total(rows, key) for key in ("observed_usage_increments", *TOKENS)]
            spent, bound = total(rows, "total_tokens")
            lines.append(
                (
                    minutes(seconds),
                    STRATEGY_LABELS[strategy],
                    len(rows),
                    count,
                    *(
                        NOTHING if value is None else f"{mark}{number(value)}"
                        for value, mark in sums
                    ),
                    median(rows, tokens_used, exact),
                    f"{bound}{number(spent / count)}"
                    if count and spent is not None
                    else NOTHING,
                )
            )
    header = ("Wait", "Assigned", "Attempts", "Correct", "Requests")
    header += ("Cached input", "Uncached input", "Total input", "Output")
    header += ("Median tokens per attempt", "Tokens per correct completion")
    return table(header, lines, 2)


def quota_table(records):
    def percent(limits, length):
        # The account does not promise which of its limits is which.
        used = next(
            (
                limit.get("usedPercent")
                for limit in (limits or {}).values()
                if limit.get("windowDurationMins") == length
            ),
            None,
        )
        return UNKNOWN if used is None else f"{used:g}%"

    def reading(row, length):
        return " → ".join(
            percent(row[key], length) for key in ("quota_before", "quota_after")
        )

    lines = [
        (*lead, *(reading(row, length) for length in WINDOWS.values()))
        for lead, row in slots_and_rows(records)
        if row
    ]
    return table((*SLOT_HEADER, *WINDOWS), lines, 4)


def changed_settings(stop):
    names = [
        key.replace("_", " ")
        for key, value in stop["expected"].items()
        if stop["observed"].get(key) != value
    ]
    return ", ".join(names) or "no published setting"


def interruptions(records):
    lines = [
        f"- **{row['trial']}:** {row['cause']}."
        for row in records.get("deviations", ())
    ]
    lines += [
        f"- **Stop before attempt {or_unknown(stop['trial'])}:** {changed_settings(stop)}"
        f" changed. {'Reviewed' if stop['reconciled'] else 'Not reviewed yet'}."
        for stop in records["environment_stops"]
    ]
    return "\n".join(lines) or "None."


def how_to_check(records):
    """Give the command for the published pages. An example has its own."""
    if records.get("controlled") is True:
        return []
    command = CHECK
    settings = records["configuration"]
    if settings["model"] != ASTRA:
        cohort = f"benchmarks/waiting/results/{settings['model']}-{settings['effort']}"
        command = command.replace(
            "astra_report\n",
            f"astra_report \\\n  --records {cohort}/measurements.json \\\n"
            f"  --report {cohort}.md --readme {cohort}/table.md\n",
        )
    return [
        "## Check these numbers",
        (
            f"From the root of a clone, offline and without an account:\n\n{command}\n\n"
            "It fails if this page or the README differs from the records. Name"
            " other files with `--records`, `--report` and `--readme`."
        ),
    ]


def report_passage(records, records_link):
    count = records["reconciliation"]
    outcomes = ", ".join(f"{count[status]} {status}" for status in STATUSES)
    return "\n\n".join(
        [
            *notice(records),
            (
                f"{configuration_text(records)}. Harness revision"
                f" {or_unknown(records['configuration'].get('revision'))}. The"
                f" [sanitized records]({records_link}) hold the exact prompts, the order"
                " and every number below."
            ),
            (
                f"Of {count['scheduled']} scheduled attempts,"
                f" {count['observed_attempts']} were made: {outcomes}."
                f" Not made: {count['not_attempted']}."
            ),
            "## Comparison",
            comparison_table(records["trials"]),
            (
                "Attempts count under their assigned condition, whatever the agent did.\n\n"
                "- **Correct** is out of all attempts. A correct attempt read the published"
                " value and submitted it once, in the original Conversation and without"
                " help. This verifies Autonomous continuation. Slots that were not attempted are left out.\n"
                "- **Median requests** covers every attempt with complete usage, including"
                " unsuccessful ones. An agent that stopped early made few requests, so read"
                " it next to the correct count.\n"
                "- **Median delay** covers correct attempts only. It runs from publication"
                " of the result to the submission, with no cutoff.\n"
                "- Parentheses give the attempts in each median. The median of an even"
                f" number is the mean of the middle two. {NOTHING} means there was none."
            ),
            "## Every attempt",
            usage_table(records),
            (
                "Usage covers all turns of the Conversation, including those after"
                " Wake-up. Total input is cached plus uncached input. ≥ marks a lower bound"
                " from an attempt whose usage record is incomplete. Such an attempt enters"
                " no median of requests or tokens, but keeps its outcome and delay."
            ),
            "## How the agents waited",
            waiting_table(records),
            (
                "Sleep calls and terminal polls count over the whole attempt. A poll looks"
                " at a command that is still running. One script can poll in a loop with a"
                " single model request. Codex reports only some of those polls, so the"
                " count is a lower bound. Shell commands include starting the"
                " work, reading the result and submitting it. More of them can mean that"
                " the agent waited with `sleep` or checked files in the shell."
            ),
            "## Pairs",
            paired_table(records),
            (
                "Differences are Walkaway minus native, so a negative one means that"
                " Walkaway used fewer requests or answered sooner. A difference in requests"
                " needs complete usage on both sides, whatever the outcome. A difference in"
                " delay needs two correct attempts."
            ),
            "## Usage per attempt and per correct completion",
            group_table(records),
            (
                "Sums cover all attempts of a group, including unsuccessful ones and the"
                " lower bounds of incomplete ones. Tokens are total input plus output. The"
                " median describes one attempt with complete usage, with their number in"
                " parentheses. Tokens per correct completion divide the tokens of all"
                " attempts by the correct ones, so failures make each completion dearer."
                f" It is {NOTHING} without a correct attempt."
            ),
            "## Interruptions and changes",
            interruptions(records),
            "## Subscription readings",
            quota_table(records),
            (
                "Context only. The account reports whole percentages before and after an"
                " attempt. They include other work, can lag and can reset in between, so"
                " they do not measure what an attempt cost."
            ),
            *how_to_check(records),
        ]
    )


def relative(path, start):
    return Path(os.path.relpath(path.resolve(), start.resolve())).as_posix()


def defaults():
    return COHORT / "measurements.json", COHORT.with_suffix(".md"), ROOT / "README.md"


def split(text):
    """Return the text before, between and after the markers."""
    if text.count(START) != 1 or text.count(END) != 1:
        raise ValueError(f"needs {START} and {END} once each")
    before, rest = text.split(START)
    if END not in rest:
        raise ValueError(f"has {END} before {START}")
    passage, after = rest.split(END)
    return before, passage.strip("\n"), after


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    records_path, report_path, readme_path = defaults()
    parser.add_argument("--records", type=Path, default=records_path)
    parser.add_argument("--report", type=Path, default=report_path)
    parser.add_argument("--readme", type=Path, default=readme_path)
    parser.add_argument(
        "--write",
        action="store_true",
        help="Replace the passage between the markers on both pages. A missing"
        " page is created.",
    )
    args = parser.parse_args(argv)
    try:
        records = json.loads(args.records.read_text())
        problems = contradictions(records)
        if problems:
            print("\n".join(f"FAILED  {problem}" for problem in problems))
            return 1
        passages = {
            args.report: report_passage(
                records,
                relative(args.records, args.report.parent),
            ),
            args.readme: readme_passage(
                records, relative(args.report, args.readme.parent)
            ),
        }
        pages = {}
        for page in passages:
            if args.write and not page.exists():
                text = f"{title(records)}\n\n{START}\n{END}\n"
            else:
                text = page.read_text()
            try:
                pages[page] = split(text)
            except ValueError as error:
                raise ValueError(f"{page} {error}") from error
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"Could not check: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    failed = False
    for page, passage in passages.items():
        before, published, after = pages[page]
        if args.write:
            page.write_text(f"{before}{START}\n\n{passage}\n\n{END}{after}")
            print(f"wrote   {page}")
            continue
        changed = published != passage
        failed = failed or changed
        print(f"{'FAILED' if changed else 'ok':6}  {page}")
        if changed:
            print(
                "\n".join(
                    difflib.unified_diff(
                        published.splitlines(),
                        passage.splitlines(),
                        "published",
                        "calculated from the records",
                        lineterm="",
                        n=0,
                    )
                )
            )
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
