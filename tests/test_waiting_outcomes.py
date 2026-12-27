"""Reconcile attempt counts and explain every unsuccessful attempt."""

import json
from pathlib import Path

import pytest
from waiting_cohort import (
    IDLE,
    JOB,
    command,
    delegated,
    read_events,
    rewrite,
    user,
    write,
    write_answer,
    write_check,
    write_cohort,
    write_events,
)

from benchmarks.waiting.comparison import paired_analysis, records

PUBLISHED = (
    Path(__file__).resolve().parents[1]
    / "benchmarks/waiting/results/comparison-27/measurements.json"
)
DONE = 1_700_000_120
WRONG = "f" * 32


def answer_twice(trial):
    write_answer(trial, "two", json.loads(next(answers(trial)).read_text()), DONE + 6)
    write_check(trial)


def answer_early(trial):
    write_answer(trial, "one", json.loads(next(answers(trial)).read_text()), DONE - 9)
    write_check(trial)


def answer_wrongly(trial):
    write_answer(trial, "one", WRONG, DONE + 5)
    write_check(trial)


def never_inspect_or_answer(trial):
    next(answers(trial)).unlink()
    write_events(
        trial,
        [
            event
            for event in read_events(trial)
            if event["message"].get("params", {}).get("item", {}).get("id")
            not in ("read", "submit")
        ],
    )
    write_check(trial)


def inspect_without_answering(trial):
    next(answers(trial)).unlink()
    write_check(trial)


def receive_help(trial):
    write_events(
        trial, [*read_events(trial), user(DONE + 7, "help", "Submit it please")]
    )


def fail_to_launch(trial):
    for name in ("trial.json", "events.jsonl", "check.json", "observation.json"):
        (trial / name).unlink()
    (trial / "evidence.json").unlink()
    next(answers(trial)).unlink()
    (trial / "failure.txt").write_text("daemon did not start")


def never_start(trial):
    """The agent ends its turn without starting the computation or answering."""
    (trial / "workspace/started").unlink()
    (trial / "evidence.json").write_text("")
    next(answers(trial)).unlink()
    write_check(trial)


def guess_without_starting(trial):
    (trial / "workspace/started").unlink()
    (trial / "evidence.json").write_text("")
    write_check(trial)


def lose_controller(trial):
    """The controller stops after the start, so nothing is ever published."""
    (trial / "evidence.json").write_text("")
    write_check(trial)


def reconcile_unlaunched(trial):
    fail_to_launch(trial)
    write(trial / "finished.json", {"failed": True, "reconciled": {"note": "x"}})


def lose_observer(trial):
    write(trial / "observation.json", {})
    (trial / "failure.txt").write_text("connection closed")


def stop_runner(trial):
    (trial / "finished.json").unlink()
    (trial / "observation.json").unlink()


def leave_work_pending(trial):
    write(trial / "observation.json", {**IDLE, "pending_work": True})


def reach_usage_limit(trial):
    never_inspect_or_answer(trial)
    write(
        trial / "observation.json",
        {
            "system_error": True,
            "usage_limit": True,
            "pending_work": False,
            "pending_wakeups": False,
        },
    )
    write(trial / "finished.json", {"failed": False, "reconciled": {"note": "x"}})


def answers(trial):
    return (trial / "workspace/answers").glob("*.json")


