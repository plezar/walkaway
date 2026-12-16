import json
import os
import time
from pathlib import Path
from typing import Literal, NotRequired, TypedDict
from uuid import uuid4

ARRAY_OUTCOME_PRECEDENCE = ("failed", "cancelled", "succeeded")
TERMINAL_OUTCOMES = frozenset(ARRAY_OUTCOME_PRECEDENCE)


class WakeUp(TypedDict):
    id: str
    state: Literal["pending", "uncertain", "delivered"]
    turn_id: NotRequired[str]
    error: NotRequired[str]


def begin_delivery(wake: WakeUp):
    # Until the acknowledgement is persisted a crash leaves the send ambiguous.
    wake.pop("error", None)
    wake["state"] = "uncertain"


def acknowledge(wake: WakeUp, turn_id: str):
    wake["turn_id"] = turn_id
    wake["state"] = "delivered"


def intent(thread: str, script: str, options: list[str], policy: list[str]) -> dict:
    key = uuid4().hex
    return {
        "id": key,
        "submitted_at_ns": time.time_ns(),
        "thread": thread,
        "script": script,
        "options": options,
        "stdout": f"walkaway-{key}.out",
        "policy": policy,
        "state": "submitting",
        "scheduler_id": None,
        "wake_up": None,
    }


def accept(job: dict, scheduler_id: str, *, recovered: bool = False):
    job.update(scheduler_id=scheduler_id, state="accepted")
    job.pop("error", None)
    if recovered:
        job["submission_recovered"] = time.time_ns()


def uncertain(job: dict, error: str):
    job.update(state="uncertain", error=error)


def save(home: Path, job: dict):
    path = home / (job["id"] + ".json")
    with path.with_suffix(".tmp").open("w") as out:
        json.dump(job, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, path)


def jobs(home: Path):
    return [json.loads(path.read_text()) for path in sorted(home.glob("*.json"))]


def cancellation_dir(home: Path) -> Path:
    return home / "cancellations"


def with_cancellation(home: Path, job: dict) -> dict:
    path = cancellation_dir(home) / (job["id"] + ".json")
    try:
        request = json.loads(path.read_text())
    except FileNotFoundError:
        return job
    return {**job, "cancellation": request}


def observe(job: dict, state: str | None):
    job["scheduler_state"] = state
    job["state"] = {"r": "running", "qw": "queued", None: "awaiting evidence"}.get(
        state, "active"
    )


def confirm(job: dict, outcome: str, evidence: str | None = None):
    job["state"] = outcome
    if evidence is not None:
        job["evidence"] = evidence
    if outcome in job["policy"]:
        job["wake_up"] = WakeUp(id=uuid4().hex, state="pending")


def reconcile_array(job: dict):
    states = {task["state"] for task in job["tasks"].values()}
    if states and states.issubset(TERMINAL_OUTCOMES):
        for outcome in ARRAY_OUTCOME_PRECEDENCE:
            if outcome in states:
                confirm(job, outcome)
                return
    job["state"] = "awaiting evidence" if "awaiting evidence" in states else "active"
