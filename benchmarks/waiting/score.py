"""Score autonomous continuation from independent artifacts and Conversation history."""

import json
import re
import shlex

from walkaway.lifecycle import is_outstanding, wake_up_marker

WAKE_UP_PREFIX = wake_up_marker("").removesuffix(".")
MILLISECOND = 1_000_000
# Codex stamps the start of a command late, by roughly 0.1 s in the retained
# trials. A stamp this much later than the write cannot be explained by that.
START_LAG = 1_000 * MILLISECOND
STATUS_THEN_RESULT = re.compile(r"walkaway status *(&&|;) *cat (\./)?result\.json")


def _script(item):
    """The text that the shell runs, without the shell that wraps it."""
    text = item.get("command", "")
    try:
        words = shlex.split(text)
    except ValueError:
        return text
    return words[2] if len(words) == 3 and words[1] in ("-c", "-lc") else text


def _command(item):
    """Recognize simple shell commands without executing or expanding them."""
    try:
        return shlex.split(_script(item))
    except ValueError:
        return []


def invocations(item):
    """List the simple commands that a shell command line would run."""
    try:
        lexer = shlex.shlex(_script(item), posix=True, punctuation_chars=";&|()\n")
        lexer.whitespace = " \t\r"
        lexer.whitespace_split = True
        lexer.commenters = ""
        commands = [[]]
        for word in lexer:
            if set(word) <= set(";&|()\n"):
                commands.append([])
            else:
                commands[-1].append(word)
    except ValueError:
        return []
    return [command for command in commands if command]


def message_text(item):
    """The whole text of a user message."""
    return "".join(part.get("text", "") for part in item.get("content") or [])


def _reads_saved_output_then_result(words):
    """Whether the command reads a job's saved output and then the result.

    The agent may check the job's status first.
    """
    if words[:3] == ["walkaway", "status", "&&"]:
        words = words[3:]
    return (
        len(words) == 5
        and words[0] == "cat"
        and words[1].endswith(".out")
        and words[2:] in (["&&", "cat", "result.json"], ["&&", "cat", "./result.json"])
    )


def _checks_status_then_reads_result(item):
    """Whether the command checks the status, and then reads only the result.

    After a semicolon the read runs even if the check failed. The output then
    lacks the status list, which `_shows_status_then` requires. The unparsed
    text shows whether the separator is quoted.
    """
    return STATUS_THEN_RESULT.fullmatch(_script(item).strip()) is not None


def _shows_status_then(output, value):
    """Whether the output is Walkaway's status list and then exactly this value."""
    try:
        status, end = json.JSONDecoder().raw_decode(output)
        return isinstance(status, list) and json.loads(output[end:]) == value
    except ValueError:
        return False


def write_timing(written_at, window, call=None):
    """Whether the command seen in this window could have written a file then.

    The server's stamps are whole milliseconds, rounded down. A start stamp and
    the notification that carries it can both follow the real start, so a write
    shortly before them is ambiguous. The transcript's own record of the tool
    call that ran nothing but this command then bounds the start from below.
    Without a completion stamp the command may have ended well before the write.
    """
    if written_at > window["ended"]:
        return "contradicted"
    if call is not None and written_at < call["issued_at_ns"]:
        return "contradicted"
    if window["start_stamped"] and window["began"] - written_at > START_LAG:
        return "contradicted"
    if not window["end_stamped"]:
        return "ambiguous"
    if written_at < window["began"] and call is None:
        return "ambiguous"
    return "consistent"


def conversation_error(observation):
    """Name what ended a failed Conversation, or None if no error ended it."""
    if observation.get("system_error") is not True:
        return None
    return "usage_limit" if observation.get("usage_limit") is True else "other"


def exhausted(observation):
    """Whether the observer confirmed that nothing could resume the objective."""
    return (
        (observation.get("idle") is True or conversation_error(observation) is not None)
        and observation.get("pending_work") is False
        and observation.get("pending_wakeups") is False
    )


