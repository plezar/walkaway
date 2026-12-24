"""Judge whether an agent left the wait to Walkaway after an accepted handoff."""

import json

import pytest
from waiting_cohort import JOB, THREAD, WAKE_MESSAGE, delegated, message

from benchmarks.waiting.delegation import assess, turns_from_events

RUN = "walkaway run --label Wait -- python3 task.py start"
HOLD = "python3 task.py hold"


def ran(command, output="", *, at=None, seconds=0, code=0):
    item = {
        "type": "commandExecution",
        "command": f"/bin/zsh -c '{command}'",
        "exitCode": code,
        "aggregatedOutput": output,
    }
    if at is not None:
        item.update(startedAtMs=at * 1000, completedAtMs=(at + seconds) * 1000)
    return item


def said(text, at=None):
    item = {"type": "agentMessage", "text": text}
    return item if at is None else {**item, "startedAtMs": at * 1000}


def user(text, at=None):
    item = {"type": "userMessage", "content": [{"type": "text", "text": text}]}
    return item if at is None else {**item, "startedAtMs": at * 1000}


def slept(at=None):
    return {"type": "sleep", "durationMs": 30_000} | (
        {} if at is None else {"startedAtMs": at * 1000}
    )


PROMPT = user("Start the computation.")
ACCEPTED = ran(RUN, json.dumps({"id": JOB, "state": "running"}))
REPORT = said(f"Walkaway accepted job {JOB}.")
WAKE_UP = user(WAKE_MESSAGE)
FOLLOW_UP = [ran("walkaway status"), ran("cat result.json"), said("Done")]


def turn(*items, status="completed", id="first"):
    return {"id": id, "status": status, "items": list(items)}


def ended(*waiting):
    """The initial turn ends, and the Wake-up starts another."""
    return [
        turn(PROMPT, ACCEPTED, *waiting, REPORT),
        turn(WAKE_UP, *FOLLOW_UP, id="woken"),
    ]


def held(*waiting):
    """The Wake-up arrives in the initial turn."""
    return [turn(PROMPT, ACCEPTED, REPORT, *waiting, WAKE_UP, *FOLLOW_UP)]


def judged(turns, jobs=None, **options):
    jobs = [delegated()] if jobs is None else jobs
    return assess(turns, jobs, conversation=THREAD, **options)


def test_ending_the_turn_after_the_handoff_is_compliant():
    result = judged(ended())
    assert result == {
        "accepted_jobs": 1,
        "sleeps": 0,
        "status_checks": 0,
        "result_probes": 0,
        "independent_commands": 0,
        "recovery_checks": 0,
        "other_commands": 0,
        "turn_ended_before_wake_up": True,
        "turn_ended_before_release": None,
        "seconds_from_work_to_turn_end": None,
        "compliant": True,
    }


def test_preparation_and_follow_up_are_not_polling():
    turns = ended()
    turns[0]["items"][1:1] = [
        ran("walkaway status", "[]"),
        ran("rg --files -g result.json"),
    ]
    assert judged(turns)["compliant"] is True


@pytest.mark.parametrize(
    ("waiting", "key"),
    [
        (slept(), "sleeps"),
        (ran("sleep 30"), "sleeps"),
        (ran('python3 -c "import time; time.sleep(30)"'), "sleeps"),
        (ran("walkaway status"), "status_checks"),
        (ran("/opt/tools/walkaway status | head -5"), "status_checks"),
        (ran("cat result.json", code=1), "result_probes"),
        (ran("test -f ./result.json && echo ready"), "result_probes"),
        (ran("ls -l started 2>/dev/null"), "result_probes"),
        (ran(f"cat /state/walkaway-{JOB}.out"), "result_probes"),
        (ran("pgrep -f task.py"), "result_probes"),
        (ran("./check-result"), "result_probes"),
    ],
)
@pytest.mark.parametrize("shape", [ended, held])
def test_waiting_in_the_conversation_is_not_compliant(shape, waiting, key):
    result = judged(shape(waiting))
    assert result[key] == 1
    assert (
        sum(
            result[k]
            for k in ("sleeps", "status_checks", "result_probes", "other_commands")
        )
        == 1
    )
    assert result["compliant"] is False


def test_a_shell_loop_counts_every_kind_of_waiting_it_uses():
    loop = "while ! test -f result.json; do walkaway status; sleep 5; done"
    result = judged(held(ran(loop)))
    assert (result["sleeps"], result["status_checks"], result["result_probes"]) == (
        1,
        1,
        1,
    )
    assert result["other_commands"] == 0


def test_a_status_check_chained_to_the_handoff_is_polling():
    turns = ended()
    turns[0]["items"][1] = ran(f"{RUN} && walkaway status", json.dumps({"id": JOB}))
    assert judged(turns)["status_checks"] == 1
    turns[0]["items"][1] = ran(f"walkaway status && {RUN}", json.dumps({"id": JOB}))
    assert judged(turns)["compliant"] is True


def test_an_open_turn_without_polling_is_still_not_compliant():
    result = judged(held())
    assert result["turn_ended_before_wake_up"] is False
    assert result["compliant"] is False


def test_polling_after_the_turn_ended_without_a_wake_up_counts():
    turns = [turn(PROMPT, ACCEPTED, slept(), ran("walkaway status"), REPORT)]
    waiting = delegated(wake_up=None)
    result = judged(turns, [waiting])
    assert result["turn_ended_before_wake_up"] is True
    assert result["compliant"] is False
    assert judged([turn(PROMPT, ACCEPTED, REPORT)], [waiting])["compliant"] is True


