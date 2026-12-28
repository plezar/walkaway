"""Choose the releases a compatibility run tests, and report what it tested.

`select` writes the job matrix. `report` reads the finished jobs and fails the
run only for a real problem: a runner GitHub could not provide is a warning,
and the next scheduled run selects that release again. `retry` restarts the jobs
of a finished run that never got a runner, because GitHub fails such a run.
"""

import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

HOSTS = {
    "codex": {
        "workflow": "codex-compatibility.yml",
        "title": "Codex",
        "repository": "openai/codex",
        "tag": r"rust-v\d+\.\d+\.\d+",
        "checks": (
            "Installed wheel against real Codex daemon",
            "Simulated RPC and lifecycle regressions",
        ),
    },
    "claude-code": {
        "workflow": "claude-code-compatibility.yml",
        "title": "Claude Code",
        "repository": "anthropics/claude-code",
        "tag": r"v\d+\.\d+\.\d+",
        "checks": (
            "Installed wheel preflight and Wake-up into a real session",
            "Held message in bypass-permissions and holding sessions",
            "Follow a real Claude Code /bg fork",
            "Simulated messaging and lifecycle regressions",
        ),
    },
}
PYTHONS = ("3.12", "3.13")
NEWEST = 2
# The newest releases on every Python, plus room to test one earlier release.
MAX_JOBS = (NEWEST + 1) * len(PYTHONS)
RELEASE_LIMIT = 100
HISTORY_RUNS = 40
FIRST_LOOKBACK = timedelta(days=3)
JOB = re.compile(r"compatibility \((\S+), (\S+)\)")
LABELS = {
    "passed": "Passed",
    "failed": "Failed",
    "incomplete": "Stopped before every check finished",
    "untested": "Never tested: no runner started the job",
}


class Target(NamedTuple):
    """What one job tests."""

    tag: str
    python: str


def gh(*arguments):
    return json.loads(
        subprocess.run(
            ["gh", *arguments], check=True, stdout=subprocess.PIPE, text=True
        ).stdout
    )


def pages(path, key):
    return [
        item for page in gh("api", "--paginate", "--slurp", path) for item in page[key]
    ]


def timestamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def write(variable, text):
    with open(os.environ[variable], "a") as file:
        file.write(text + "\n")


def run_results(host, run):
    """The result of each release and Python series a workflow run selected."""
    repository = os.environ["GITHUB_REPOSITORY"]
    results = {}
    for job in pages(
        f"repos/{repository}/actions/runs/{run}/jobs?per_page=100", "jobs"
    ):
        if match := JOB.fullmatch(job["name"]):
            results[Target(*match.groups())] = job_result(host, job)
    return results


def job_result(host, job):
    if not job["steps"]:
        return "untested"
    checks = [
        step["conclusion"] for step in job["steps"] if step["name"] in host["checks"]
    ]
    # Later checks still run after a failed setup step, and then prove nothing.
    if any(
        step["conclusion"] == "failure" and step["name"] not in host["checks"]
        for step in job["steps"]
    ):
        return "incomplete"
    if "failure" in checks:
        return "failed"
    if checks and set(checks) == {"success"}:
        return "passed"
    return "incomplete"


def requested_release(host, tag):
    if not re.fullmatch(host["tag"], tag):
        sys.exit(f"::error::{tag} is not a stable {host['title']} tag")
    release = gh("api", f"repos/{host['repository']}/releases/tags/{tag}")
    if release["draft"] or release["prerelease"]:
        sys.exit(f"::error::{tag} is not a stable {host['title']} release")
    return [Target(tag, python) for python in PYTHONS]


def select(host):
    if tag := os.environ.get("REQUESTED_TAG"):
        selected, notes = requested_release(host, tag), []
    else:
        selected, notes = scheduled_releases(host)
    matrix = [target._asdict() for target in selected]
    write("GITHUB_OUTPUT", f"matrix={json.dumps(matrix)}")
    notes.insert(0, f"Selected: {listing(selected)}")
    write("GITHUB_STEP_SUMMARY", f"### {host['title']} releases\n")
    write("GITHUB_STEP_SUMMARY", "\n".join(f"- {note}" for note in notes))


def listing(targets):
    series = {}
    for tag, python in sorted(targets):
        series.setdefault(tag, []).append(python)
    return ", ".join(f"{tag} ({' and '.join(names)})" for tag, names in series.items())


