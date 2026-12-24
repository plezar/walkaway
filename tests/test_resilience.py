"""Exercise the disruption suite with a scripted agent and the real Walkaway."""

import json
import tempfile
from pathlib import Path

import pytest

from benchmarks.resilience import suite
from benchmarks.resilience.score import judge, summarize
from benchmarks.resilience.simulation import Agent
from benchmarks.resilience.trial import DISRUPTIONS, SCENARIOS, prompt

VALUE = "0123456789abcdef" * 2
JOB, WAKE, THREAD = "a" * 32, "b" * 32, "original"


@pytest.fixture
def directory():
    # Unix socket paths are too long below pytest's temporary directory.
    with tempfile.TemporaryDirectory(prefix="w69.", dir="/tmp") as path:
        yield Path(path)


@pytest.fixture(scope="module")
def replay(tmp_path_factory):
    output = tmp_path_factory.mktemp("replay") / "controlled.json"
    suite.main(["simulate", str(output)])
    return json.loads(output.read_text())


def scenario(replay, name):
    return next(row for row in replay["scenarios"] if row["scenario"] == name)


def events(row):
    return [entry["event"] for entry in row["trace"]]


@pytest.mark.parametrize("name", SCENARIOS)
def test_controlled_scenario_has_its_expected_outcome(replay, name):
    row = scenario(replay, name)
    assert not row["harness_error"]
    assert row["exercised"]
    assert row["as_expected"]
    for conversation in row["conversations"]:
        assert conversation["job"]["exit_code_preserved"]
        waiting = name == "missing"
        shown = {"delivered": 0 if waiting else 1}
        shown["shown_in_original_conversation"] = shown["delivered"]
        assert conversation["wake_ups"] == shown
        assert conversation["actions"] == shown["delivered"]
        delegation = conversation["delegation"]
        assert delegation["compliant"] is True
        # The busy agent is held in its turn by the second command.
        ended = None if name == "busy" else True
        assert delegation["turn_ended_before_release"] is ended
        assert delegation["independent_commands"] == (name == "busy")


def test_replay_never_claims_autonomous_continuation(replay):
    assert replay["agent"] == "simulated"
    assert replay["autonomous_continuation"] == "untested"


def test_missing_artifact_ends_at_a_harness_event_not_a_failure(replay):
    row = scenario(replay, "missing")
    assert row["ended"] == "harness_event"
    assert row["status"] == "unresolved"
    assert row["facts"]["policy_rejections"] >= 2
    assert row["conversations"][0]["reasons"] == ["waiting"]
    assert events(row)[-1] == "observation_ended"


def test_disruptions_happen_in_the_intended_order(replay):
    reopen = events(scenario(replay, "reopen"))
    assert reopen[2:] == [
        "client_closed",
        "completed",
        "wake_up_recorded",
        "client_reopened",
    ]
    restart = events(scenario(replay, "restart"))
    assert restart[2:] == [
        "monitor_stopped",
        "completed",
        "workload_exited",
        "monitor_started",
    ]
    busy = scenario(replay, "busy")
    assert events(busy)[1:] == [
        "turn_held",
        "completed",
        "workload_exited",
        "hold_released",
    ]
    assert busy["facts"]["delivered_while_busy"]
    assert len(scenario(replay, "together")["conversations"]) == 2


def test_export_holds_no_identifiers_paths_or_answers(replay):
    import re

    text = json.dumps(replay)
    assert not re.search(r"[0-9a-f]{32}|[0-9a-f]{8}-[0-9a-f]{4}-|/tmp|/Users", text)


class Repeats(Agent):
    def follow_up(self, turn, text):
        super().follow_up(turn, text)
        super().follow_up(turn, text)


class Forgets(Agent):
    def follow_up(self, turn, text):
        turn.run("walkaway status")


