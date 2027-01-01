"""Read when the agent issued each command from Codex's own private transcript.

The app-server stream stamps a command's start late. The transcript records the
tool call itself before Codex runs it, which bounds the real start from below.
"""

import json
import re
from datetime import datetime

STRING = r'"(?:[^"\\]|\\.)*"'
# Without escapes, single quotes hold exactly the text between them.
SINGLE_QUOTED = r"'[^'\\\n]*'"
# A script whose first and only action is one command given as a literal string.
# It saves the result in a variable or prints it at once. Any other spelling is
# no evidence and leaves the timing to the stream alone.
SINGLE_COMMAND = re.compile(
    r"\s*(?:(?:const|let|var)\s+\w+\s*=\s*|text\(\s*\(?\s*)"
    r"await\s+tools\.exec_command\(\{\s*"
    rf'(?:"?\w+"?\s*:\s*(?:{STRING}|\w+)\s*,\s*)*?'
    rf'"?cmd"?\s*:\s*({STRING}|{SINGLE_QUOTED})\s*[,}}]'
)

# Empty input only looks at a command that is still running.
POLL = re.compile(r"""tools\.write_stdin\(\{[^}]*\bchars"?\s*:\s*(?:""|'')""")
LOOP = re.compile(r"\b(?:for|while)\b")
# How a native agent waited, judged by its tool calls while the command ran.
WAITED_BY = (
    "single_poll",  # One invocation polled until the result, and nothing else.
    "poll_and_other_calls",  # One polled, and the model made other calls too.
    "repeated_polls",  # The model was asked again to go on polling.
    "blocking_call",  # The launching call returned only with the result.
    "no_poll",  # Other calls only, such as sleeps or looks at the file.
    "no_wait",  # The turn ended while the command was running.
    "unknown",
)


def _single_command(script):
    """The command a tool call ran, or None if it may have done anything else."""
    match = SINGLE_COMMAND.match(script)
    if not match or script.count("tools.") != 1 or script.count("await") != 1:
        return None
    if match[1].startswith("'"):
        return match[1][1:-1]
    try:
        return json.loads(match[1])
    except ValueError:
        return None


def _nanoseconds(timestamp):
    return round(datetime.fromisoformat(timestamp).timestamp() * 1000) * 1_000_000


