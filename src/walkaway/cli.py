import argparse
import fcntl
import json
import os
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from xml.etree.ElementTree import ParseError

from websockets.exceptions import WebSocketException

from . import codex, lifecycle, sge

WAKE_POLICIES = {
    "success-or-failure": ("succeeded", "failed"),
    "success-only": ("succeeded",),
    "failure-only": ("failed",),
}


def submit(home, args):
    thread = os.getenv("CODEX_THREAD_ID")
    if not thread:
        raise SystemExit("Submit inside the dedicated Codex CLI thread")
    script = args.script.read_text()
    array_range = sge.validate(script, args.options)
    with (home / "submit.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        matching = [
            job
            for job in lifecycle.jobs(home)
            if (job["thread"], job["script"], job["options"])
            == (thread, script, args.options)
        ]
        for job in matching:
            if not job["scheduler_id"]:
                try:
                    scheduler_id = sge.submission_id(job, sge.queue())
                except (
                    OSError,
                    subprocess.SubprocessError,
                    ValueError,
                    ParseError,
                ) as error:
                    raise SystemExit(
                        f"Could not reconcile submission {job['id']}: {error}"
                    ) from error
                observe_submission(home, job, scheduler_id)
                if not job["scheduler_id"]:
                    raise SystemExit(
                        f"Submission {job['id']} is still uncertain. See walkaway status."
                    )
                return job

        if not args.new:
            latest = max(
                matching,
                key=lambda job: job.get(
                    "submitted_at_ns", job.get("submission_recovered", 0)
                ),
                default=None,
            )
            if latest and latest.get("submission_recovered"):
                return latest

        policy = list(WAKE_POLICIES[args.wake_on])
        if args.wake_on_cancel:
            policy.append("cancelled")
        job = lifecycle.intent(thread, script, args.options, policy)
        if array_range:
            job.update(
                array_range=array_range,
                stdout=job["stdout"] + "." + sge.TASK_ID_PLACEHOLDER,
            )
        lifecycle.save(home, job)
        try:
            accept_submission(job, sge.submit(job))
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            lifecycle.uncertain(job, str(error))
            if isinstance(error, sge.ArrayRangeMismatch):
                job["reported_array_range"] = error.reported_range
            raise SystemExit(
                f"Submission {job['id']} is uncertain. See walkaway status."
            ) from error
        finally:
            lifecycle.save(home, job)
        return job


def accept_submission(job, scheduler_id, *, recovered=False):
    lifecycle.accept(job, scheduler_id, recovered=recovered)
    if array_range := job.get("array_range"):
        job["tasks"] = {
            str(task): {"state": "accepted"} for task in sge.task_ids(array_range)
        }


def observe_submission(home, job, scheduler_id):
    previous_error = job.pop("observation_error", None)
    if scheduler_id:
        accept_submission(job, scheduler_id, recovered=True)
    elif job["state"] == "submitting":
        lifecycle.uncertain(job, "No scheduler reply was saved")
    elif previous_error is None:
        return
    lifecycle.save(home, job)


