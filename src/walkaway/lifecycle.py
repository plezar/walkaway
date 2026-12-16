import json
import os
from pathlib import Path
from uuid import uuid4


def intent(thread: str, script: str, options: list[str]) -> dict:
    key = uuid4().hex
    return {
        "id": key,
        "thread": thread,
        "script": script,
        "options": options,
        "stdout": f"walkaway-{key}.out",
        "policy": ["succeeded", "failed"],
        "state": "submitting",
        "scheduler_id": None,
        "wake_up": None,
    }


def save(home: Path, job: dict):
    path = home / (job["id"] + ".json")
    with path.with_suffix(".tmp").open("w") as out:
        json.dump(job, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, path)


def jobs(home: Path):
    return [json.loads(path.read_text()) for path in sorted(home.glob("*.json"))]


def observe(job: dict, state: str | None):
    job["scheduler_state"] = state
    job["state"] = {"r": "running", "qw": "queued", None: "awaiting evidence"}.get(
        state, "active"
    )


def confirm(job: dict, outcome: str, evidence: str):
    job.update(state=outcome, evidence=evidence)
    if outcome in job["policy"]:
        job["wake_up"] = {"id": uuid4().hex, "state": "pending"}
