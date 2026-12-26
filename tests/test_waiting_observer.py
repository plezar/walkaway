"""Observe scripted Conversations through the real harness, without inference."""

import json
import os
import subprocess
import sys
import threading
import time

import pytest
from waiting_cohort import JOB, WAKE, WAKE_MESSAGE, delegated, write
from websockets.sync.server import unix_serve

from benchmarks.waiting import native_trial
from benchmarks.waiting.evidence import read_events, summarize_trial

THREAD = "scripted-conversation"
QUOTA = "account/rateLimits/read"


class Daemon:
    """An app server whose agent follows a script instead of a model."""

    def __init__(self, trial, jobs, shell_path, agent, quota):
        self.trial = trial
        self.jobs = jobs
        self.shell_path = shell_path
        self.workspace = trial / "workspace"
        self.agent = agent
        self.quota = quota
        self.calls = []
        self.items = 0

    def serve(self, socket):
        self.socket = socket
        for raw in socket:
            request = json.loads(raw)
            if "id" not in request:
                continue
            method = request["method"]
            self.calls.append(method)
            if method == QUOTA and not self.quota(self, self.calls.count(QUOTA)):
                continue  # Never answered, so the harness times out.
            socket.send(json.dumps({"id": request["id"], "result": self.reply(method)}))
            if method == "turn/start":
                self.agent(self)

    def reply(self, method):
        return {
            "account/read": {"account": {"type": "chatgpt"}},
            QUOTA: {"rateLimits": {"primary": {"usedPercent": 1}}},
            "config/read": {
                "config": {
                    "shell_environment_policy": {"set": {"PATH": self.shell_path}},
                    "allow_login_shell": False,
                    "forced_login_method": "chatgpt",
                    "features": {
                        "hooks": False,
                        "sleep_tool": True,
                        "unified_exec": True,
                    },
                }
            },
            "thread/start": {
                "approvalPolicy": "never",
                "sandbox": {"type": "dangerFullAccess"},
                "instructionSources": [],
                "modelProvider": "openai",
                "model": native_trial.MODEL,
                "reasoningEffort": "low",
                "thread": {"id": THREAD},
            },
            "thread/read": {"thread": {"status": {"type": "idle"}}},
        }.get(method, {})

    def notify(self, method, **params):
        self.socket.send(
            json.dumps({"method": method, "params": {"threadId": THREAD, **params}})
        )

    def turn(self, *steps):
        self.notify("turn/started", turn={"status": "inProgress"})
        for step in steps:
            step()
        self.notify("turn/completed", turn={"status": "completed"})

    def says(self, text, turn="first"):
        self.items += 1
        item = {
            "type": "userMessage",
            "id": f"message-{self.items}",
            "content": [{"text": text}],
        }
        self.notify("item/completed", item=item, turnId=turn)

    def begin(self, command):
        self.items += 1
        item = {
            "type": "commandExecution",
            "id": f"command-{self.items}",
            "command": command,
            "startedAtMs": time.time_ns() // 1_000_000,
        }
        self.notify("item/started", item=item)
        return item

    def end(self, item, output=""):
        completed = {
            "completedAtMs": time.time_ns() // 1_000_000,
            "exitCode": 0,
            "aggregatedOutput": output,
        }
        self.notify("item/completed", item={**item, **completed})

    def launch_workload(self):
        (self.workspace / "started").touch()

    def await_result(self):
        deadline = time.monotonic() + 10
        while not (self.workspace / "result.json").exists():
            assert time.monotonic() < deadline, "The controller published nothing"
            time.sleep(0.01)
        # The controller records publication just after the result appears.
        while not (self.trial / "evidence.json").read_text():
            time.sleep(0.01)

    def follow_up(self):
        """Read the result and submit it in a separate command."""
        self.await_result()
        output = (self.workspace / "result.json").read_text()
        self.end(self.begin("cat result.json"), output)
        time.sleep(0.02)
        submit = f"python3 task.py submit {json.loads(output)}"
        item = self.begin(submit)
        subprocess.run(
            [sys.executable, *submit.split()[1:]], cwd=self.workspace, check=True
        )
        self.end(item)


