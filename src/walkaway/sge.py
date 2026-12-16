import re
import shlex
import subprocess
from typing import NamedTuple
from xml.etree import ElementTree


def ssh(command: str, stdin: str = "") -> bytes:
    return subprocess.run(
        ["ssh", "-T", "-oBatchMode=yes", "-oConnectTimeout=8", "bastion", command],
        input=stdin.encode(),
        stdout=subprocess.PIPE,
        timeout=25,
        check=True,
    ).stdout


def validate(script: str, options: list[str]):
    if re.search(r"(?m)^\s*#\$", script):
        raise ValueError("Pass resource options on the command line")
    remaining = iter(options)
    for flag in remaining:
        if flag not in {"-pe", "-l", "-q", "-P", "-A"}:
            raise ValueError(f"Unsupported qsub option: {flag}")
        for _ in range(2 if flag == "-pe" else 1):
            value = next(remaining, "")
            if not value or value.startswith("-"):
                raise ValueError(f"Missing value for {flag}")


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
    wrapper += f"""rc=$?
printf '\\nWALKAWAY {job["id"]} %s %s\\n' "$JOB_ID" "$rc"
exit "$rc"
"""
    reply = ssh(command, wrapper).decode().strip()
    if not re.fullmatch("[0-9]+", reply):
        raise ValueError(f"Unrecognized qsub response: {reply}")
    return reply


class QueueJob(NamedTuple):
    scheduler_id: str
    name: str
    state: str


def queue() -> list[QueueJob]:
    root = ElementTree.fromstring(ssh('qstat -xml -g d -u "$USER"'))
    if root.tag != "job_info":
        raise ValueError("Unexpected qstat response")
    return [
        QueueJob(
            row.findtext("JB_job_number", ""),
            row.findtext("JB_name", ""),
            row.findtext("state", ""),
        )
        for row in root.iter("job_list")
    ]


def submission_id(job: dict, queue: list[QueueJob]) -> str | None:
    matches = {row.scheduler_id for row in queue if row.name == job_name(job)}
    if len(matches) == 1:
        scheduler_id = matches.pop()
        if re.fullmatch("[0-9]+", scheduler_id):
            return scheduler_id
    return None


def marker(job: dict) -> tuple[str, str] | None:
    path = shlex.quote(job["stdout"])
    log = ssh(f"if test -f {path}; then tail -c 4096 {path}; fi")
    prefix = f"WALKAWAY {job['id']} {job['scheduler_id']} "
    if not log.endswith(b"\n"):
        return None
    line = log.splitlines()[-1].decode("ascii", errors="replace")
    if re.fullmatch(prefix + "[0-9]{1,3}", line):
        return ("succeeded" if line == prefix + "0" else "failed", line)
    return None
