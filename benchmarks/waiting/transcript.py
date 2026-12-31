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
