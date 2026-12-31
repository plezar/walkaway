"""Rebuild and check the Astra comparison from controlled, sanitized records."""

import shutil
from contextlib import suppress
from pathlib import Path

import pytest
from test_waiting_schedule import Run, reach_usage_limit
from waiting_cohort import rewrite

from benchmarks.waiting import astra_schedule
from benchmarks.waiting.astra_report import main
from benchmarks.waiting.stage import UsageLimitReached

EXAMPLE = (
    Path(__file__).resolve().parents[1] / "benchmarks/waiting/examples/astra-controlled"
)


class Publication:
    """The three published files, which a test may damage."""

    def __init__(self, folder):
        self.records = folder / "measurements.json"
        self.report = folder / "report.md"
        self.readme = folder / "readme.md"

    def run(self, *options):
        paths = ("records", "report", "readme")
        named = [part for key in paths for part in (f"--{key}", str(vars(self)[key]))]
        return main([*named, *options])

    def change(self, change):
        rewrite(self.records, change)

    def rows(self):
        """The five duration rows of the README table, by duration."""
        lines = self.readme.read_text().splitlines()
        cells = [[c.strip() for c in line.strip("|").split("|")] for line in lines]
        return {row[0]: row[1:] for row in cells if row[0].endswith(" min")}


@pytest.fixture
def published(tmp_path):
    return Publication(Path(shutil.copytree(EXAMPLE, tmp_path / "example")))


def test_readme_has_one_row_per_duration_with_every_denominator(published):
    published.readme.write_text(
        "Before\n\n<!-- astra-comparison -->\n<!-- /astra-comparison -->\n\nAfter\n"
    )
    assert published.run("--write") == 0
    # Medians worked out by hand from the controlled values.
    assert published.rows() == {
        "2 min": ["3/3", "3/3", "9 (3)", "7 (3)", "3.50 (3)", "11.50 (3)"],
        "5 min": ["3/3", "3/3", "16.5 (2)", "8 (3)", "3.00 (3)", "8.00 (3)"],
        "15 min": ["2/3", "2/3", "28 (3)", "8 (3)", "3.50 (2)", "10.00 (2)"],
        "30 min": ["0/3", "3/3", "6 (3)", "7 (3)", "— (0)", "8.50 (3)"],
        "60 min": ["2/3", "2/2", "119.5 (2)", "7.5 (2)", "6.00 (2)", "11.50 (2)"],
    }
    text = published.readme.read_text()
    assert text.startswith("Before\n\n<!--") and text.endswith("-->\n\nAfter\n")


def trial(records, number):
    return next(row for row in records["trials"] if row["trial"] == number)


def recount(records):
    """Keep the reconciliation in step with attempts that a test removed."""
    count = records["reconciliation"]
    rows = records["trials"]
    count.update(observed_attempts=len(rows), launched=len(rows))
    count["not_attempted"] = count["scheduled"] - len(rows)
    for status in ("correct", "failed", "unresolved"):
        count[status] = sum(row["status"] == status for row in rows)


def cells(page, start):
    """The cells of the first table row that starts with these cells."""
    line = next(x for x in page.read_text().splitlines() if x.startswith(start))
    return [cell.strip() for cell in line.strip("|").split("|")]


def test_published_example_follows_from_its_records(published, capsys):
    before = [published.report.read_text(), published.readme.read_text()]
    assert published.run() == 0
    assert "FAILED" not in capsys.readouterr().out
    assert before == [published.report.read_text(), published.readme.read_text()]
    # Regenerating a page that is up to date changes nothing either.
    assert published.run("--write") == 0
    assert before == [published.report.read_text(), published.readme.read_text()]


def test_report_shows_every_attempt_with_partial_usage_as_a_bound(published):
    page = published.report
    assert cells(page, "| 01 |")[4:] == (
        ["Correct", "11.50", "7", "70,000", "3,700", "73,700", "350"]
    )
    limited = cells(page, "| 27 |")
    assert limited[4].startswith("Unresolved: usage limit")
    assert limited[5:] == ["—", "≥ 88", "≥ 880,000", "≥ 11,800", "≥ 891,800", "≥ 4,400"]
    assert cells(page, "| 18 |")[4] == "Failed: incorrect submission"
    assert cells(page, "| 29 |")[4] == "Not attempted"
    text = page.read_text()
    for number in range(1, 31):
        assert f"\n| {number:02d} |" in text
    # A handoff that was refused, and one after which the agent kept checking.
    waiting = text.partition("## How the agents waited")[2]
    assert "| 12 | 5 min | 3 | Walkaway | 0/1 | No accepted handoff seen |" in waiting
    assert "kept its turn open, 3 status checks" in waiting