def _lines(path):
    for line in path.read_text(errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and isinstance(entry.get("payload"), dict):
            yield entry


def _linked_calls(entries):
    """Link a command to the only tool call open when it completed."""
    calls = {}
    pending = {}
    for entry in entries:
        payload = entry["payload"]
        kind = payload.get("type")
        if kind in ("custom_tool_call", "function_call"):
            script = payload.get("input")
            pending[payload.get("call_id")] = (
                entry.get("timestamp"),
                _single_command(script) if isinstance(script, str) else None,
            )
        elif kind in ("custom_tool_call_output", "function_call_output"):
            pending.pop(payload.get("call_id"), None)
        elif kind == "item_completed" and len(pending) == 1:
            item = payload.get("item")
            [(issued, command)] = pending.values()
            if (
                isinstance(item, dict)
                and item.get("type") == "CommandExecution"
                and command is not None
            ):
                calls[item.get("id")] = {
                    "issued_at_ns": _nanoseconds(issued),
                    "command": command,
                }
    return calls


def transcripts(trial):
    return sorted((trial / "codex/sessions").glob("**/rollout-*.jsonl"))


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


def observed_modes(trial, conversation):
    """Every model and effort that a transcript still shows, even a damaged one."""
    modes = set()
    for path in transcripts(trial):
        entries = list(_lines(path))
        if entries and entries[0]["payload"].get("id") == conversation:
            modes.update(
                (entry["payload"].get("model"), entry["payload"].get("effort"))
                for entry in entries
                if entry.get("type") == "turn_context"
            )
    return modes


def scripted_polls(trial, conversation):
    """Count the tool calls whose script polls a running command.

    Codex reports a terminal interaction for only some of these polls, and for
    none in the short waits. One script can poll in a loop, so this is the number
    of calls and not of single looks.
    """
    count = 0
    for path in transcripts(trial):
        entries = list(_lines(path))
        if entries and entries[0]["payload"].get("id") == conversation:
            count += sum(
                entry["payload"].get("type") == "custom_tool_call"
                and bool(POLL.search(str(entry["payload"].get("input"))))
                for entry in entries
            )
    return count


def _script_of(payload):
    return str(payload.get("input") or payload.get("arguments") or "")


def _polls(payload):
    """Whether a tool call looks at a running command, in a script or by itself."""
    if payload.get("type") != "function_call":
        return bool(POLL.search(_script_of(payload)))
    if payload.get("name") != "write_stdin":
        return False
    try:
        return not json.loads(_script_of(payload)).get("chars")
    except (ValueError, AttributeError):
        return False


def _resumes(payload):
    """Whether a call only goes back to a script that is still running."""
    return payload.get("type") == "function_call" and payload.get("name") == "wait"


def _timeline(trial, conversation):
    """The tool calls, their returns and the first turn's end, with their times."""
    entries = next(
        (
            entries
            for path in transcripts(trial)
            if (entries := list(_lines(path)))
            and entries[0]["payload"].get("id") == conversation
        ),
        [],
    )
    calls = []
    returned = {}
    ended_at = None
    for entry in entries:
        payload = entry["payload"]
        kind = payload.get("type")
        if kind in ("custom_tool_call", "function_call"):
            calls.append((_nanoseconds(entry["timestamp"]), payload))
        elif kind in ("custom_tool_call_output", "function_call_output"):
            returned[payload.get("call_id")] = _nanoseconds(entry["timestamp"])
        elif kind == "task_complete" and ended_at is None:
            ended_at = _nanoseconds(entry["timestamp"])
    return calls, returned, ended_at


def waiting(trial, conversation, published_ns):
    """Say how the agent waited for a result published at this time.

    `calls` counts the tool calls after the launch that belong to the wait. Each
    is a separate model request. `polling_calls` counts those that polled,
    including the launch. A script that polls in a loop counts once, however
    often it looks.
    """
    try:
        calls, returned, ended_at = _timeline(trial, conversation)
    except (OSError, KeyError, TypeError, ValueError):
        calls, returned, ended_at = [], {}, None
    launch = next(
        (at for at, (_, p) in enumerate(calls) if "task.py start" in _script_of(p)),
        None,
    )
    if launch is None or published_ns is None:
        return {
            "waited_by": "unknown",
            "calls": None,
            "polling_calls": None,
            "looped": None,
        }
    first = calls[launch][1]
    # Polls and resumes belong to the wait even if the result appeared meanwhile.
    later = [
        payload
        for issued, payload in calls[launch + 1 :]
        if issued < published_ns or _polls(payload) or _resumes(payload)
    ]
    polling = [p for p in (first, *later) if _polls(p) or _resumes(p)]
    # Whether the launch alone held on until the result, if no call followed.
    held = returned.get(first.get("call_id"), published_ns) >= published_ns
    if ended_at is not None and ended_at < published_ns:
        waited_by = "no_wait"
    elif len(polling) > 1:
        waited_by = "repeated_polls"
    elif polling:
        alone = all(_polls(p) or _resumes(p) for p in later)
        waited_by = "single_poll" if alone else "poll_and_other_calls"
    elif later:
        waited_by = "no_poll"
    else:
        waited_by = "blocking_call" if held else "no_wait"
    looped = any(
        _polls(p) and bool(LOOP.search(_script_of(p))) for p in (first, *later)
    )
    return {
        "waited_by": waited_by,
        "calls": len(later),
        "polling_calls": len(polling),
        "looped": looped,
    }


def tool_calls(trial, conversation):
    """Return this Conversation's single-command tool calls by command item ID."""
    calls = {}
    for path in transcripts(trial):
        try:
            entries = list(_lines(path))
            if entries and entries[0]["payload"].get("id") == conversation:
                calls.update(_linked_calls(entries))
        except (OSError, TypeError, ValueError):
            # An unusable transcript leaves the timing to the stream alone.
            continue
    return calls