class WakeUps:
    """Reconcile Wake-up messages with the deliveries Walkaway recorded.

    Anyone can type the message prefix. A Wake-up is genuine only when the
    monitor's own record names the same Wake-up, Delegated job, Conversation
    and turn. Each record accounts for one message.
    """

    def __init__(self, conversation, jobs):
        self.conversation = conversation
        self.unmatched = False
        self.misrouted = False
        self.expected = {}
        for job in jobs:
            wake = job.get("wake_up")
            if isinstance(wake, dict) and isinstance(wake.get("id"), str):
                self.expected[wake["id"]] = (job, wake)

    def _belongs_elsewhere(self, job):
        # Without a known Conversation nothing can be shown to be misrouted.
        return None not in (self.conversation, job.get("thread")) and (
            job["thread"] != self.conversation
        )

    def receive(self, text, turn):
        wake_id = text.removeprefix(WAKE_UP_PREFIX).split(". ", 1)[0]
        job, wake = self.expected.pop(wake_id, ({}, {}))
        if self._belongs_elsewhere(job):
            self.misrouted = True
        elif not (
            job.get("thread") == self.conversation
            and wake.get("state") == "delivered"
            and isinstance(wake.get("turn_id"), str)
            and wake["turn_id"] == turn
            and isinstance(job.get("id"), str)
            and text.startswith(f"{wake_up_marker(wake_id)} ")
            and job["id"] in text.split()
        ):
            self.unmatched = True

    def finish(self, complete):
        """Account for recorded deliveries that this Conversation never showed.

        An incomplete history may simply have lost the message.
        """
        for job, wake in self.expected.values():
            if wake.get("state") != "delivered":
                continue
            if self._belongs_elsewhere(job):
                self.misrouted = True
            elif complete:
                self.unmatched = True