def test_usage_per_attempt_differs_from_usage_per_correct_completion(published):
    page = published.report
    # 287,200 + 307,500 + 53,750 tokens for two correct completions.
    assert cells(page, "| 15 min | Native | 3 |")[-2:] == ["287,200 (3)", "324,225"]
    assert cells(page, "| 30 min | Native | 3 |")[-2:] == ["63,900 (3)", "—"]
    # The unresolved attempt adds its lower bound but not to the median.
    assert cells(page, "| 60 min | Native | 3 |")[-2:] == (
        ["1,215,925 (2)", "≥ 1,664,025"]
    )


def test_pairs_are_compared_only_where_both_measures_exist(published):
    page = published.report
    assert cells(page, "| 2 min | 1 |")[5:] == [
        "9",
        "7",
        "−2",
        "3.50",
        "11.50",
        "+8.00",
    ]
    assert cells(page, "| 5 min | 2 |")[5:8] == ["≥ 16", "8", "—"]
    assert cells(page, "| 30 min | 1 |")[5:] == ["6", "7", "+1", "—", "12.00", "—"]
    assert cells(page, "| 60 min | 3 |")[3:5] == ["Correct", "Not attempted"]


def test_empty_groups_stay_in_the_table(published):
    def stop_early(records):
        records["trials"] = [r for r in records["trials"] if r["seconds"] == 120]
        recount(records)

    published.change(stop_early)
    assert published.run("--write") == 0
    rows = published.rows()
    assert rows["2 min"][0] == "3/3"
    assert rows["60 min"] == ["0/0", "0/0", "— (0)", "— (0)", "— (0)", "— (0)"]
    assert "6 of 30 scheduled attempts made and 24 not made" in (
        published.readme.read_text()
    )
    assert cells(published.report, "| 60 min | Native | 0 |")[4:] == ["—"] * 5 + [
        "— (0)",
        "—",
    ]


def test_missing_measurements_are_unknown_instead_of_zero(published):
    def lose(records):
        row = trial(records, "27")
        row["usage"] = {**dict.fromkeys(row["usage"]), "usage_missing": True}
        row["observed_waits"] = dict.fromkeys(row["observed_waits"])
        row["quota_after"] = None

    published.change(lose)
    assert published.run("--write") == 0
    assert cells(published.report, "| 27 |")[6:] == ["Unknown"] * 5
    # The sums keep what the other two attempts prove.
    assert cells(published.report, "| 60 min | Native | 3 |")[4] == "≥ 239"
    assert "| 10% → Unknown |" in published.report.read_text()


@pytest.mark.parametrize(
    ("page", "figure", "wrong"),
    [
        ("readme", "16.5 (2)", "16 (2)"),
        ("readme", "| 0/3 | 3/3 |", "| 1/3 | 3/3 |"),
        ("readme", "8.50 (3)", "8.50 (2)"),
        ("report", "≥ 891,800", "891,800"),
        ("report", "Failed: early stop", "Correct"),
        ("report", "| −110 |", "| −111 |"),
    ],
)
def test_a_changed_figure_on_a_page_is_noticed(published, capsys, page, figure, wrong):
    path = getattr(published, page)
    text = path.read_text()
    assert figure in text
    path.write_text(text.replace(figure, wrong, 1))
    assert published.run() == 1
    output = capsys.readouterr().out
    assert f"FAILED  {path}" in output
    assert figure in output


def test_a_changed_record_is_noticed_on_both_pages(published, capsys):
    def faster(records):
        row = trial(records, "01")
        row["response_seconds"] = row["timing"]["end_to_end_seconds"] = 1.0

    published.change(faster)
    assert published.run() == 1
    output = capsys.readouterr().out
    assert f"FAILED  {published.readme}" in output
    assert f"FAILED  {published.report}" in output


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda row: row["usage"].update(input_tokens=1), "cached plus uncached"),
        (lambda row: row["usage"].update(total_tokens=1), "input plus output"),
        (lambda row: row["usage"].update(model_requests=None), "requests and complete"),
        (lambda row: row.update(status="failed"), "only a correct attempt"),
        (lambda row: row.update(response_seconds=-1), "delay is negative"),
        (lambda row: row.update(verified=False), "unverified"),
        (lambda row: row.update(strategy="native"), "assignment differs"),
        (lambda row: row.update(trial="02"), "listed twice"),
        (lambda row: row.update(response_seconds=0.1), "differs from its parts"),
        (lambda row: row["outcome"].update(correct_continuation=False), "its outcome"),
        (lambda row: row["turns"][1].update(model="gpt-6-luna"), "other settings"),
    ],
)
def test_records_that_contradict_themselves_are_refused(
    published, capsys, change, problem
):
    before = published.readme.read_text()
    published.change(lambda records: change(trial(records, "01")))
    assert published.run("--write") == 1
    assert problem in capsys.readouterr().out
    assert published.readme.read_text() == before


