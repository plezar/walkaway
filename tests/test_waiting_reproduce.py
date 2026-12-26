"""Verify the published comparisons again from public records alone."""

import json
import shutil
from pathlib import Path

import pytest

from benchmarks.waiting.reproduce import PUBLICATIONS, main

RESULTS = Path(__file__).resolve().parents[1] / "benchmarks/waiting/results"


def test_published_results_reproduce_without_starting_a_trial(
    tmp_path, monkeypatch, capsys
):
    calls = tmp_path / "calls"
    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("codex", "walkaway", "launchctl"):
        tool = tools / name
        tool.write_text(f'#!/bin/sh\necho "{name} $*" >> "{calls}"\nexit 1\n')
        tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tools), prepend=":")
    before = {path: path.read_bytes() for path in RESULTS.rglob("*") if path.is_file()}
    output = tmp_path / "output"

    assert main(["--output", str(output)]) == 0

    assert not calls.exists()
    assert before == {
        path: path.read_bytes() for path in RESULTS.rglob("*") if path.is_file()
    }
    for harness in ("pinned", "current"):
        assert len(list((output / "comparison-27" / harness).glob("*.svg"))) == 3
        assert len(list((output / "pinned-hour" / harness).glob("*.svg"))) == 6
    report = capsys.readouterr().out
    assert "FAILED" not in report
    # The harness of #72 reports handoffs, which the older publication lacks.
    assert "Later schema additions" in report
    assert "handoffs (×9)" in report


@pytest.fixture
def results(tmp_path):
    """A copy of the published results that a test may damage."""
    return Path(shutil.copytree(RESULTS, tmp_path / "results"))


def edit(path, old, new):
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))


def edit_records(path, change):
    records = json.loads(path.read_text())
    change(records)
    path.write_text(json.dumps(records, indent=2) + "\n")


def test_changed_publication_fails_against_its_own_revision(results, capsys):
    cohort = results / "comparison-27"

    def change(records):
        records["trials"][4]["usage"]["total_tokens"] += 1
        records["analysis"]["900"]["walkaway"]["correct"] = 2
        del records["trials"][6]["timing"]["detection_seconds"]
        records["trials"].pop()

    edit_records(cohort / "measurements.json", change)
    edit(cohort / "tokens-vs-duration.svg", "132,198", "132,199")
    (cohort / "tokens-vs-detection.svg").unlink()
    edit(results / "comparison-27.md", "| 3/3 | 3 | 0 |", "| 2/3 | 3 | 0 |")

    arguments = ["--results", str(results), "--cohort", "comparison-27"]
    assert main([*arguments, "--harness", "pinned"]) == 1

    report = capsys.readouterr().out
    assert "analysis.900.walkaway.correct: 3 became 2" in report
    assert "trials[4].usage.total_tokens: 132126 became 132127" in report
    assert "trials[6].timing.detection_seconds: missing" in report
    assert "trials: 27 items became 26" in report
    assert "tokens-vs-duration.svg: plot differs" in report
    assert "tokens-vs-detection.svg: only on one side" in report
    assert "missing row: | 2 min | Native | 3/3" in report


def test_current_harness_fails_on_a_changed_value_or_plot(results, capsys):
    cohort = results / "comparison-27"

    def change(records):
        records["trials"][4]["usage"]["total_tokens"] += 1

    edit_records(cohort / "measurements.json", change)

    arguments = ["--results", str(results), "--cohort", "comparison-27"]
    assert main([*arguments, "--harness", "current"]) == 1

    report = capsys.readouterr().out
    assert "total_tokens.median: 132126 became 132127" in report
    assert "analysis.120.native-sleep.tokens_per_correct: 131937.3" in report
    assert "tokens-vs-duration.svg: plot differs" in report


def test_later_fields_and_line_endings_are_not_changed_results(results, capsys):
    cohort = results / "comparison-27"

    def change(records):
        for trial in records["trials"]:
            trial["later_field"] = None

    edit_records(cohort / "measurements.json", change)
    figure = cohort / "tokens-vs-duration.svg"
    lines = figure.read_text().splitlines()
    figure.write_text("\n".join(line.rstrip() for line in lines) + "\n")

    arguments = ["--results", str(results), "--cohort", "comparison-27"]
    assert main([*arguments, "--harness", "pinned"]) == 0

    report = capsys.readouterr().out
    assert "Later schema additions: later_field (×27)" in report
    assert "3 figures, 1 after removing trailing whitespace" in report


def test_missing_history_is_not_reported_as_a_changed_result(monkeypatch, capsys):
    monkeypatch.setitem(PUBLICATIONS, "comparison-27", "0" * 40)

    assert main(["--cohort", "comparison-27", "--harness", "pinned"]) == 2

    captured = capsys.readouterr()
    assert "FAILED" not in captured.out
    assert "full Git history" in captured.err