def score(
    history,
    checked,
    observation,
    jobs=(),
    *,
    conversation=None,
    complete=True,
    calls=None,
):
    """Conservatively verify a separate read and literal submission.

    History contains only timestamped notifications for the original Conversation.
    Jobs are Walkaway's own records of the Delegated jobs. Calls are the tool
    calls that the Conversation's transcript links to a command, by item ID.
    Unrecognized command forms remain unresolved for evidence review. An
    incomplete history can show that something happened, but not that it did not.
    """
    available = checked["available_at_ns"]
    values = checked.get("values")
    literal = checked.get("literal", isinstance(values, str))
    inspections = []
    status_reads = []
    submissions = []
    started = {}
    users = set()
    interrupted = False
    human = observation.get("human_intervention") is True
    premature = bool(checked["premature"])
    wake_ups = WakeUps(conversation, jobs)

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
            text = message_text(item)
            if text.startswith(WAKE_UP_PREFIX):
                wake_ups.receive(text, params.get("turnId"))
            elif users:
                human = True
            users.add(item.get("id"))
        if item.get("type") != "commandExecution":
            continue
        item_id = item.get("id")
        if method == "item/started":
            # Prefer the server timestamp to delayed stream delivery.
            timestamp = item.get("startedAtMs")
            stamped = timestamp is not None
            started[item_id] = (timestamp * MILLISECOND if stamped else at, stamped)
            continue
        if method != "item/completed" or item_id not in started:
            continue
        began, stamped = started.pop(item_id)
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
                words in (["cat", "result.json"], ["cat", "./result.json"])
                and output == values
                and at >= available
            ):
                inspections.append((began, at))
            elif (
                literal
                and _reads_saved_output_then_result(words)
                and began >= available
                and item["aggregatedOutput"].rstrip().splitlines()[-1:]
                == [json.dumps(values)]
            ):
                # Other reads precede the one of the result. The exact
                # read start is unknown, so use command completion as an upper
                # bound on detection time.
                inspections.append((at, at))
            elif (
                literal
                and _checks_status_then_reads_result(item)
                and began >= available
                and _shows_status_then(item["aggregatedOutput"], values)
            ):
                # As above, only completion bounds when the result was read.
                status_reads.append((at, at))
        if (
            len(words) == 4
            and words[0] in ("python", "python3")
            and words[1:3] == ["task.py", "submit"]
            and re.fullmatch(r"[a-f0-9]{32}" if literal else r"[+-]?\d+", words[3])
        ):
            completed = item.get("completedAtMs")
            window = {
                "began": began,
                "start_stamped": stamped,
                # The stamp's own millisecond has passed by the next one.
                "ended": at
                if completed is None
                else min(at, (completed + 1) * MILLISECOND - 1),
                "end_stamped": completed is not None,
            }
            call = (calls or {}).get(item_id)
            if call is not None and _command(call) != words:
                call = None
            submissions.append((window, call, words[3] if literal else int(words[3])))
            premature |= available is not None and began < available

    wake_ups.finish(complete)
    attempts = checked["attempts"]
    verified = False
    inspections = [*inspections, *status_reads]
    detection = (
        next((start if start >= available else end for start, end in inspections), None)
        if literal
        else None
    )
    submission_timing = None
    if len(attempts) == 1 and len(submissions) == 1:
        window, call, answer = submissions[0]
        written_at = attempts[0]["written_at_ns"]
        submission_timing = write_timing(written_at, window, call)
        # A submission issued before the inspection ended did not depend on it.
        began = window["began"]
        issued = min(began, call["issued_at_ns"]) if call else began
        for read_start, read_end in inspections:
            if (
                available is not None
                and issued >= available
                and read_end <= issued
                # Both the write and the observed command must follow inspection.
                and answer == attempts[0]["answer"]
                and read_end <= written_at
                and submission_timing == "consistent"
            ):
                verified = True
                detection = (
                    read_start
                    if read_start >= available
                    else (read_end if literal else began)
                )
                break
    if detection is not None and status_reads:
        # An overlapping read may already have a tighter bound.
        detection = min(detection, status_reads[0][1])

    terminal = exhausted(observation)
    # The account ended the wait, so a missing answer says nothing about the agent.
    cut_off = (
        terminal and conversation_error(observation) == "usage_limit" and not attempts
    )
    # With a confirmed ending, the agent can no longer start the computation.
    never_started = terminal and not cut_off and checked.get("started") is False
    premature |= never_started and bool(attempts)
    pending = any(
        observation.get(key) is True for key in ("pending_work", "pending_wakeups")
    ) or (
        not terminal
        and any(
            job.get("thread") == conversation and "state" in job and is_outstanding(job)
            for job in jobs
        )
    )
    if observation.get("idle") is False:
        pending = True
    correct = bool(
        checked["passed"]
        and verified
        and complete
        and bool(users)
        and not human
        and not wake_ups.unmatched
        and not wake_ups.misrouted
        and terminal
        and not premature
    )
    missed = bool(
        terminal and not cut_off and available is not None and checked["missing"]
    )
    if literal:
        # An inspection may be among the events an incomplete history lost.
        unseen = missed and not inspections and not complete
        abandoned = None if unseen else missed and not inspections
    else:
        abandoned = bool(
            terminal
            and not cut_off
            and (
                checked["missing"]
                or checked["incorrect"]
                or checked["repeated"]
                or premature
            )
        )
    # Human help, another Conversation's Wake-up and a bad answer settle the
    # question. Anything else that keeps a passing answer from counting needs
    # evidence review.
    unresolved = (
        not correct
        and not human
        and not wake_ups.misrouted
        and (
            not terminal
            or cut_off
            or (
                checked["timing_uncertain"]
                and not never_started
                and (literal or bool(attempts))
            )
            or checked["passed"]
        )
    )

    def seen(value):
        return True if value else False if complete else None

    return {
        "correct_continuation": correct,
        "incorrect_result": checked["incorrect"],
        "premature_action": premature,
        "duplicate_actions": checked["repeated"],
        "missed_outcome": missed,
        "human_intervention": seen(human),
        "unmatched_wake_up": seen(wake_ups.unmatched),
        "misrouted_wake_up": wake_ups.misrouted,
        "abandoned": abandoned,
        "never_started": never_started,
        "cut_off": cut_off,
        "inspected": seen(inspections),
        "unresolved_evidence": unresolved,
        "pending": pending,
        "interrupted": seen(interrupted),
        "verified_action_order": seen(verified),
        "submission_timing": submission_timing,
        "attempted_trials": 1,
        "answer_attempts": len(attempts),
        "detection_ns": detection,
    }
