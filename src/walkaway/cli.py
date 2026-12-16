import argparse
import fcntl
import json
import os
import subprocess
import time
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
    sge.validate(script, args.options)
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
                    reconcile_submission(home, job, sge.queue())
                except (
                    OSError,
                    subprocess.SubprocessError,
                    ValueError,
                    ParseError,
                ) as error:
                    raise SystemExit(
                        f"Could not reconcile submission {job['id']}: {error}"
                    ) from error
                if not job["scheduler_id"]:
                    raise SystemExit(
                        f"Submission {job['id']} is still uncertain. See walkaway status."
                    )
                return job

        if not args.new:
            recovered = [job for job in matching if job.get("submission_recovered")]
            if recovered:
                return max(recovered, key=lambda job: job["submission_recovered"])

        job = lifecycle.intent(
            thread, script, args.options, list(WAKE_POLICIES[args.wake_on])
        )
        lifecycle.save(home, job)
        try:
            job.update(scheduler_id=sge.submit(job), state="accepted")
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            job.update(state="uncertain", error=str(error))
            raise SystemExit(
                f"Submission {job['id']} is uncertain. See walkaway status."
            ) from error
        finally:
            lifecycle.save(home, job)
        return job


def reconcile_submission(home, job, queue):
    scheduler_id = sge.submission_id(job, queue)
    if scheduler_id:
        job.update(
            scheduler_id=scheduler_id,
            state="accepted",
            submission_recovered=time.time_ns(),
        )
        job.pop("error", None)
    elif job["state"] == "submitting":
        job.update(state="uncertain", error="No scheduler reply was saved")
    else:
        return
    lifecycle.save(home, job)


def check(home):
    with (home / "submit.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        tracked = [
            job
            for job in lifecycle.jobs(home)
            if job["state"] not in {"succeeded", "failed"}
        ]
        queue = sge.queue() if tracked else []
        for job in tracked:
            if not job["scheduler_id"]:
                reconcile_submission(home, job, queue)

    states = {row.scheduler_id: row.state for row in queue}
    for job in tracked:
        if job["scheduler_id"]:
            lifecycle.observe(job, states.get(job["scheduler_id"]))
            if not job["scheduler_state"] and (result := sge.marker(job)):
                lifecycle.confirm(job, *result)
            lifecycle.save(home, job)

    for job in lifecycle.jobs(home):
        if job["wake_up"] and job["wake_up"]["state"] == "pending":
            notify(home, job)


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
        )
        if turn_id:
            lifecycle.acknowledge(wake, turn_id)
        wake.pop("error", None)
    except (OSError, WebSocketException, ValueError, KeyError) as error:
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
    batch.add_argument("script", type=Path)
    batch.add_argument("options", nargs=argparse.REMAINDER)
    commands.add_parser("status")
    commands.add_parser("monitor").add_argument("--once", action="store_true")
    args = parser.parse_args()
    home = Path(os.getenv("WALKAWAY_HOME", "~/.walkaway")).expanduser()
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.command == "submit":
        result = submit(home, args)
    else:
        if args.command == "monitor":
            monitor(home, args.once)
        result = lifecycle.jobs(home)
    print(json.dumps(result, indent=2, default=str))
