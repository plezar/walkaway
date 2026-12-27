"""Build private run directories like those the waiting comparison leaves behind."""

import json
import os
from datetime import UTC, datetime

from benchmarks.waiting.pilot import DURATIONS
from benchmarks.waiting.stage import assignments

SECOND = 1_000_000_000
START = 1_700_000_000
JOB = "a" * 32
WAKE = "b" * 32
WAKE_MESSAGE = f'Walkaway Wake-up {WAKE}. Local job {JOB} "Wait" succeeded.'
THREAD = "original-conversation"
IDLE = {"idle": True, "pending_work": False, "pending_wakeups": False}
USAGE_LIMIT = {
    "system_error": True,
    "usage_limit": True,
    "pending_work": False,
    "pending_wakeups": False,
}


def literal(index):
    return f"{index:032x}"


def message(at, method, **params):
    return {
        "at_ns": round(at * SECOND),
        "message": {"method": method, "params": {"threadId": THREAD, **params}},
    }


def user(at, id, text, turn="first"):
    item = {"type": "userMessage", "id": id, "content": [{"text": text}]}
    return message(at, "item/completed", item=item, turnId=turn)


def command(start, end, id, text, output=""):
    item = {
        "type": "commandExecution",
        "id": id,
        "command": text,
        "startedAtMs": round(start * 1000),
    }
    return [
        message(start, "item/started", item=item),
        message(
            end,
            "item/completed",
            item={
                **item,
                "completedAtMs": round(end * 1000),
                "exitCode": 0,
                "aggregatedOutput": output,
            },
        ),
    ]


def tokens(at, total):
    counters = {
        "inputTokens": total - 10,
        "cachedInputTokens": 0,
        "outputTokens": 10,
        "totalTokens": total,
        "cacheWriteInputTokens": 0,
    }
    return message(
        at,
        "thread/tokenUsage/updated",
        tokenUsage={"total": counters, "last": counters},
    )


def delegated(**changes):
    return {
        "id": JOB,
        "thread": THREAD,
        "state": "succeeded",
        "exit_code": 0,
        "wake_up": {"id": WAKE, "state": "delivered", "turn_id": "woken"},
        **changes,
    }


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def rewrite(path, change):
    value = json.loads(path.read_text())
    change(value)
    path.write_text(json.dumps(value))


def write_events(trial, events):
    """Save a stream and the number of events the observer says it holds."""
    observation = trial / "observation.json"
    if observation.exists():
        rewrite(observation, lambda saved: saved.update(events=len(events)))
    (trial / "events.jsonl").write_text(
        "".join(json.dumps(event) + "\n" for event in events)
    )


def read_events(trial):
    return [
        json.loads(line) for line in (trial / "events.jsonl").read_text().splitlines()
    ]


def write_answer(trial, name, answer, at):
    path = trial / "workspace/answers" / f"{name}.json"
    write(path, answer)
    os.utime(path, ns=(at * SECOND, at * SECOND))


def transcript_call(issued, returned, id, text, *, script=None):
    """One tool call and the command it ran, as Codex's own transcript has them."""

    def line(at, **payload):
        when = datetime.fromtimestamp(at, UTC).isoformat(timespec="milliseconds")
        return {"timestamp": when.replace("+00:00", "Z"), "payload": payload}

    script = script or (
        f"const r = await tools.exec_command({{cmd:{json.dumps(text)},"
        "yield_time_ms:1000}); text(r.output);\n"
    )
    item = {"type": "CommandExecution", "id": id}
    call = f"call-{id}"
    return [
        line(issued, type="custom_tool_call", name="exec", call_id=call, input=script),
        line(returned, type="item_completed", item=item),
        line(returned, type="custom_tool_call_output", call_id=call, output=[]),
    ]


def write_transcript(trial, lines, thread=THREAD):
    path = trial / f"codex/sessions/2026/12/22/rollout-{thread}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = {"type": "session_meta", "payload": {"id": thread}}
    path.write_text("".join(json.dumps(line) + "\n" for line in [meta, *lines]))


def write_check(trial):
    """Save the independent answer check, as the observer does when it ends."""
    from benchmarks.waiting.workload import check

    checked = check(trial / "workspace", trial / "evidence.json")
    write(trial / "check.json", {**checked, "literal": True})


def write_correct_trial(trial, index, row):
    """One confirmed, correct attempt at the literal workload."""
    value = literal(index)
    done = START + row["seconds"]
    delegates = row["strategy"] == "walkaway"
    trial.mkdir(mode=0o700)
    write(
        trial / "evidence.json",
        {
            "started_at_ns": START * SECOND,
            "publication_started_at_ns": done * SECOND,
            "available_at_ns": done * SECOND,
            "values": value,
        },
    )
    write_answer(trial, "one", value, done + 5)
    write(
        trial / "trial.json",
        {
            "strategy": row["strategy"],
            "seconds": row["seconds"],
            "codex_version": "0.180.0",
            "app_server_version": "0.180.0",
            "model": "gpt-6-luna",
            "reasoning_effort": "low",
            "sandbox": "dangerFullAccess",
            "subscription": True,
        },
    )
    write(trial / "observation.json", IDLE)
    write(trial / "finished.json", {"failed": False})
    (trial / "walkaway-state").mkdir()
    start = "python3 task.py start"
    if delegates:
        write(trial / f"walkaway-state/{JOB}.json", delegated())
        start = f"walkaway run --label Wait -- {start}"
    write_events(
        trial,
        [
            {
                "at_ns": (START - 9) * SECOND,
                "message": {
                    "id": 1,
                    "result": {"instructionSources": [], "thread": {"id": THREAD}},
                },
            },
            user(START - 5, "prompt", "Start the computation."),
            *command(
                START - 1,
                START,
                "start",
                start,
                json.dumps({"id": JOB, "state": "running"}) if delegates else "",
            ),
            *(
                [
                    message(START + 1, "turn/completed", turn={"status": "completed"}),
                    user(
                        done + 1,
                        "wake",
                        WAKE_MESSAGE,
                        "woken",
                    ),
                ]
                if delegates
                else []
            ),
            *command(done + 2, done + 3, "read", "cat result.json", json.dumps(value)),
            *command(
                done + 4, done + 6, "submit", f"python3 task.py submit {value}", ""
            ),
            tokens(done + 7, 1000 + index),
            message(done + 8, "turn/completed", turn={"status": "completed"}),
        ],
    )
    (trial / "workspace/started").touch()
    write_check(trial)


def write_cohort(
    directory, *, seconds=120, seed=7, configuration=None, durations=DURATIONS
):
    """Write every attempt of one stage and return its trial directories."""
    directory.chmod(0o700)
    schedule = assignments(seed, durations)
    write(
        directory / "plan.json",
        {
            "seed": seed,
            "assignments": schedule,
            "configuration": configuration or {},
        },
    )
    trials = []
    for index, row in enumerate(schedule, 1):
        if row["seconds"] == seconds:
            trial = directory / f"{index:02d}-{row['strategy']}"
            write_correct_trial(trial, index, row)
            trials.append(trial)
    return trials
