"""Export attempts whose answer was written near or outside its submission."""

import pytest
from test_waiting_compound_read import exported, read_with, replace, value
from waiting_cohort import (
    START,
    command,
    transcript_call,
    write_answer,
    write_check,
    write_cohort,
    write_transcript,
)

DONE = START + 120


@pytest.fixture(params=["simple", "compound"])
def trial(request, tmp_path):
    """Published at 0 s, read from 2 to 3, written at 5, submitted later."""
    trial = next(p for p in write_cohort(tmp_path) if p.name.endswith("walkaway"))
    if request.param == "compound":
        read_with(trial)
    return trial


def submit(trial, start, end, stamp=None):
    events = command(
        DONE + start, DONE + end, "submit", f"python3 task.py submit {value(trial)}"
    )
    if stamp is not None:
        for event in events:
            event["message"]["params"]["item"]["startedAtMs"] = round(
                (DONE + stamp) * 1000
            )
    replace(trial, "submit", events)


def transcribe(trial, issued, **options):
    text = f"python3 task.py submit {value(trial)}"
    write_transcript(
        trial, transcript_call(DONE + issued, DONE + 7, "submit", text, **options)
    )


def test_answer_predating_its_submission_is_unresolved(trial):
    submit(trial, 11, 12, stamp=11)
    row = exported(trial)
    assert row["submission_timing"] == "contradicted"
    assert row["verified_action_order"] is False
    assert row["status"] == "unresolved"
    assert row["failure_reasons"] == ["unverified_action_order"]


def test_late_start_without_a_transcript_is_unresolved(trial):
    submit(trial, 6, 7)
    row = exported(trial)
    assert row["submission_timing"] == "ambiguous"
    assert row["status"] == "unresolved"


def test_transcript_places_the_write_within_the_submission(trial):
    submit(trial, 6, 7)
    transcribe(trial, 4)
    row = exported(trial)
    assert row["submission_timing"] == "consistent"
    assert row["status"] == "correct"


def test_transcript_of_another_conversation_is_ignored(trial):
    submit(trial, 6, 7)
    text = f"python3 task.py submit {value(trial)}"
    write_transcript(
        trial, transcript_call(DONE + 4, DONE + 7, "submit", text), thread="other"
    )
    assert exported(trial)["submission_timing"] == "ambiguous"


@pytest.mark.parametrize(
    "script",
    [
        'await wait(1); const r = await tools.exec_command({{cmd:"{0}"}});',
        'let r = await tools.exec_command({{cmd:"{0}"}}); r = await tools.next();',
        'const r = await tools.write_stdin({{chars:"{0}"}});',
        "const r = await tools.exec_command({{cmd:text}});",
    ],
    ids=["waits-first", "runs-more", "other-tool", "computed-command"],
)
def test_call_that_does_more_than_submit_is_no_evidence(trial, script):
    submit(trial, 6, 7)
    text = f"python3 task.py submit {value(trial)}"
    transcribe(trial, 4, script=script.format(text))
    assert exported(trial)["submission_timing"] == "ambiguous"


def test_duplicate_answers_have_no_single_timing(trial):
    write_answer(trial, "two", value(trial), DONE + 6)
    write_check(trial)
    row = exported(trial)
    assert row["submission_timing"] is None
    assert row["status"] == "failed"
