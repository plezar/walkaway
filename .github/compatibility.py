"""Choose the releases a compatibility run tests, and report what it tested.

`select` writes the job matrix. `report` reads the finished jobs and fails the
run only for a real problem: a runner GitHub could not provide is a warning,
and the next scheduled run selects that release again.
"""

import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta

AGENTS = {
    "codex": {
        "title": "Codex",
        "repository": "openai/codex",
        "tag": r"rust-v\d+\.\d+\.\d+",
        "checks": (
            "Installed wheel against real Codex daemon",
            "Simulated RPC and lifecycle regressions",
        ),
    },
    "claude-code": {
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
HISTORY = timedelta(days=30)
FIRST_LOOKBACK = timedelta(days=3)
JOB = re.compile(r"compatibility \((\S+), (\S+)\)")
LABELS = {
    "passed": "Passed",
    "failed": "Failed",
    "incomplete": "Stopped before every check finished",
    "untested": "Never tested: no runner started the job",
}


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


def run_results(agent, run):
    """The result of each release and Python series a workflow run selected."""
    repository = os.environ["GITHUB_REPOSITORY"]
    results = {}
    for job in pages(
        f"repos/{repository}/actions/runs/{run}/jobs?per_page=100", "jobs"
    ):
        if match := JOB.fullmatch(job["name"]):
            results[match.groups()] = job_result(agent, job)
    return results


def job_result(agent, job):
    if not job["steps"]:
        return "untested"
    checks = [
        step["conclusion"] for step in job["steps"] if step["name"] in agent["checks"]
    ]
    if "failure" in checks:
        return "failed"
    if checks and set(checks) == {"success"}:
        return "passed"
    return "incomplete"


def requested_release(agent, tag):
    if not re.fullmatch(agent["tag"], tag):
        sys.exit(f"::error::{tag} is not a stable {agent['title']} tag")
    release = gh("api", f"repos/{agent['repository']}/releases/tags/{tag}")
    if release["draft"] or release["prerelease"]:
        sys.exit(f"::error::{tag} is not a stable {agent['title']} release")
    return [(tag, python) for python in PYTHONS]


def select(name, agent):
    if tag := os.environ.get("REQUESTED_TAG"):
        selected, notes = requested_release(agent, tag), []
    else:
        selected, notes = scheduled_releases(name, agent)
    matrix = [{"tag": tag, "python": python} for tag, python in selected]
    write("GITHUB_OUTPUT", f"matrix={json.dumps(matrix)}")
    notes.insert(0, f"Selected: {listing(selected)}")
    write("GITHUB_STEP_SUMMARY", f"### {agent['title']} releases\n")
    write("GITHUB_STEP_SUMMARY", "\n".join(f"- {note}" for note in notes))


def listing(jobs):
    series = {}
    for tag, python in jobs:
        series.setdefault(tag, []).append(python)
    return ", ".join(f"{tag} ({' and '.join(names)})" for tag, names in series.items())


def scheduled_releases(name, agent):
    now = datetime.now(UTC)
    listed = gh(
        *("release", "list", "--repo", agent["repository"]),
        *("--exclude-drafts", "--exclude-pre-releases"),
        *("--limit", str(RELEASE_LIMIT), "--json", "tagName,publishedAt"),
    )
    published = {
        release["tagName"]: release["publishedAt"]
        for release in sorted(listed, key=lambda item: item["publishedAt"])
        if re.fullmatch(agent["tag"], release["tagName"])
    }
    if len(published) < NEWEST:
        sys.exit(f"::error::Expected at least {NEWEST} stable releases")

    results, scheduled = history(name, agent, now - HISTORY)
    # Every release since the earliest one that a scheduled run selected needs a
    # result. The backlog is taken oldest first, so nothing older is waiting.
    since = min(
        (published[tag] for tag in scheduled if tag in published),
        default=timestamp(now - FIRST_LOOKBACK),
    )
    if len(listed) == RELEASE_LIMIT and min(published.values()) > since:
        sys.exit(
            "::error::Release history exceeds the discovery window. "
            "Retest omitted tags individually."
        )

    oldest_first = list(published)
    newest = oldest_first[: -NEWEST - 1 : -1]
    earlier = [
        (tag, python)
        for tag in oldest_first[:-NEWEST]
        if published[tag] >= since
        for python in PYTHONS
    ]
    backlog = [job for job in earlier if job not in results]
    failed = [job for job in earlier if results.get(job) == "failed"]
    selected = [(tag, python) for tag in newest for python in PYTHONS]
    room = MAX_JOBS - len(selected)
    notes = []
    if waiting := backlog[room:]:
        notes.append(f"Waiting for a later night, not tested yet: {listing(waiting)}")
    if failed:
        notes.append(
            "Failed when last tested, retested only on request: " + listing(failed)
        )
    return selected + backlog[:room], notes


def history(name, agent, since):
    """The latest pass or failure of each job, and the tags of scheduled runs."""
    repository = os.environ["GITHUB_REPOSITORY"]
    runs = pages(
        f"repos/{repository}/actions/workflows/{name}-compatibility.yml/runs"
        f"?branch=main&status=completed&created=%3E%3D{timestamp(since)}&per_page=100",
        "workflow_runs",
    )
    results, scheduled = {}, set()
    for run in sorted(runs, key=lambda item: item["created_at"], reverse=True):
        for job, result in run_results(agent, run["id"]).items():
            if run["event"] == "schedule":
                scheduled.add(job[0])
            if result in ("passed", "failed"):
                results.setdefault(job, result)
    return results, scheduled


def report(name, agent):
    results = run_results(agent, os.environ["GITHUB_RUN_ID"])
    rows = [
        f"| {tag} | {python} | {LABELS[result]} |"
        for (tag, python), result in sorted(results.items())
    ]
    write(
        "GITHUB_STEP_SUMMARY",
        "\n".join(
            [
                f"### {agent['title']} results\n",
                "| Release | Python | Result |",
                "| --- | --- | --- |",
                *rows,
            ]
        ),
    )
    found = {
        result: [job for job, value in results.items() if value == result]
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


def main():
    command, name = sys.argv[1:]
    try:
        {"select": select, "report": report}[command](name, AGENTS[name])
    except SystemExit as error:
        # Workflow commands are read from standard output.
        if isinstance(error.code, str):
            print(error.code)
            sys.exit(1)
        raise


if __name__ == "__main__":
    main()
