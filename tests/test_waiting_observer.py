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
from benchmarks.waiting.comparison import record
from benchmarks.waiting.evidence import read_events, summarize_trial

THREAD = "scripted-conversation"
QUOTA = "account/rateLimits/read"
READS = 10
# As Codex 0.180.0 worded it in #82, with invented account details.
LIMIT = {
    "message": "You've hit your usage limit. Upgrade to Secret Plan.",
    "codexErrorInfo": "usageLimitExceeded",
}
OVERLOAD = {"message": "Secret outage", "codexErrorInfo": "serverOverloaded"}
DISCONNECT = {
    "message": "Secret outage",
    "codexErrorInfo": {"responseStreamDisconnected": {"httpStatusCode": 502}},
}


class Daemon:
    """An app server whose agent follows a script instead of a model."""

    def __init__(self, trial, jobs, shell_path, agent, quota, thread=THREAD):
        self.trial = trial
        self.thread = thread
        self.jobs = jobs
        self.shell_path = shell_path
        self.workspace = trial / "workspace"
        self.agent = agent
        self.quota = quota
        self.calls = []
        self.items = 0
        self.status = "idle"
        self.turns = []

    def serve(self, socket):
        self.socket = socket
        for raw in socket:
            request = json.loads(raw)
            if "id" not in request:
                continue
            method = request["method"]
            self.calls.append(method)
            if self.calls.count("thread/read") > READS:
                return  # Hang up on an observer that would never finish.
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
                "thread": {"id": self.thread},
            },
            "thread/read": {
                "thread": {"status": {"type": self.status}, "turns": self.turns}
            },
        }.get(method, {})

    def notify(self, method, **params):
        self.socket.send(
            json.dumps(
                {"method": method, "params": {"threadId": self.thread, **params}}
            )
        )

    def turn(self, *steps, error=None):
        self.notify("turn/started", turn={"status": "inProgress"})
        for step in steps:
            step()
        turn = {"status": "failed" if error else "completed", "error": error}
        self.status = "systemError" if error else "idle"
        self.turns.append(turn)
        self.notify("turn/completed", turn=turn)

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
        read = self.begin("cat result.json")
        self.end(read, output)
        # The submission must follow the read in the observer's own log.
        deadline = time.monotonic() + 10
        while (self.trial / "events.jsonl").read_text().count(read["id"]) < 2:
            assert time.monotonic() < deadline, "The observer logged no read"
            time.sleep(0.01)
        time.sleep(0.002)  # Command stamps are whole milliseconds.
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


def exported(trial, strategy="native"):
    """The public record of a trial that the stage runner has closed."""
    write(trial / "finished.json", {"failed": False})
    return record(trial, 1, {"seconds": 120, "block": 1, "strategy": strategy})


@pytest.mark.parametrize(
    ("error", "limited", "status", "reasons"),
    [
        (LIMIT, True, "unresolved", ["usage_limit"]),
        (
            OVERLOAD,
            False,
            "failed",
            ["missing_submission", "early_stop", "conversation_error"],
        ),
        (
            DISCONNECT,
            False,
            "failed",
            ["missing_submission", "early_stop", "conversation_error"],
        ),
    ],
    ids=["usage-limit", "overload", "disconnect"],
)
def test_conversation_error_ends_the_observation(
    observe, error, limited, status, reasons
):
    def fail(daemon):
        daemon.says("Start the computation.")
        daemon.turn(daemon.launch_workload, error=error)

    daemon, summary = observe(fail)
    trial = daemon.trial
    observation = json.loads((trial / "observation.json").read_text())
    events, _ = read_events(trial / "events.jsonl")
    assert observation == {
        "system_error": True,
        "usage_limit": limited,
        "pending_work": False,
        "pending_wakeups": False,
        "events": len(events),
    }
    # The error did not cut the workload short.
    assert (trial / "workspace/result.json").exists()
    assert json.loads((trial / "check.json").read_text())["missing"]
    assert (trial / "quota-after.json").exists()
    assert summary["observation_complete"]
    row = exported(trial)
    assert row["status"] == status
    assert row["failure_reasons"] == reasons
    assert row["conversation_error"] == ("usage_limit" if limited else "other")
    assert "Secret" not in json.dumps(row)


