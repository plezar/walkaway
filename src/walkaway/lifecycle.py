import json
import os
import time
from pathlib import Path
from typing import Literal, NotRequired, TypedDict
from uuid import uuid4

ARRAY_OUTCOME_PRECEDENCE = ("failed", "cancelled", "succeeded")
TERMINAL_OUTCOMES = frozenset(ARRAY_OUTCOME_PRECEDENCE)
WAKE_POLICIES = {
    "success-or-failure": ("succeeded", "failed"),
    "success-only": ("succeeded",),
    "failure-only": ("failed",),
}
EVIDENCE_GRACE = 120
UNRESOLVED_INTERVAL = 300
# How long an unconfirmed send may take to show up before the user is asked
# to approve it.
HELD_AFTER = 10


class DeliveryRejected(Exception):
    """The Agent host refused the Wake-up, so it was not delivered."""


class Unreachable(Exception):
    """No running process of the Conversation can receive the Wake-up now.

    The message says how the user can make it reachable again.
    """


def wake_up_marker(wake_id: str) -> str:
    return f"Walkaway Wake-up {wake_id}."


def wake_up_message(wake_id: str, subject: str, outcome: str) -> str:
    return f"{wake_up_marker(wake_id)} {subject} {outcome}."


class WakeUp(TypedDict):
    id: str
    state: Literal["pending", "uncertain", "delivered"]
    turn_id: NotRequired[str]
    error: NotRequired[str]
    # The host process an unconfirmed send went to, and when.
    sent_to: NotRequired[str]
    sent_at: NotRequired[float]
    # The reasons the user has already been notified for.
    notified: NotRequired[list[str]]


def begin_delivery(wake: WakeUp, process: str | None = None):
    # Until the acknowledgement is persisted a crash leaves the send ambiguous.
    wake.pop("error", None)
    wake["state"] = "uncertain"
    if process is not None:
        wake.update(sent_to=process, sent_at=time.time())


def may_resend(wake: WakeUp, process: str | None) -> bool:
    """Whether an unconfirmed send may be repeated to `process`.

    A held message lives as long as the process that holds it, so only a
    different process of the Conversation may receive the Wake-up again.
    """
    return process is not None and process != wake.get("sent_to")


def awaits_approval(wake: WakeUp) -> bool:
    return "sent_to" in wake and time.time() - wake["sent_at"] >= HELD_AFTER


def acknowledge(wake: WakeUp, turn_id: str):
    wake["turn_id"] = turn_id
    wake["state"] = "delivered"


def reject_delivery(wake: WakeUp, error: str):
    wake.update(state="pending", error=error)


def new_record(origin: dict, policy: list[str]) -> dict:
    return {
        "id": uuid4().hex,
        "submitted_at_ns": time.time_ns(),
        **origin,
        "policy": policy,
        "wake_up": None,
    }


def new_job(origin: dict, policy: list[str]) -> dict:
    job = new_record(origin, policy)
    job["stdout"] = f"walkaway-{job['id']}.out"
    return job


def is_sge_job(job: dict) -> bool:
    # Older SGE records have no kind field.
    return job.get("kind") not in {"local", "watch"}


def accept(job: dict, scheduler_id: str, *, recovered: bool = False):
    job.update(scheduler_id=scheduler_id, state="accepted")
    job.pop("error", None)
    if recovered:
        job["submission_recovered"] = time.time_ns()


def uncertain(job: dict, error: str):
    job.update(state="uncertain", error=error)


def job_path(home: Path, job_id: str) -> Path:
    return home / f"{job_id}.json"


def read_job(path: Path) -> dict:
    return json.loads(path.read_text())


def save(home: Path, job: dict):
    path = job_path(home, job["id"])
    with path.with_suffix(".tmp").open("w") as out:
        json.dump(job, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, path)


def jobs(home: Path):
    return [read_job(path) for path in sorted(home.glob("*.json"))]


def is_outstanding(job: dict) -> bool:
    wake = job.get("wake_up")
    return bool(
        (
            job["state"] not in TERMINAL_OUTCOMES
            and not (job["state"] == "condition-met" and wake)
        )
        or (wake and wake["state"] != "delivered")
        or (job.get("policy_executable") and not wake)
    )


def outstanding_work(home: Path) -> list[str]:
    return [job["id"] for job in jobs(home) if is_outstanding(job)]


def cancellation_dir(home: Path) -> Path:
    return home / "cancellations"


def with_cancellation(home: Path, job: dict) -> dict:
    path = cancellation_dir(home) / (job["id"] + ".json")
    try:
        request = json.loads(path.read_text())
    except FileNotFoundError:
        return job
    return {**job, "cancellation": request}


def clear_evidence_wait(job: dict):
    for key in ("missing_since", "unresolved_reason", "next_evidence_at"):
        job.pop(key, None)


def note_queue_disappearance(job: dict):
    job.setdefault("missing_since", time.time())


def await_evidence(job: dict, reason: str):
    observe(job, None)
    now = time.time()
    since = job.setdefault("missing_since", now)
    if now - since >= EVIDENCE_GRACE:
        job.update(
            state="unresolved",
            unresolved_reason=reason,
            next_evidence_at=now + UNRESOLVED_INTERVAL,
        )


def observe(job: dict, state: str | None):
    if state:
        clear_evidence_wait(job)
    job["scheduler_state"] = state
    job["state"] = {"r": "running", "qw": "queued", None: "awaiting evidence"}.get(
        state, "active"
    )


def request_wake_up(job: dict):
    job["wake_up"] = WakeUp(id=uuid4().hex, state="pending")


def confirm(job: dict, outcome: str, evidence: str | None = None):
    clear_evidence_wait(job)
    job["state"] = outcome
    job.setdefault("finished_at_ns", time.time_ns())
    if evidence is not None:
        job["evidence"] = evidence
    if outcome in job["policy"]:
        request_wake_up(job)


def reconcile_array(job: dict):
    states = {task["state"] for task in job["tasks"].values()}
    if states and states.issubset(TERMINAL_OUTCOMES):
        for outcome in ARRAY_OUTCOME_PRECEDENCE:
            if outcome in states:
                confirm(job, outcome)
                return
    unresolved = {
        task_id: task
        for task_id, task in job["tasks"].items()
        if task["state"] == "unresolved"
    }
    if unresolved:
        job["unresolved_reason"] = "; ".join(
            f"task {task_id}: {task['unresolved_reason']}"
            for task_id, task in unresolved.items()
        )
    else:
        job.pop("unresolved_reason", None)
    if unresolved and states <= TERMINAL_OUTCOMES | {"unresolved"}:
        job["state"] = "unresolved"
        job["next_evidence_at"] = min(
            task["next_evidence_at"] for task in unresolved.values()
        )
    else:
        job.pop("next_evidence_at", None)
        job["state"] = (
            "awaiting evidence" if "awaiting evidence" in states else "active"
        )
