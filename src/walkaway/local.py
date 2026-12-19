import fcntl
import subprocess
import sys
from contextlib import ExitStack, nullcontext
from pathlib import Path

from . import lifecycle, rendezvous


def worker_lock(home: Path, job: dict) -> Path:
    return home / f"{job['id']}.worker.lock"


def watch(home: Path, origin: dict, executable: Path) -> dict:
    job = lifecycle.new_record(origin, [])
    job.update(
        kind="watch",
        state="watching",
        **rendezvous.settings(executable),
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
            **rendezvous.settings(executable_policy),
        )
    with ExitStack() as stack:
        if executable_policy is not None:
            stack.enter_context(rendezvous.record_lock(home, job["id"]))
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
    with rendezvous.record_lock(record.parent, job["id"]) if custom else nullcontext():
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


if __name__ == "__main__":
    execute(Path(sys.argv[1]))
