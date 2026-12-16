import json
import subprocess
import sys
from pathlib import Path

from . import lifecycle


def launch(home: Path, thread: str, argv: list[str], policy: list[str]) -> dict:
    job = lifecycle.new_job(thread, policy)
    job.update(
        kind="local",
        argv=argv,
        stdout=str(home / job["stdout"]),
        state="running",
        codex_backend="daemon",
    )
    with Path(job["stdout"]).open("xb") as output:
        lifecycle.save(home, job)
        try:
            subprocess.Popen(
                [
                    sys.executable,
                    "-P",
                    "-m",
                    "walkaway.local",
                    str(home / f"{job['id']}.json"),
                ],
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
            )
        except OSError as error:
            job.update(state="unresolved", unresolved_reason=str(error))
            lifecycle.save(home, job)
            raise OSError(f"{job['id']}: {error}") from error
    return job


def execute(record: Path):
    job = json.loads(record.read_text())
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
