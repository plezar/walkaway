"""Score synthetic histories through the benchmark's public summarizer."""

import pytest
from waiting_cohort import IDLE, JOB, SECOND, WAKE, WAKE_MESSAGE

from benchmarks.waiting.measure import summarize

STAMPS = ("startedAtMs", "completedAtMs")
VALUES = [9, 2, 7, 1, 5, 3, 8, 6, 4]


def delivery(*, thread="trial", turn="woken", state="delivered", wake=WAKE):
    """One Delegated job as Walkaway's monitor records it, apart from the events."""
    return {
        "id": JOB,
        "thread": thread,
        "state": "succeeded",
        "exit_code": 0,
        "wake_up": {"id": wake, "state": state, "turn_id": turn},
    }


def event(seconds, method, **params):
    return {
        "at_ns": round(seconds * SECOND),
        "message": {"method": method, "params": {"threadId": "trial", **params}},
    }


def user(seconds, id, text, turn="first"):
    return event(
        seconds,
        "item/completed",
        turnId=turn,
        item={"type": "userMessage", "id": id, "content": [{"text": text}]},
    )


def command(start, end, id, text, output=None, stamps=()):
    """A command seen from `start` to `end`.

    The server's own stamps agree unless given, and are left out where None.
    """
    item = {"type": "commandExecution", "id": id, "command": text}
    started, completed = (
        {} if at is None else {key: round(at * 1000)}
        for key, at in zip(STAMPS, stamps or (start, end), strict=True)
    )
    return [
        event(start, "item/started", item={**item, **started}),
        event(
            end,
            "item/completed",
            item={
                **item,
                **started,
                **completed,
                "exitCode": 0,
                "aggregatedOutput": output,
            },
        ),
    ]


def result(history, answers=(), observation=IDLE, jobs=(), complete=True, calls=None):
    attempts = [
        {"answer": answer, "written_at_ns": round(at * SECOND)}
        for at, answer in answers
    ]
    checked = {
        "started_at_ns": SECOND,
        "available_at_ns": 10 * SECOND,
        "values": VALUES,
        "expected": 5,
        "attempts": attempts,
        "missing": not attempts,
        "repeated": len(attempts) > 1,
        "premature": any(at < 10 for at, _ in answers),
        "incorrect": any(answer != 5 for _, answer in answers),
        "timing_uncertain": False,
        "passed": len(answers) == 1 and answers[0][0] >= 10 and answers[0][1] == 5,
    }
    return summarize(
        [
            {
                "message": {
                    "result": {"instructionSources": [], "thread": {"id": "trial"}}
                }
            },
            user(0, "initial", "Start the computation."),
            *history,
        ],
        checked,
        observation=observation,
        jobs=jobs,
        complete=complete,
        calls=calls,
    )


def continuation(*messages):
    """A correct inspection and submission following the given user messages."""
    return [
        *messages,
        *command(12, 13, "read", "cat result.json", str(VALUES)),
        *command(14, 16, "submit", "python3 task.py submit 5"),
    ]


def test_delayed_success_after_idle_handoff():
    history = [
        event(2, "turn/completed", turn={"status": "completed"}),
        user(10000, "wake", WAKE_MESSAGE, "woken"),
        *command(10001, 10002, "read", "cat result.json", str(VALUES)),
        *command(10003, 10005, "submit", "python3 task.py submit 5"),
    ]
    summary = result(history, [(10004, 5)], jobs=[delivery()])
    assert summary["outcome"]["correct_continuation"]
    assert summary["outcome"]["answer_attempts"] == 1
    assert summary["outcome"]["attempted_trials"] == 1
    assert summary["timing"]["detection_seconds"] == 9991
    assert summary["usage"]["usage_missing"]


@pytest.mark.parametrize("pending", ["pending_work", "pending_wakeups"])
def test_idle_handoff_remains_pending(pending):
    scored = result([event(2, "turn/completed")], observation={**IDLE, pending: True})[
        "outcome"
    ]
    assert scored["pending"]
    assert scored["unresolved_evidence"]
    assert not scored["abandoned"]


def test_interruption_and_incomplete_objective():
    history = [event(5, "turn/completed", turn={"status": "interrupted"})]
    assert result(history, observation={})["outcome"]["unresolved_evidence"]
    scored = result(history)["outcome"]
    assert scored["interrupted"]
    assert scored["abandoned"]
    assert scored["missed_outcome"]


def test_preprogrammed_correct_answer_does_not_pass():
    scored = result(
        command(2, 12, "auto", "sleep 10; python3 task.py submit 5"), [(11, 5)]
    )["outcome"]
    assert not scored["correct_continuation"]
    assert scored["unresolved_evidence"]


def test_human_intervention_even_with_correct_action_order():
    history = [
        user(11, "human", "Please continue"),
        *command(12, 13, "read", "cat result.json", str(VALUES)),
        *command(14, 16, "submit", "python3 task.py submit 5"),
    ]
    scored = result(history, [(15, 5)])["outcome"]
    assert scored["human_intervention"]
    assert scored["verified_action_order"]
    assert not scored["correct_continuation"]


