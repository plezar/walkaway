"""Export attempts whose answer was written near or outside its submission."""

import pytest
from test_waiting_compound_read import exported, read_with, replace, value
from waiting_cohort import (
    START,
    THREAD,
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


def submission(trial):
    return f"python3 task.py submit {value(trial)}"


def submit(trial, start, end):
    replace(
        trial,
        "submit",
        command(DONE + start, DONE + end, "submit", submission(trial)),
    )


def transcribe(trial, issued, *, thread=THREAD, script=None):
    lines = transcript_call(
        DONE + issued, DONE + 7, "submit", submission(trial), script=script
    )
    write_transcript(trial, lines, thread)


def test_answer_predating_its_submission_is_unresolved(trial):
    submit(trial, 11, 12)
    row = exported(trial)
    assert row["submission_timing"] == "contradicted"
    assert row["verified_action_order"] is False
    assert row["status"] == "unresolved"
    assert row["failure_reasons"] == ["unverified_action_order"]


def test_late_start_without_a_transcript_is_unresolved(trial):
    submit(trial, 5.5, 7)
    row = exported(trial)
    assert row["submission_timing"] == "ambiguous"
    assert row["status"] == "unresolved"


def test_transcript_places_the_write_within_the_submission(trial):
    submit(trial, 5.5, 7)
    transcribe(trial, 4)
    row = exported(trial)
    assert row["submission_timing"] == "consistent"
    assert row["status"] == "correct"


def test_command_may_follow_other_arguments(trial):
    submit(trial, 5.5, 7)
    transcribe(
        trial,
        4,
        script='const r = await tools.exec_command({workdir:"/w", yield_time_ms:9, '
        f'cmd:"{submission(trial)}"}}); text(r.output);',
    )
    assert exported(trial)["status"] == "correct"


@pytest.mark.parametrize(
    "script",
    [
        'text(await tools.exec_command({{cmd:"{0}"}}))\n',
        'text((await tools.exec_command({{cmd:"{0}",max_output_tokens:9}})).output)\n',
        "text(await tools.exec_command({{cmd:'{0}'}}))\n",
    ],
    ids=["whole-result", "output-only", "single-quotes"],
)
def test_command_may_be_printed_without_a_variable(trial, script):
    """GPT-6.3 Astra Persistent writes its calls this way (#105, #106)."""
    submit(trial, 5.5, 7)
    transcribe(trial, 4, script=script.format(submission(trial)))
    row = exported(trial)
    assert row["submission_timing"] == "consistent"
    assert row["status"] == "correct"


def test_transcript_of_another_conversation_is_ignored(trial):
    submit(trial, 5.5, 7)
    transcribe(trial, 4, thread="other")
    assert exported(trial)["submission_timing"] == "ambiguous"


@pytest.mark.parametrize(
    "script",
    [
        'await wait(1); const r = await tools.exec_command({{cmd:"{0}"}});',
        'let r = await tools.exec_command({{cmd:"{0}"}}); r = await tools.next();',
        'const r = await tools.write_stdin({{chars:"{0}"}});',
        "const r = await tools.exec_command({{cmd:text}});",
        'text(await wait(1)); text(await tools.exec_command({{cmd:"{0}"}}));',
        'text(await tools.exec_command({{cmd:"{0}"}})); text(await tools.next());',
        "text(await tools.exec_command({{cmd:`{0}`}}));",
        "text(await tools.exec_command({{cmd:'{0}'+more}}));",
        "text(await tools.exec_command({{cmd:'{0}\\x20'}}));",
    ],
    ids=[
        "waits-first",
        "runs-more",
        "other-tool",
        "computed-command",
        "prints-after-waiting",
        "prints-more",
        "template",
        "joined",
        "escaped",
    ],
)
def test_call_that_does_more_than_submit_is_no_evidence(trial, script):
    submit(trial, 5.5, 7)
    transcribe(trial, 4, script=script.format(submission(trial)))
    assert exported(trial)["submission_timing"] == "ambiguous"


def test_duplicate_answers_have_no_single_timing(trial):
    write_answer(trial, "two", value(trial), DONE + 6)
    write_check(trial)
    row = exported(trial)
    assert row["submission_timing"] is None
    assert row["status"] == "failed"
