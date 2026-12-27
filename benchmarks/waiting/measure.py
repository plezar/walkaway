"""Summarize native trial counters and outcome timing without retaining raw messages."""

from pathlib import Path

if __package__:
    from .delegation import assess, turns_from_events
    from .score import conversation_error, exhausted, invocations, score
else:
    from delegation import assess, turns_from_events
    from score import conversation_error, exhausted, invocations, score

COUNTERS = (
    "inputTokens",
    "cachedInputTokens",
    "outputTokens",
    "totalTokens",
    "cacheWriteInputTokens",
)
RATES = {
    "uncached_input": 0.10,
    "cached_input": 0.01,
    "cache_write_input": 0.125,
    "output": 0.50,
}


def usage(snapshots):
    """Account for distinct cumulative snapshots from a fresh Conversation."""
    previous = dict.fromkeys(COUNTERS, 0)
    contexts = []
    gaps = False
    increments = []
    for snapshot in snapshots:
        total = snapshot.get("total") or {}
        if any(key not in total or not isinstance(total[key], int) for key in COUNTERS):
            gaps = True
            continue
        delta = {key: total[key] - previous[key] for key in COUNTERS}
        if not any(delta.values()):
            continue
        last = snapshot.get("last") or {}
        if any(delta[key] != last.get(key) or delta[key] < 0 for key in COUNTERS):
            gaps = True
        increments.append({key: total[key] for key in COUNTERS})
        contexts.append(last.get("inputTokens"))
        previous = total
    if not contexts:
        return {"usage_missing": True, "total_tokens": None, "model_requests": None}
    cached = previous["cachedInputTokens"]
    writes = previous["cacheWriteInputTokens"]
    uncached = previous["inputTokens"] - cached
    output = previous["outputTokens"]
    cost = (
        (uncached - writes) * RATES["uncached_input"]
        + cached * RATES["cached_input"]
        + writes * RATES["cache_write_input"]
        + output * RATES["output"]
    ) / 1_000_000
    return {
        "usage_missing": gaps,
        "total_tokens": previous["totalTokens"],
        "cached_input_tokens": cached,
        "uncached_input_tokens": uncached,
        "cache_write_input_tokens": writes,
        "output_tokens": output,
        "model_requests": None if gaps else len(contexts),
        "observed_usage_increments": len(contexts),
        "cumulative_snapshots": increments,
        "request_input_tokens": contexts,
        "context_growth_tokens": contexts[-1] - contexts[0]
        if contexts[-1] is not None and contexts[0] is not None
        else None,
        "estimated_api_equivalent_usd": cost,
        "pricing_usd_per_million_tokens": RATES,
    }


def timing(start_ns, available_ns, detection_ns, answer_ns):
    """Use a verified post-publication agent action as the detection proxy."""
    seconds = 1_000_000_000
    detected = (
        detection_ns is not None
        and available_ns is not None
        and detection_ns >= available_ns
    )
    return {
        "workload_seconds": (available_ns - start_ns) / seconds
        if start_ns is not None and available_ns is not None
        else None,
        "detection_seconds": (detection_ns - available_ns) / seconds
        if detected
        else None,
        "execution_seconds": (answer_ns - detection_ns) / seconds
        if detected and answer_ns is not None and answer_ns >= detection_ns
        else None,
    }


def observed_choices(notifications):
    """Retain observable waiting mechanisms without exporting raw commands."""
    counts = dict.fromkeys(
        ("sleep", "walkaway_run", "walkaway_status", "command_execution", "wake_up"), 0
    )
    for event in notifications:
        item = event["params"].get("item", {})
        if (
            event.get("method") == "item/completed"
            and item.get("type") == "userMessage"
        ) and any(
            part.get("text", "").startswith("Walkaway Wake-up ")
            for part in item.get("content", [])
        ):
            counts["wake_up"] += 1
        if event.get("method") != "item/started":
            continue
        if item.get("type") == "sleep":
            counts["sleep"] += 1
        elif item.get("type") == "commandExecution":
            counts["command_execution"] += 1
            for words in invocations(item):
                options = words[: words.index("--")] if "--" in words else words
                if (
                    Path(words[0]).name == "walkaway"
                    and words[1:2] in (["run"], ["status"])
                    and not {"-h", "--help"} & set(options)
                ):
                    counts[f"walkaway_{words[1]}"] += 1
    return counts


