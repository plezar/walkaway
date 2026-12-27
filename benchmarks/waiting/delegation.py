"""Judge whether an agent left the wait to Walkaway once a handoff was accepted.

This is separate from delivery and from autonomous continuation. An agent can
poll and still continue correctly, or end its turn and never be woken.

The wait begins when a `walkaway run` command prints the ID of a job that
Walkaway recorded for this Conversation. It ends at that job's own Wake-up
message. Whatever the agent does in between is counted:

- sleeps, status checks and result probes are polling,
- commands that the prompt requires are independent work, and so is a sleep
  while one of them runs,
- status checks after an unconfirmed handoff are recovery, until Walkaway has
  answered one, the agent sleeps, or a handoff is accepted,
- any other command is left for review.
"""

import re
from pathlib import Path

from walkaway.lifecycle import wake_up_marker

if __package__:
    from .outcomes import ACCEPTED_STATES
    from .score import invocations, message_text
else:
    from outcomes import ACCEPTED_STATES
    from score import invocations, message_text

POLLING = ("sleeps", "status_checks", "result_probes")
COUNTS = (*POLLING, "independent_commands", "recovery_checks", "other_commands")
# Items that neither wait nor act.
SILENT = {"agentMessage", "reasoning", "plan", "contextCompaction", "userMessage"}
# Shell words that can precede a simple command, and those that stand alone.
PREFIXES = {"while", "until", "if", "elif", "then", "else", "do", "!", "time", "{"}
SYNTAX = {"for", "done", "fi", "}"}
# Words that run the rest of the line, with any options of their own.
WRAPPERS = {"command", "env", "exec", "nohup", "timeout", "watch"}
PROCESS_TOOLS = {"ps", "pgrep", "pidof", "lsof", "jobs"}
HARMLESS = {"pwd", "cd", "true", ":", "date", "echo", "printf", "which", "command"}
# Harmless on piped input. What they say about a file depends on the file.
READERS = {"cat", "head", "tail", "nl", "cut", "tee", "wc"}
SEARCHES = {"jq", "grep", "rg", "sed", "awk"}  # Their first operand is a program.
# Reading these says nothing about the outcome.
INSTRUCTION_FILES = {"SKILL.md", "task.py", "check-result"}
EVIDENCE = re.compile(
    r"(result|released)\.json|walkaway-state|walkaway-\S*\.(out|err)|(^|/)started$"
)
REDIRECTION = re.compile(r"""\d?>&\d|(&|\d)?>>?\s*[^\s'"&|;()]+""")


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


def _commands(item):
    """List the simple commands of an item without shell syntax or wrappers."""
    text = REDIRECTION.sub("", item.get("command") or "")
    return [words for words in map(_simple, invocations({"command": text})) if words]


def _simple(words):
    words = list(words)
    while words:
        if words[0] in PREFIXES or re.match(r"\w+=", words[0]):
            words = words[1:]
        elif words[0] in WRAPPERS and words[1:2] not in ([], ["-v"], ["-V"]):
            words = words[1:]
            while words and re.match(r"-|\d+[smh]?$", words[0]):
                words = words[1:]
        else:
            break
    return [] if words and words[0] in SYNTAX else words


