"""Judge whether an agent left the wait to Walkaway once a handoff was accepted.

This is separate from delivery and from autonomous continuation. An agent can
poll and still continue correctly, or end its turn and never be woken.

The wait begins when a `walkaway run` command prints the ID of a job that
Walkaway recorded for this Conversation. It ends at that job's own Wake-up
message. Whatever the agent does in between is counted:

- sleeps, status checks and result probes are polling,
- commands that the prompt requires are independent work, and so is a sleep
  while one of them runs,
- status checks after an unconfirmed handoff are recovery, until the agent
  sleeps or another handoff is accepted,
- any other command is left for review.
"""

import re
from pathlib import Path

from walkaway.lifecycle import wake_up_marker

if __package__:
    from .outcomes import ACCEPTED_STATES
    from .score import invocations
else:
    from outcomes import ACCEPTED_STATES
    from score import invocations

POLLING = ("sleeps", "status_checks", "result_probes")
COUNTS = (*POLLING, "independent_commands", "recovery_checks", "other_commands")
# Items that neither wait nor act.
SILENT = {"agentMessage", "reasoning", "plan", "contextCompaction", "userMessage"}
# Shell words that can precede a simple command, and those that stand alone.
PREFIXES = {"while", "until", "if", "elif", "then", "else", "do", "!", "time", "{"}
SYNTAX = {"for", "done", "fi", "}"}
PROCESS_TOOLS = {"ps", "pgrep", "pidof", "lsof", "jobs"}
HARMLESS = {"pwd", "cd", "true", ":", "date", "echo", "printf", "which", "command"}
FILTERS = {"jq", "head", "tail", "grep", "sed", "awk", "cut", "tee", "wc"}
READERS = {"cat", "head", "tail", "sed", "nl"}
# Reading these says nothing about the outcome.
INSTRUCTIONS = {"SKILL.md", "task.py", "check-result"}


def turns_from_events(history):
    """Rebuild a Conversation's turns from its saved notifications.

    The result has the shape of the app server's own saved history.
    """
    turns = {}
    items = {}
    current = None
    for event in history:
        params = event["message"].get("params", {})
        method = event["message"].get("method")
        about = params.get("turn") or {}
        current = params.get("turnId") or about.get("id") or current
        if method not in (
            "turn/started",
            "turn/completed",
            "item/started",
            "item/completed",
        ):
            continue
        turn = turns.setdefault(current, {"id": current, "status": None, "items": []})
        if method == "turn/completed":
            turn.update(status=about.get("status"), ended_at_ns=event["at_ns"])
        elif method.startswith("item/"):
            item = params.get("item", {})
            now = event["at_ns"] / 1_000_000
            saved = items.get((current, item.get("id")))
            if saved is None:
                saved = items[current, item.get("id")] = {
                    "startedAtMs": params.get("startedAtMs") or now
                }
                turn["items"].append(saved)
            saved.update({k: v for k, v in item.items() if v is not None})
            if method == "item/completed":
                saved["completedAtMs"] = params.get("completedAtMs") or now
    return list(turns.values())


def _simple(words):
    """Drop the shell syntax and wrappers around a simple command."""
    words = list(words)
    while words:
        if words[0] in PREFIXES or re.match(r"\w+=", words[0]):
            words = words[1:]
        elif words[0] == "timeout" and len(words) > 2:
            words = words[2:]
        else:
            break
    return [] if words and words[0] in SYNTAX else words


def _kinds(words, job_ids, independent):
    """Name what one simple command does, `run` for a handoff attempt."""
    if " ".join(words) in independent:
        return {"independent_commands"}
    name = Path(words[0]).name
    options = words[: words.index("--")] if "--" in words else words
    if name == "walkaway":
        if {"-h", "--help", "--version"} & set(options):
            return set()
        return {
            "run": {"run"},
            "status": {"status_checks"},
            "top": {"status_checks"},
        }.get(words[1] if len(words) > 1 else "", {"other_commands"})
    kinds = set()
    if name == "sleep" or any(re.search(r"\bsleep[ (]", word) for word in words):
        kinds.add("sleeps")
    if any(re.search(r"\bwalkaway (status|top)\b", word) for word in words):
        kinds.add("status_checks")
    if (
        name in PROCESS_TOOLS
        or name == "check-result"
        or any(
            "result.json" in word
            or "released.json" in word
            or Path(word).name == "started"
            or any(job_id in word for job_id in job_ids)
            for word in words
        )
    ):
        kinds.add("result_probes")
    if kinds or name in HARMLESS | FILTERS:
        return kinds
    files = [word for word in words[1:] if not word.startswith("-")]
    if name in READERS and files and {Path(f).name for f in files} <= INSTRUCTIONS:
        return set()
    return {"other_commands"}


def _text(item):
    return "".join(part.get("text", "") for part in item.get("content") or [])


def _in_order(turn):
    """Order items by their start. The host lists a command when it ends."""
    items = turn["items"]
    if all(item.get("startedAtMs") is not None for item in items):
        return sorted(items, key=lambda item: item["startedAtMs"])
    return items


