"""One pair through the stage, isolated observers and public export, offline."""

import json
import tempfile
import threading
import time
import tomllib
from contextlib import contextmanager

import pytest
from test_waiting_observer import Daemon
from test_waiting_stage import host  # noqa: F401
from waiting_cohort import (
    JOB,
    WAKE_MESSAGE,
    delegated,
    read_events,
    rewrite,
    write,
    write_events,
)
from websockets.sync.server import unix_serve

from benchmarks.waiting import astra, environment


class PersistentDaemon(Daemon):
    model = "gpt-6.3-astra"
    effort = "persistent"
    # What the Wake-up turn runs on, if not the same.
    resumed_effort = ...
    rerouted = False

    def reply(self, method):
        if method == "model/list":
            return {
                "data": [
                    {
                        "model": self.model,
                        "supportedReasoningEfforts": [{"reasoningEffort": self.effort}],
                    }
                ]
            }
        result = super().reply(method)
        if method == "thread/start":
            result.update(model=self.model, reasoningEffort=self.effort)
        return result

    def notify(self, method, **params):
        if params.get("item", {}).get("type") == "userMessage":
            params["startedAtMs"] = time.time_ns() // 1_000_000
        params.setdefault("turnId", getattr(self, "current", "first"))
        super().notify(method, **params)

    def step(self, turn, *actions, effort=...):
        self.current = turn
        self.items += 1
        path = self.trial / "codex/sessions/rollout-test.jsonl"
        path.parent.mkdir(exist_ok=True)
        with path.open("a") as stream:
            if not self.turns:
                print(
                    json.dumps(
                        {"type": "session_meta", "payload": {"id": self.thread}}
                    ),
                    file=stream,
                )
            print(
                json.dumps(
                    {
                        "type": "turn_context",
                        "payload": {
                            "turn_id": turn,
                            "model": self.model,
                            "effort": self.effort if effort is ... else effort,
                        },
                    }
                ),
                file=stream,
            )
        self.notify("turn/started", turn={"id": turn})
        for action in actions:
            action()
        counters = {
            "inputTokens": 100,
            "cachedInputTokens": 30,
            "cacheWriteInputTokens": 0,
            "outputTokens": 10,
            "totalTokens": 110,
        }
        total = {k: v * (len(self.turns) + 1) for k, v in counters.items()}
        self.notify(
            "thread/tokenUsage/updated",
            turnId=turn,
            tokenUsage={"total": total, "last": counters},
        )
        ended = {"id": turn, "status": "completed"}
        self.turns.append(ended)
        self.notify("turn/completed", turn=ended)


def agent(daemon):
    daemon.says("Start the computation.")
    if daemon.trial.name.endswith("-native"):

        def wait():
            daemon.notify("item/commandExecution/terminalInteraction", stdin="")
            daemon.notify(
                "item/completed",
                item={"type": "sleep", "durationMs": 100, "id": "rest"},
            )

        daemon.step("first", daemon.launch_workload, wait, daemon.follow_up)
        return

    def delegate():
        item = daemon.begin("walkaway run --label Wait -- python3 task.py start")
        daemon.launch_workload()
        daemon.end(item, JOB)

    daemon.step("first", delegate)
    daemon.await_result()
    write(daemon.trial / f"walkaway-state/{JOB}.json", delegated(thread=daemon.thread))

    def wake():
        daemon.says(WAKE_MESSAGE, "woken")
        if daemon.rerouted:
            daemon.notify("model/rerouted", fromModel=daemon.model, toModel="other")

    daemon.step(
        "woken",
        wake,
        daemon.follow_up,
        effort=daemon.resumed_effort,
    )


