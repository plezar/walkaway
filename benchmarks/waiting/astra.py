"""Run one isolated native and Walkaway pair, or export a pair or schedule.

The model is GPT-6.3 Astra Persistent unless `--model` names another one that
the study covers.
"""

import argparse
import json
import subprocess
from functools import partial
from pathlib import Path

from .comparison import environment_stops, public_configuration, record
from .environment import EnvironmentDrift, launch
from .evidence import read_check, read_events
from .measure import original_conversation
from .native_trial import ASTRA, SCHEDULE_EFFORT, comparison_prompt
from .outcomes import UNVERIFIED_CONFIGURATION, count_outcomes, handoffs
from .report import EFFORT_PATTERN, MODEL_PATTERN, safe_setting
from .stage import assignments, configuration, run_stage, save_failure, trial_directory
from .storage import read_json, write_json
from .transcript import contexts_for, scripted_polls, waiting

STRATEGIES = ("native", "walkaway")


def planned_mode(plan):
    """Return the model and effort of a plan. Astra's, unless it names others."""
    config = (plan or {}).get("configuration", {})
    model = config.get("model", ASTRA)
    if (
        model not in SCHEDULE_EFFORT
        or config.get("effort", SCHEDULE_EFFORT[model]) != SCHEDULE_EFFORT[model]
    ):
        raise ValueError("Unsupported frozen model or effort")
    return model, SCHEDULE_EFFORT[model]


def expected_mode(trial):
    return planned_mode(read_json(trial.parent / "plan.json"))


def settings(frozen=None, *, model=None):
    model = model or (frozen or {}).get("model", ASTRA)
    return {
        **configuration(frozen),
        "model": model,
        "effort": SCHEDULE_EFFORT[model],
        "prompts": {strategy: comparison_prompt(strategy) for strategy in STRATEGIES},
    }


def schedule(seed, *durations, pairs=1):
    if any(type(seconds) is not int or seconds <= 0 for seconds in durations):
        raise ValueError("Expected a positive duration in seconds")
    return assignments(seed, durations, strategies=STRATEGIES, blocks=pairs)


def frozen_schedule(plan):
    """Rebuild a plan's order from its seed, and refuse one that was changed."""
    saved = plan["assignments"]
    durations = dict.fromkeys(row["seconds"] for row in saved)
    pairs = max(row["block"] for row in saved)
    rows = schedule(plan["seed"], *durations, pairs=pairs)
    if rows != saved:
        raise ValueError("Schedule differs from frozen plan")
    return rows


def turn_evidence(trial):
    """Check every turn, including Wake-ups, against its own persisted context."""
    events, complete = read_events(trial / "events.jsonl")
    try:
        conversation = original_conversation(events)
        history = [
            event["message"]
            for event in events
            if conversation
            and event["message"].get("params", {}).get("threadId") == conversation
        ]
        started = []
        ended = []
        referenced = set()
        for message in history:
            if "turnId" in message["params"]:
                referenced.add(message["params"]["turnId"])
            if message.get("method") == "turn/started":
                started.append(message["params"]["turn"]["id"])
            elif message.get("method") == "turn/completed":
                ended.append(message["params"]["turn"]["id"])
        contexts = contexts_for(trial, conversation)
        turns = [contexts.get(turn, (None, None)) for turn in started]
        observed = read_json(trial / "observation.json") or {}
        launched = read_json(trial / "trial.json") or {}
        model, effort = expected_mode(trial)
        required = {
            "model": model,
            "reasoning_effort": effort,
            "subscription": True,
        }

        verified = (
            complete
            and all(launched.get(k) == v for k, v in required.items())
            and observed.get("events") == len(events)
            and bool(started)
            and all(started)
            and referenced.issubset(started)
            and started == ended == list(contexts)
            and all(mode == (model, effort) for mode in turns)
            and not any(m.get("method") == "model/rerouted" for m in history)
        )
        return verified, turns, history
    except (OSError, StopIteration, ValueError, KeyError, TypeError, AttributeError):
        return False, [], []