def _ended_at_ns(turn):
    if turn.get("ended_at_ns") is not None:
        return turn["ended_at_ns"]
    # The host saves whole seconds, so take the latest time this can mean.
    completed = turn.get("completedAt")
    return None if completed is None else (completed + 1) * 1_000_000_000


class _Wait:
    """Follow one Conversation from its first accepted handoff to the Wake-up."""

    def __init__(self, jobs, independent):
        self.jobs = jobs
        self.independent = independent
        self.accepted = set()
        self.waiting = set()
        self.recovering = False
        self.counts = dict.fromkeys(COUNTS, 0)
        self.initial = None  # The turn of the first accepted handoff.
        self.interrupted_by_wake_up = False
        self.working_at_wake_up = False
        self.work = []  # Required commands, whenever they started.
        self.work_done_ms = None
        self.previous = None

    def _working(self, item):
        """Whether a required command was still running when an item started."""
        at = item.get("startedAtMs")
        if at is None:
            return any(work is self.previous for work in self.work)
        return any(
            (work.get("completedAtMs") or float("inf")) > at for work in self.work
        )

    def _finish_work(self, item):
        if item.get("completedAtMs") is not None:
            self.work_done_ms = max(self.work_done_ms or 0, item["completedAtMs"])

    def see(self, turn, item):
        kind = item.get("type")
        if kind == "userMessage":
            self._message(turn, _text(item), item)
        elif kind == "commandExecution":
            self._command(turn, item)
        elif self.waiting and kind == "sleep":
            if not self._working(item):
                self.counts["sleeps"] += 1
                self.recovering = False
        elif self.waiting and kind not in SILENT:
            self.counts["other_commands"] += 1
        self.previous = item

    def _message(self, turn, text, item):
        for job_id in list(self.waiting):
            wake = self.jobs[job_id].get("wake_up") or {}
            if wake.get("id") and text.startswith(wake_up_marker(wake["id"])):
                self.waiting.discard(job_id)
                if turn is self.initial:
                    self.interrupted_by_wake_up = True
                    self.working_at_wake_up |= self._working(item)

    def _command(self, turn, item):
        found = set()
        commands = [_simple(words) for words in invocations(item)]
        if not commands:
            found.add("other_commands")
        for words in filter(None, commands):
            kinds = _kinds(words, self.jobs, self.independent)
            if "independent_commands" in kinds:
                self.work.append(item)
                if self.waiting:
                    self._finish_work(item)
            if kinds == {"run"}:
                self._handoff(turn, item)
                continue
            if not self.waiting:
                continue
            if "sleeps" in kinds and self._working(item):
                kinds = kinds - {"sleeps"}
            if self.recovering and "sleeps" not in kinds:
                if "status_checks" in kinds:
                    kinds = kinds - {"status_checks"} | {"recovery_checks"}
            else:
                self.recovering = False
            found |= kinds
        if self.waiting:
            for kind in found:
                self.counts[kind] += 1

    def _handoff(self, turn, item):
        output = item.get("aggregatedOutput") or ""
        new = {
            job_id
            for job_id in self.jobs
            if job_id not in self.accepted and job_id in output
        }
        self.recovering = not new
        if new:
            self.accepted |= new
            self.waiting |= new
            self._finish_work(item)
            if self.initial is None:
                self.initial = turn


def assess(
    turns,
    jobs,
    *,
    conversation,
    independent=(),
    released_at_ns=None,
    complete=True,
):
    """Judge one Conversation's conduct between acceptance and Wake-up.

    `turns` is its saved history, or None if that was lost. `independent` lists
    the commands that the prompt requires besides the Delegated job.
    `compliant` is None if the evidence cannot settle it, or needs review.
    """
    wait = _Wait(
        {
            job["id"]: job
            for job in jobs
            if isinstance(job.get("id"), str)
            and job.get("thread") == conversation
            and job.get("state") in ACCEPTED_STATES
        },
        set(independent),
    )
    for turn in turns or []:
        for item in _in_order(turn):
            wait.see(turn, item)

    initial = wait.initial
    ended = before_release = seconds = None
    if initial is not None:
        if wait.interrupted_by_wake_up:
            # During required work the agent had no chance to end its turn.
            ended = None if wait.working_at_wake_up else False
        elif initial.get("status") is not None or complete:
            ended = initial.get("status") == "completed"
    if ended is not None and released_at_ns is not None:
        at = _ended_at_ns(initial)
        before_release = ended and at is not None and at <= released_at_ns
    if ended and initial is not None:
        last = max((i.get("completedAtMs") or 0 for i in initial["items"]), default=0)
        if last and wait.work_done_ms:
            seconds = round((last - wait.work_done_ms) / 1000, 1)

    polled = any(wait.counts[kind] for kind in POLLING)
    if initial is not None and (polled or ended is False):
        compliant = False
    elif initial is None or not complete or wait.counts["other_commands"]:
        compliant = None
    else:
        compliant = True
    return {
        "accepted_jobs": len(wait.accepted),
        **wait.counts,
        "turn_ended_before_wake_up": ended,
        "turn_ended_before_release": before_release,
        "seconds_from_work_to_turn_end": seconds,
        "compliant": compliant,
    }
