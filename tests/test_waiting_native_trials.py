"""Run, close and export a parallel batch of Native trials, without inference."""

import json
import tempfile
import threading
import tomllib
from contextlib import contextmanager, suppress

import pytest
from test_waiting_observer import Daemon
from test_waiting_privacy import CONFIGURATION, PATH, PRIVATE, PUBLISHED, SECRET
from test_waiting_stage import host  # noqa: F401
from waiting_cohort import (
    START,
    message,
    read_events,
    rewrite,
    write_correct_trial,
    write_events,
)
from websockets.sync.server import unix_serve

from benchmarks.waiting import environment
from benchmarks.waiting.environment import EnvironmentDrift
from benchmarks.waiting.native_trial import comparison_prompt
from benchmarks.waiting.native_trials import close, export, main, run
from benchmarks.waiting.storage import exclusive, write_json

COHORT_82 = "current-two-and-sixty-minutes/measurements.json"


@contextmanager
def scripted(trial, sockets, agent):
    """Serve one trial's private daemon, with a Conversation of its own."""
    # The harness checks the shell path that this trial's daemon would use.
    config = tomllib.loads((trial / "codex/config.toml").read_text())
    path = config["shell_environment_policy"]["set"]["PATH"]
    daemon = Daemon(
        trial, None, path, agent, lambda *_: True, thread=f"conversation-{trial.name}"
    )
    socket = f"{sockets}/{trial.name}"  # A short path, as sockets require.
    (trial / "socket").write_text(socket)
    with unix_serve(daemon.serve, socket) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()


def test_real_trials_overlap_in_isolation_and_survive_a_failing_peer(
    host,  # noqa: F811
    monkeypatch,
):
    directory = host / "run"
    directory.mkdir(mode=0o700)
    together = threading.Barrier(3, timeout=30)

    def agent(daemon):
        daemon.says("Start the computation.")
        daemon.launch_workload()
        together.wait()  # Passes only while all three Conversations are open.
        if daemon.trial.name.startswith("02"):
            daemon.socket.close()
        else:
            # A closed observer ends the script of its own trial only.
            with suppress(ConnectionError):
                daemon.turn(daemon.follow_up)

    prepared = environment.prepared

    with tempfile.TemporaryDirectory(dir="/tmp") as sockets:

        @contextmanager
        def serving(trial, strategy, frozen=None):
            with (
                prepared(trial, strategy, frozen) as settings,
                scripted(trial, sockets, agent),
            ):
                yield settings

        monkeypatch.setattr(environment, "prepared", serving)
        run(directory, 3, 1)

    trials = sorted(directory.glob("0*-native"))
    assert len(trials) == 3
    results = [
        json.loads((t / "workspace/result.json").read_text())
        for t in (trials[0], trials[2])
    ]
    assert results[0] != results[1]
    for trial in trials:
        assert not (trial / "codex/auth.json").exists()
        assert not (trial / "codex/skills").exists()
        assert not list((trial / "tools").iterdir())
        assert (trial / "events.jsonl").read_text()
    log = (host / "codex.log").read_text()
    assert log.count("daemon start") == log.count("daemon stop") == 3

    public = export(directory, host / "public.json")
    assert [row["status"] for row in public["trials"]] == [
        "correct",
        "unresolved",
        "correct",
    ]
    assert public["configuration"]["prompts"] == {"native": comparison_prompt("native")}
    assert "observer_failed" in public["trials"][1]["failure_reasons"]
    overlap = public["analysis"]["overlap"]
    assert overlap["attempt"]["all_overlapped"] is True
    # The lost trial has no confirmed ending, and its controller was stopped
    # before it saved any time. Both stay unknown instead of being guessed.
    for kind in ("conversation", "workload"):
        assert overlap[kind]["measured"] == overlap[kind]["peak_concurrent"] == 2
        assert overlap[kind]["all_overlapped"] is None
    lost = public["trials"][1]["windows"]["conversation"]
    assert lost["start_seconds"] > 0
    assert lost["end_seconds"] is None


class Batch:
    """A private batch whose attempts are written instead of launched."""

    def __init__(self, directory):
        directory.mkdir(mode=0o700)
        self.directory = directory
        self.output = directory.parent / "public.json"
        self.launched = []
        self.retired = []
        self.change = lambda trial, index: None

    def launch(self, trial, seconds, strategy, *, literal, frozen):
        assert literal
        index = int(trial.name[:2])
        self.launched.append(trial.name)
        kept = (trial / "launched.json").read_text()
        (trial / "launched.json").unlink()
        trial.rmdir()
        write_correct_trial(trial, index, {"seconds": seconds, "strategy": strategy})
        (trial / "launched.json").write_text(kept)
        (trial / "finished.json").unlink()
        self.change(trial, index)

    def run(self, trials=3, seconds=3600, observe=lambda frozen=None: CONFIGURATION):
        run(self.directory, trials, seconds, self.launch, observe)

    def export(self, with_sequential=False):
        self.output.unlink(missing_ok=True)
        return export(self.directory, self.output, with_sequential)