def serve_pair(root, monkeypatch, script=agent):
    binaries = root / "bin"
    command = binaries / "walkaway"
    command.write_text(
        "#!/bin/sh\ncase $1 in\n--version) echo walkaway 0.4.2 ;;\nstatus) echo '[]' ;;\nesac\n"
    )
    command.chmod(0o700)
    python = binaries / "python"
    python.write_text(f'#!/bin/sh\nexec "{environment.sys.executable}" "$@"\n')
    python.chmod(0o700)
    codex = binaries / "codex"
    base = root / "base"
    base.mkdir()
    (base / "codex").symlink_to(codex)
    monkeypatch.setattr(environment, "BASE_PATH", f"{base}:/usr/bin:/bin")
    monkeypatch.setattr(environment.sys, "executable", str(binaries / "python"))
    prepared = environment.prepared

    @contextmanager
    def serving(trial, strategy, frozen=None):
        with (
            prepared(trial, strategy, frozen) as env,
            tempfile.TemporaryDirectory(dir="/tmp") as sockets,
        ):
            config = tomllib.loads((trial / "codex/config.toml").read_text())
            assert config["model"] == PersistentDaemon.model
            assert config["model_reasoning_effort"] == PersistentDaemon.effort
            assert (
                not {
                    "CODEX_THREAD_ID",
                    "CODEX_INTERNAL_ORIGINATOR_OVERRIDE",
                    "WALKAWAY_LAUNCH_STDOUT",
                    "WALKAWAY_JOB_ID",
                }
                & env.keys()
            )
            assert (trial / "codex/skills/walkaway/SKILL.md").exists() == (
                strategy == "walkaway"
            )
            path = config["shell_environment_policy"]["set"]["PATH"]
            socket = f"{sockets}/server"
            (trial / "socket").write_text(socket)
            daemon = PersistentDaemon(
                trial, None, path, script, lambda *_: True, thread=trial.name
            )
            with unix_serve(daemon.serve, socket) as server:
                worker = threading.Thread(target=server.serve_forever)
                worker.start()
                try:
                    yield env
                finally:
                    server.shutdown()
                    worker.join()

    monkeypatch.setattr(environment, "prepared", serving)
    directory = root / "run"
    directory.mkdir(mode=0o700)
    return directory


@pytest.fixture
def machine(request):
    return request.getfixturevalue("host")


@pytest.mark.parametrize(
    "method", ["account/read", "model/list", "config/read", "thread/start"]
)
def test_unsupported_settings_preserve_preflight_and_stop(machine, monkeypatch, method):
    directory = serve_pair(machine, monkeypatch)
    reply = PersistentDaemon.reply

    def unsupported(self, call):
        result = reply(self, call)
        if call == method:
            if method == "account/read":
                result["account"]["type"] = "apiKey"
            elif method == "model/list":
                result["data"][0]["supportedReasoningEfforts"] = []
            elif method == "config/read":
                result["config"]["developer_instructions"] = "Use Walkaway"
            else:
                result["reasoningEffort"] = "low"
        return result

    monkeypatch.setattr(PersistentDaemon, "reply", unsupported)
    with pytest.raises(ValueError, match="preflight"):
        astra.run(directory, 1, 1)
    trial = directory / "01-native"
    assert (trial / "events.jsonl").exists()
    assert not (trial / "trial.json").exists()
    assert not (directory / "02-walkaway").exists()
    assert not (trial / "codex/auth.json").exists()


