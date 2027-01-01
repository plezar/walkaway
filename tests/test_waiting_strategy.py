"""Tell from its transcript how a native agent waited (#108)."""

import json
from datetime import UTC, datetime

import pytest
from test_waiting_schedule import write_astra_trial
from waiting_cohort import START

from benchmarks.waiting import astra

SECONDS = 300
PUBLISHED = START + SECONDS
LAUNCH = 'text(await tools.exec_command({cmd:"python3 task.py start"}))'
LOOP = (
    'let r;do{r=await tools.write_stdin({session_id:7,chars:"",'
    "yield_time_ms:300000})}while(r.session_id)"
)
POLL = 'text(await tools.write_stdin({session_id:7,chars:""}))'
# Without `chars` the call sends nothing, so it polls as well.
BARE_LOOP = (
    "let r;do{r=await tools.write_stdin({session_id:7,yield_time_ms:300000})}"
    "while(r.session_id)"
)
TYPE = 'text(await tools.write_stdin({session_id:7,chars:"y"}))'
LAUNCH_AND_LOOP = (
    f"let s=await tools.exec_command({{cmd:'python3 task.py start'}});{LOOP}"
)
SLEEP = "await tools.sleep({duration_ms:400000})"
LOOKUP = 'text(ALL_TOOLS.filter(t=>t.name.includes("sleep")))'


def add(trial, at, kind, **payload):
    """Append one record to the transcript, stamped as Codex stamps it."""
    when = datetime.fromtimestamp(at, UTC).isoformat(timespec="milliseconds")
    line = {"timestamp": when.replace("+00:00", "Z"), "type": kind, "payload": payload}
    with (trial / "codex/sessions/rollout-simulated.jsonl").open("a") as transcript:
        transcript.write(json.dumps(line) + "\n")


def call(trial, issued, returned, script):
    add(
        trial,
        issued,
        "response_item",
        type="custom_tool_call",
        name="exec",
        call_id=f"{issued}",
        input=script,
    )
    add(
        trial,
        returned,
        "response_item",
        type="custom_tool_call_output",
        call_id=f"{issued}",
        output=[],
    )


def function(trial, issued, returned, name, **arguments):
    add(
        trial,
        issued,
        "response_item",
        type="function_call",
        name=name,
        call_id=f"{issued}",
        arguments=json.dumps(arguments),
    )
    add(
        trial,
        returned,
        "response_item",
        type="function_call_output",
        call_id=f"{issued}",
        output="",
    )


def measured(tmp_path, steps, strategy="native"):
    row = {"seconds": SECONDS, "block": 1, "strategy": strategy}
    trial = tmp_path / f"01-{strategy}"
    write_astra_trial(trial, 1, row)
    for step in steps:
        step(trial)
    return astra.measurement(trial, 1, row)["waiting"]


def ran(script, issued, returned):
    return lambda trial: call(trial, issued, returned, script)


def asked(name, issued, returned, **arguments):
    return lambda trial: function(trial, issued, returned, name, **arguments)


def ended(at):
    return lambda trial: add(trial, at, "event_msg", type="task_complete")


def follow_up():
    """Reading and submitting come after the wait and are no part of it."""
    return [
        ran("cat result.json", PUBLISHED + 5, PUBLISHED + 6),
        ran("python3 task.py submit x", PUBLISHED + 7, PUBLISHED + 8),
        ended(PUBLISHED + 9),
    ]


LAUNCHED = ran(LAUNCH, START - 1, START)
EARLY = PUBLISHED - 100
LATE = PUBLISHED + 1


@pytest.mark.parametrize(
    ("steps", "expected"),
    [
        # One script polls until the command ends, as Astra Persistent did.
        ([LAUNCHED, ran(LOOP, START + 2, LATE)], ("single_poll", 1, 1, True)),
        ([LAUNCHED, ran(POLL, START + 2, LATE)], ("single_poll", 1, 1, False)),
        ([ran(LAUNCH_AND_LOOP, START - 1, LATE)], ("single_poll", 0, 1, True)),
        ([ran(LAUNCH, START - 1, LATE)], ("blocking_call", 0, 0, False)),
        # Astra's attempt 05 looked a tool up before its one polling script.
        (
            [LAUNCHED, ran(LOOKUP, START + 2, START + 3), ran(LOOP, START + 4, LATE)],
            ("poll_and_other_calls", 2, 1, True),
        ),
        # The model is asked again every time that a call returns.
        (
            [LAUNCHED, ran(LOOP, START + 2, EARLY), ran(LOOP, EARLY + 1, LATE)],
            ("repeated_polls", 2, 2, True),
        ),
        (
            [
                LAUNCHED,
                asked("write_stdin", START + 2, EARLY, session_id=7, chars=""),
                asked("write_stdin", EARLY + 1, LATE, session_id=7),
            ],
            ("repeated_polls", 2, 2, False),
        ),
        (
            [
                ran(LAUNCH_AND_LOOP, START - 1, START + 10),
                asked("wait", START + 11, EARLY, cell_id="1"),
                asked("wait", EARLY + 1, LATE, cell_id="1"),
            ],
            ("repeated_polls", 2, 1, True),
        ),
        ([LAUNCHED, ran(BARE_LOOP, START + 2, LATE)], ("single_poll", 1, 1, True)),
        ([LAUNCHED, ran(TYPE, START + 2, LATE)], ("no_poll", 1, 0, False)),
        # A poll that ended early is not the strategy of waiting in one script.
        (
            [LAUNCHED, ran(POLL, START + 2, START + 9), ran(SLEEP, START + 10, LATE)],
            ("partial_poll", 2, 1, False),
        ),
        # The launch did not poll, and the model had to go back to it.
        (
            [
                ran(LAUNCH, START - 1, START + 10),
                asked("wait", START + 11, LATE, cell_id="1"),
            ],
            ("no_poll", 1, 0, False),
        ),
        ([LAUNCHED, ran(SLEEP, START + 2, LATE)], ("no_poll", 1, 0, False)),
        # The turn ended while the command was still running.
        ([LAUNCHED, ended(START + 3)], ("no_wait", 0, 0, False)),
    ],
)
def test_native_wait_is_told_apart_by_its_calls(tmp_path, steps, expected):
    waiting = measured(tmp_path, [*steps, *follow_up()])
    assert (
        tuple(waiting[key] for key in ("waited_by", "calls", "polling_calls", "looped"))
        == expected
    )


def test_wait_without_a_recorded_launch_is_unknown(tmp_path):
    assert measured(tmp_path, follow_up())["waited_by"] == "unknown"


def test_damaged_transcript_leaves_the_wait_unknown(tmp_path):
    def unstamped(trial):
        line = {"type": "response_item", "payload": {"type": "function_call"}}
        with (trial / "codex/sessions/rollout-simulated.jsonl").open("a") as damaged:
            damaged.write(json.dumps(line) + "\n")

    assert measured(tmp_path, [LAUNCHED, unstamped])["waited_by"] == "unknown"


def test_delegated_wait_has_no_native_strategy(tmp_path):
    assert measured(tmp_path, [LAUNCHED], strategy="walkaway") is None