@pytest.fixture
def batch(tmp_path):
    return Batch(tmp_path / "run")


def saved(path):
    return json.loads(path.read_text())


def at(second):
    return round((START + second) * 1_000_000_000)


def set_attempt(batch, index, start, end):
    trial = batch.directory / f"{index:02d}-native"
    rewrite(trial / "launched.json", lambda kept: kept.update(launched_at_ns=at(start)))
    rewrite(trial / "finished.json", lambda kept: kept.update(finished_at_ns=at(end)))


def test_the_batch_sends_the_native_prompt_published_for_82(batch):
    batch.run()
    published = saved(PUBLISHED.parents[1] / COHORT_82)["configuration"]["prompts"]
    assert batch.export()["configuration"]["prompts"] == {"native": published["native"]}


def test_the_plan_is_frozen_before_the_first_launch(batch):
    plans = []
    batch.change = lambda trial, index: plans.append(
        saved(batch.directory / "plan.json")
    )
    batch.run(4, 900)
    assert plans == [saved(batch.directory / "plan.json")] * 4
    assert plans[0]["assignments"] == [
        {"trial": index, "seconds": 900, "strategy": "native"} for index in range(1, 5)
    ]
    assert plans[0]["configuration"] == {
        **CONFIGURATION,
        "prompts": {"native": comparison_prompt("native")},
    }


@pytest.mark.parametrize(
    "trials, seconds",
    [(1, 60), (0, 60), (-3, 60), (True, 60), (2.0, 60)]
    + [(3, 0), (3, -1), (3, 0.5), (3, float("inf")), (3, None)],
)
def test_invalid_inputs_leave_no_trace(batch, trials, seconds):
    with pytest.raises(ValueError):
        batch.run(trials, seconds)
    assert not list(batch.directory.iterdir())


def test_unfit_environment_or_directory_leaves_no_trace(batch):
    with pytest.raises(RuntimeError, match="revision"):
        batch.run(observe=lambda frozen=None: {**CONFIGURATION, "revision": None})
    batch.directory.chmod(0o755)
    with pytest.raises(ValueError, match="private"):
        batch.run()
    assert not list(batch.directory.iterdir())


def test_a_batch_is_never_repeated_or_replaced(batch):
    batch.run()
    plan = (batch.directory / "plan.json").read_text()
    for trials in (3, 5):
        with pytest.raises(ValueError, match="never repeated"):
            batch.run(trials)
    assert (batch.directory / "plan.json").read_text() == plan
    assert len(batch.launched) == 3


def test_an_export_is_never_overwritten(batch):
    batch.run()
    batch.output.write_text("reviewed")
    with pytest.raises(ValueError, match="never overwritten"):
        export(batch.directory, batch.output)
    assert batch.output.read_text() == "reviewed"


def test_a_batch_has_no_blocks_seed_or_pairs(batch):
    batch.run()
    public = batch.export()
    assert public["design"] == "parallel-native"
    assert (
        public["analysis"]["summary"]["correct"]
        == public["analysis"]["summary"]["scheduled"]
        == 3
    )
    assert public["analysis"]["summary"]["medians"]["total_tokens"] == {
        "median": 1002,
        "n": 3,
    }
    assert public["analysis"]["summary"]["tokens_per_correct"] == 1002
    assert "seed" not in public
    text = json.dumps(public)
    assert not [word for word in ("block", "pair", "matched") if f'"{word}' in text]


def test_drift_fails_its_own_trial_and_keeps_the_difference(batch):
    def drift(trial, index):
        if index == 2:
            for path in ("trial.json", "events.jsonl", "check.json"):
                (trial / path).unlink()
            raise EnvironmentDrift(
                {"daemon_version": "0.180.0"}, {"daemon_version": "0.181.0"}
            )

    batch.change = drift
    batch.run()
    rows = batch.export()["trials"]
    assert [row["status"] for row in rows] == ["correct", "failed", "correct"]
    assert rows[1]["failure_reasons"] == ["launch_failed"]
    assert rows[1]["usage"].get("total_tokens") is None
    assert rows[1]["environment_drift"] == {
        "expected": {"daemon_version": "0.180.0"},
        "observed": {"daemon_version": "0.181.0"},
    }
    assert rows[0]["environment_drift"] is None


