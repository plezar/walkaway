"""Recheck published outcomes against the evidence that a run still holds."""

import json
import shutil

import pytest
from test_waiting_compound_read import replace
from waiting_cohort import START, command, literal, write_cohort

from benchmarks.waiting.comparison import records
from benchmarks.waiting.recheck import main, recheck

DONE = START + 120


@pytest.fixture
def cohort(tmp_path):
    """The nine published rows of one stage and the run they came from."""
    directory = tmp_path / "private-run"
    directory.mkdir()
    trials = write_cohort(directory)
    return {"trials": records(directory)}, directory, trials


def resubmit(trial, start, end):
    """Move the submission of the answer that was written 5 s after publication."""
    text = f"python3 task.py submit {literal(int(trial.name[:2]))}"
    replace(trial, "submit", command(DONE + start, DONE + end, "submit", text))


def test_intact_evidence_changes_nothing(cohort):
    published, directory, _ = cohort
    result = recheck(published, directory)
    assert result["rechecked"] == 9
    assert result["changed_trials"] == []
    assert result["unsupported_timing"] == []
    assert result["missing_evidence"] == []
    assert result["changed_comparisons"] == {}
    assert result["trials"][0]["after"] == {
        "status": "correct",
        "verified_action_order": True,
        "submission_timing": "consistent",
    }


def test_changed_outcome_changes_its_comparisons(cohort):
    published, directory, trials = cohort
    trial = next(path for path in trials if path.name.endswith("-native"))
    resubmit(trial, 20, 21)
    result = recheck(published, directory)
    assert result["changed_trials"] == [trial.name[:2]]
    assert result["unsupported_timing"] == [trial.name[:2]]
    [row] = [row for row in result["trials"] if row["trial"] == trial.name[:2]]
    assert row["before"] == {"status": "correct", "verified_action_order": True}
    assert row["after"]["status"] == "unresolved"
    assert row["after"]["submission_timing"] == "contradicted"
    change = result["changed_comparisons"]["120"]["native"]
    assert change["correct"] == {"before": 3, "after": 2}


def test_trial_without_its_stream_is_reported_and_not_rejudged(cohort):
    published, directory, trials = cohort
    (trials[0] / "events.jsonl").unlink()
    shutil.rmtree(trials[1])
    result = recheck(published, directory)
    names = [trial.name[:2] for trial in trials[:2]]
    assert result["rechecked"] == 7
    assert result["changed_trials"] == []
    assert [row["trial"] for row in result["missing_evidence"]] == names
    assert result["missing_evidence"][0]["missing"] == ["events.jsonl"]
    assert result["trials"][0]["after"] is None


def test_late_start_without_a_transcript_is_missing_evidence(cohort):
    published, directory, trials = cohort
    resubmit(trials[0], 5.5, 6)
    result = recheck(published, directory)
    assert result["missing_evidence"] == [
        {"trial": trials[0].name[:2], "missing": ["transcript"]}
    ]
    assert result["changed_trials"] == result["unsupported_timing"] == []


def test_published_recheck_holds_no_private_evidence(cohort, tmp_path):
    published, directory, _ = cohort
    source = tmp_path / "measurements.json"
    source.write_text(json.dumps(published))
    before = source.read_bytes()
    output = tmp_path / "recheck.json"
    main([str(output), "--cohort", "stage", str(source), str(directory)])
    text = output.read_text()
    assert json.loads(text)["stage"]["rechecked"] == 9
    assert source.read_bytes() == before
    for private in (str(tmp_path), "original-conversation", "task.py", literal(1)):
        assert private not in text
