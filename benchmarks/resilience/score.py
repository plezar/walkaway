"""Judge one disruption trial from job records, history and saved actions.

A trial is correct, failed or unresolved. Unresolved is not a failure: either
the wait was still open or the evidence cannot settle what happened.
"""

import json
import re
from pathlib import Path

from benchmarks.waiting.delegation import assess
from benchmarks.waiting.score import WAKE_UP_PREFIX, WakeUps, invocations
from benchmarks.waiting.storage import read_json
from walkaway.lifecycle import is_outstanding

from .trial import HOLD_COMMAND

FAILURES = (
    "human_intervention",
    "misrouted_wake_up",
    "repeated_wake_up",
    "premature_wake_up",
    "premature_action",
    "duplicate_action",
    "wrong_action",
    "missing_action",
)
UNCERTAINTIES = (
    "incomplete_observation",
    "waiting",
    "unmatched_wake_up",
    "no_wake_up",
    "unverified_inspection",
)


def saved_jobs(trial):
    paths = sorted((trial / "walkaway-state").glob("*.json"))
    return [job for job in map(read_json, paths) if job]


def saved_actions(workspace):
    actions = []
    for path in (workspace / "actions").glob("*.json"):
        action = read_json(path) or {}
        actions.append({**action, "at_ns": path.stat().st_mtime_ns})
    return sorted(actions, key=lambda action: action["at_ns"])


def text_of(item):
    return "".join(part.get("text", "") for part in item.get("content", []))


def inspects(output, published):
    """Whether a command's output shows the outcome that has to be acted on."""
    if published["exit_code"]:
        code = published["exit_code"]
        return bool(re.search(rf'(exit status |"exit_code": ?){code}\b', output or ""))
    return bool(published["value"]) and published["value"] in (output or "")


def acts(item, action):
    """Whether a command carries the literal answer of a saved action."""
    wanted = ["task.py", action.get("kind"), str(action.get("value"))]
    return any(
        Path(words[0]).name.startswith("python") and words[1:] == wanted
        for words in invocations(item)
    )


def judge(saved, turns, jobs, actions, *, name, ended):
    """Score one Conversation. `turns` is its own complete saved history."""
    thread, published = saved["thread"], saved["published"]
    items = [(turn["id"], item) for turn in turns or [] for item in turn["items"]]
    users = [(turn, text_of(i)) for turn, i in items if i["type"] == "userMessage"]
    messages = [(turn, text) for turn, text in users if text.startswith(WAKE_UP_PREFIX)]
    own = [job for job in jobs if job.get("thread") == thread]
    shown = " ".join(text for _, text in messages)
    wake_ups = WakeUps(
        thread,
        [
            job
            for job in jobs
            if job in own or (job.get("wake_up") or {}).get("id", "\0") in shown
        ],
    )
    for turn, text in messages:
        wake_ups.receive(text, turn)
    wake_ups.finish(turns is not None)

    commands = [
        item
        for _, item in items
        if item["type"] == "commandExecution" and item.get("exitCode") == 0
    ]
    released = published.get("at_ns")
    expects_action = name != "missing"
    if published.get("exit_code"):
        wanted = ("report-failure", published["exit_code"])
    else:
        wanted = ("submit", published.get("value"))
    inspected = verified = False
    if released is not None:
        for item in commands:
            if inspected and len(actions) == 1 and acts(item, actions[0]):
                verified = True
            # The outcome has to be read by an earlier, separate command.
            inspected |= inspects(item.get("aggregatedOutput"), published)

    flags = {
        "human_intervention": len(users) - len(messages) > 1,
        "misrouted_wake_up": wake_ups.misrouted,
        "repeated_wake_up": len(messages) > 1,
        "premature_wake_up": bool(messages) and not expects_action,
        "premature_action": any(
            released is None or not expects_action or action["at_ns"] < released
            for action in actions
        ),
        "duplicate_action": len(actions) > 1,
        "wrong_action": expects_action
        and any((a.get("kind"), a.get("value")) != wanted for a in actions),
        "missing_action": expects_action and ended == "settled" and not actions,
        "incomplete_observation": ended == "interrupted" or turns is None,
        "waiting": any(map(is_outstanding, own)),
        "unmatched_wake_up": wake_ups.unmatched,
        "no_wake_up": expects_action and not messages,
        "unverified_inspection": bool(expects_action and actions and not verified),
    }
    status = (
        "failed"
        if any(flags[key] for key in FAILURES)
        else "unresolved"
        if any(flags[key] for key in UNCERTAINTIES)
        else "correct"
    )
    return {
        "job": {
            "accepted": len(own),
            "outcome": own[0]["state"] if len(own) == 1 else None,
            "exit_code_preserved": len(own) == 1
            and own[0].get("exit_code") == published.get("exit_code"),
        },
        "policy": (
            "waiting"
            if any(job.get("wake_up") is None for job in own)
            else "wake"
            if own
            else None
        ),
        "wake_ups": {
            "delivered": sum(
                (job.get("wake_up") or {}).get("state") == "delivered" for job in own
            ),
            "shown_in_original_conversation": len(messages),
        },
        # Judged apart from the status, which it never changes.
        "delegation": assess(
            turns,
            jobs,
            conversation=thread,
            independent=[HOLD_COMMAND] if name == "busy" else [],
            released_at_ns=released,
        ),
        "inspected": inspected,
        "actions": len(actions),
        "status": status,
        "reasons": [key for key, value in flags.items() if value],
    }