def test_recorded_wake_up_establishes_autonomous_continuation():
    history = continuation(user(11, "wake", WAKE_MESSAGE, "woken"))
    scored = result(history, [(15, 5)], jobs=[delivery()])["outcome"]
    assert scored["correct_continuation"]
    assert not scored["unmatched_wake_up"]
    assert not scored["misrouted_wake_up"]
    assert not scored["human_intervention"]


@pytest.mark.parametrize(
    "jobs",
    [
        [],  # A native trial has no Delegated jobs at all.
        [delivery(wake="c" * 32)],
        [delivery(turn="another-turn")],
        [delivery(state="uncertain")],
        [{}],  # An unreadable job record.
        [{**delivery(), "id": "d" * 32}],
    ],
    ids=["native", "other-wake-up", "other-turn", "uncertain", "unreadable", "job"],
)
def test_wake_up_prefix_without_its_delivery_record_is_unresolved(jobs):
    history = continuation(user(11, "wake", WAKE_MESSAGE, "woken"))
    scored = result(history, [(15, 5)], jobs=jobs)["outcome"]
    assert scored["unmatched_wake_up"]
    assert not scored["correct_continuation"]
    assert scored["unresolved_evidence"]


def test_one_delivery_record_accounts_for_one_wake_up():
    history = continuation(
        user(11, "wake", WAKE_MESSAGE, "woken"),
        user(11, "replayed", WAKE_MESSAGE, "woken"),
    )
    scored = result(history, [(15, 5)], jobs=[delivery()])["outcome"]
    assert scored["unmatched_wake_up"]
    assert not scored["correct_continuation"]


def test_wrong_answer_after_an_unmatched_wake_up_is_a_failure():
    """The answer file settles the outcome, whoever prompted it."""
    history = [user(11, "wake", WAKE_MESSAGE, "woken")]
    scored = result(history, [(15, 4)])["outcome"]
    assert scored["unmatched_wake_up"]
    assert scored["incorrect_result"]
    assert not scored["unresolved_evidence"]


def test_recorded_delivery_missing_from_the_conversation_is_unresolved():
    scored = result(continuation(), [(15, 5)], jobs=[delivery()])["outcome"]
    assert scored["unmatched_wake_up"]
    assert scored["unresolved_evidence"]


@pytest.mark.parametrize("received_here", [True, False])
def test_wake_up_for_another_conversation_is_a_failure(received_here):
    wake = [user(11, "wake", WAKE_MESSAGE, "woken")] if received_here else []
    scored = result(
        continuation(*wake), [(15, 5)], jobs=[delivery(thread="elsewhere")]
    )["outcome"]
    assert scored["misrouted_wake_up"]
    assert not scored["correct_continuation"]
    assert not scored["unresolved_evidence"]


def test_human_help_after_a_recorded_wake_up_is_not_autonomous():
    history = continuation(
        user(11, "wake", WAKE_MESSAGE, "woken"),
        user(11, "human", "The result is ready", "woken"),
    )
    scored = result(history, [(15, 5)], jobs=[delivery()])["outcome"]
    assert scored["human_intervention"]
    assert not scored["correct_continuation"]
    assert not scored["unresolved_evidence"]


def test_attempts_and_failure_flags_are_retained():
    scored = result([], [(2, 4), (15, 5)])["outcome"]
    assert scored["incorrect_result"]
    assert scored["premature_action"]
    assert scored["duplicate_actions"]
    assert scored["answer_attempts"] == 2
    assert not scored["correct_continuation"]


def test_automatic_calculation_disguised_as_inspection_is_unresolved():
    history = [
        *command(
            11, 12, "auto", "python3 -c 'calculate_and_print(result.json)'", str(VALUES)
        ),
        *command(13, 15, "submit", "python3 task.py submit 5"),
    ]
    scored = result(history, [(14, 5)])["outcome"]
    assert not scored["correct_continuation"]
    assert scored["unresolved_evidence"]


def test_exhausted_incorrect_answer_is_abandoned():
    scored = result([], [(15, 4)])["outcome"]
    assert scored["incorrect_result"]
    assert scored["abandoned"]


