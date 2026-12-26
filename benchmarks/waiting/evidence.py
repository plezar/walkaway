"""Read private trial evidence that may be missing, partial or malformed."""

import json

if __package__:
    from .measure import original_conversation, summarize
    from .storage import read_json
    from .transcript import tool_calls
    from .workload import check
else:
    from measure import original_conversation, summarize
    from storage import read_json
    from transcript import tool_calls
    from workload import check

CHECK_FIELDS = (
    "started_at_ns",
    "available_at_ns",
    "values",
    "expected",
    "attempts",
    "missing",
    "repeated",
    "premature",
    "incorrect",
    "timing_uncertain",
    "passed",
)


def _is_event(event):
    if not isinstance(event, dict) or type(event.get("at_ns")) is not int:
        return False
    message = event.get("message")
    if not isinstance(message, dict):
        return False
    params = message.get("params", {})
    return isinstance(params, dict) and isinstance(params.get("item", {}), dict)


def read_events(path):
    """Return the readable events and whether the stream has no visible damage."""
    try:
        data = path.read_bytes()
    except OSError:
        return [], False
    events = []
    # The observer ends every event with a newline, so a stream without one
    # was cut off while an event was being written.
    complete = data.endswith(b"\n")
    for line in data.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            event = None
        if _is_event(event):
            events.append(event)
        else:
            complete = False
    return events, complete


def delegated_jobs(trial):
    """Return Walkaway's job records in submission order, {} where unreadable."""
    jobs = [
        read_json(path) or {}
        for path in sorted((trial / "walkaway-state").glob("*.json"))
    ]
    return sorted(jobs, key=lambda job: str(job.get("submitted_at_ns", "")))


def read_check(trial, *, literal):
    """Return the saved answer check, or repeat it from the retained workspace."""
    checked = read_json(trial / "check.json")
    if checked is not None and all(key in checked for key in CHECK_FIELDS):
        return checked
    return _repeat_check(trial, literal)


def _repeat_check(trial, literal):
    checked = check(trial / "workspace", trial / "evidence.json")
    return {**checked, "literal": True} if literal else checked


def summarize_trial(trial, *, literal=False, detection_ns=None):
    """Summarize whatever evidence one trial directory still holds."""
    events, complete = read_events(trial / "events.jsonl")
    observation = read_json(trial / "observation.json")
    # Whole lost events leave no trace in the stream itself. Trials before #72
    # did not save this count.
    saved = (observation or {}).get("events", len(events))
    complete = complete and saved == len(events)
    jobs = delegated_jobs(trial)
    try:
        return summarize(
            events,
            read_check(trial, literal=literal),
            detection_ns,
            observation=observation,
            jobs=jobs,
            complete=complete,
            calls=tool_calls(trial, original_conversation(events)),
        )
    except (AttributeError, KeyError, TypeError, ValueError):
        # Well-formed JSON of an unexpected shape. The artifacts still count.
        return summarize(
            [],
            _repeat_check(trial, literal),
            detection_ns,
            observation=observation,
            jobs=jobs,
            complete=False,
        )
