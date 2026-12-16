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
    job = lifecycle.intent(
        thread, script, args.options, list(WAKE_POLICIES[args.wake_on])
    )
    lifecycle.save(home, job)
    try:
        job.update(scheduler_id=sge.submit(job), state="accepted")
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        job.update(state="uncertain", error=str(error))
        raise
    finally:
        lifecycle.save(home, job)
    return job


def check(home):
    tracked = [
        job
        for job in lifecycle.jobs(home)
        if job["scheduler_id"] and job["state"] not in {"succeeded", "failed"}
    ]
    if tracked:
        queue = sge.queue()
        for job in tracked:
            lifecycle.observe(job, queue.get(job["scheduler_id"]))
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
