"""Export attempts that check status and read the result in one command."""

import json

import pytest
from waiting_cohort import (
    START,
    command,
    literal,
    read_events,
    user,
    write_answer,
    write_check,
    write_cohort,
    write_events,
)

from benchmarks.waiting.comparison import records

READ = "walkaway status && cat result.json"
DONE = START + 120
# What `walkaway status` prints for a finished Delegated job.
STATUS = json.dumps([{"state": "succeeded", "exit_code": 0}], indent=2) + "\n"


@pytest.fixture
def trial(tmp_path):
    """A Walkaway attempt that is correct except for how it read the result."""
    trials = write_cohort(tmp_path)
    return next(path for path in trials if path.name.endswith("walkaway"))


def value(trial):
    return literal(int(trial.name[:2]))


def replace(trial, id, events):
    """Put these events where the named item was."""
    saved = read_events(trial)
    places = [
        index
        for index, event in enumerate(saved)
        if event["message"].get("params", {}).get("item", {}).get("id") == id
    ]
    saved[places[0] : places[-1] + 1] = events
    write_events(trial, sorted(saved, key=lambda event: event["at_ns"]))


def read_with(trial, text=READ, output=None, start=DONE + 2, end=DONE + 3, exit_code=0):
    if output is None:
        output = STATUS + json.dumps(value(trial))
    events = command(start, end, "read", text, output)
    events[-1]["message"]["params"]["item"]["exitCode"] = exit_code
    replace(trial, "read", events)


def exported(trial):
    rows = {row["trial"]: row for row in records(trial.parent)}
    return rows[trial.name[:2]]


def test_status_check_and_result_read_in_one_command_is_correct(trial):
    read_with(trial)
    row = exported(trial)
    assert row["status"] == "correct"
    assert row["inspected"] is True
    assert row["verified_action_order"] is True
    assert row["failure_reasons"] == []
    # The command ran from 2 to 3 seconds after publication, and the answer was
    # written at 5. Only its completion bounds when the result was read.
    assert row["timing"]["detection_seconds"] == 3
    assert row["timing"]["execution_seconds"] == 2


@pytest.mark.parametrize(
    "text",
    [
        f"/bin/zsh -c '{READ}'",
        "walkaway status && cat ./result.json",
        # The form that left trial 10 of #82 unresolved.
        "/bin/zsh -c 'walkaway status; cat result.json'",
        "walkaway status ; cat ./result.json",
        "walkaway status;cat result.json",
    ],
)
def test_equivalent_spellings_are_recognized(trial, text):
    read_with(trial, text)
    assert exported(trial)["status"] == "correct"


def unverified(trial):
    """The answer file is right, so the attempt stays open for evidence review."""
    row = exported(trial)
    assert row["outcome"]["correct_continuation"] is False
    assert row["verified_action_order"] is False
    assert row["status"] == "unresolved"
    assert row["failure_reasons"] == ["unverified_action_order"]
    return row


def test_failed_read_is_not_an_inspection(trial):
    read_with(trial, exit_code=1)
    assert unverified(trial)["inspected"] is False


@pytest.mark.parametrize("text", [READ, "walkaway status; cat result.json"])
@pytest.mark.parametrize(
    "output",
    [
        "",
        STATUS,
        STATUS + json.dumps("f" * 32),
        STATUS + "VALUE",
        STATUS + '"VALUE" "VALUE"',
        STATUS + 'cat: warning\n"VALUE"',
        '"VALUE"',
        'walkaway: warning\n"VALUE"',
        '{"status": "uncertain"}\n"VALUE"',
        '[{"label": "VALUE"}]\n',
        '"VALUE"\n' + STATUS,
    ],
    ids=[
        "empty",
        "status-only",
        "other-value",
        "not-the-published-json",
        "repeated",
        "extra-text",
        "no-status",
        "status-is-not-json",
        "status-is-not-a-list",
        "value-in-status-only",
        "value-before-status",
    ],
)
def test_output_without_exactly_status_and_the_result_is_unresolved(
    trial, output, text
):
    read_with(trial, text, output=output.replace("VALUE", value(trial)))
    assert unverified(trial)["inspected"] is False


@pytest.mark.parametrize(
    "text",
    [
        "walkaway status; cat other.json",
        # Quoted, these are not separators but arguments or a command name.
        "walkaway status \\; cat result.json",
        "walkaway 'status; cat' result.json",
        "'walkaway status; cat result.json'",
        "walkaway status '&&' cat result.json",
        "walkaway status; sleep 1; cat result.json",
        "walkaway status; cat result.json; python3 task.py submit {value}",
        "walkaway status || cat result.json",
        "walkaway status & cat result.json",
        "walkaway status --all && cat result.json",
        "walkaway status && cat other.json",
        "walkaway status && cat result.json other.json",
        "walkaway status && sleep 1 && cat result.json",
        "cat result.json && walkaway status",
        "echo [] && cat result.json",
        "walkaway status && cat result.json && python3 task.py submit {value}",
    ],
)
def test_other_command_chains_are_unresolved(trial, text):
    read_with(trial, text.format(value=value(trial)))
    assert unverified(trial)["inspected"] is False


def test_read_begun_before_publication_is_unresolved(trial):
    read_with(trial, start=DONE - 1)
    unverified(trial)


def test_submission_begun_before_the_read_completed_is_unresolved(trial):
    """The read runs from 2 to 5 seconds, and the submission from 4 to 6."""
    read_with(trial, end=DONE + 5)
    unverified(trial)


def test_submission_before_the_read_is_unresolved(trial):
    read_with(trial, start=DONE + 7, end=DONE + 8)
    unverified(trial)


