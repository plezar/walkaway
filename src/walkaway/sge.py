import base64
import re
import shlex
import subprocess
from collections.abc import Iterator
from itertools import batched
from typing import NamedTuple
from xml.etree import ElementTree

TASK_ID_PLACEHOLDER = "$TASK_ID"
ARRAY_RANGE_MISMATCH = "qsub accepted an unexpected array range: "


class ArrayRangeMismatch(ValueError):
    def __init__(self, job_id: str, reported_range: str):
        self.reported_range = reported_range
        super().__init__(f"{ARRAY_RANGE_MISMATCH}{job_id}.{reported_range}")


def ssh(command: str, stdin: str = "") -> bytes:
    return subprocess.run(
        ["ssh", "-T", "-oBatchMode=yes", "-oConnectTimeout=8", "bastion", command],
        input=stdin.encode(),
        stdout=subprocess.PIPE,
        timeout=25,
        check=True,
    ).stdout


def task_ids(spec: str) -> range:
    match = re.fullmatch(r"([0-9]+)(?:-([0-9]+)(?::([0-9]+))?)?", spec)
    if not match:
        raise ValueError(f"Invalid SGE array range: {spec}")
    first, last, step = match.groups()
    start, end, stride = int(first), int(last or first), int(step or "1")
    if start < 1 or end < start or stride < 1 or end > 2**31 - 1:
        raise ValueError(f"Invalid SGE array range: {spec}")
    return range(start, end + 1, stride)


def validate(script: str, options: list[str]) -> str | None:
    if re.search(r"(?m)^\s*#\$", script):
        raise ValueError("Pass resource options on the command line")
    remaining = iter(options)
    array_range = None
    for flag in remaining:
        if flag not in {"-pe", "-l", "-q", "-P", "-A", "-t"}:
            raise ValueError(f"Unsupported qsub option: {flag}")
        for _ in range(2 if flag == "-pe" else 1):
            value = next(remaining, "")
            if not value or value.startswith("-"):
                raise ValueError(f"Missing value for {flag}")
        if flag == "-t":
            if array_range is not None:
                raise ValueError("Specify -t only once")
            task_ids(value)
            array_range = value
    return array_range


def job_name(job: dict) -> str:
    return "wa" + job["id"]


def submit(job: dict) -> str:
    command = shlex.join(
        [
            "qsub",
            "-terse",
            "-cwd",
            "-S",
            "/bin/bash",
            "-N",
            job_name(job),
            "-o",
            job["stdout"],
            *job["options"],
        ]
    )
    delimiter = "WALKAWAY_SCRIPT"
    while delimiter in job["script"].splitlines():
        delimiter += "_"
    script = job["script"]
    if not script.endswith("\n"):
        script += "\n"
    wrapper = f"#!/bin/bash\n/bin/bash -s <<'{delimiter}'\n{script}{delimiter}\n"
    task_format = " %s" if job.get("array_range") else ""
    task_arg = ' "$SGE_TASK_ID"' if task_format else ""
    wrapper += f"""rc=$?
printf '\\nWALKAWAY {job["id"]} %s{task_format} %s\\n' "$JOB_ID"{task_arg} "$rc"
exit "$rc"
"""
    reply = ssh(command, wrapper).decode().strip()
    match = re.fullmatch(r"([0-9]+)(?:\.([0-9:-]+))?", reply)
    if not match or (match[2] and not job.get("array_range")):
        raise ValueError(f"Unrecognized qsub response: {reply}")
    if match[2] and task_ids(match[2]) != task_ids(job["array_range"]):
        raise ArrayRangeMismatch(match[1], match[2])
    return match[1]


def cancel(job: dict) -> dict[str, str]:
    # Target the unique submission name so a recycled numeric ID is safe.
    command = f"qdel {shlex.quote(job_name(job))} 2>&1"
    try:
        output = ssh(command)
    except subprocess.CalledProcessError as error:
        return {
            "status": "uncertain" if error.returncode == 255 else "rejected",
            "response": (error.output or b"").decode(errors="replace").strip(),
            "error": str(error),
        }
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"status": "uncertain", "error": str(error)}
    return {"status": "accepted", "response": output.decode(errors="replace").strip()}


def deletion_evidence(job: dict) -> str | None:
    request = job.get("cancellation")
    if not request or request["status"] != "accepted":
        return None
    if request["scheduler_id"] != job["scheduler_id"]:
        return None
    scheduler_id = re.escape(job["scheduler_id"])
    for line in request["response"].splitlines():
        if re.fullmatch(rf"\S+ has deleted job {scheduler_id}", line):
            return line
    return None