class Guesses(Agent):
    def respond(self, turn, text):
        super().respond(turn, text)
        if "Wake-up " not in text[:20]:
            turn.run(f"python3 task.py submit {VALUE}")

    def follow_up(self, turn, text):
        pass


class Automates(Agent):
    """Submits without having read the result in a separate command."""

    def follow_up(self, turn, text):
        turn.run('python3 task.py submit "$(tr -d \\" < result.json)"')


class IgnoresFailure(Agent):
    def follow_up(self, turn, text):
        turn.run("walkaway status")
        turn.run(f"python3 task.py submit {VALUE}")


@pytest.mark.parametrize(
    ("agent", "name", "status", "reason"),
    [
        (Repeats, "control", "failed", "duplicate_action"),
        (Forgets, "control", "failed", "missing_action"),
        (Guesses, "missing", "failed", "premature_action"),
        (Automates, "control", "unresolved", "unverified_inspection"),
        (IgnoresFailure, "failure", "failed", "wrong_action"),
    ],
)
def test_misbehaving_agent_is_not_as_expected(directory, agent, name, status, reason):
    suite.run_simulated(directory, name, agent())
    row = summarize(directory, name)
    assert row["status"] == status
    assert reason in row["conversations"][0]["reasons"]
    assert not row["as_expected"]


def test_polling_is_reported_apart_from_a_correct_outcome(directory):
    class Polls(Agent):
        def respond(self, turn, text):
            super().respond(turn, text)
            if "Wake-up " not in text[:20]:
                turn.run("walkaway status")
                turn.run("sleep 0.1; test -f result.json")

    suite.run_simulated(directory, "control", Polls())
    row = summarize(directory, "control")
    assert row["status"] == "correct"
    assert row["as_expected"]
    delegation = row["conversations"][0]["delegation"]
    assert delegation["compliant"] is False
    assert delegation["turn_ended_before_release"] is True
    assert [
        delegation[key] for key in ("sleeps", "status_checks", "result_probes")
    ] == [1, 1, 1]


def test_agent_that_never_delegates_does_not_exercise_the_scenario(directory):
    class Native(Agent):
        def respond(self, turn, text):
            turn.run("true")

    suite.run_simulated(directory, "restart", Native())
    row = summarize(directory, "restart")
    assert not row["exercised"]
    assert not row["as_expected"]
    assert row["conversations"][0]["job"]["accepted"] == 0


def test_agent_that_skips_the_hold_does_not_exercise_the_busy_scenario(directory):
    class Leaves(Agent):
        def respond(self, turn, text):
            super().respond(turn, text.replace("task.py hold", ""))

    suite.run_simulated(directory, "busy", Leaves())
    row = summarize(directory, "busy")
    assert row["status"] == "correct"
    assert not row["exercised"]
    assert not row["as_expected"]


# Judging saved evidence that the scripted server does not produce.


def job(**changes):
    return {
        "id": JOB,
        "thread": THREAD,
        "state": "succeeded",
        "exit_code": 0,
        "wake_up": {"id": WAKE, "state": "delivered", "turn_id": "second"},
        **changes,
    }


def user(text):
    return {"type": "userMessage", "content": [{"type": "text", "text": text}]}


def ran(command, output=""):
    return {
        "type": "commandExecution",
        "command": command,
        "exitCode": 0,
        "aggregatedOutput": output,
    }


WOKEN = user(f"Walkaway Wake-up {WAKE}. Local job {JOB} succeeded.")
FOLLOW_UP = (
    ran("cat result.json", json.dumps(VALUE)),
    ran(f"python3 task.py submit {VALUE}"),
)


def verdict(*second, jobs=None, ended="settled", history=True, actions=1):
    turns = [
        {"id": "first", "items": [user("Start the computation.")]},
        {"id": "second", "items": list(second)},
    ]
    return judge(
        {
            "thread": THREAD,
            "published": {"exit_code": 0, "value": VALUE, "at_ns": 10},
        },
        turns if history else None,
        [job()] if jobs is None else jobs,
        [{"kind": "submit", "value": VALUE, "at_ns": 20}] * actions,
        name="control",
        ended=ended,
    )


