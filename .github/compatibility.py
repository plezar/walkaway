"""Choose the releases a compatibility run tests, and report what it tested.

`select` writes the job matrix. `report` reads the finished jobs and fails the
run for a real problem, or when nothing was tested. A runner that GitHub could
not provide is otherwise a warning. `retry` restarts the jobs of a finished run
that never got a runner, because GitHub fails such a run.
"""

import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

HOSTS = {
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
# A nightly run is one job, because hosted macOS runners are often unavailable.
NIGHTLY_PYTHON = "3.13"
MANUAL_RELEASES = 2
RECENT = timedelta(days=2)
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
        selected, notes = newest_releases(host)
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


def newest_releases(host):
    listed = gh(
        *("release", "list", "--repo", host["repository"]),
        *("--exclude-drafts", "--exclude-pre-releases"),
        *("--limit", "100", "--json", "tagName,publishedAt"),
    )
    published = {
        release["tagName"]: release["publishedAt"]
        for release in sorted(
            listed, key=lambda item: item["publishedAt"], reverse=True
        )
        if re.fullmatch(host["tag"], release["tagName"])
    }
    if not published:
        sys.exit(f"::error::Found no stable {host['title']} release")
    tags = list(published)
    if os.environ["GITHUB_EVENT_NAME"] != "schedule":
        newest = tags[:MANUAL_RELEASES]
        return [Target(tag, python) for tag in newest for python in PYTHONS], []

    since = (datetime.now(UTC) - RECENT).strftime("%Y-%m-%dT%H:%M:%SZ")
    notes = []
    if left_out := [tag for tag in tags[1:] if published[tag] >= since]:
        notes.append(
            "Not selected, though published in the last two days: "
            f"{', '.join(left_out)}. Dispatch the workflow with a tag to test one."
        )
    return [Target(tags[0], NIGHTLY_PYTHON)], notes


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