def observed_waits(notifications):
    """Count how the agent waited on its own, whatever it was assigned.

    A sleep counts even if only its end was seen, unlike in `observed_choices`.
    """
    sleeps = {}
    polls = 0
    for event in notifications:
        params = event["params"]
        item = params.get("item", {})
        if item.get("type") == "sleep":
            sleeps[item.get("id")] = item
        elif event.get("method") == "item/commandExecution/terminalInteraction":
            # Codex sends empty input to look at a command that is still running.
            polls += params.get("stdin") == ""

    def seconds(milliseconds):
        return None if None in milliseconds else sum(milliseconds) / 1000

    return {
        "sleeps": len(sleeps),
        "requested_sleep_seconds": seconds(
            [item.get("durationMs") for item in sleeps.values()]
        ),
        # Shorter than requested if a Wake-up interrupted a sleep.
        "slept_seconds": seconds([_elapsed(item) for item in sleeps.values()]),
        "terminal_polls": polls,
    }


def _elapsed(item):
    stamps = item.get("completedAtMs"), item.get("startedAtMs")
    return None if None in stamps else stamps[0] - stamps[1]


def original_conversation(events):
    """The Conversation the harness started, or None if its start was not saved."""
    return next(
        (
            event["message"]["result"]["thread"]["id"]
            for event in events
            if "instructionSources" in (event["message"].get("result") or {})
        ),
        None,
    )


def summarize(
    events,
    checked,
    detection_ns=None,
    *,
    observation=None,
    jobs=(),
    complete=True,
    calls=None,
):
    """Summarize usage, timing and independently scored continuation."""
    thread_id = original_conversation(events)
    complete = complete and thread_id is not None
    history = [
        event
        for event in events
        if thread_id is not None
        and event["message"].get("params", {}).get("threadId") == thread_id
    ]
    notifications = [event["message"] for event in history]
    outcome = score(
        history,
        checked,
        observation or {},
        jobs,
        conversation=thread_id,
        complete=complete,
        calls=calls,
    )
    if detection_ns is None:
        detection_ns = outcome["detection_ns"]
    snapshots = [
        event["params"]["tokenUsage"]
        for event in notifications
        if event.get("method") == "thread/tokenUsage/updated"
    ]
    counters = usage(snapshots)
    confirmed = exhausted(observation or {})
    if not (complete and confirmed) or outcome["cut_off"]:
        # Later requests may be missing, or the usage limit prevented them, so
        # these totals are lower bounds.
        counters.update(usage_missing=True, model_requests=None)
    choices = observed_choices(notifications)
    waits = observed_waits(notifications)
    attempts = checked["attempts"]
    answer_ns = attempts[0]["written_at_ns"] if len(attempts) == 1 else None
    return {
        "usage": counters,
        "outcome": outcome,
        # Judged apart from the outcome, which it never changes.
        "delegation": assess(
            turns_from_events(history),
            jobs,
            conversation=thread_id,
            released_at_ns=checked["available_at_ns"],
            complete=complete,
        ),
        "event_stream_complete": complete,
        "observation_complete": confirmed,
        "conversation_error": conversation_error(observation or {}),
        "observed_choices": choices if complete else dict.fromkeys(choices),
        "observed_waits": waits if complete else dict.fromkeys(waits),
        "timing": timing(
            checked["started_at_ns"],
            checked["available_at_ns"],
            detection_ns,
            answer_ns,
        ),
        "turns_completed": sum(
            event.get("method") == "turn/completed" for event in notifications
        )
        if complete
        else None,
        "answer_check": {
            key: checked[key]
            for key in (
                "expected",
                "missing",
                "repeated",
                "premature",
                "incorrect",
                "timing_uncertain",
                "passed",
            )
        },
        "answers": [attempt["answer"] for attempt in attempts],
    }


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--detection-ns",
        type=int,
        help="Manually verified first outcome-driven action timestamp",
    )
    args = parser.parse_args()
    if __package__:
        from .evidence import summarize_trial
    else:
        from evidence import summarize_trial
    summary = summarize_trial(args.directory, detection_ns=args.detection_ns)
    metadata = args.directory / "trial.json"
    if metadata.exists():
        summary["assignment"] = json.loads(metadata.read_text())
    print(json.dumps(summary, indent=2))