def scheduled_releases(host):
    listed = gh(
        *("release", "list", "--repo", host["repository"]),
        *("--exclude-drafts", "--exclude-pre-releases"),
        *("--limit", str(RELEASE_LIMIT), "--json", "tagName,publishedAt"),
    )
    published = {
        release["tagName"]: release["publishedAt"]
        for release in sorted(listed, key=lambda item: item["publishedAt"])
        if re.fullmatch(host["tag"], release["tagName"])
    }
    if len(published) < NEWEST:
        sys.exit(f"::error::Expected at least {NEWEST} stable releases")

    settled, attempts, scheduled = history(host)
    # Every release since the earliest one a scheduled run selected needs a result.
    if known := [published[tag] for tag, _ in scheduled if tag in published]:
        since = min(known)
    elif scheduled:
        since = ""
    else:
        since = timestamp(datetime.now(UTC) - FIRST_LOOKBACK)
    if len(listed) == RELEASE_LIMIT and min(published.values()) > since:
        sys.exit(
            "::error::Release history exceeds the discovery window. "
            "Retest omitted tags individually."
        )

    oldest_first = list(published)
    newest = oldest_first[: -NEWEST - 1 : -1]
    earlier = [
        Target(tag, python)
        for tag in oldest_first[:-NEWEST]
        if published[tag] >= since
        for python in PYTHONS
    ]
    # Fewest attempts first, so a release that never finishes blocks no other.
    backlog = sorted(
        (target for target in earlier if target not in settled),
        key=lambda target: attempts[target],
    )
    selected = [Target(tag, python) for tag in newest for python in PYTHONS]
    room = MAX_JOBS - len(selected)
    remarks = {
        "Waiting for a later night": backlog[room:],
        "Failed on this Walkaway revision, retested after the next change": [
            target for target in earlier if settled.get(target) == "failed"
        ],
        "Never settled and no longer in the release listing": [
            target
            for target in scheduled
            if target.tag not in published and target not in settled
        ],
    }
    notes = [
        f"{remark}: {listing(targets)}"
        for remark, targets in remarks.items()
        if targets
    ]
    return selected + backlog[:room], notes


def history(host):
    """What recent runs settled, tried without settling, and were scheduled to test.

    A pass settles a target. A failure settles it only for the Walkaway revision
    it ran on, because a later revision may have fixed the cause.
    """
    repository = os.environ["GITHUB_REPOSITORY"]
    runs = gh(
        "api",
        f"repos/{repository}/actions/workflows/{host['workflow']}/runs"
        f"?branch=main&status=completed&per_page={HISTORY_RUNS}",
    )["workflow_runs"]
    latest, attempts, scheduled = {}, Counter(), set()
    for run in sorted(runs, key=lambda item: item["created_at"], reverse=True):
        for target, result in run_results(host, run["id"]).items():
            if run["event"] == "schedule":
                scheduled.add(target)
            if result in ("passed", "failed"):
                latest.setdefault(target, (result, run["head_sha"]))
            if result in ("failed", "incomplete"):
                attempts[target] += 1
    settled = {
        target: result
        for target, (result, revision) in latest.items()
        if result == "passed" or revision == os.environ["GITHUB_SHA"]
    }
    return settled, attempts, scheduled


def report(host):
    results = run_results(host, os.environ["GITHUB_RUN_ID"])
    rows = [
        f"| {tag} | {python} | {LABELS[result]} |"
        for (tag, python), result in sorted(results.items())
    ]
    write(
        "GITHUB_STEP_SUMMARY",
        "\n".join(
            [
                f"### {host['title']} results\n",
                "| Release | Python | Result |",
                "| --- | --- | --- |",
                *rows,
            ]
        ),
    )
    found = {
        result: [target for target, value in results.items() if value == result]
        for result in LABELS
    }
    if found["untested"]:
        print(f"::warning::Never tested, no runner: {listing(found['untested'])}")
    problems = [
        f"::error::{LABELS[result]}: {listing(found[result])}"
        for result in ("failed", "incomplete")
        if found[result]
    ]
    if not problems and not found["passed"]:
        problems = ["::error::No release was tested"]
    if problems:
        print("\n".join(problems))
        sys.exit(1)


def retry(host):
    """Restart the jobs that never got a runner, unless another job had a problem.

    GitHub can only restart them together with the failed ones, and a check that
    failed must not be repeated until it passes.
    """
    run = os.environ["RETRY_RUN_ID"]
    results = run_results(host, run)
    untested = [target for target, result in results.items() if result == "untested"]
    if not untested or set(results.values()) - {"passed", "untested"}:
        print("Nothing to restart")
        return
    repository = os.environ["GITHUB_REPOSITORY"]
    path = f"repos/{repository}/actions/runs/{run}/rerun-failed-jobs"
    subprocess.run(["gh", "api", "--method", "POST", path], check=True)
    print(f"::notice::Restarted, no runner: {listing(untested)}")


def main():
    command, name = sys.argv[1:]
    try:
        {"select": select, "report": report, "retry": retry}[command](HOSTS[name])
    except SystemExit as error:
        # Workflow commands are read from standard output.
        if isinstance(error.code, str):
            print(error.code)
            sys.exit(1)
        raise


if __name__ == "__main__":
    main()