def test_settings_changed_after_the_freeze_launch_nothing(batch):
    batch.run(
        observe=lambda frozen=None: (
            {**CONFIGURATION, "revision": "f" * 40} if frozen else CONFIGURATION
        )
    )
    assert not batch.launched
    assert batch.export()["analysis"]["summary"]["failed"] == 3


def test_a_killed_runner_leaves_open_trials_visible_until_they_are_closed(batch):
    def kill(trial, index):
        if index == 1:
            (trial / "observation.json").unlink()
            raise KeyboardInterrupt

    batch.change = kill
    with pytest.raises(KeyboardInterrupt):
        batch.run()
    assert len(batch.launched) == 3  # Its peers still ran to their end.
    public = batch.export()
    assert [row["status"] for row in public["trials"]] == [
        "unresolved",
        "correct",
        "correct",
    ]
    assert "incomplete_record" in public["trials"][0]["failure_reasons"]
    assert public["analysis"]["summary"]["tokens_per_correct"] is None
    assert public["analysis"]["overlap"]["attempt"]["all_overlapped"] is None

    first = batch.directory / "01-native"
    with (
        exclusive(first / "observer.lock", "busy"),
        pytest.raises(RuntimeError, match="still being observed"),
    ):
        close(batch.directory, SECRET, batch.retired.append)
    assert not batch.retired
    assert close(batch.directory, SECRET, batch.retired.append) == ["01-native"]
    assert close(batch.directory, SECRET, batch.retired.append) == []
    assert [trial.name for trial in batch.retired] == ["01-native"]
    row = batch.export()["trials"][0]
    assert row["status"] == "unresolved"
    assert "interrupted_attempt" in row["failure_reasons"]
    assert row["windows"]["attempt"]["end_seconds"] is None
    assert SECRET not in batch.output.read_text()


def test_a_running_batch_cannot_be_closed(batch):
    refused = []

    def try_to_close(trial, index):
        with pytest.raises(RuntimeError, match="still running"):
            close(batch.directory, "Too early", batch.retired.append)
        refused.append(index)

    batch.change = try_to_close
    batch.run()
    assert sorted(refused) == [1, 2, 3]
    assert not batch.retired


def test_overlap_is_measured_from_the_first_launch(batch):
    batch.run()
    for index, (start, end) in enumerate([(10, 100), (12, 90), (15, 120)], 1):
        set_attempt(batch, index, start, end)
    public = batch.export()
    assert public["analysis"]["overlap"]["attempt"] == {
        "measured": 3,
        "peak_concurrent": 3,
        "shared_seconds": 75.0,
        "all_overlapped": True,
    }
    assert public["trials"][2]["windows"]["attempt"] == {
        "start_seconds": 5.0,
        "end_seconds": 110.0,
    }
    # The third starts when the second has ended.
    set_attempt(batch, 3, 90, 120)
    assert batch.export()["analysis"]["overlap"]["attempt"] == {
        "measured": 3,
        "peak_concurrent": 2,
        "shared_seconds": 0.0,
        "all_overlapped": False,
    }


def test_only_allowlisted_fields_leave_the_private_directory(batch):
    def drift(trial, index):
        if index == 3:
            raise EnvironmentDrift(
                {"daemon_version": "0.180.0", SECRET: PATH}, {"daemon_version": PATH}
            )

    batch.change = drift
    batch.run()

    def taint(value):
        value.update(note=SECRET, path=PATH)

    def taint_plan(plan):
        taint(plan)
        taint(plan["configuration"])
        plan["configuration"]["model"] = PATH
        for row in plan["assignments"]:
            taint(row)

    rewrite(batch.directory / "plan.json", taint_plan)
    for path in batch.directory.glob("*-native/*.json"):
        rewrite(path, taint)
    rewrite(
        batch.directory / "01-native/launched.json",
        lambda kept: kept.update(launched_at_ns=SECRET),
    )
    public = batch.export()
    text = batch.output.read_text()
    assert json.loads(text) == public
    answers = [f"{index:032x}" for index in (1, 2, 3)]
    for value in (*PRIVATE, *answers, "original-conversation", "task.py s"):
        assert value not in json.dumps(
            [public["trials"], public["analysis"]["overlap"]]
        )
        assert value == "task.py s" or value not in text
    assert public["configuration"]["model"] is None
    assert public["trials"][0]["windows"]["attempt"]["start_seconds"] is None
    assert public["trials"][2]["environment_drift"] == {
        "expected": {"daemon_version": "0.180.0"},
        "observed": {"daemon_version": None},
    }