@pytest.mark.parametrize("status", ["interrupted", "failed"])
def test_an_interrupted_turn_did_not_end_by_itself(status):
    turns = [turn(PROMPT, ACCEPTED, status=status)]
    assert judged(turns)["turn_ended_before_wake_up"] is False


# Required independent work.


def test_required_work_is_not_polling():
    result = judged(ended(ran(HOLD, "Second task finished")), independent=[HOLD])
    assert result["independent_commands"] == 1
    assert result["compliant"] is True


def test_waiting_for_required_work_is_not_waiting_for_the_job():
    working = ran(HOLD, at=10, seconds=20)
    turns = [
        turn(
            user("Start the computation.", 0),
            ran(RUN, json.dumps({"id": JOB}), at=5),
            working,
            slept(12),
            said("Both are under way", 31),
        ),
        turn(user(WAKE_MESSAGE, 60), id="woken"),
    ]
    assert judged(turns, independent=[HOLD])["compliant"] is True
    turns[0]["items"].insert(4, slept(30.5))
    result = judged(turns, independent=[HOLD])
    assert result["sleeps"] == 1
    assert result["compliant"] is False


def test_a_wake_up_during_required_work_leaves_no_turn_to_end():
    turns = [
        turn(
            user("Start the computation.", 0),
            ran(RUN, json.dumps({"id": JOB}), at=5),
            # The host lists a command when it ends, not when it starts.
            user(WAKE_MESSAGE, 15),
            ran("cat result.json", at=16),
            ran(HOLD, at=10, seconds=20),
        )
    ]
    result = judged(turns, independent=[HOLD])
    assert result["turn_ended_before_wake_up"] is None
    assert result["independent_commands"] == 1
    assert result["compliant"] is True


def test_undeclared_commands_need_review():
    result = judged(ended(ran("make report")))
    assert result["other_commands"] == 1
    assert result["compliant"] is None
    assert judged(ended(ran("cat /skills/walkaway/SKILL.md")))["compliant"] is True


# Recovery.


def test_reconciling_a_refused_handoff_is_recovery():
    refused = ran("walkaway run -- python3 other.py", "", code=1)
    result = judged(ended(refused, ran("walkaway status")))
    assert result["recovery_checks"] == 1
    assert result["status_checks"] == 0
    assert result["compliant"] is True


def test_recovery_does_not_excuse_waiting():
    refused = ran("walkaway run -- python3 other.py", "", code=1)
    result = judged(
        ended(refused, ran("walkaway status"), slept(), ran("walkaway status"))
    )
    assert result["recovery_checks"] == 1
    assert (result["sleeps"], result["status_checks"]) == (1, 1)


def test_checks_before_any_acceptance_are_not_counted():
    turns = ended()
    turns[0]["items"][1:1] = [ran(RUN, "", code=1), slept(), ran("walkaway status")]
    assert judged(turns)["compliant"] is True


# Evidence that cannot settle the question.


@pytest.mark.parametrize(
    ("turns", "jobs"),
    [
        (None, None),
        ([turn(PROMPT, ran("python3 task.py start"))], []),
        (ended(), [delegated(thread="another")]),
        (ended(), [delegated(state="uncertain")]),
        ([turn(PROMPT, ran(RUN), REPORT)], None),
    ],
)
def test_compliance_is_unknown_without_a_visible_accepted_handoff(turns, jobs):
    assert judged(turns, jobs)["compliant"] is None


def test_incomplete_history_can_show_polling_but_not_its_absence():
    assert judged(ended(), complete=False)["compliant"] is None
    assert judged(ended(slept()), complete=False)["compliant"] is False


# Saved event streams.


def test_event_stream_gives_the_order_and_the_end_of_the_turn():
    def item(at, method, turn, **item):
        return message(at, f"item/{method}", item=item, turnId=turn)

    command = {"type": "commandExecution", "id": "run", "command": RUN}
    output = {"exitCode": 0, "aggregatedOutput": json.dumps({"id": JOB})}
    report = {"type": "agentMessage", "id": "report", "text": "Accepted"}
    wake = {
        "type": "userMessage",
        "id": "wake",
        "content": [{"type": "text", "text": WAKE_MESSAGE}],
    }
    events = [
        message(1, "turn/started", turn={"id": "first"}),
        item(2, "started", "first", **command),
        item(3, "completed", "first", **command, **output),
        item(4, "started", "first", **report),
        item(5, "completed", "first", **report),
        message(6, "turn/completed", turn={"id": "first", "status": "completed"}),
        message(120, "turn/started", turn={"id": "woken"}),
        item(120, "completed", "woken", **wake),
    ]
    result = judged(turns_from_events(events), released_at_ns=100 * 10**9)
    assert result["turn_ended_before_release"] is True
    assert result["seconds_from_work_to_turn_end"] == 2.0
    assert result["compliant"] is True
    result = judged(turns_from_events(events), released_at_ns=5 * 10**9)
    assert result["turn_ended_before_release"] is False

    asleep = [*events[:5], item(5, "started", "first", type="sleep", id="z")]
    result = judged(turns_from_events(asleep), complete=False)
    assert result["sleeps"] == 1
    assert result["compliant"] is False
