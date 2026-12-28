"""Verify the published comparisons again from public records alone."""

import shutil
from pathlib import Path

import pytest
from test_waiting_native_trials import Batch
from waiting_cohort import rewrite

from benchmarks.waiting.native_trials import export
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
    for harness in ("publishing", "current"):
        assert len(list((output / "comparison-27" / harness).glob("*.svg"))) == 3
        assert len(list((output / "pinned-hour" / harness).glob("*.svg"))) == 6
        quarter_hour = output / "current-quarter-hour" / harness
        assert len(list(quarter_hour.glob("*.svg"))) == 3
        two_and_sixty = output / "current-two-and-sixty-minutes" / harness
        assert len(list(two_and_sixty.glob("*.svg"))) == 3
        batch = output / "parallel-native-hour" / harness
        assert [path.name for path in batch.iterdir()] == ["analysis.json"]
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


def test_changed_publication_fails_against_its_own_revision(results, capsys):
    cohort = results / "comparison-27"

    def change(records):
        records["trials"][4]["usage"]["total_tokens"] += 1
        records["analysis"]["900"]["walkaway"]["correct"] = 2
        del records["trials"][6]["timing"]["detection_seconds"]
        records["trials"].pop()

    rewrite(cohort / "measurements.json", change)
    edit(cohort / "tokens-vs-duration.svg", "132,198", "132,199")
    (cohort / "tokens-vs-detection.svg").unlink()
    report = results / "comparison-27.md"
    edit(report, "18,483,340", "99,483,340")
    edit(report, "| 2 min | Native | 3/3 |", "| 2 min | Native | 0/3 |")
    row = "| 60 min | Walkaway | 3/3 |"
    edit(report, row, "| 60 min | Walkaway | 0/3 | bogus |\n" + row)

    arguments = ["--results", str(results), "--cohort", "comparison-27"]
    assert main([*arguments, "--harness", "publishing"]) == 1

    report = capsys.readouterr().out
    assert "analysis.900.walkaway.correct: 3 became 2" in report
    assert "trials[4].usage.total_tokens: 132126 became 132127" in report
    assert "trials[6].timing.detection_seconds: missing" in report
    assert "trials: 27 items became 26" in report
    assert "tokens-vs-duration.svg: plot differs" in report
    assert "tokens-vs-detection.svg: only on one side" in report
    assert "no longer as published: | Duration | Assignment | Correct / 3" in report
    assert "no longer as published: Total measured usage was 18,483,340" in report


def test_current_harness_fails_on_a_changed_value_or_plot(results, capsys):
    cohort = results / "comparison-27"

    def change(records):
        records["trials"][4]["usage"]["total_tokens"] += 1

    rewrite(cohort / "measurements.json", change)

    arguments = ["--results", str(results), "--cohort", "comparison-27"]
    assert main([*arguments, "--harness", "current"]) == 1

    report = capsys.readouterr().out
    assert "total_tokens.median: 132126 became 132127" in report
    assert "analysis.120.native-sleep.tokens_per_correct: 131937.3" in report
    assert "tokens-vs-duration.svg: plot differs" in report


def test_later_additions_and_line_endings_are_not_changed_results(results, capsys):
    cohort = results / "comparison-27"

    def change(records):
        for trial in records["trials"]:
            trial["later_field"] = None

    rewrite(cohort / "measurements.json", change)
    heading = "## Evidence review\n"
    edit(results / "comparison-27.md", heading, heading + "\nA later note.\n")
    figure = cohort / "tokens-vs-duration.svg"
    lines = figure.read_text().splitlines()
    figure.write_text("\n".join(line.rstrip() for line in lines) + "\n")

    arguments = ["--results", str(results), "--cohort", "comparison-27"]
    assert main([*arguments, "--harness", "publishing"]) == 0

    report = capsys.readouterr().out
    assert "Later schema additions: later_field (×27)" in report
    assert "Later additions: A later note." in report
    assert "3 figures, 1 after removing trailing whitespace" in report


def test_missing_history_is_not_reported_as_a_changed_result(monkeypatch, capsys):
    monkeypatch.setitem(PUBLICATIONS, "comparison-27", "0" * 40)

    assert main(["--cohort", "comparison-27", "--harness", "publishing"]) == 2

    captured = capsys.readouterr()
    assert "FAILED" not in captured.out
    assert "full Git history" in captured.err


def test_missing_tools_are_not_reported_as_a_changed_result(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("PATH", str(tmp_path))

    assert main(["--cohort", "comparison-27", "--harness", "publishing"]) == 2

    captured = capsys.readouterr()
    assert "FAILED" not in captured.out
    assert "needs uv" in captured.err


def test_a_parallel_batch_is_recomputed_from_its_records(
    results, tmp_path, monkeypatch, capsys
):
    batch = Batch(tmp_path / "run")
    batch.run()
    records = results / "parallel/measurements.json"
    export(batch.directory, records, with_sequential=True)
    monkeypatch.setitem(PUBLICATIONS, "parallel", "0" * 40)
    arguments = ["--results", str(results), "--cohort", "parallel"]
    arguments += ["--harness", "current"]

    assert main(arguments) == 0

    def change(published):
        published["trials"][1]["usage"]["total_tokens"] += 9
        published["trials"][1]["windows"]["workload"]["end_seconds"] -= 100

    rewrite(records, change)
    capsys.readouterr()
    assert main(arguments) == 1
    report = capsys.readouterr().out
    assert "analysis.summary.tokens_per_correct: 1002.0 became 1005.0" in report
    assert "analysis.overlap.workload.shared_seconds: 3600.0 became 3500.0" in report
    assert "analysis.with_sequential.successful_medians.total_tokens" in report