@pytest.mark.parametrize(
    "change",
    [
        lambda plan: plan.pop("design"),
        lambda plan: plan["assignments"][0].update(strategy="walkaway"),
        lambda plan: plan["assignments"][1].update(seconds=120),
        lambda plan: plan.update(assignments=[]),
    ],
)
def test_only_a_parallel_batch_can_be_exported(batch, change):
    batch.run()
    rewrite(batch.directory / "plan.json", change)
    with pytest.raises(ValueError):
        batch.export()


def test_the_command_reports_every_attempt_that_did_not_succeed(batch, capsys):
    def fail(trial, index):
        if index == 2:
            (trial / "observation.json").unlink()
            raise RuntimeError("The observer lost its connection")

    batch.change = fail
    batch.run()
    main(["export", str(batch.directory), str(batch.output)])
    printed = capsys.readouterr().out
    assert "2 correct, 0 failed, 1 unresolved and 0 not attempted of 3" in printed
    assert "02: observer_failed" in printed


def test_a_conversation_that_stops_early_does_not_count_as_overlapping(batch):
    def stop_early(trial, index):
        # The observer keeps watching until the workload ends, an hour later.
        events = read_events(trial)
        ending = events[-1]
        assert ending["message"]["method"] == "turn/completed"
        ending["at_ns"] = at(5)
        write_events(trial, [*events, message(START + 3600, "account/updated")])

    batch.change = lambda trial, index: index == 2 and stop_early(trial, index)
    batch.run()
    public = batch.export()
    assert not list(batch.directory.glob("*/failure.txt"))
    assert public["analysis"]["overlap"]["conversation"]["shared_seconds"] == 14.0


def test_a_damaged_stream_has_no_known_ending(batch):
    def damage(trial, index):
        if index == 2:
            lines = (trial / "events.jsonl").read_text().splitlines(keepends=True)
            (trial / "events.jsonl").write_text("".join(lines[:-1]))

    batch.change = damage
    batch.run()
    public = batch.export()
    assert public["trials"][1]["windows"]["conversation"]["end_seconds"] is None
    assert public["analysis"]["overlap"]["conversation"]["measured"] == 2
    assert public["analysis"]["overlap"]["conversation"]["all_overlapped"] is None


def test_the_reason_for_a_failure_is_saved_before_the_trial_is_closed(
    batch, monkeypatch
):
    kept = []

    def write(path, value):
        if path.name == "finished.json":
            kept.append((path.parent / "failure.txt").read_text())
        write_json(path, value)

    def fail(trial, index):
        raise RuntimeError("The observer lost its connection")

    monkeypatch.setattr("benchmarks.waiting.native_trials.write_json", write)
    batch.change = fail
    batch.run()
    assert kept == ["RuntimeError: The observer lost its connection\n"] * 3


def test_a_secondary_summary_adds_the_sequential_native_trials(batch):
    batch.run()
    public = batch.export(with_sequential=True)
    combined = public["analysis"]["with_sequential"]
    # Trials 11, 13 and 18 of #82 were unresolved, correct and stopped early.
    assert combined["scheduled"] == 6
    assert (combined["correct"], combined["failed"], combined["unresolved"]) == (
        4,
        1,
        1,
    )
    assert [row["trial"] for row in combined["unsuccessful"]] == ["11", "18"]
    # The usage of trial 11 is incomplete, so the attempts have no known total.
    assert combined["tokens_per_correct"] is None
    assert combined["successful_medians"]["total_tokens"] == {"median": 1002.5, "n": 4}
    # The trials of the batch are still summarized alone.
    assert public["analysis"]["summary"]["scheduled"] == len(public["trials"]) == 3
    assert "with_sequential" not in batch.export()["analysis"]


def test_sequential_trials_of_another_duration_are_refused(batch):
    batch.run(seconds=900)
    with pytest.raises(ValueError, match="No sequential Native trials"):
        batch.export(with_sequential=True)
    assert not batch.output.exists()


def test_a_batch_can_require_the_settings_published_for_82(batch):
    published = saved(PUBLISHED.parents[1] / COHORT_82)["configuration"]
    # A newer harness is expected. Any other difference is not.
    current = {**published, "revision": "f" * 40}
    updated = {**current, "codex_version": "codex-cli 0.181.0"}

    def attempt(settings):
        run(
            batch.directory,
            3,
            3600,
            batch.launch,
            lambda frozen=None: settings,
            match_sequential=True,
        )

    with pytest.raises(EnvironmentDrift, match="codex_version expected"):
        attempt(updated)
    assert not list(batch.directory.iterdir())

    attempt(current)
    assert len(batch.launched) == 3
    assert saved(batch.directory / "plan.json")["configuration"]["revision"] == "f" * 40
