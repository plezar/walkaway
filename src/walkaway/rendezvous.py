"""Executable Rendezvous policies and their durable transitions."""

import fcntl
import os
import signal
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryFile

from . import lifecycle


@contextmanager
def record_lock(home: Path, job_id: str):
    with (home / f"{job_id}.policy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


POLICY_TIMEOUT = 30


def settings(executable: Path) -> dict:
    return {
        "policy_executable": str(executable.absolute()),
        "policy_cwd": str(Path.cwd()),
    }


def evaluate(home: Path, job: dict) -> dict | None:
    """Evaluate a Delegated job and return its saved record if it changed."""
    if not job.get("policy_executable") or job["wake_up"]:
        return None
    job_id = job["id"]
    record = lifecycle.job_path(home, job_id)
    # Launch holds this lock until the worker is started or startup fails.
    with record_lock(home, job_id):
        job = lifecycle.read_job(record)
    if job["wake_up"] or job["state"] == "unresolved":
        return None

    previous_error = job.get("policy_error")
    satisfied, error = _invoke(job)
    if not satisfied and error == previous_error:
        return None

    if satisfied:
        job.setdefault("finished_at_ns", time.time_ns())

    # The worker may have saved its exit evidence during policy execution.
    with record_lock(home, job_id):
        latest = lifecycle.read_job(record)
        if latest["wake_up"]:
            return None
        if satisfied:
            latest.setdefault("finished_at_ns", job["finished_at_ns"])
            lifecycle.request_wake_up(latest)
            if latest.get("kind") == "watch":
                latest["state"] = "condition-met"
        if error is None:
            latest.pop("policy_error", None)
        else:
            latest["policy_error"] = error
        lifecycle.save(home, latest)
        return latest


def _invoke(job: dict) -> tuple[bool, str | None]:
    env = dict(os.environ)
    env.pop("WALKAWAY_LAUNCH_STDOUT", None)
    if "stdout" in job:
        env["WALKAWAY_LAUNCH_STDOUT"] = job["stdout"]
    env.pop("WALKAWAY_LAUNCH_EXIT_CODE", None)
    if "exit_code" in job:
        exit_code = job["exit_code"]
        env["WALKAWAY_LAUNCH_EXIT_CODE"] = "" if exit_code is None else str(exit_code)
    try:
        with (
            TemporaryFile() as stderr,
            subprocess.Popen(
                [job["policy_executable"]],
                cwd=job["policy_cwd"],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=stderr,
                start_new_session=True,
            ) as check,
        ):
            try:
                status = check.wait(timeout=POLICY_TIMEOUT)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(check.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                raise
            if status not in (0, 1):
                end = stderr.seek(0, os.SEEK_END)
                stderr.seek(max(0, end - 4096))
                detail = stderr.read(4096).decode(errors="replace").strip()
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        return False, str(error)
    if status == 0:
        return True, None
    if status == 1:
        return False, None
    message = f"Rendezvous policy exited with status {status}"
    return False, f"{message}: {detail}" if detail else message
