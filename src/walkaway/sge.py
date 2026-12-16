import base64
import re
import shlex
import subprocess
from collections.abc import Iterator
from enum import StrEnum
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
    lines = accepted_deletion_reply(job, job.get("cancellation"))
    if not lines:
        return None
    scheduler_id = re.escape(job["scheduler_id"])
    for line in lines:
        if re.fullmatch(rf"\S+ has deleted job {scheduler_id}", line):
            return line
    return None


def accepted_deletion_reply(job: dict, request: dict | None) -> list[str]:
    if (
        request
        and request["status"] == "accepted"
        and request["scheduler_id"] == job["scheduler_id"]
    ):
        return request["response"].splitlines()
    return []


def array_deletions(
    job: dict, request: dict | None, tasks: list[str]
) -> Iterator[tuple[str, str]]:
    if not tasks:
        return
    scheduler_id = re.escape(job["scheduler_id"])
    remaining = {int(task): task for task in tasks}
    for line in accepted_deletion_reply(job, request):
        if match := re.fullmatch(
            rf"\S+ has deleted job-array task {scheduler_id}\.([0-9]+)", line
        ):
            if task := remaining.pop(int(match[1]), None):
                yield task, line
        elif match := re.fullmatch(
            rf"\S+ has deleted job-array tasks ([0-9,:-]+) of job {scheduler_id}", line
        ):
            try:
                spans = [task_ids(span) for span in match[1].split(",")]
            except ValueError:
                continue
            for task in list(remaining):
                if any(task in span for span in spans):
                    yield remaining.pop(task), line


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
            result.marker.scheduler_id
            for _, result in read_array_markers(job, tasks)
            if result.marker
        }
        return next(iter(marker_ids)) if len(marker_ids) == 1 else None
    if result := read_marker(job).marker:
        return result.scheduler_id
    return None


class CompletionMarker(NamedTuple):
    scheduler_id: str
    outcome: str
    evidence: str


class MarkerIssue(StrEnum):
    MISSING = "missing completion marker"
    MISMATCHED = "mismatched completion marker"
    CONFLICTING = "conflicting completion markers"


class MarkerObservation(NamedTuple):
    marker: CompletionMarker | None
    reason: MarkerIssue | None = None


def read_marker(job: dict) -> MarkerObservation:
    path = shlex.quote(job["stdout"])
    log = ssh(f"if test -f {path}; then tail -c 4096 {path}; fi")
    return inspect_markers(job, log)


def read_array_markers(
    job: dict, tasks: list[str]
) -> Iterator[tuple[str, MarkerObservation]]:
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
            yield task, inspect_markers(job, log, task)
    if unreadable:
        raise ValueError(
            "Could not read stdout for array tasks: " + ", ".join(unreadable)
        )


def inspect_markers(
    job: dict, log: bytes, task: str | None = None
) -> MarkerObservation:
    lines = log.split(b"\n")
    final_line = lines[-2] if len(lines) > 1 and not lines[-1] else None
    expected_id = job["scheduler_id"]
    matches = {}
    mismatched = False
    for raw in lines[:-1]:
        line = raw.decode("ascii", errors="replace").rstrip("\r")
        match = re.fullmatch(
            r"WALKAWAY (\S+) ([0-9]+) (?:([0-9]+) )?([0-9]{1,3})", line
        )
        if not match:
            continue
        key, scheduler_id, marker_task, code = match.groups()
        if (
            key != job["id"]
            or marker_task != task
            or (expected_id is not None and scheduler_id != expected_id)
        ):
            mismatched = True
            continue
        matches[scheduler_id, int(code)] = raw

    if len(matches) > 1:
        return MarkerObservation(None, MarkerIssue.CONFLICTING)
    if matches and final_line is not None:
        (scheduler_id, code), evidence = next(iter(matches.items()))
        if evidence == final_line:
            return MarkerObservation(
                CompletionMarker(
                    scheduler_id,
                    "succeeded" if code == 0 else "failed",
                    evidence.decode("ascii").rstrip("\r"),
                )
            )
    reason = MarkerIssue.MISMATCHED if mismatched else MarkerIssue.MISSING
    return MarkerObservation(None, reason)
