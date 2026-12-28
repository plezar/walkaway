"""Check the consolidated findings against the sanitized records."""

import shutil
from pathlib import Path

import pytest
from waiting_cohort import rewrite

from benchmarks.waiting.findings import PAGE, RESULTS, main


@pytest.fixture
def copies(tmp_path):
    """The published page and records, which a test may damage."""
    results = Path(shutil.copytree(RESULTS, tmp_path / "results"))
    page = Path(shutil.copy(PAGE, tmp_path / "findings.md"))
    return page, results, ["--page", str(page), "--results", str(results)]


def test_published_findings_follow_from_the_records(capsys):
    assert main([]) == 0

    report = capsys.readouterr().out
    assert "FAILED" not in report
    # Known from the separate reports of #78, #82, #70, #73 and #86.
    page = PAGE.read_text()
    for value in ("107,863", "142,595", "141,301", "3,400,708", "−328,264"):
        assert value in page
    for value in ("871,424", "101,504", "2,424,036.5"):
        assert value in page


def test_a_changed_record_is_noticed(copies, capsys):
    _, results, arguments = copies

    def change(records):
        records["trials"][1]["usage"]["total_tokens"] += 300_000

    rewrite(results / "current-quarter-hour/measurements.json", change)

    assert main(arguments) == 1

    report = capsys.readouterr().out
    assert "FAILED  current comparison" in report
    assert "FAILED  paired differences" in report
    # Trial 02, a Walkaway attempt, belongs to three correct completions.
    assert "242,595" in report


@pytest.mark.parametrize(
    ("figure", "wrong", "failure"),
    [
        ("3/3 | 142,595 |", "3/3 | 142,596 |", "current comparison"),
        ("| 23, 5, 25 |", "| 23, 5, 26 |", "observed waiting"),
        ("| −328,264 | 3/3 |", "| −328,264 | 2/3 |", "paired differences"),
        ("≥ 3,975,115", "3,975,115", "token breakdown"),
        ("0/1 · Unavailable · 1 wrong answer", "0/1", "historical cohorts"),
        ("**68.0% fewer", "**78.0% fewer", "statement"),
    ],
)
def test_a_changed_figure_on_the_page_is_noticed(
    copies, capsys, figure, wrong, failure
):
    page, _, arguments = copies
    text = page.read_text()
    assert figure in text
    page.write_text(text.replace(figure, wrong))

    assert main(arguments) == 1

    assert f"FAILED  {failure}" in capsys.readouterr().out


def test_an_attempt_with_unconfirmed_usage_has_no_cost_per_completion(copies, capsys):
    _, results, arguments = copies

    def change(records):
        records["trials"][1]["usage"]["usage_missing"] = True

    rewrite(results / "current-quarter-hour/measurements.json", change)

    assert main(arguments) == 1

    assert "| 15 min | Walkaway | 3/3 | Unavailable |" in capsys.readouterr().out