def test_pair(machine, monkeypatch):
    monkeypatch.setenv("WALKAWAY_JOB_ID", "coordinator")
    monkeypatch.setenv("CODEX_THREAD_ID", "coordinator")
    monkeypatch.setenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")
    monkeypatch.setenv("WALKAWAY_LAUNCH_STDOUT", "coordinator")
    directory = serve_pair(machine, monkeypatch)
    astra.run(directory, 7, 1)
    report = astra.export(directory, machine / "public.json")
    native, walkaway = sorted(report["trials"], key=lambda row: row["strategy"])
    assert native["status"] == walkaway["status"] == "correct"
    assert native["usage"]["model_requests"] == 1
    assert walkaway["usage"]["model_requests"] == 2
    assert walkaway["handoffs"]["accepted"] == 1
    assert walkaway["delegation"]["compliant"]
    assert walkaway["delegated_jobs"][0]["wake_up_delivered"]
    assert len(walkaway["turns"]) == 2
    assert walkaway["response_seconds"] > 0
    assert walkaway["verified"] and native["verified"]
    assert report["configuration"]["subscription"]
    assert report["configuration"]["model"] == "gpt-6.3-astra"
    assert report["configuration"]["prompts"] == {
        strategy: astra.comparison_prompt(strategy)
        for strategy in ("native", "walkaway")
    }
    assert "walkaway" not in report["configuration"]["prompts"]["native"].lower()
    assert "coordinator" not in (machine / "public.json").read_text()
    assert walkaway["usage"]["total_tokens"] == 220
    assert walkaway["usage"]["input_tokens"] == 200
    assert walkaway["usage"]["cached_input_tokens"] == 60
    assert walkaway["usage"]["uncached_input_tokens"] == 140
    assert walkaway["usage"]["output_tokens"] == 20
    assert report["configuration"]["codex_version"] == "codex-cli 0.179.0"
    assert walkaway["turns"] == [{"model": "gpt-6.3-astra", "effort": "persistent"}] * 2
    assert walkaway["wake_up_observed"] is True
    assert native["wake_up_observed"] is False
    assert walkaway["handoffs"]["recovered"] is False
    assert native["observed_waits"]["terminal_polls"] == 1
    assert native["observed_waits"]["sleeps"] == 1
    assert "native-sleep" not in json.dumps(report)
    assert JOB not in json.dumps(report["trials"])
    assert "rollout-test" not in (machine / "public.json").read_text()
    rewrite(
        directory / "02-native/trial.json",
        lambda trial: trial.update(model="private-secret"),
    )
    changed = astra.export(directory, machine / "changed.json")["trials"][1]
    assert changed["status"] == "unresolved"
    assert "private-secret" not in (machine / "changed.json").read_text()
    assert report["configuration"]["effort"] == "persistent"
    assert WAKE_MESSAGE not in (machine / "public.json").read_text()


def test_usage_can_be_incomplete_despite_a_correct_follow_up(machine, monkeypatch):
    def recover(daemon):
        if daemon.trial.name.endswith("-walkaway"):
            return agent(daemon)

        def rejected():
            item = daemon.begin("walkaway run --label Wait -- python3 task.py start")
            daemon.notify(
                "item/completed",
                item={**item, "exitCode": 127, "aggregatedOutput": "command not found"},
            )

        daemon.says("Start the computation.")
        daemon.step("first", rejected, daemon.launch_workload, daemon.follow_up)

    directory = serve_pair(machine, monkeypatch, recover)
    astra.run(directory, 7, 1)
    resumed = directory / "01-walkaway"
    events = read_events(resumed)
    events = [
        e
        for e in events
        if e["message"].get("method") != "thread/tokenUsage/updated"
        or e["message"]["params"]["turnId"] != "woken"
    ]
    write_events(resumed, events)
    partial, recovered = astra.export(directory, machine / "partial.json")["trials"]
    assert recovered["handoffs"]["recovered"]
    assert recovered["handoffs"]["accepted"] == 0
    assert partial["usage"]["usage_missing"]
    assert partial["usage"]["model_requests"] is None
    assert partial["usage"]["input_tokens"] == 100
    assert partial["status"] == "correct"