def _operands(name, words):
    """The files that a reading command names, if it is one."""
    named = [w for w in words[1:] if not re.match(r"-|\+?\d+$", w)]
    return named[1:] if name in SEARCHES else named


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
    files = _operands(name, words)
    reads = name in READERS | SEARCHES
    if reads and files and {Path(f).name for f in files} <= INSTRUCTION_FILES:
        return set()
    if name in ("echo", "printf"):
        # Printed text does nothing, unless the shell substitutes a command.
        words = [word for word in words if "$(" in word or "`" in word]
    kinds = set()
    if name == "sleep" or any(re.search(r"\bsleep[ (]", word) for word in words):
        kinds.add("sleeps")
    if any(re.search(r"\bwalkaway (status|top)\b", word) for word in words):
        kinds.add("status_checks")
    if (
        name in PROCESS_TOOLS
        or name == "check-result"
        or any(
            EVIDENCE.search(word) or any(job_id in word for job_id in job_ids)
            for word in words
        )
    ):
        kinds.add("result_probes")
    if kinds or name in HARMLESS or (reads and not files):
        return kinds
    return {"other_commands"}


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
        self.accepted = {}  # The turn in which each job was accepted.
        self.waiting = set()
        # A handoff was attempted and its acceptance is not confirmed yet.
        self.unconfirmed = False
        self.counts = dict.fromkeys(COUNTS, 0)
        self.held = False  # A Wake-up found its own turn still open.
        self.held_by_work = False  # The same, during required work.
        self.work = []  # Required commands, whenever they started.
        self.work_done_ms = None
        self.previous = None

    @property
    def initial(self):
        """The turn of the first accepted handoff."""
        return next(iter(self.accepted.values()), None)

    def _work_running(self, item):
        """The required command that was running when an item started, if any."""
        at = item.get("startedAtMs")
        for work in self.work:
            if at is None:
                if work is self.previous:
                    return work
            elif (work.get("completedAtMs") or float("inf")) > at:
                return work
        return None

    def _sleep(self, item):
        """Name a sleep. One that only bridges required work is not polling."""
        work = self._work_running(item)
        if work is None:
            return "sleeps"
        end = item.get("completedAtMs")
        if end is None and None not in (
            item.get("startedAtMs"),
            item.get("durationMs"),
        ):
            end = item["startedAtMs"] + item["durationMs"]
        done = work.get("completedAtMs")
        outlasts = None not in (end, done) and end > done
        return "other_commands" if outlasts else None

    def _finish_work(self, item):
        if item.get("completedAtMs") is not None:
            self.work_done_ms = max(self.work_done_ms or 0, item["completedAtMs"])

    def see(self, turn, item):
        kind = item.get("type")
        if kind == "userMessage":
            self._message(turn, item)
        elif kind == "commandExecution":
            self._command(turn, item)
        elif kind == "sleep":
            self._count({"sleeps"}, item)
        elif kind not in SILENT:
            self._count({"other_commands"}, item)
        self.previous = item

    def _count(self, kinds, item):
        if not self.waiting:
            return
        if "sleeps" in kinds:
            kinds = kinds - {"sleeps"} | {self._sleep(item)} - {None}
        for kind in kinds:
            self.counts[kind] += 1

    def _message(self, turn, item):
        text = message_text(item)
        for job_id in list(self.waiting):
            wake = self.jobs[job_id].get("wake_up") or {}
            if wake.get("id") and text.startswith(wake_up_marker(wake["id"])):
                self.waiting.discard(job_id)
                if turn is self.accepted[job_id]:
                    if self._work_running(item) is None:
                        self.held = True
                    else:
                        self.held_by_work = True

    def _command(self, turn, item):
        found = set()
        commands = _commands(item)
        if not commands:
            found.add("other_commands")
        for words in commands:
            kinds = _kinds(words, self.jobs, self.independent)
            if kinds == {"run"}:
                self.unconfirmed = not self._accept(turn, item)
                continue
            if self.unconfirmed:
                kinds = self._recover(turn, item, kinds)
            if "independent_commands" in kinds:
                self.work.append(item)
                if self.waiting:
                    self._finish_work(item)
            if self.waiting:
                found |= kinds
        self._count(found, item)

    def _accept(self, turn, item):
        """Note every job whose ID an item shows for the first time."""
        output = item.get("aggregatedOutput") or ""
        new = [
            job_id
            for job_id in self.jobs
            if job_id not in self.accepted and job_id in output
        ]
        if new:
            self.accepted.update(dict.fromkeys(new, turn))
            self.waiting.update(new)
            self._finish_work(item)
        return bool(new)

    def _recover(self, turn, item, kinds):
        """Reconcile an unconfirmed handoff. One answer from Walkaway settles it."""
        waited_for_another = bool(self.waiting)
        if self._accept(turn, item):
            self.unconfirmed = False
            return {"recovery_checks"} if waited_for_another else set()
        if "sleeps" in kinds:
            self.unconfirmed = False
        elif "status_checks" in kinds:
            self.unconfirmed = item.get("exitCode") != 0
            return kinds - {"status_checks"} | {"recovery_checks"}
        return kinds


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
        if wait.held:
            ended = False
        elif wait.held_by_work:
            # During required work the agent had no chance to end its turn.
            ended = None
        elif initial.get("status") is not None or complete:
            ended = initial.get("status") == "completed"
    if ended is not None and released_at_ns is not None:
        at = _ended_at_ns(initial)
        before_release = ended and at is not None and at <= released_at_ns
    if ended and initial is not None:
        # A command left running can complete long after the turn that began it.
        end_ns = _ended_at_ns(initial)
        done = [i.get("completedAtMs") or 0 for i in initial["items"]]
        last = max(
            (ms for ms in done if end_ns is None or ms * 10**6 <= end_ns), default=0
        )
        if wait.work_done_ms and last >= wait.work_done_ms:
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
