"""Report Sol and Luna at Low beside the historical Astra run (#108).

The records come from the real exporter over simulated private evidence.
"""

import json
import tempfile
from pathlib import Path

import pytest
from test_waiting_schedule import FROZEN, Run
from test_waiting_strategy import LATE, LAUNCHED, LOOP, ran
from waiting_cohort import rewrite

from benchmarks.waiting import astra, astra_report, astra_schedule, model_comparison

MODELS = ("gpt-6.3-astra", "gpt-6.2-sol", "gpt-6-luna")
EARLY = LATE - 60


def poll_once(trial):
    """Give the attempt's transcript the calls of one polling script."""
    if trial.name.endswith("-native"):
        for step in (LAUNCHED, ran(LOOP, LATE - 100, LATE + 3600)):
            step(trial)


def poll_twice(trial):
    for step in (
        LAUNCHED,
        ran(LOOP, EARLY - 10, EARLY),
        ran(LOOP, EARLY + 1, LATE + 3600),
    ):
        step(trial)


@pytest.fixture(scope="module")
def cohorts(tmp_path_factory):
    """One exported schedule of each model. One Luna agent polls twice."""
    folder = tmp_path_factory.mktemp("cohorts")
    records = []
    odd = next(
        index
        for index, row in enumerate(astra_schedule.schedule(5), 1)
        if row["strategy"] == "native"
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(astra, "configuration", lambda frozen=None: dict(FROZEN))
        for model in MODELS:
            run = Run(Path(tempfile.mkdtemp(dir=folder)))
            run.outcomes = dict.fromkeys(range(1, 31), poll_once)
            if model == "gpt-6-luna":
                run.outcomes[odd] = poll_twice
            run.start(seed=5, model=model, observe=None)
            records.append(folder / f"{model}.json")
            astra_schedule.export(run.directory, records[-1])
    return records, f"{odd:02d}"


def compare(records, page, *options):
    return model_comparison.main(
        ["--records", *map(str, records), "--page", str(page), *options]
    )


def table_row(text, *cells):
    return f"| {' | '.join(cells)} |" in text


def test_each_cohort_has_its_own_checked_report(cohorts, tmp_path):
    records, _ = cohorts
    for path in records:
        report, table = tmp_path / f"{path.stem}.md", tmp_path / f"{path.stem}-table.md"
        options = ["--records", str(path), "--report", str(report)]
        options += ["--readme", str(table)]
        assert astra_report.main([*options, "--write"]) == 0
        assert astra_report.main(options) == 0
    assert (
        (tmp_path / "gpt-6.2-sol.md")
        .read_text()
        .startswith("# Native Codex and Walkaway on gpt-6.2-sol at effort low\n")
    )
    assert (
        (tmp_path / "gpt-6.3-astra.md")
        .read_text()
        .startswith("# Native Codex and Walkaway on Astra Persistent\n")
    )


def test_a_turn_on_another_effort_contradicts_its_cohort(cohorts, tmp_path):
    path = tmp_path / "records.json"
    path.write_text(cohorts[0][1].read_text())
    rewrite(
        path, lambda records: records["trials"][0]["turns"][0].update(effort="medium")
    )
    assert "a verified attempt had other settings" in str(
        astra_report.contradictions(json.loads(path.read_text()))
    )


def test_page_says_how_each_model_waited_and_names_exceptions(cohorts, tmp_path):
    records, odd = cohorts
    page = tmp_path / "comparison.md"
    assert compare(records, page, "--write") == 0
    assert compare(records, page) == 0
    text = page.read_text()
    assert "model and reasoning effort both differ" in text
    # Model, attempts, one poll, poll and other calls, repeated, then the rest.
    assert table_row(text, "gpt-6.2-sol at low", "15", "15", *["0"] * 6)
    assert table_row(text, "gpt-6-luna at low", "15", "14", "0", "1", *["0"] * 4)
    assert f"- gpt-6-luna at low, attempt {odd} (2 min): repeated polls" in text
    for model in MODELS:
        effort = "persistent" if "astra" in model else "low"
        for minutes in (2, 5, 15, 30, 60):
            assert f"| {model} at {effort} | {minutes} min | 3/3 | 3/3 |" in text


def test_cohorts_with_other_prompts_are_not_compared(cohorts, tmp_path, capsys):
    records, _ = cohorts
    changed = tmp_path / "changed.json"
    changed.write_text(records[2].read_text())
    rewrite(
        changed,
        lambda saved: saved["configuration"]["prompts"].update(
            native=astra.comparison_prompt("walkaway")
        ),
    )
    page = tmp_path / "comparison.md"
    assert compare([*records[:2], changed], page, "--write") == 1
    assert "prompts differ" in capsys.readouterr().out
    assert not page.exists()


def test_page_names_unusual_request_counts_and_missing_usage(cohorts, tmp_path):
    records = [tmp_path / path.name for path in cohorts[0]]
    for source, path in zip(cohorts[0], records):
        path.write_text(source.read_text())

    def change(saved):
        first, second = [r for r in saved["trials"] if r["strategy"] == "native"][:2]
        first["usage"]["model_requests"] += 3
        second["usage"].update(usage_missing=True, model_requests=None)

    rewrite(records[1], change)
    page = tmp_path / "comparison.md"
    assert compare(records, page, "--write") == 0
    text = page.read_text()
    assert "4 model requests, against a median of 1" in text
    assert "incomplete usage record" in text


def test_a_cohort_report_says_which_pages_its_check_covers(cohorts, tmp_path):
    report, table = tmp_path / "report.md", tmp_path / "table.md"
    options = ["--records", str(cohorts[0][1]), "--report", str(report)]
    assert astra_report.main([*options, "--readme", str(table), "--write"]) == 0
    text = report.read_text()
    assert "--records benchmarks/waiting/results/gpt-6.2-sol-low/measurements" in text
    assert "It fails if this page or its table differs" in text


def test_exceptions_are_departures_from_how_a_cohort_usually_waited(cohorts, tmp_path):
    records = [tmp_path / path.name for path in cohorts[0]]
    for source, path in zip(cohorts[0], records):
        path.write_text(source.read_text())

    def change(saved):
        native = [r for r in saved["trials"] if r["strategy"] == "native"]
        for count, row in enumerate(native, 10):
            row["waiting"]["waited_by"] = "repeated_polls"
            row["usage"]["model_requests"] = count
        native[0]["waiting"]["waited_by"] = "no_wait"

    rewrite(records[1], change)
    page = tmp_path / "comparison.md"
    assert compare(records, page, "--write") == 0
    text = page.read_text()
    listed = text.split("## Exceptions")[1].split("## Usage by wait")[0]
    # The simulated attempts also have gaps in usage, which are always listed.
    sol = [
        line
        for line in listed.splitlines()
        if line.startswith("- gpt-6.2-sol") and "usage record" not in line
    ]
    assert len(sol) == 1
    assert "stopped waiting" in sol[0]
    # Where one script usually waits, the count should not move with the wait.
    assert "model requests, against" not in listed