class QueueJob(NamedTuple):
    scheduler_id: str
    name: str
    state: str
    tasks: tuple[str | None, ...]


def queue() -> list[QueueJob]:
    root = ElementTree.fromstring(ssh('qstat -xml -g d -u "$USER"'))
    if root.tag != "job_info":
        raise ValueError("Unexpected qstat response")
    return [
        QueueJob(
            row.findtext("JB_job_number", ""),
            row.findtext("JB_name", ""),
            row.findtext("state", ""),
            tuple(
                str(task) for span in spec.split(",") for task in task_ids(span.strip())
            )
            if (spec := row.findtext("tasks") or row.findtext("JAT_task_number"))
            else (None,),
        )
        for row in root.iter("job_list")
    ]


def submission_id(job: dict, queue: list[QueueJob]) -> str | None:
    # Older intents recorded the discrepancy only in the error text.
    if job.get("reported_array_range") or job.get("error", "").startswith(
        ARRAY_RANGE_MISMATCH
    ):
        return None
    matches = {row.scheduler_id for row in queue if row.name == job_name(job)}
    if matches:
        if len(matches) == 1 and re.fullmatch(
            "[0-9]+", scheduler_id := next(iter(matches))
        ):
            return scheduler_id
        return None
    if array_range := job.get("array_range"):
        tasks = [str(task) for task in task_ids(array_range)]
        marker_ids = {
            result.scheduler_id for _, result in read_array_markers(job, tasks)
        }
        return next(iter(marker_ids)) if len(marker_ids) == 1 else None
    if result := read_marker(job):
        return result.scheduler_id
    return None


class CompletionMarker(NamedTuple):
    scheduler_id: str
    outcome: str
    evidence: str


def read_marker(job: dict) -> CompletionMarker | None:
    path = shlex.quote(job["stdout"])
    log = ssh(f"if test -f {path}; then tail -c 4096 {path}; fi")
    return match_marker(job, log)


def marker(job: dict) -> tuple[str, str] | None:
    result = read_marker(job)
    if result and result.scheduler_id == job["scheduler_id"]:
        return result.outcome, result.evidence
    return None


def array_markers(job: dict, tasks: list[str]) -> Iterator[tuple[str, tuple[str, str]]]:
    for task, marker in read_array_markers(job, tasks):
        if marker.scheduler_id == job["scheduler_id"]:
            yield task, (marker.outcome, marker.evidence)


def read_array_markers(
    job: dict, tasks: list[str]
) -> Iterator[tuple[str, CompletionMarker]]:
    # Limit the work per SSH request. Encode each tail so binary log output
    # cannot interfere with the per-task delimiters.
    unreadable = []
    for batch in batched(tasks, 64):
        paths = [
            shlex.quote(job["stdout"].replace(TASK_ID_PLACEHOLDER, task))
            for task in batch
        ]
        script = (
            "set -e -o pipefail\n"
            "for path in " + " ".join(paths) + "; do\n"
            '  if test -f "$path"; then\n'
            '    if log=$(tail -c 4096 "$path" | base64 | tr -d "\\n"); then\n'
            '      printf "%s" "$log"\n'
            "    else\n"
            '      printf "!"\n'
            "    fi\n"
            "  fi\n"
            "  printf '\\n'\n"
            "done\n"
        )
        logs = ssh("/bin/bash -s", script)
        for task, encoded in zip(batch, logs.splitlines(), strict=True):
            if encoded == b"!":
                unreadable.append(task)
                continue
            log = base64.b64decode(encoded, validate=True)
            if result := match_marker(job, log, task):
                yield task, result
    if unreadable:
        raise ValueError(
            "Could not read stdout for array tasks: " + ", ".join(unreadable)
        )


def match_marker(
    job: dict, log: bytes, task: str | None = None
) -> CompletionMarker | None:
    if not log.endswith(b"\n"):
        return None
    line = log.splitlines()[-1].decode("ascii", errors="replace")
    pattern = rf"WALKAWAY {re.escape(job['id'])} ([0-9]+) "
    if task is not None:
        pattern += re.escape(task) + " "
    if match := re.fullmatch(pattern + r"([0-9]{1,3})", line):
        return CompletionMarker(
            match[1], "succeeded" if match[2] == "0" else "failed", line
        )
    return None
