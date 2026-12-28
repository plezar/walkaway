"""Durable Wake-up delivery for the monitor and SessionStart hook."""

import fcntl
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from . import hosts, lifecycle, notification, rendezvous

# How long an unconfirmed send may take to show up before the user is asked
# to approve it.
HELD_AFTER = 10


def _begin_delivery(wake: lifecycle.WakeUp, process: str | None = None):
    # Until the acknowledgement is persisted a crash leaves the send ambiguous.
    wake.pop("error", None)
    wake["state"] = "uncertain"
    if process is not None:
        wake.update(sent_to=process, sent_at=time.time())


def _may_resend(wake: lifecycle.WakeUp, process: str | None) -> bool:
    """Whether an unconfirmed send may be repeated to `process`.

    A held message lives as long as the process that holds it, so only a
    different process of the Conversation may receive the Wake-up again.
    """
    return process is not None and process != wake.get("sent_to")


def awaits_approval(wake: lifecycle.WakeUp) -> bool:
    return "sent_to" in wake and time.time() - wake["sent_at"] >= HELD_AFTER


def _acknowledge(wake: lifecycle.WakeUp, turn_id: str):
    wake["turn_id"] = turn_id
    wake["state"] = "delivered"


def _reject_delivery(wake: lifecycle.WakeUp, error: str):
    wake.update(state="pending", error=error)


@contextmanager
def _delivery_lock(home: Path, job_id: str):
    # The monitor and the SessionStart hook may deliver at the same time.
    with (home / f"{job_id}.delivery.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def deliver(home: Path, job_id: str) -> None:
    """Deliver or reconcile the job's Wake-up from its latest durable record."""
    with rendezvous.record_lock(home, job_id), _delivery_lock(home, job_id):
        job = lifecycle.read_job(lifecycle.job_path(home, job_id))
        wake = job["wake_up"]
        if wake and wake["state"] != "delivered":
            _deliver_wake_up(home, job)


def _deliver_wake_up(home: Path, job: dict):
    wake: lifecycle.WakeUp = job["wake_up"]

    def before_send(process=None):
        _begin_delivery(wake, process)
        lifecycle.save(home, job)

    match job.get("kind"):
        case "local":
            subject = f"Local job {job['id']}"
        case "watch":
            subject = f"Watch {job['id']}"
        case _:
            subject = f"CRC job {job['scheduler_id']}"
    if job.get("label"):
        subject += f' "{job["label"]}"'
    outcome = (
        "met its Rendezvous condition" if job.get("policy_executable") else job["state"]
    )

    try:
        conversation = hosts.conversation_of(home, job)
        receipt = None
        should_send = wake["state"] == "pending"
        if not should_send:
            receipt = conversation.reconcile(
                wake["id"], queued=wake["state"] == "queued"
            )
            should_send = not receipt and _may_resend(wake, conversation.process())
            if not receipt and not should_send and awaits_approval(wake):
                _post_notification(
                    wake,
                    "held",
                    f"{subject} {outcome}. Approve Walkaway's message in "
                    f"{conversation.describe()} to receive its Wake-up.",
                )
        if should_send:
            message = lifecycle.wake_up_message(wake["id"], subject, outcome)
            receipt = conversation.deliver(wake["id"], message, before_send)
        if isinstance(receipt, lifecycle.Queued):
            wake.update(state="queued", submission_id=receipt.submission_id)
            # A resume can fail or lose its reply after the queue accepted us.
            lifecycle.save(home, job)
            receipt = conversation.reconcile(wake["id"], queued=True)
        if isinstance(receipt, str) and receipt:
            _acknowledge(wake, receipt)
        if wake["state"] != "uncertain":
            wake.pop("error", None)
    except lifecycle.DeliveryRejected as error:
        _reject_delivery(wake, str(error))
    except lifecycle.Unreachable as error:
        wake["error"] = str(error)
        _post_notification(wake, "unreachable", f"{subject} {outcome}. {error}")
    except hosts.ERRORS as error:
        wake["error"] = str(error)
    lifecycle.save(home, job)


def _post_notification(wake: lifecycle.WakeUp, reason: str, text: str):
    """Notify the user once per reason that a Wake-up waits on them."""
    notified = wake.setdefault("notified", [])
    if reason in notified:
        return
    try:
        notification.post(text)
    except (OSError, subprocess.SubprocessError) as error:
        # Retried on the next pass.
        print(f"Could not post a notification: {error}", file=sys.stderr)
    else:
        notified.append(reason)
