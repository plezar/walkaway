"""Run one isolated GPT-6.3 Astra Persistent pair or export its saved evidence."""

import argparse
import json
import subprocess
from pathlib import Path

from .comparison import public_configuration, record
from .environment import EnvironmentDrift, launch
from .evidence import read_check, read_events
from .measure import original_conversation
from .native_trial import ASTRA, PERSISTENT, comparison_prompt
from .stage import assignments, configuration, run_stage, save_failure, trial_directory
from .storage import read_json, write_json
from .transcript import transcripts

STRATEGIES = ("native", "walkaway")


def settings(frozen=None):
    return {
        **configuration(frozen),
        "model": ASTRA,
        "effort": PERSISTENT,
        "prompts": {strategy: comparison_prompt(strategy) for strategy in STRATEGIES},
    }


def schedule(seed, seconds):
    if type(seconds) is not int or seconds <= 0:
        raise ValueError("Expected a positive duration in seconds")
    return assignments(seed, (seconds,), strategies=STRATEGIES, blocks=1)


def contexts_for(trial, conversation):
    """A rollout can repeat context, but must agree each time it does."""
    contexts = {}
    for path in transcripts(trial):
        with path.open() as stream:
            meta = json.loads(next(stream))
            if meta["type"] != "session_meta" or meta["payload"]["id"] != conversation:
                continue
            for line in stream:
                entry = json.loads(line)
                if entry["type"] != "turn_context":
                    continue
                context = entry["payload"]
                turn = context["turn_id"]
                mode = (context.get("model"), context.get("effort"))
                if contexts.setdefault(turn, mode) != mode:
                    raise ValueError("Conflicting turn settings")
    return contexts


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
        for message in history:
            if message.get("method") == "turn/started":
                started.append(message["params"]["turn"]["id"])
            elif message.get("method") == "turn/completed":
                ended.append(message["params"]["turn"]["id"])
        contexts = contexts_for(trial, conversation)
        turns = [contexts.get(turn, (None, None)) for turn in started]
        observed = read_json(trial / "observation.json") or {}
        launched = read_json(trial / "trial.json") or {}
        required = {
            "model": ASTRA,
            "reasoning_effort": PERSISTENT,
            "subscription": True,
        }
        if any(launched.get(k) != v for k, v in required.items()):
            complete = False
        verified = (
            complete
            and observed.get("events") == len(events)
            and bool(started)
            and all(started)
            and started == ended == list(contexts)
            and all(mode == (ASTRA, PERSISTENT) for mode in turns)
            and not any(m.get("method") == "model/rerouted" for m in history)
        )
        return verified, turns, history
    except (OSError, StopIteration, ValueError, KeyError, TypeError, AttributeError):
        return False, [], []


def attempt(trial, seconds, strategy, frozen):
    try:
        launch(trial, seconds, strategy, literal=True, frozen=frozen)
    except EnvironmentDrift:
        raise
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        save_failure(trial, error)
        phase = "observer" if (trial / "trial.json").exists() else "preflight"
        raise ValueError(
            f"{trial.name}: {phase} failed, inspect private evidence"
        ) from error
    verified, _, _ = turn_evidence(trial)
    if not verified:
        raise ValueError(f"{trial.name}: unverifiable Astra Persistent turn")


def run(directory, seed, seconds):
    run_stage(
        directory,
        seed,
        seconds,
        attempt,
        settings,
        (seconds,),
        schedule=schedule(seed, seconds),
    )


def covered(history):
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
            row["failure_reasons"] = ["unverified_configuration"]
        else:
            row["failure_reasons"].append("unverified_configuration")
        row["timing"]["end_to_end_seconds"] = None
    row["turns"] = [
        {
            "model": ASTRA if model == ASTRA else None,
            "effort": PERSISTENT if effort == PERSISTENT else None,
        }
        for model, effort in turns
    ]
    row["verified"] = verified
    observed = row["observed_choices"]["wake_up"]
    row["wake_up_observed"] = bool(observed) if observed is not None else None
    usage = row["usage"]
    usage.pop("estimated_api_equivalent_usd")
    usage.pop("pricing_usd_per_million_tokens")
    if not verified or not covered(history):
        usage.update(usage_missing=True, model_requests=None)
    cached, uncached = usage["cached_input_tokens"], usage["uncached_input_tokens"]
    usage["input_tokens"] = (
        cached + uncached if None not in (cached, uncached) else None
    )
    checked = read_check(trial, literal=True)
    row["response_seconds"] = (
        (checked["attempts"][0]["written_at_ns"] - checked["available_at_ns"]) / 1e9
        if row["status"] == "correct"
        else None
    )
    return row


def export(directory, output):
    plan = json.loads((directory / "plan.json").read_text())
    rows = schedule(plan["seed"], plan["assignments"][0]["seconds"])
    if rows != plan["assignments"]:
        raise ValueError("Pair differs from frozen plan")
    config = public_configuration(plan["configuration"])
    config["prompts"] = {key: config["prompts"][key] for key in STRATEGIES}
    trials = []
    for index, row in enumerate(rows, 1):
        trial = trial_directory(directory, index, row["strategy"])
        if trial.exists():
            trials.append(measurement(trial, index, row))
    report = {"configuration": config, "assignments": rows, "trials": trials}
    write_json(output, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seed", type=int, default=101)
    parser.add_argument("--seconds", type=int, default=120)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    if args.export:
        export(args.directory, args.export)
    else:
        run(args.directory, args.seed, args.seconds)