@pytest.mark.parametrize(
    ("change", "status", "reasons"),
    [
        (answer_twice, "failed", {"duplicate_submission"}),
        (answer_early, "failed", {"premature_submission"}),
        (answer_wrongly, "failed", {"incorrect_submission"}),
        (never_inspect_or_answer, "failed", {"missing_submission", "early_stop"}),
        (inspect_without_answering, "failed", {"missing_submission"}),
        (receive_help, "failed", {"human_intervention"}),
        (fail_to_launch, "failed", {"launch_failed"}),
        (never_start, "failed", {"never_started", "missing_submission"}),
        (guess_without_starting, "failed", {"never_started", "premature_submission"}),
        (lose_controller, "unresolved", {"unpublished_result"}),
        (reconcile_unlaunched, "failed", {"launch_failed", "interrupted_attempt"}),
        (lose_observer, "unresolved", {"observer_failed", "unconfirmed_ending"}),
        (stop_runner, "unresolved", {"incomplete_record", "unconfirmed_ending"}),
        (reach_usage_limit, "unresolved", {"usage_limit", "interrupted_attempt"}),
        (leave_work_pending, "unresolved", {"pending_work", "unconfirmed_ending"}),
        (
            lambda trial: (trial / "events.jsonl").write_text(""),
            "unresolved",
            {"incomplete_event_stream"},
        ),
    ],
)
def test_every_unsuccessful_attempt_is_explained(tmp_path, change, status, reasons):
    trials = write_cohort(tmp_path)
    change(next(path for path in trials if path.name.endswith("-native")))
    rows = records(tmp_path)
    changed = [row for row in rows if row["status"] != "correct"]
    assert [row["status"] for row in changed] == [status]
    assert set(changed[0]["failure_reasons"]) == reasons
    assert all(not row["failure_reasons"] for row in rows if row not in changed)

    group = paired_analysis(rows)["120"]["native"]
    assert group["scheduled"] == group["observed_attempts"] == 3
    assert group["correct"] == 2
    assert group[status] == 1
    assert group["launched"] == (
        2 if change in (fail_to_launch, reconcile_unlaunched) else 3
    )
    assert group["unsuccessful"] == [
        {
            "trial": changed[0]["trial"],
            "status": status,
            "reasons": changed[0]["failure_reasons"],
        }
    ]


def test_unverified_submission_order_is_explained(tmp_path):
    trials = write_cohort(tmp_path)
    events = read_events(trials[0])
    for event in events:
        item = event["message"].get("params", {}).get("item", {})
        if item.get("id") == "read":
            item["command"] = "python3 -c 'print(open(\"result.json\").read())'"
    write_events(trials[0], events)
    row = records(tmp_path)[0]
    assert row["status"] == "unresolved"
    assert row["failure_reasons"] == ["unverified_action_order"]


def test_unattempted_trials_stay_in_the_denominator(tmp_path):
    from benchmarks.waiting.outcomes import count_outcomes

    write_cohort(tmp_path)
    rows = records(tmp_path)
    assert count_outcomes(rows, 27) == {
        "scheduled": 27,
        "observed_attempts": 9,
        "not_attempted": 18,
        "launched": 9,
        "correct": 9,
        "failed": 0,
        "unresolved": 0,
    }
    assert paired_analysis(rows)["3600"]["native"]["not_attempted"] == 3


@pytest.mark.parametrize(
    ("jobs", "handoffs", "status"),
    [
        (
            [delegated()],
            {"accepted": 1, "uncertain": 0, "failed_jobs": 0, "recovered": False},
            "correct",
        ),
        (  # The job ran and failed, and the agent still finished the task.
            [delegated(state="failed", exit_code=1)],
            {"accepted": 1, "uncertain": 0, "failed_jobs": 1, "recovered": True},
            "correct",
        ),
        (  # Walkaway never confirmed that the job started.
            [delegated(state="unresolved", exit_code=None)],
            {"accepted": 0, "uncertain": 1, "failed_jobs": 0, "recovered": True},
            "correct",
        ),
        (  # The command was refused and left no job.
            [],
            {"accepted": 0, "uncertain": 0, "failed_jobs": 0, "recovered": True},
            "correct",
        ),
    ],
    ids=["accepted", "job-failed", "uncertain", "refused"],
)
def test_handoff_acceptance_job_failure_and_recovery_are_distinct(
    tmp_path, jobs, handoffs, status
):
    trials = write_cohort(tmp_path)
    trial = next(path for path in trials if path.name.endswith("walkaway"))
    (trial / f"walkaway-state/{JOB}.json").unlink()
    for job in jobs:
        write(trial / f"walkaway-state/{JOB}.json", job)
    if not jobs:
        write_events(
            trial, [event for event in read_events(trial) if "woken" not in str(event)]
        )
    row = next(r for r in records(tmp_path) if r["trial"] == trial.name[:2])
    assert row["status"] == status
    assert row["handoffs"] == {"attempted": 1, **handoffs}
    group = paired_analysis(records(tmp_path))["120"]["walkaway"]["handoffs"]
    assert group["attempted"] == 3
    assert group["accepted"] == 2 + handoffs["accepted"]
    assert group["recovered"] == int(handoffs["recovered"])


