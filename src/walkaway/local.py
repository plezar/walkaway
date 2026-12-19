import fcntl
import os
import signal
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager, nullcontext
from pathlib import Path
from tempfile import TemporaryFile

from . import lifecycle


@contextmanager
def policy_record_lock(home: Path, job_id: str):
    with (home / f"{job_id}.policy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def worker_lock(home: Path, job: dict) -> Path:
    return home / f"{job['id']}.worker.lock"


POLICY_TIMEOUT = 30


def policy_settings(executable: Path) -> dict:
    return {
        "policy_executable": str(executable.absolute()),
        "policy_cwd": str(Path.cwd()),
    }


def watch(home: Path, origin: dict, executable: Path) -> dict:
    job = lifecycle.new_record(origin, [])
    job.update(
        kind="watch",
        state="watching",
        **policy_settings(executable),
    )
    lifecycle.save(home, job)
    return job


def launch(
    home: Path,
    origin: dict,
    argv: list[str],
    policy: list[str],
    executable_policy: Path | None = None,
) -> dict:
    job = lifecycle.new_job(origin, policy)
    job.update(
        kind="local",
        argv=argv,
        stdout=str(home / job["stdout"]),
        state="running",
    )
    if executable_policy is not None:
        job.update(
            stderr=str(home / f"walkaway-{job['id']}.err"),
            **policy_settings(executable_policy),
        )
    with ExitStack() as stack:
        if executable_policy is not None:
            stack.enter_context(policy_record_lock(home, job["id"]))
        lock = stack.enter_context(worker_lock(home, job).open("xb"))
        output = stack.enter_context(Path(job["stdout"]).open("xb"))
        stderr = (
            stack.enter_context(Path(job["stderr"]).open("xb"))
            if executable_policy is not None
            else subprocess.STDOUT
        )
        # The detached worker inherits the lock before the submitter closes it.
        # Its command does not inherit the descriptor.
        fcntl.flock(lock, fcntl.LOCK_EX)
        lifecycle.save(home, job)
        try:
            subprocess.Popen(
                [
                    sys.executable,
                    "-P",
                    "-m",
                    "walkaway.local",
                    str(lifecycle.job_path(home, job["id"])),
                ],
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=stderr,
                pass_fds=(lock.fileno(),),
            )
        except OSError as error:
            job.update(state="unresolved", unresolved_reason=str(error))
            lifecycle.save(home, job)
            raise OSError(f"{job['id']}: {error}") from error
    return job


def with_observation(home: Path, job: dict) -> dict:
    if job.get("kind") != "local" or job["state"] != "running":
        return job

    reason = "No observable local worker or saved command result"
    try:
        with worker_lock(home, job).open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return job
    except FileNotFoundError:
        reason = "Worker tracking is unavailable and no command result was saved"

    # A worker can publish its result between the listing and the lock check.
    # Report an unconfirmed outcome without writing over any late result.
    latest = lifecycle.read_job(lifecycle.job_path(home, job["id"]))
    if latest["state"] == "running":
        latest.update(state="unresolved", unresolved_reason=reason)
    return latest


def execute(record: Path):
    job = lifecycle.read_job(record)
    try:
        result = subprocess.run(job["argv"], check=False)
    except (OSError, ValueError) as error:
        print(f"Could not execute local command: {error}", file=sys.stderr, flush=True)
        exit_code = None
        launch_error = str(error)
    else:
        exit_code = result.returncode
        launch_error = None

    custom = job.get("policy_executable")
    with policy_record_lock(record.parent, job["id"]) if custom else nullcontext():
        if custom:
            job = lifecycle.read_job(record)
        job["exit_code"] = exit_code
        if launch_error is not None:
            job["error"] = launch_error
        lifecycle.confirm(
            job,
            "succeeded" if exit_code == 0 else "failed",
            "local command could not start"
            if exit_code is None
            else "local process exit",
        )
        lifecycle.save(record.parent, job)


def check_policy(job: dict) -> bool:
    if job["wake_up"] or job["state"] == "unresolved":
        return False

    previous_error = job.pop("policy_error", None)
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
        job["policy_error"] = str(error)
    else:
        if status == 0:
            job.setdefault("finished_at_ns", time.time_ns())
            lifecycle.request_wake_up(job)
            return True
        if status != 1:
            message = f"Rendezvous policy exited with status {status}"
            job["policy_error"] = f"{message}: {detail}" if detail else message
    return job.get("policy_error") != previous_error


if __name__ == "__main__":
    execute(Path(sys.argv[1]))
