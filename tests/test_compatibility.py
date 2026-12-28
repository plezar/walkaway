"""Release selection and reporting for the nightly compatibility workflows."""

import json
import os
import runpy
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECKS = [
    "Installed wheel preflight and Wake-up into a real session",
    "Held message in bypass-permissions and holding sessions",
    "Follow a real Claude Code /bg fork",
    "Simulated messaging and lifecycle regressions",
]
# Serves recorded responses, one page per list, and rejects any other call.
FAKE_GH = """\
import json, os, sys
github = json.load(open(os.environ["FAKE_GITHUB"]))
arguments = sys.argv[1:]
if arguments[:2] == ["release", "list"]:
    print(json.dumps(github["releases"]))
elif arguments[:3] == ["api", "--method", "POST"]:
    print(arguments[-1], file=open(os.environ["FAKE_POSTS"], "a"))
elif arguments[0] == "api":
    path = arguments[-1].split("?")[0]
    if path not in github["api"]:
        sys.exit(f"HTTP 404: {path}")
    page = github["api"][path]
    print(json.dumps([page] if "--slurp" in arguments else page))
else:
    sys.exit(f"unexpected call: {arguments}")
"""


def days_ago(days):
    return (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def job(tag, python, result):
    """A job as GitHub reports it. A job that never got a runner has no steps."""
    outcomes = {
        "passed": ["success"] * 4,
        "failed": ["success", "success", "success", "failure"],
        "timed out": ["success", "success", "success", "cancelled"],
        "download failed": ["skipped", "success", "success", "success"],
        "setup failed": ["failure"] * 4,
        "never started": [],
    }[result]
    steps = [
        {"name": name, "conclusion": outcome}
        for name, outcome in zip(CHECKS, outcomes, strict=False)
    ]
    if steps:
        setup = "failure" if result == "setup failed" else "success"
        steps.insert(0, {"name": "Set up job", "conclusion": setup})
    conclusions = {"passed": "success", "failed": "failure"}
    return {
        "name": f"compatibility ({tag}, {python})",
        "conclusion": conclusions.get(result, "cancelled"),
        "steps": steps,
    }


def both(tag, result):
    return [job(tag, python, result) for python in ("3.12", "3.13")]


@pytest.fixture
def compatibility(tmp_path):
    gh = tmp_path / "bin/gh"
    gh.parent.mkdir()
    gh.write_text(f"#!{sys.executable}\n{FAKE_GH}")
    gh.chmod(0o755)

    def run(
        command, releases=(), nights=(), jobs=(), tag="", api=None, sha="old", gap=0
    ):
        """`nights` lists the jobs of each earlier scheduled run, newest first.

        They ran on revision "old", the latest one `gap` days before yesterday.
        """
        actions = "repos/plezar/walkaway/actions"
        runs = [
            {
                "id": index,
                "event": "schedule",
                "created_at": days_ago(index + gap),
                "head_sha": "old",
            }
            for index in range(1, len(nights) + 1)
        ]
        responses = {
            f"{actions}/workflows/claude-code-compatibility.yml/runs": {
                "workflow_runs": runs
            },
            f"{actions}/runs/99/jobs": {"jobs": list(jobs)},
            **(api or {}),
        }
        for index, night in enumerate(nights, 1):
            responses[f"{actions}/runs/{index}/jobs"] = {"jobs": night}
        published = [
            {"tagName": name, "publishedAt": days_ago(age)} for name, age in releases
        ]
        github = tmp_path / "github.json"
        github.write_text(json.dumps({"releases": published, "api": responses}))
        output, summary = tmp_path / "output", tmp_path / "summary"
        posts = tmp_path / "posts"
        posts.write_text("")
        output.write_text("")
        summary.write_text("")
        result = subprocess.run(
            [sys.executable, ROOT / ".github/compatibility.py", command, "claude-code"],
            env={
                **os.environ,
                "PATH": f"{gh.parent}:{os.environ['PATH']}",
                "FAKE_GITHUB": str(github),
                "FAKE_POSTS": str(posts),
                "GITHUB_REPOSITORY": "plezar/walkaway",
                "GITHUB_RUN_ID": "100" if command == "retry" else "99",
                "RETRY_RUN_ID": "99",
                "GITHUB_SHA": sha,
                "GITHUB_OUTPUT": str(output),
                "GITHUB_STEP_SUMMARY": str(summary),
                "REQUESTED_TAG": tag,
            },
            capture_output=True,
            text=True,
            check=False,
        )
        matrix = output.read_text().removeprefix("matrix=")
        selected = [
            (entry["tag"], entry["python"]) for entry in json.loads(matrix or "[]")
        ]
        return SimpleNamespace(
            returncode=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr,
            selected=selected,
            summary=summary.read_text(),
            posts=posts.read_text().splitlines(),
        )

    return run


NEWEST = [(tag, python) for tag in ("v1.0.9", "v1.0.8") for python in ("3.12", "3.13")]


def test_a_covered_history_selects_the_two_newest_releases(compatibility):
    result = compatibility(
        "select",
        releases=[("v1.0.9", 0.1), ("v1.0.8", 1.5), ("v1.0.7", 2.5), ("v1.0.6", 9)],
        nights=[both("v1.0.8", "passed") + both("v1.0.7", "passed")],
    )
    assert result.returncode == 0, result.stderr
    assert result.selected == NEWEST


def test_only_the_untested_python_series_is_carried_over(compatibility):
    result = compatibility(
        "select",
        releases=[("v1.0.9", 0.1), ("v1.0.8", 0.5), ("v1.0.7", 2.5)],
        nights=[[job("v1.0.7", "3.12", "passed"), job("v1.0.7", "3.13", "timed out")]],
    )
    assert result.selected == [*NEWEST, ("v1.0.7", "3.13")]


def test_outages_keep_the_matrix_bounded_and_list_what_waits(compatibility):
    releases = [(f"v1.0.{patch}", 9.5 - patch) for patch in range(9, 2, -1)]
    outage = [both(f"v1.0.{patch}", "never started") for patch in (7, 6, 5, 4)]
    nights = [*outage, both("v1.0.3", "passed")]

    result = compatibility("select", releases=releases, nights=nights)

    assert result.selected == [*NEWEST, ("v1.0.4", "3.12"), ("v1.0.4", "3.13")]
    waiting = next(line for line in result.summary.splitlines() if "Waiting" in line)
    for patch in (5, 6, 7):
        assert f"v1.0.{patch}" in waiting
    assert "v1.0.4" not in waiting

    nights.insert(0, both("v1.0.4", "passed"))
    result = compatibility("select", releases=releases, nights=nights)
    assert result.selected[4:] == [("v1.0.5", "3.12"), ("v1.0.5", "3.13")]


def test_a_failure_is_retested_only_on_another_walkaway_revision(compatibility):
    history = {
        "releases": [("v1.0.9", 0.1), ("v1.0.8", 0.5), ("v1.0.7", 2.5)],
        "nights": [[job("v1.0.7", "3.12", "passed"), job("v1.0.7", "3.13", "failed")]],
    }
    result = compatibility("select", **history, sha="old")
    assert result.selected == NEWEST
    failed = next(line for line in result.summary.splitlines() if "Failed" in line)
    assert "v1.0.7 (3.13)" in failed

    result = compatibility("select", **history, sha="new")
    assert result.selected == [*NEWEST, ("v1.0.7", "3.13")]
    assert "Failed" not in result.summary


def test_a_release_that_never_finishes_does_not_block_later_ones(compatibility):
    result = compatibility(
        "select",
        releases=[("v1.0.9", 0.1), ("v1.0.8", 0.5), ("v1.0.7", 2.5), ("v1.0.6", 3.5)],
        nights=[both("v1.0.6", "timed out")],
    )
    assert result.selected[4:] == [("v1.0.7", "3.12"), ("v1.0.7", "3.13")]
    assert "v1.0.6 (3.12 and 3.13)" in result.summary


def test_a_pause_in_the_schedule_hides_no_release(compatibility):
    result = compatibility(
        "select",
        releases=[("v1.0.9", 1), ("v1.0.8", 9), ("v1.0.7", 20), ("v1.0.6", 41)],
        nights=[both("v1.0.6", "passed")],
        gap=39,
    )
    assert result.selected[4:] == [("v1.0.7", "3.12"), ("v1.0.7", "3.13")]


def test_an_untested_release_that_left_the_listing_is_named(compatibility):
    result = compatibility(
        "select",
        releases=[("v1.0.9", 0.1), ("v1.0.8", 1), ("v1.0.7", 2)],
        nights=[both("v1.0.7", "passed") + both("v1.0.1", "never started")],
    )
    assert result.returncode == 0, result.stderr
    gone = next(line for line in result.summary.splitlines() if "listing" in line)
    assert "v1.0.1 (3.12 and 3.13)" in gone


def test_history_entirely_beyond_the_listing_is_an_error(compatibility):
    result = compatibility(
        "select",
        releases=[(f"v1.1.{patch}", 90 - patch / 2) for patch in range(100)],
        nights=[both("v1.0.7", "passed")],
        gap=100,
    )
    assert result.returncode == 1
    assert "Release history exceeds" in result.stdout


def test_the_first_run_looks_back_three_days(compatibility):
    result = compatibility(
        "select",
        releases=[("v1.0.9", 0.1), ("v1.0.8", 1), ("v1.0.7", 2), ("v1.0.6", 4)],
    )
    assert result.selected == [*NEWEST, ("v1.0.7", "3.12"), ("v1.0.7", "3.13")]
    assert "Waiting" not in result.summary


def test_a_requested_tag_is_tested_alone(compatibility):
    path = "repos/anthropics/claude-code/releases/tags/v1.0.2"
    stable = {"tag_name": "v1.0.2", "draft": False, "prerelease": False}

    result = compatibility("select", tag="v1.0.2", api={path: stable})
    assert result.selected == [("v1.0.2", "3.12"), ("v1.0.2", "3.13")]

    result = compatibility(
        "select", tag="v1.0.2", api={path: {**stable, "prerelease": True}}
    )
    assert result.returncode == 1
    assert "::error::" in result.stdout
    assert compatibility("select", tag="v1.0.2-beta").returncode == 1


def test_release_history_beyond_the_listing_is_an_error(compatibility):
    result = compatibility(
        "select",
        releases=[(f"v1.0.{patch}", 2 - patch / 100) for patch in range(100)],
    )
    assert result.returncode == 1
    assert "Release history exceeds" in result.stdout


def test_an_unavailable_runner_is_a_warning_not_a_failure(compatibility):
    result = compatibility(
        "report", jobs=both("v1.0.9", "passed") + both("v1.0.8", "never started")
    )
    assert result.returncode == 0, result.stdout
    assert "::warning::" in result.stdout
    assert "| v1.0.9 | 3.12 | Passed |" in result.summary
    assert "| v1.0.8 | 3.12 | Never tested: no runner started the job |" in (
        result.summary
    )


@pytest.mark.parametrize(
    ("outcome", "label"),
    [
        ("failed", "Failed"),
        ("timed out", "Stopped before every check finished"),
        ("download failed", "Stopped before every check finished"),
        ("setup failed", "Stopped before every check finished"),
    ],
)
def test_a_real_problem_fails_the_night(compatibility, outcome, label):
    result = compatibility(
        "report", jobs=both("v1.0.9", "passed") + [job("v1.0.8", "3.12", outcome)]
    )
    assert result.returncode == 1
    assert f"| v1.0.8 | 3.12 | {label} |" in result.summary


def test_a_night_that_tested_nothing_fails(compatibility):
    result = compatibility("report", jobs=both("v1.0.9", "never started"))
    assert result.returncode == 1
    assert "No release was tested" in result.stdout


@pytest.mark.parametrize("started", ["passed", "never started"])
def test_jobs_without_a_runner_are_restarted(compatibility, started):
    result = compatibility(
        "retry", jobs=both("v1.0.9", started) + both("v1.0.8", "never started")
    )
    assert result.returncode == 0, result.stderr
    assert result.posts == ["repos/plezar/walkaway/actions/runs/99/rerun-failed-jobs"]


@pytest.mark.parametrize("outcome", ["passed", "failed", "timed out", "setup failed"])
def test_a_job_that_ran_is_never_restarted(compatibility, outcome):
    # GitHub restarts failed jobs together with the ones that never started.
    waiting = [] if outcome == "passed" else both("v1.0.8", "never started")
    result = compatibility("retry", jobs=both("v1.0.9", outcome) + waiting)
    assert result.returncode == 0, result.stderr
    assert result.posts == []


@pytest.mark.parametrize("host", ["codex", "claude-code"])
def test_workflows_use_the_check_names_the_script_reads(host):
    script = runpy.run_path(str(ROOT / ".github/compatibility.py"))
    workflow = (ROOT / f".github/workflows/{host}-compatibility.yml").read_text()
    names = [
        line.split("name: ", 1)[1]
        for line in workflow.splitlines()
        if line.startswith("      - name: ")
    ]
    start = next(i for i, name in enumerate(names) if name.startswith("Download"))
    checks = names[start + 1 : names.index("Record compatibility coverage")]
    assert checks == list(script["HOSTS"][host]["checks"])