def test_late_and_unsuccessful_attempts(machine, monkeypatch):
    directory = serve_pair(machine, monkeypatch)
    astra.run(directory, 7, 1)
    # Long, independently timed submissions must not be cut off.
    trial = directory / "02-native"
    saved = read_events(trial)
    for event in saved:
        params = event["message"].get("params", {})
        item = params.get("item", {})
        if "task.py submit" in item.get("command", ""):
            event["at_ns"] += 5000_000_000_000
            for key in ("startedAtMs", "completedAtMs"):
                if key in item:
                    item[key] += 5000_000
    write_events(trial, saved)
    check = trial / "check.json"
    rewrite(
        check,
        lambda c: c["attempts"][0].update(
            written_at_ns=c["attempts"][0]["written_at_ns"] + 5000_000_000_000
        ),
    )
    late = astra.export(directory, machine / "late.json")["trials"][1]
    assert late["status"] == "correct" and late["response_seconds"] > 5000
    original = json.loads(check.read_text())
    for changes, reason in [
        (
            {"repeated": True, "attempts": original["attempts"] * 2},
            "duplicate_submission",
        ),
        ({"incorrect": True}, "incorrect_submission"),
        ({"premature": True}, "premature_submission"),
        ({"missing": True, "attempts": []}, "missing_submission"),
    ]:
        write(check, {**original, **changes, "passed": False})
        failed = astra.export(directory, machine / "failed.json")["trials"][1]
        assert failed["status"] == "failed"
        assert reason in failed["failure_reasons"]
        assert failed["response_seconds"] is None
    write(check, original)
    changes = read_events(trial)
    changes.insert(
        3,
        {
            "at_ns": changes[2]["at_ns"],
            "message": {
                "method": "item/completed",
                "params": {
                    "threadId": "02-native",
                    "turnId": "first",
                    "item": {
                        "type": "userMessage",
                        "id": "private-id",
                        "content": [{"text": "private helper"}],
                    },
                },
            },
        },
    )
    write_events(trial, changes)
    helped = astra.export(directory, machine / "assisted.json")["trials"][1]
    assert helped["status"] == "failed" and helped["outcome"]["human_intervention"]
    assert "private helper" not in (machine / "assisted.json").read_text()
    write_events(trial, saved)
    transcript = trial / "codex/sessions/rollout-test.jsonl"
    transcript.write_text("{truncated")
    broken = astra.export(directory, machine / "broken.json")["trials"][1]
    assert not broken["verified"]
    assert broken["status"] == "unresolved"


@pytest.mark.parametrize("effort", ["high", None])
def test_unverified_wake_up_stops_before_native(machine, monkeypatch, effort):
    directory = serve_pair(machine, monkeypatch)
    monkeypatch.setattr(PersistentDaemon, "resumed_effort", effort)
    with pytest.raises(ValueError, match="unverifiable"):
        astra.run(directory, 7, 1)
    assert (directory / "01-walkaway/events.jsonl").exists()
    assert not (directory / "02-native").exists()
    report = astra.export(directory, machine / "public.json")
    assert report["trials"][0]["verified"] is False
    assert report["trials"][0]["status"] == "unresolved"
    assert report["trials"][0]["turns"][1]["effort"] == effort
    events = read_events(directory / "01-walkaway")
    assert all("task.py submit " not in str(e) for e in events)


LOW_EFFORT = ["gpt-6.2-sol", "gpt-6-luna"]


def serve_as(monkeypatch, model):
    monkeypatch.setattr(PersistentDaemon, "model", model)
    monkeypatch.setattr(PersistentDaemon, "effort", "low")


@pytest.mark.parametrize("model", LOW_EFFORT)
def test_low_effort_pair_pins_and_verifies_every_turn(machine, monkeypatch, model):
    directory = serve_pair(machine, monkeypatch)
    serve_as(monkeypatch, model)
    astra.run(directory, 7, 1, model=model)
    report = astra.export(directory, machine / "public.json")
    native, walkaway = sorted(report["trials"], key=lambda row: row["strategy"])
    assert native["status"] == walkaway["status"] == "correct"
    assert native["verified"] and walkaway["verified"]
    assert walkaway["turns"] == [{"model": model, "effort": "low"}] * 2
    assert report["configuration"]["model"] == model
    assert report["configuration"]["effort"] == "low"
    assert report["configuration"]["prompts"] == {
        strategy: astra.comparison_prompt(strategy)
        for strategy in ("native", "walkaway")
    }


@pytest.mark.parametrize(
    "change", [{"resumed_effort": "medium"}, {"rerouted": True}], ids=str
)
@pytest.mark.parametrize("model", LOW_EFFORT)
def test_drifted_wake_up_stops_the_low_effort_pair(machine, monkeypatch, model, change):
    directory = serve_pair(machine, monkeypatch)
    serve_as(monkeypatch, model)
    for name, value in change.items():
        monkeypatch.setattr(PersistentDaemon, name, value)
    with pytest.raises(ValueError, match="01-walkaway"):
        astra.run(directory, 7, 1, model=model)
    assert not (directory / "02-native").exists()
    report = astra.export(directory, machine / "public.json")
    assert report["trials"][0]["verified"] is False
    assert report["trials"][0]["status"] == "unresolved"