def test_usage_limit_before_the_workload_starts_ends_the_observation(observe):
    def fail(daemon):
        daemon.says("Start the computation.")
        daemon.turn(error=LIMIT)

    daemon, _ = observe(fail)
    row = exported(daemon.trial)
    assert row["status"] == "unresolved"
    assert row["failure_reasons"] == ["usage_limit", "unpublished_result"]


def test_error_after_a_verified_submission_keeps_the_trial_correct(observe):
    def finish_then_fail(daemon):
        daemon.says("Start the computation.")
        daemon.turn(daemon.launch_workload, daemon.follow_up, error=LIMIT)

    daemon, _ = observe(finish_then_fail)
    row = exported(daemon.trial)
    assert row["status"] == "correct"
    assert row["failure_reasons"] == []
    assert row["conversation_error"] == "usage_limit"


def test_pending_command_keeps_a_failed_conversation_open(observe):
    def background(daemon):
        daemon.says("Start the computation.")
        running = []

        def start():
            daemon.launch_workload()
            running.append(daemon.begin("python3 task.py start"))

        daemon.turn(start, error=LIMIT)
        daemon.await_result()
        time.sleep(0.4)
        assert "thread/read" not in daemon.calls
        daemon.end(running[0])

    _, summary = observe(background)
    assert summary["observation_complete"]


@pytest.mark.parametrize(
    ("error", "submit", "status", "reasons"),
    [
        (None, True, "correct", []),
        (LIMIT, False, "unresolved", ["usage_limit"]),
        (LIMIT, True, "correct", []),
        (
            OVERLOAD,
            False,
            "failed",
            ["missing_submission", "early_stop", "conversation_error"],
        ),
    ],
    ids=[
        "recovered",
        "limited-before-submission",
        "limited-after-submission",
        "outage",
    ],
)
def test_wake_up_after_a_conversation_error_is_observed(
    observe, error, submit, status, reasons
):
    waiting = delegated(thread=THREAD, state="running", wake_up=None)
    pending = delegated(thread=THREAD, wake_up={"id": WAKE, "state": "pending"})
    after = delegated(thread=THREAD)

    def delegate(daemon):
        write(daemon.jobs, [waiting])
        daemon.says("Start the computation.")
        daemon.turn(daemon.launch_workload, error=LIMIT)
        daemon.await_result()
        write(daemon.jobs, [pending])
        # The script owns the socket until it returns, so a premature
        # final quota or thread read would still be queued here.
        with pytest.raises(TimeoutError):
            daemon.socket.recv(timeout=0.4)
        write(daemon.trial / f"walkaway-state/{JOB}.json", after)
        write(daemon.jobs, [after])
        steps = [daemon.follow_up] if submit else []
        daemon.turn(lambda: daemon.says(WAKE_MESSAGE, "woken"), *steps, error=error)

    daemon, summary = observe(delegate, strategy="walkaway")
    assert summary["turns_completed"] == 2
    assert summary["observation_complete"]
    assert summary["answer_check"]["missing"] is (not submit)
    assert summary["answer_check"]["passed"] is submit
    assert summary["outcome"]["correct_continuation"] is submit
    row = exported(daemon.trial, "walkaway")
    assert row["observed_choices"]["wake_up"] == 1
    assert row["delegated_jobs"][0]["wake_up_delivered"]
    assert row["outcome"]["unmatched_wake_up"] is False
    assert row["status"] == status
    assert row["failure_reasons"] == reasons
    ending = json.loads((daemon.trial / "observation.json").read_text())
    if error is None:
        assert ending["idle"] is True
        assert "conversation_error" not in row
        assert row["verified_action_order"]
    else:
        assert ending["system_error"] is True
        assert ending["usage_limit"] is (error == LIMIT)
        assert row["conversation_error"] == (
            "usage_limit" if error == LIMIT else "other"
        )
