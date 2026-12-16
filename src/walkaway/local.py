import fcntl
import subprocess
import sys
from pathlib import Path

from . import lifecycle


def worker_lock(home: Path, job: dict) -> Path:
    return home / f"{job['id']}.worker.lock"


def launch(home: Path, thread: str, argv: list[str], policy: list[str]) -> dict:
    job = lifecycle.new_job(thread, policy)
    job.update(
        kind="local",
        argv=argv,
        stdout=str(home / job["stdout"]),
        state="running",
        codex_backend="daemon",
    )
    with (
        worker_lock(home, job).open("xb") as lock,
        Path(job["stdout"]).open("xb") as output,
    ):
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
                stderr=subprocess.STDOUT,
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
        job.update(exit_code=None, error=str(error))
        lifecycle.confirm(job, "failed", "local command could not start")
    else:
        job["exit_code"] = result.returncode
        lifecycle.confirm(
            job,
            "succeeded" if result.returncode == 0 else "failed",
            "local process exit",
        )
    # The monitor only writes local records after a Wake-up has been published.
    lifecycle.save(record.parent, job)


if __name__ == "__main__":
    execute(Path(sys.argv[1]))