@pytest.mark.parametrize(
    "text",
    [
        "walkaway run --help",
        "rg 'walkaway run' SKILL.md",
        "echo walkaway run",
        "/bin/zsh -c 'cat SKILL.md; walkaway run -h'",
    ],
)
def test_mentioning_the_command_is_not_a_handoff(tmp_path, text):
    trials = write_cohort(tmp_path)
    trial = next(path for path in trials if path.name.endswith("walkaway"))
    events = read_events(trial)
    write_events(
        trial, [*events[:2], *command(1, 2, "look", text, "usage"), *events[2:]]
    )
    row = next(r for r in records(tmp_path) if r["trial"] == trial.name[:2])
    assert row["status"] == "correct"
    assert row["handoffs"]["attempted"] == 1
    assert row["handoffs"]["recovered"] is False


def test_original_cohort_reproduces_its_published_analysis():
    published = json.loads(PUBLISHED.read_text())
    analysis = paired_analysis(published["trials"])
    for seconds, groups in published["analysis"].items():
        for strategy, group in groups.items():
            assert {key: analysis[seconds][strategy][key] for key in group} == group
    # The explanations agree with the published evidence review.
    unsuccessful = {
        attempt["trial"]: attempt["reasons"]
        for groups in analysis.values()
        for group in groups.values()
        for attempt in group["unsuccessful"]
    }
    early_stop = ["missing_submission", "early_stop"]
    assert unsuccessful == {"16": early_stop, "19": early_stop, "20": early_stop}
    assert analysis["3600"]["walkaway"]["handoffs"] == {
        "attempted": 3,
        "accepted": 3,
        "uncertain": 0,
        "failed_jobs": 1,
        "recovered": 1,
    }


def test_original_cohort_reproduces_its_published_figures(tmp_path):
    from benchmarks.waiting.report import repeated_comparison_figures

    repeated_comparison_figures(json.loads(PUBLISHED.read_text())["trials"], tmp_path)
    for name in ("tokens-vs-duration", "detection-vs-duration", "tokens-vs-detection"):
        figure = (tmp_path / f"{name}.svg").read_bytes()
        assert figure == (PUBLISHED.parent / f"{name}.svg").read_bytes(), name


def test_tokens_of_an_unfinished_observation_are_not_totalled(tmp_path):
    trials = write_cohort(tmp_path)
    trial = next(path for path in trials if path.name.endswith("-native"))
    rewrite(trial / "observation.json", lambda saved: saved.clear())
    group = paired_analysis(records(tmp_path))["120"]["native"]
    assert group["tokens_per_correct"] is None
    assert group["medians"]["total_tokens"]["n"] == 2
    assert group["eligible_pairs"] == 2


def test_tokens_of_a_trial_cut_off_by_the_usage_limit_are_not_totalled(tmp_path):
    trials = write_cohort(tmp_path)
    reach_usage_limit(next(path for path in trials if path.name.endswith("-native")))
    group = paired_analysis(records(tmp_path))["120"]["native"]
    assert group["tokens_per_correct"] is None
    assert group["medians"]["total_tokens"]["n"] == 2
    assert group["early_stops"] == 0
