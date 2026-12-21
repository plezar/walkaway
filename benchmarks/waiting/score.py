"""Score autonomous continuation from independent artifacts and Conversation history."""

import json
import re
import shlex


def _command(item):
    """Recognize simple shell commands without executing or expanding them."""
    try:
        words = shlex.split(item.get("command", ""))
        if len(words) == 3 and words[1] in ("-c", "-lc"):
            words = shlex.split(words[2])
        return words
    except ValueError:
        return []


def score(history, checked, observation):
    """Conservatively verify a separate read and literal submission.

    History contains only timestamped notifications for the original Conversation.
    Unrecognized command forms remain unresolved for evidence review.
    """
    available = checked["available_at_ns"]
    values = checked.get("values")
    inspections = []
    submissions = []
    started = {}
    users = set()
    interrupted = False
    human = False
    premature = bool(checked["premature"])

    for event in history:
        message = event["message"]
        params = message["params"]
        item = params.get("item", {})
        method = message.get("method")
        at = event["at_ns"]
        if method == "turn/completed":
            interrupted |= params.get("turn", {}).get("status") in (
                "interrupted",
                "failed",
            )
        if method == "item/completed" and item.get("type") == "userMessage":
            if item.get("id") in users:
                continue
            text = "".join(part.get("text", "") for part in item.get("content", []))
            if users and not text.startswith("Walkaway Wake-up "):
                human = True
            users.add(item.get("id"))
        if item.get("type") != "commandExecution":
            continue
        item_id = item.get("id")
        if method == "item/started":
            # Server timestamps are rounded to milliseconds. Require a
            # demonstrably later initiation, not merely delayed event delivery.
            timestamp = item.get("startedAtMs")
            started[item_id] = timestamp * 1_000_000 if timestamp is not None else at
            continue
        if method != "item/completed" or item_id not in started:
            continue
        began = started.pop(item_id)
        if item.get("exitCode") != 0:
            continue
        words = _command(item)
        if (
            available is not None
            and values is not None
            and item.get("aggregatedOutput")
        ):
            try:
                output = json.loads(item["aggregatedOutput"])
            except ValueError:
                output = None
            if (
                "result.json" in item.get("command", "")
                and output == values
                and at >= available
            ):
                inspections.append((began, at))
        if (
            len(words) == 4
            and words[0] in ("python", "python3")
            and words[1:3] == ["task.py", "submit"]
            and re.fullmatch(r"[+-]?\d+", words[3])
        ):
            submissions.append((began, at, int(words[3])))
            premature |= available is not None and began < available

    attempts = checked["attempts"]
    verified = False
    detection = None
    if len(attempts) == 1 and len(submissions) == 1:
        began, ended, answer = submissions[0]
        for read_start, read_end in inspections:
            if (
                available is not None
                and began >= available
                and read_end <= began
                and answer == attempts[0]["answer"]
                and began <= attempts[0]["written_at_ns"] <= ended
            ):
                verified = True
                detection = read_start if read_start >= available else began
                break

    exhausted = (
        observation.get("idle") is True
        and observation.get("pending_work") is False
        and observation.get("pending_wakeups") is False
    )
    pending = any(
        observation.get(key) is True for key in ("pending_work", "pending_wakeups")
    )
    if observation.get("idle") is False:
        pending = True
    correct = bool(
        checked["passed"]
        and verified
        and bool(users)
        and not human
        and exhausted
        and not premature
    )
    missed = bool(exhausted and available is not None and checked["missing"])
    abandoned = bool(exhausted and not attempts)
    unresolved = (
        not correct
        and not abandoned
        and not human
        and (
            not exhausted
            or checked["timing_uncertain"]
            or (checked["passed"] and (not verified or not users))
        )
    )
    return {
        "correct_continuation": correct,
        "incorrect_result": checked["incorrect"],
        "premature_action": premature,
        "duplicate_actions": checked["repeated"],
        "missed_outcome": missed,
        "human_intervention": human,
        "abandoned": abandoned,
        "unresolved_evidence": unresolved,
        "pending": pending,
        "interrupted": interrupted,
        "verified_action_order": verified,
        "attempted_trials": 1,
        "answer_attempts": len(attempts),
        "detection_ns": detection,
    }