@pytest.mark.parametrize(
    "plant",
    [
        lambda records, text: trial(records, "01").update(note=text),
        lambda records, text: trial(records, "01").update(model=text),
        lambda records, text: trial(records, "17")["failure_reasons"].append(text),
        lambda records, text: records["deviations"][0].update(cause=text),
        lambda records, text: trial(records, "01").update({text: 1}),
        lambda records, text: trial(records, "01").update({text: text}),
        lambda records, text: records["configuration"].update(failure_reasons=[text]),
        lambda records, text: records["configuration"]["prompts"].update(native=text),
    ],
)
def test_private_text_is_refused_without_repeating_it(published, capsys, plant):
    published.change(lambda records: plant(records, "/Users/private-person"))
    assert published.run("--write") == 1
    output = capsys.readouterr()
    assert "private-person" not in output.out + output.err
    for page in (published.report, published.readme):
        assert "private-person" not in page.read_text()


def test_damaged_evidence_is_flagged_beside_what_it_still_shows(published):
    def damage(records):
        trial(records, "02").update(failure=True, finished=False)
        trial(records, "04")["event_stream_complete"] = False
        lost = trial(records, "05")
        lost["event_stream_complete"] = False
        lost["delegation"]["accepted_jobs"] = 0

    published.change(damage)
    assert published.run("--write") == 0
    assert cells(published.report, "| 02 |")[4] == (
        "Correct (observer failed, record never closed afterwards)"
    )
    waiting = published.report.read_text().partition("## How the agents waited")[2]
    assert "| 1/1 | ended its turn, later activity may be missing |" in waiting
    assert "| 05 | 2 min | 3 | Walkaway | 1/1 | Unknown |" in waiting


def test_quota_windows_are_recognized_by_their_length(published):
    def weekly_only(records):
        weekly = {"usedPercent": 2, "windowDurationMins": 10080}
        trial(records, "01").update(
            quota_before={"primary": weekly}, quota_after={"primary": weekly}
        )

    published.change(weekly_only)
    assert published.run("--write") == 0
    readings = published.report.read_text().partition("## Subscription readings")[2]
    assert "| Walkaway | Unknown → Unknown | 2% → 2% |" in readings


def test_live_report_names_the_command_that_checks_it(published):
    published.change(lambda records: records.pop("controlled"))
    assert published.run("--write") == 0
    text = published.report.read_text()
    assert "Controlled example" not in text
    assert "```sh\nuv run --locked python -m benchmarks.waiting.astra_report\n" in text


def test_a_page_without_markers_cannot_be_checked(published, capsys):
    published.readme.write_text("# No comparison yet\n")
    before = published.report.read_text()
    assert published.run("--write") == 2
    assert "astra-comparison" in capsys.readouterr().err
    assert published.report.read_text() == before


def test_an_exported_run_with_interruptions_becomes_a_report(tmp_path):
    """The records come from the real exporter over simulated private evidence."""
    private = tmp_path / "private"
    private.mkdir()
    run = Run(private)
    secret = "private-note-4417"
    order = astra_schedule.schedule(11)
    natives = [i for i, row in enumerate(order, 1) if row["strategy"] == "native"]
    limited, late, unreadable = natives[0], natives[4], natives[8]
    run.outcomes = {
        limited: lambda path: reach_usage_limit(path, submitted=False),
        late: lambda path: reach_usage_limit(path, submitted=True),
        unreadable: lambda path: (path / "failure.txt").write_text(secret),
    }
    # The runner may stop at a usage limit or wait for its reset by itself.
    for options in ({"seed": 11}, {}, {}):
        with suppress(UsageLimitReached):
            run.start(**options)
    assert run.status()["state"] == "complete"
    unverified = private / run.slots(30, 30)[0][0]
    rewrite(unverified / "trial.json", lambda saved: saved.update(model=secret))

    output = tmp_path / "public"
    output.mkdir()
    published = Publication(output)
    astra_schedule.export(private, published.records)
    published.readme.write_text("<!-- astra-comparison -->\n<!-- /astra-comparison -->")
    assert published.run("--write") == 0
    assert published.run() == 0

    first = cells(published.report, f"| {limited:02d} |")
    assert first[4].startswith("Unresolved: usage limit")
    assert first[6].startswith("≥ ")
    assert cells(published.report, f"| {late:02d} |")[4] == (
        "Correct (usage limit reached, closed by recovery afterwards)"
    )
    assert "unverified configuration" in cells(published.report, "| 30 |")[4]
    assert published.rows()["2 min"][:2] == ["2/3", "3/3"]
    # The scripted answers arrive five seconds after publication.
    assert published.rows()["2 min"][4:] == ["5.00 (2)", "5.00 (3)"]
    for page in (published.records, published.report, published.readme):
        assert secret not in page.read_text()
        assert str(tmp_path) not in page.read_text()