def cancel(home, job_id):
    directory = lifecycle.cancellation_dir(home)
    directory.mkdir(mode=0o700, exist_ok=True)
    with (directory / "cancel.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        job = next((job for job in lifecycle.jobs(home) if job["id"] == job_id), None)
        if job is None or not job["scheduler_id"]:
            raise SystemExit("Specify the Walkaway ID of an accepted job")
        if job.get("array_range"):
            raise SystemExit("Only single jobs support cancellation")
        existing = lifecycle.with_cancellation(home, job)
        if "cancellation" in existing or job["state"] in lifecycle.TERMINAL_OUTCOMES:
            return existing

        request = {
            "id": job_id,
            "scheduler_id": job["scheduler_id"],
            "requested_at": datetime.now(UTC).isoformat(),
            "status": "uncertain",
        }
        lifecycle.save(directory, request)
        request.update(sge.cancel(job))
        lifecycle.save(directory, request)
        return lifecycle.with_cancellation(home, job)


def check(home):
    with (home / "submit.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        tracked = [
            job
            for job in lifecycle.jobs(home)
            if job["state"] not in lifecycle.TERMINAL_OUTCOMES
        ]
        queue = sge.queue() if tracked else []
        for job in tracked:
            if not job["scheduler_id"]:
                try:
                    scheduler_id = sge.submission_id(job, queue)
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    if not job.get("array_range"):
                        raise
                    job["observation_error"] = str(error)
                    lifecycle.save(home, job)
                else:
                    observe_submission(home, job, scheduler_id)

    array_states = {
        (row.scheduler_id, row.name, task): row.state
        for row in queue
        for task in row.tasks
        if task is not None
    }
    states = {
        (row.scheduler_id, task): row.state for row in queue for task in row.tasks
    }
    for job in tracked:
        if job["scheduler_id"]:
            if "tasks" in job:
                check_array(home, job, array_states)
            else:
                lifecycle.observe(job, states.get((job["scheduler_id"], None)))
                if not job["scheduler_state"]:
                    result = sge.marker(job)
                    if result:
                        lifecycle.confirm(job, *result)
                    elif evidence := sge.deletion_evidence(
                        lifecycle.with_cancellation(home, job)
                    ):
                        lifecycle.confirm(job, "cancelled", evidence)
                lifecycle.save(home, job)

    for job in lifecycle.jobs(home):
        if job["wake_up"] and job["wake_up"]["state"] != "delivered":
            notify(home, job)


def check_array(home, job, states):
    absent = []
    for task_id, task in job["tasks"].items():
        if task["state"] in lifecycle.TERMINAL_OUTCOMES:
            continue
        state = states.get((job["scheduler_id"], sge.job_name(job), task_id))
        lifecycle.observe(task, state)
        if not state:
            absent.append(task_id)

    try:
        for task_id, (outcome, evidence) in sge.array_markers(job, absent):
            job["tasks"][task_id].update(state=outcome, evidence=evidence)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        job["observation_error"] = str(error)
    else:
        job.pop("observation_error", None)
    finally:
        lifecycle.reconcile_array(job)
        lifecycle.save(home, job)


def notify(home, job):
    wake: lifecycle.WakeUp = job["wake_up"]

    def before_send():
        lifecycle.begin_delivery(wake)
        lifecycle.save(home, job)

    try:
        turn_id = codex.deliver(
            home / "server.sock",
            job["thread"],
            job["scheduler_id"],
            job["state"],
            wake["id"],
            before_send,
            reconcile=wake["state"] == "uncertain",
        )
        if turn_id:
            lifecycle.acknowledge(wake, turn_id)
            wake.pop("error", None)
        elif wake["state"] == "pending":
            wake.pop("error", None)
    except codex.TurnRejected as error:
        wake.update(state="pending", error=str(error))
    except (
        OSError,
        WebSocketException,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as error:
        wake["error"] = str(error)
    lifecycle.save(home, job)


def monitor(home, once):
    with (home / "monitor.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            try:
                check(home)
            except (
                OSError,
                ValueError,
                ParseError,
                subprocess.SubprocessError,
            ) as error:
                if once:
                    raise
                print(error, flush=True)
            if once:
                return
            time.sleep(30)


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    batch = commands.add_parser("submit")
    batch.add_argument(
        "--wake-on",
        choices=WAKE_POLICIES,
        default="success-or-failure",
        help="Rendezvous policy (default: %(default)s). Place before SCRIPT.",
    )
    batch.add_argument(
        "--new",
        action="store_true",
        help="Start a new job after a recovered submission.",
    )
    batch.add_argument(
        "--wake-on-cancel",
        action="store_true",
        help="Include confirmed cancellation in the Rendezvous policy.",
    )
    batch.add_argument("script", type=Path)
    batch.add_argument("options", nargs=argparse.REMAINDER)
    commands.add_parser("status")
    commands.add_parser("cancel").add_argument("job_id", metavar="WALKAWAY_ID")
    commands.add_parser("monitor").add_argument("--once", action="store_true")
    args = parser.parse_args()
    home = Path(os.getenv("WALKAWAY_HOME", "~/.walkaway")).expanduser()
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.command == "submit":
        result = submit(home, args)
    elif args.command == "cancel":
        result = cancel(home, args.job_id)
    else:
        if args.command == "monitor":
            monitor(home, args.once)
        result = [
            lifecycle.with_cancellation(home, job) for job in lifecycle.jobs(home)
        ]
    print(json.dumps(result, indent=2, default=str))