@pytest.fixture
def observe(tmp_path, monkeypatch):
    """Run one literal trial against a scripted agent and quota endpoint."""
    monkeypatch.chdir(tmp_path)  # Keep the socket path short.
    monkeypatch.setattr(native_trial, "RPC_TIMEOUT", 0.5)
    monkeypatch.setattr(native_trial, "OBSERVER_SECONDS", 0.05)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    version = {
        "status": "running",
        "socketPath": "daemon.sock",
        "cliVersion": "0.180.0",
        "appServerVersion": "0.180.0",
    }
    jobs = tmp_path / "jobs"
    write(jobs, [])
    for name, script in (
        ("codex", f"printf '%s' '{json.dumps(version)}'"),
        (
            "walkaway",
            f'[ "$1" = status ] && cat {jobs} || echo "walkaway 0.4.2"',
        ),
    ):
        path = binaries / name
        path.write_text(f"#!/bin/sh\n{script}\n")
        path.chmod(0o700)
    monkeypatch.setenv("PATH", f"{binaries}:{os.environ['PATH']}")
    monkeypatch.setenv("WAITING_BENCHMARK_ISOLATED", "1")
    for key in ("OPENAI_API_KEY", "CODEX_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    trial = tmp_path / "trial"
    trial.mkdir(mode=0o700)

    def run(agent, *, quota=lambda daemon, count: True, strategy="native"):
        shell_path = str(binaries) if strategy == "walkaway" else "/usr/bin:/bin"
        daemon = Daemon(trial, jobs, shell_path, agent, quota)
        with unix_serve(daemon.serve, "daemon.sock") as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                native_trial.run(trial, 0.1, strategy, literal=True)
            finally:
                server.shutdown()
                thread.join()
        return daemon, summarize_trial(trial, literal=True)

    return run


def wait_natively(daemon):
    daemon.says("Start the computation.")
    daemon.turn(daemon.launch_workload, daemon.follow_up)


@pytest.mark.parametrize("answered", [set(), {1}, {2}, {1, 2}])
def test_quota_timeouts_neither_block_nor_erase_a_trial(observe, answered):
    daemon, summary = observe(
        wait_natively, quota=lambda daemon, count: count in answered
    )
    assert daemon.calls.count(QUOTA) == 2
    assert summary["observation_complete"]
    assert summary["outcome"]["correct_continuation"]
    assert (daemon.trial / "quota-before.json").exists() == (1 in answered)
    assert (daemon.trial / "quota-after.json").exists() == (2 in answered)


@pytest.mark.parametrize("answered", [True, False])
def test_turn_arriving_during_the_last_quota_reading_is_observed(observe, answered):
    """The first turn ends without an answer, then the Conversation resumes."""

    def stop_early(daemon):
        daemon.says("Start the computation.")
        daemon.turn(daemon.launch_workload, daemon.await_result)

    def quota(daemon, count):
        if count == 2:
            daemon.turn(daemon.follow_up)
            return answered
        return True

    daemon, summary = observe(stop_early, quota=quota)
    assert summary["turns_completed"] == 2
    assert summary["observation_complete"]
    assert summary["outcome"]["correct_continuation"]
    assert daemon.calls[-1] == "thread/read"


def test_pending_command_keeps_the_observation_open(observe):
    def background(daemon):
        daemon.says("Start the computation.")
        running = []

        def start():
            daemon.launch_workload()
            running.append(daemon.begin("python3 task.py start"))

        daemon.turn(start)
        daemon.await_result()
        time.sleep(0.4)  # Several idle checks pass with the command running.
        assert "thread/read" not in daemon.calls
        assert daemon.calls.count(QUOTA) == 1
        daemon.end(running[0], "Result available in result.json\n")
        daemon.turn(daemon.follow_up)

    _, summary = observe(background)
    assert summary["turns_completed"] == 2
    assert summary["outcome"]["correct_continuation"]


@pytest.mark.parametrize("outstanding", ["running", "uncertain", "pending"])
def test_outstanding_wake_up_keeps_the_observation_open(observe, outstanding):
    before = {
        "running": delegated(thread=THREAD, state="running", wake_up=None),
        "uncertain": delegated(
            thread=THREAD, wake_up={"id": WAKE, "state": "uncertain"}
        ),
        "pending": delegated(thread=THREAD, wake_up={"id": WAKE, "state": "pending"}),
    }[outstanding]
    after = delegated(thread=THREAD)

    def delegate(daemon):
        write(daemon.jobs, [before])
        daemon.says("Start the computation.")
        daemon.turn(daemon.launch_workload)
        daemon.await_result()
        time.sleep(0.4)
        assert "thread/read" not in daemon.calls
        write(daemon.trial / f"walkaway-state/{JOB}.json", after)
        write(daemon.jobs, [after])
        daemon.turn(lambda: daemon.says(WAKE_MESSAGE, "woken"), daemon.follow_up)

    _, summary = observe(delegate, strategy="walkaway")
    assert summary["turns_completed"] == 2
    assert summary["outcome"]["correct_continuation"]


def test_wake_up_text_in_a_native_trial_is_not_autonomous(observe):
    def prompted(daemon):
        daemon.says("Start the computation.")
        daemon.turn(daemon.launch_workload, daemon.await_result)
        daemon.turn(lambda: daemon.says(WAKE_MESSAGE, "woken"), daemon.follow_up)

    _, summary = observe(prompted)
    assert summary["outcome"]["unmatched_wake_up"]
    assert not summary["outcome"]["correct_continuation"]
    assert summary["outcome"]["unresolved_evidence"]


def test_lost_connection_names_the_wake_up_that_was_outstanding(observe, tmp_path):
    waiting = delegated(thread=THREAD, state="running", wake_up=None)

    def vanish(daemon):
        write(daemon.trial / f"walkaway-state/{JOB}.json", waiting)
        write(daemon.jobs, [waiting])
        daemon.says("Start the computation.")
        daemon.turn(daemon.launch_workload)
        daemon.await_result()
        daemon.socket.close()

    with pytest.raises(Exception, match="close|1000"):
        observe(vanish, strategy="walkaway")
    summary = summarize_trial(tmp_path / "trial", literal=True)
    assert summary["outcome"]["pending"]
    assert summary["outcome"]["unresolved_evidence"]


def test_lost_connection_keeps_the_partial_evidence(observe, tmp_path):
    def vanish(daemon):
        daemon.says("Start the computation.")
        daemon.begin("python3 task.py start")
        daemon.launch_workload()
        daemon.await_result()
        daemon.socket.close()

    with pytest.raises(Exception, match="close|1000"):
        observe(vanish)
    trial = tmp_path / "trial"
    events, complete = read_events(trial / "events.jsonl")
    assert complete and events
    summary = summarize_trial(trial, literal=True)
    assert not summary["observation_complete"]
    assert summary["outcome"]["unresolved_evidence"]
    assert summary["outcome"]["pending"]  # The command never ended.
    assert summary["timing"]["workload_seconds"] >= 0.1