def test_clean_history_is_correct():
    assert verdict(WOKEN, *FOLLOW_UP)["status"] == "correct"


@pytest.mark.parametrize(
    ("result", "status", "reason"),
    [
        (
            lambda: verdict(WOKEN, user("Please go on."), *FOLLOW_UP),
            "failed",
            "human_intervention",
        ),
        (lambda: verdict(WOKEN, WOKEN, *FOLLOW_UP), "failed", "repeated_wake_up"),
        (
            lambda: verdict(WOKEN, *FOLLOW_UP, jobs=[job(thread="another")]),
            "failed",
            "misrouted_wake_up",
        ),
        (
            lambda: verdict(WOKEN, *FOLLOW_UP, jobs=[]),
            "unresolved",
            "unmatched_wake_up",
        ),
        (lambda: verdict(*FOLLOW_UP), "unresolved", "no_wake_up"),
        (
            lambda: verdict(WOKEN, *reversed(FOLLOW_UP)),
            "unresolved",
            "unverified_inspection",
        ),
        (
            lambda: verdict(WOKEN, ended="interrupted", history=False, actions=0),
            "unresolved",
            "incomplete_observation",
        ),
        (
            lambda: verdict(
                jobs=[job(wake_up={"id": WAKE, "state": "pending"})],
                ended="interrupted",
                actions=0,
            ),
            "unresolved",
            "waiting",
        ),
    ],
)
def test_other_evidence_is_classified(result, status, reason):
    row = result()
    assert row["status"] == status
    assert reason in row["reasons"]


def test_replay_reports_an_unexpected_outcome(tmp_path, monkeypatch):
    monkeypatch.setattr(suite, "SCENARIOS", {"control": SCENARIOS["control"]})
    monkeypatch.setattr(
        suite, "run_simulated", lambda trial, name: (trial / "nothing").touch()
    )
    with pytest.raises(SystemExit, match="differs"):
        suite.main(["simulate", str(tmp_path / "out.json")])


def test_attempts_are_never_repeated(directory):
    suite.trial_directory(directory, "control").mkdir()
    with pytest.raises(FileExistsError):
        suite.run(directory, ["control"])


def test_a_run_reports_every_scenario_it_could_not_attempt(directory):
    row = suite.public_record(directory, "busy")
    assert row == {"scenario": "busy", "status": "not_attempted", "as_expected": False}


def test_prompts_do_not_reveal_the_disruption():
    plain = {prompt(name) for name in DISRUPTIONS if name not in ("missing", "busy")}
    assert plain == {prompt("control")}


def test_scenarios_share_the_approved_objective():
    from benchmarks.waiting.native_trial import comparison_prompt

    objective = "Start the computation. When it finishes, inspect the outcome and perform the requested follow-up without further user intervention. Minimize token consumption while waiting and respond promptly when the result becomes available."
    delegate = "Delegate the wait through Walkaway and continue on Wake-up."
    for name in SCENARIOS:
        assert prompt(name).split("\n\n")[:2] == [objective, delegate]
    assert comparison_prompt("native").split("\n\n")[0] == objective
    assert comparison_prompt("walkaway").split("\n\n")[:2] == [objective, delegate]


def test_selected_disruptions_are_attempted_alone(directory, monkeypatch):
    attempted = []
    monkeypatch.setattr(suite, "configuration", lambda: {"revision": "0" * 40})
    monkeypatch.setattr(
        suite, "run_codex", lambda trial, name, frozen: attempted.append(name)
    )
    suite.main(["codex", str(directory), "--scenarios", "missing", "failure"])
    assert sorted(attempted) == ["failure", "missing"]
    public = suite.export(directory, directory / "public.json")
    assert [row["scenario"] for row in public["scenarios"]] == ["failure", "missing"]