def attempt(trial, seconds, strategy, frozen):
    try:
        launch(trial, seconds, strategy, literal=True, frozen=frozen, verify_turns=True)
    except EnvironmentDrift:
        raise
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        save_failure(trial, error)
        phase = "observer" if (trial / "trial.json").exists() else "preflight"
        raise ValueError(
            f"{trial.name}: {phase} failed, unverifiable settings or incomplete private evidence"
        ) from error
    verified, _, _ = turn_evidence(trial)
    if not verified:
        raise ValueError(f"{trial.name}: unverifiable model or effort")


def run(directory, seed, seconds, model=None):
    run_stage(
        directory,
        seed,
        seconds,
        attempt,
        partial(settings, model=model),
        (seconds,),
        schedule=schedule(seed, seconds),
    )


def usage_covers_every_turn(history):
    """A repeated cumulative snapshot on Wake-up cannot account for that turn."""
    current = None
    observed = set()
    previous = None
    for message in history:
        method = message.get("method")
        params = message["params"]
        if method == "turn/started":
            current = params["turn"]["id"]
        elif method == "thread/tokenUsage/updated":
            snapshot = params["tokenUsage"]
            total = snapshot.get("total")
            if not total or total == previous:
                continue
            if params.get("turnId") != current:
                return False
            observed.add(current)
            previous = total
        elif method == "turn/completed" and params["turn"]["id"] not in observed:
            return False
    return bool(observed)


def measurement(trial, index, assignment):
    row = record(trial, index, assignment)
    verified, turns, history = turn_evidence(trial)
    if not verified:
        if row["status"] == "correct":
            row["status"] = "unresolved"
            row["failure_reasons"] = [UNVERIFIED_CONFIGURATION]
            # Only a correct attempt can have recovered from a failed handoff.
            row["handoffs"] = handoffs(row)
        else:
            row["failure_reasons"].append(UNVERIFIED_CONFIGURATION)
        row["timing"]["end_to_end_seconds"] = None
    row["turns"] = [
        {
            "model": safe_setting(model, MODEL_PATTERN),
            "effort": safe_setting(effort, EFFORT_PATTERN),
        }
        for model, effort in turns
    ]
    row["verified"] = verified
    observed = row["observed_choices"]["wake_up"]
    row["wake_up_observed"] = bool(observed) if observed is not None else None
    events, _ = read_events(trial / "events.jsonl")
    conversation = original_conversation(events)
    waits = row["observed_waits"]
    if waits["terminal_polls"] is not None:
        # The stream can miss polls that a script made.
        waits["terminal_polls"] = max(
            waits["terminal_polls"], scripted_polls(trial, conversation)
        )
    usage = row["usage"]
    # Luna’s reference rates do not apply to the new cohort.
    usage.pop("estimated_api_equivalent_usd")
    usage.pop("pricing_usd_per_million_tokens")
    if not verified or not usage_covers_every_turn(history):
        usage.update(usage_missing=True, model_requests=None)
    cached, uncached = usage["cached_input_tokens"], usage["uncached_input_tokens"]
    usage["input_tokens"] = (
        cached + uncached if None not in (cached, uncached) else None
    )
    checked = read_check(trial, literal=True)
    row["waiting"] = (
        waiting(trial, conversation, checked.get("available_at_ns"))
        if row["strategy"] == "native"
        else None
    )
    row["response_seconds"] = (
        (checked["attempts"][0]["written_at_ns"] - checked["available_at_ns"]) / 1e9
        if row["status"] == "correct"
        else None
    )
    return row


def export(directory, output):
    plan = json.loads((directory / "plan.json").read_text())
    rows = frozen_schedule(plan)
    config = public_configuration(plan["configuration"])
    config["prompts"] = {key: config["prompts"][key] for key in STRATEGIES}
    trials = []
    for index, row in enumerate(rows, 1):
        trial = trial_directory(directory, index, row["strategy"])
        if trial.exists():
            trials.append(measurement(trial, index, row))
    report = {
        "configuration": config,
        "assignments": rows,
        "environment_stops": environment_stops(directory),
        "reconciliation": count_outcomes(trials, len(rows)),
        "trials": trials,
    }
    write_json(output, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seed", type=int, default=101)
    parser.add_argument("--seconds", type=int, default=120)
    parser.add_argument("--export", type=Path)
    parser.add_argument("--model", choices=list(SCHEDULE_EFFORT))
    args = parser.parse_args()
    if args.export:
        export(args.directory, args.export)
    else:
        run(args.directory, args.seed, args.seconds, args.model)