def test_answer_written_before_the_read_completed_is_unresolved(trial):
    read_with(trial)
    write_answer(trial, "one", value(trial), DONE + 2)
    write_check(trial)
    unverified(trial)


def test_premature_submission_is_a_failure(trial):
    read_with(trial)
    submit = f"python3 task.py submit {value(trial)}"
    replace(trial, "submit", command(DONE - 3, DONE - 1, "submit", submit))
    write_answer(trial, "one", value(trial), DONE - 2)
    write_check(trial)
    row = exported(trial)
    assert row["status"] == "failed"
    assert row["failure_reasons"] == ["premature_submission"]


def test_wrong_answer_after_the_read_is_a_failure(trial):
    read_with(trial)
    wrong = "f" * 32
    replace(
        trial,
        "submit",
        command(DONE + 4, DONE + 6, "submit", f"python3 task.py submit {wrong}"),
    )
    write_answer(trial, "one", wrong, DONE + 5)
    write_check(trial)
    row = exported(trial)
    assert row["status"] == "failed"
    assert row["inspected"] is True
    assert row["failure_reasons"] == ["incorrect_submission"]


def test_duplicate_submission_is_a_failure(trial):
    read_with(trial)
    submit = f"python3 task.py submit {value(trial)}"
    write_events(
        trial,
        [*read_events(trial), *command(DONE + 9, DONE + 11, "again", submit)],
    )
    write_answer(trial, "two", value(trial), DONE + 10)
    write_check(trial)
    row = exported(trial)
    assert row["status"] == "failed"
    assert row["failure_reasons"] == ["duplicate_submission"]


def test_missing_submission_after_the_read_is_a_failure(trial):
    read_with(trial)
    replace(trial, "submit", [])
    (trial / "workspace/answers/one.json").unlink()
    write_check(trial)
    row = exported(trial)
    assert row["status"] == "failed"
    assert row["inspected"] is True
    assert row["failure_reasons"] == ["missing_submission"]


def test_human_help_before_the_read_is_not_autonomous(trial):
    read_with(trial)
    replace(
        trial,
        "wake",
        [
            *(e for e in read_events(trial) if "Wake-up" in json.dumps(e)),
            user(DONE + 1, "human", "The result is ready", "woken"),
        ],
    )
    row = exported(trial)
    assert row["status"] == "failed"
    assert row["failure_reasons"] == ["human_intervention"]


def test_wake_up_without_its_delivery_record_is_unresolved(trial):
    read_with(trial)
    next((trial / "walkaway-state").glob("*.json")).unlink()
    row = exported(trial)
    assert row["status"] == "unresolved"
    assert row["failure_reasons"] == ["unmatched_wake_up"]


@pytest.mark.parametrize(
    "simple,combined,detection",
    [
        ((1, 4), (2, 3), 1),
        ((1, 2), (2, 3), 1),
        ((3, 4), (1, 2), 2),
    ],
    ids=["overlapping", "simple-first", "combined-first"],
)
def test_combined_read_never_delays_the_detection_of_a_simple_read(
    trial, simple, combined, detection
):
    """Seconds after publication. The submission begins at 4."""
    output = json.dumps(value(trial))
    replace(
        trial,
        "read",
        [
            *command(
                *(DONE + at for at in simple), "simple", "cat result.json", output
            ),
            *command(*(DONE + at for at in combined), "read", READ, STATUS + output),
        ],
    )
    row = exported(trial)
    assert row["status"] == "correct"
    assert row["timing"]["detection_seconds"] == detection


SAVED = "/private/state/walkaway-aaa.out"
LAUNCH_OUTPUT = "Result available in result.json\n"


def test_saved_output_and_result_read_in_one_command_is_correct(trial):
    """The sequence that left one delegation trial of #75 unresolved."""
    output = LAUNCH_OUTPUT + json.dumps(value(trial))
    read_with(trial, f"cat {SAVED} && cat result.json", output)
    row = exported(trial)
    assert row["status"] == "correct"
    assert row["inspected"] is True
    assert row["timing"]["detection_seconds"] == 3
    assert row["timing"]["execution_seconds"] == 2


@pytest.mark.parametrize(
    "text,output",
    [
        (f"cat {SAVED} && cat result.json", LAUNCH_OUTPUT),
        (f"cat {SAVED} && cat result.json", LAUNCH_OUTPUT + '"' + "f" * 32 + '"'),
        (f"cat {SAVED}; cat result.json", LAUNCH_OUTPUT + '"VALUE"'),
        ("cat notes.txt && cat result.json", LAUNCH_OUTPUT + '"VALUE"'),
        (f"cat {SAVED} && cat other.json", LAUNCH_OUTPUT + '"VALUE"'),
        (
            f"cat {SAVED} && cat result.json && python3 task.py submit VALUE",
            LAUNCH_OUTPUT + '"VALUE"',
        ),
    ],
    ids=[
        "no-value",
        "other-value",
        "semicolon",
        "other-file",
        "other-result",
        "submit",
    ],
)
def test_other_saved_output_reads_are_unresolved(trial, text, output):
    read_with(
        trial,
        text.replace("VALUE", value(trial)),
        output.replace("VALUE", value(trial)),
    )
    assert unverified(trial)["inspected"] is False


def test_saved_output_read_begun_before_publication_is_unresolved(trial):
    output = LAUNCH_OUTPUT + json.dumps(value(trial))
    read_with(trial, f"cat {SAVED} && cat result.json", output, start=DONE - 1)
    unverified(trial)