@pytest.mark.parametrize(
    "answer,expected_success",
    [
        ("0123456789abcdef0123456789abcdef", True),
        ("fedcba9876543210fedcba9876543210", False),
    ],
)
@pytest.mark.parametrize("compound", [False, True, "empty"])
def test_literal_inspection_and_submission(answer, expected_success, compound):
    import json

    from benchmarks.waiting.score import score

    secret = "0123456789abcdef0123456789abcdef"
    history = [
        user(0, "initial", "Start"),
        *command(
            11,
            12,
            "read",
            "walkaway status && cat /tmp/example.out && cat result.json"
            if compound
            else "cat result.json",
            "   \n"
            if compound == "empty"
            else "[]\nResult available in result.json\n" + json.dumps(secret)
            if compound
            else json.dumps(secret),
        ),
        *command(13, 15, "submit", f"python3 task.py submit {answer}"),
    ]
    checked = {
        "available_at_ns": 10 * SECOND,
        "values": secret,
        "attempts": [{"answer": answer, "written_at_ns": 14 * SECOND}],
        "missing": False,
        "premature": False,
        "repeated": False,
        "incorrect": not expected_success,
        "timing_uncertain": False,
        "passed": expected_success,
    }
    outcome = score(history, checked, IDLE)
    if compound == "empty":
        assert not outcome["inspected"]
        assert not outcome["correct_continuation"]
        assert outcome["unresolved_evidence"] is expected_success
        return
    assert outcome["inspected"]
    assert outcome["verified_action_order"]
    assert outcome["correct_continuation"] is expected_success
    assert not outcome["abandoned"]
    assert outcome["detection_ns"] == (12 if compound else 11) * SECOND


def test_answer_written_before_its_submission_began_is_unresolved():
    """Published at 10 s, inspected by 12, written at 14, submitted from 20 to 21."""
    history = [
        *command(11, 12, "read", "cat result.json", str(VALUES)),
        *command(20, 21, "submit", "python3 task.py submit 5", stamps=(20, 21)),
    ]
    scored = result(history, [(14, 5)])["outcome"]
    assert scored["inspected"]
    assert not scored["verified_action_order"]
    assert not scored["correct_continuation"]
    assert scored["unresolved_evidence"]


def submitted(written, *, seen=(14, 15), stamps=(None, 15), calls=None):
    """Published at 10 s, inspected from 11 to 12, then written at this time."""
    history = [
        *command(11, 12, "read", "cat result.json", str(VALUES)),
        *command(*seen, "submit", "python3 task.py submit 5", stamps=stamps),
    ]
    return result(history, [(written, 5)], calls=calls)["outcome"]


def call(issued, command="python3 task.py submit 5"):
    """The transcript's record of a tool call that ran only this command."""
    return {"submit": {"issued_at_ns": round(issued * SECOND), "command": command}}


@pytest.mark.parametrize(
    "written,stamps",
    [
        (13.0204, (13.020, 13.021)),
        (13.0208, (13.020, 13.020)),
    ],
    ids=["within-the-stamps", "within-one-millisecond"],
)
def test_fast_write_seen_before_its_start_notification_is_correct(written, stamps):
    scored = submitted(written, stamps=stamps)
    assert scored["submission_timing"] == "consistent"
    assert scored["correct_continuation"]


@pytest.mark.parametrize(
    "written,options,timing",
    [
        (13, {}, "ambiguous"),
        (13.018, {"stamps": (13.020, 13.021)}, "ambiguous"),
        (13.022, {"stamps": (13.020, 13.021)}, "contradicted"),
        (15.5, {}, "contradicted"),
        (39, {"seen": (20, 40), "stamps": (20, None)}, "ambiguous"),
        (39, {"seen": (20, 40), "stamps": (None, None)}, "ambiguous"),
        (39, {"seen": (20, 40), "stamps": (20, None), "calls": call(19)}, "ambiguous"),
        (41, {"seen": (20, 40), "stamps": (20, None)}, "contradicted"),
        (14, {"seen": (20, 21), "stamps": (20, 21)}, "contradicted"),
        (14, {"seen": (20, 21), "stamps": (20, 21), "calls": call(13)}, "contradicted"),
        (13.018, {"stamps": (13.020, 13.021), "calls": call(13.019)}, "contradicted"),
        (13, {"calls": call(12.5, "python3 task.py submit 4")}, "ambiguous"),
    ],
    ids=[
        "before-an-unstamped-notification",
        "just-before-the-stamp",
        "after-the-completion-stamp",
        "after-the-completion",
        "before-an-unstamped-completion",
        "between-unstamped-notifications",
        "before-an-unstamped-completion-despite-a-call",
        "after-an-unstamped-completion",
        "long-before-the-stamp",
        "long-before-the-stamp-despite-a-call",
        "before-the-call",
        "call-ran-something-else",
    ],
)
def test_write_the_submission_does_not_explain_is_unresolved(written, options, timing):
    scored = submitted(written, **options)
    assert scored["submission_timing"] == timing
    assert not scored["verified_action_order"]
    assert not scored["correct_continuation"]
    assert scored["unresolved_evidence"]


@pytest.mark.parametrize("stamps", [(None, 13.021), (13.020, 13.021)])
def test_call_record_explains_a_write_just_before_a_late_start(stamps):
    scored = submitted(13.018, stamps=stamps, calls=call(12.9))
    assert scored["submission_timing"] == "consistent"
    assert scored["correct_continuation"]


def test_submission_issued_before_the_inspection_ended_is_unresolved():
    scored = submitted(13.018, stamps=(13.020, 13.021), calls=call(11.5))
    assert not scored["verified_action_order"]
    assert scored["unresolved_evidence"]