def observed_history(history, saved, index, trace):
    """Add when the harness saw the initial turn end to its saved history.

    The host itself saves only whole seconds.
    """
    turns = history.get(saved["thread"])
    ended = next(
        (
            entry["at_ns"]
            for entry in trace
            if entry["event"] == "turn_ended" and entry.get("conversation") == index
        ),
        None,
    )
    if not turns or ended is None:
        return turns
    return [{**turns[0], "ended_at_ns": ended}, *turns[1:]]


def summarize(trial, name):
    """Summarize one private trial directory without any raw content."""
    observation: dict = read_json(trial / "observation.json") or {
        "ended": "interrupted",
        "exercised": False,
        "conversations": [],
    }
    history = read_json(trial / "history.json") or {}
    jobs = saved_jobs(trial)
    ended = observation["ended"]
    trace = observation.get("trace", [])
    rows = [
        judge(
            saved,
            observed_history(history, saved, index, trace),
            jobs,
            saved_actions(trial / f"workspace-{index}"),
            name=name,
            ended=ended,
        )
        for index, saved in enumerate(observation["conversations"], 1)
    ]
    known = {saved["thread"] for saved in observation["conversations"]}
    stray = any(job.get("thread") not in known for job in jobs)
    expected = "unresolved" if name == "missing" else "correct"
    # An unresolved wait is the expected result only if nothing else is unclear.
    clear = all(row["reasons"] in ([], ["waiting"]) for row in rows)
    statuses = [row["status"] for row in rows]
    status = next(
        (s for s in ("failed", "unresolved") if s in statuses),
        "correct" if rows else "unresolved",
    )
    exercised = observation["exercised"] is True
    start = trace[0]["at_ns"] if trace else 0
    return {
        "scenario": name,
        "ended": ended,
        "exercised": exercised,
        "status": status,
        "as_expected": exercised and clear and not stray and status == expected,
        "stray_jobs": stray,
        "facts": observation.get("facts", {}),
        "conversations": rows,
        "trace": [
            {
                "seconds": round((entry["at_ns"] - start) / 1e9, 1),
                "event": entry["event"],
                "conversation": entry.get("conversation"),
            }
            for entry in trace
        ],
    }


def token_usage(trial):
    """The last cumulative count that the client saw for each Conversation."""
    totals = {}
    try:
        lines = (trial / "events.jsonl").read_text().splitlines()
    except FileNotFoundError:
        return None
    for line in lines:
        message = json.loads(line)["message"]
        if message.get("method") == "thread/tokenUsage/updated":
            params = message["params"]
            totals[params["threadId"]] = params["tokenUsage"]["total"]["totalTokens"]
    return sum(totals.values()) if totals else None
