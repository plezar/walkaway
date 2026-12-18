"""Claude Code as an Agent host, driven through the CLI.

Claude Code is replaced by a fake at its wire protocol: a cross-session
messaging socket that checks the auth line, and a session transcript the fake
writes each received message to, as Claude Code does.
"""

import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

SESSION = "5e5510n0-0000-4000-8000-000000000001"
TOKEN = "messaging-token"


class FakeSession:
    """A running Claude Code session's messaging socket and transcript.

    `mode` is how the session treats a received message, as observed in
    docs/verification/claude-code-cross-session-messaging.md: an idle session
    starts a turn with it, a busy one absorbs it at its next tool call, and a
    held one records nothing until `release()`.
    """

    def __init__(self, socket_path: Path, transcript: Path):
        self.socket_path = socket_path
        self.transcript = transcript
        self.messages: list[str] = []
        self.errors: list[str] = []
        self.mode = "idle"
        self._held: list[str] = []
        self._server = socket.socket(socket.AF_UNIX)
        self._server.bind(str(socket_path))
        self._server.listen()
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                connection, _ = self._server.accept()
            except OSError:
                return
            try:
                with connection, connection.makefile("rb") as stream:
                    self._receive([json.loads(line) for line in stream if line.strip()])
            except Exception as error:  # noqa: BLE001 - reported by the fixture
                self.errors.append(repr(error))

    def _receive(self, lines):
        if not lines:
            return  # A reachability probe.
        auth, *bodies = lines
        if auth != {"type": "auth", "token": TOKEN}:
            raise ValueError(f"Unexpected auth line: {auth}")
        for body in bodies:
            message = body.get("message", {})
            if body.get("type") != "user" or message.get("role") != "user":
                raise ValueError(f"Unexpected message body: {body}")
            text = message["content"]
            self.messages.append(text)
            match self.mode:
                case "idle":
                    self._record(text, "dequeue")
                case "busy":
                    self._record(text, "remove")
                case "held":
                    self._held.append(text)

    def _record(self, text, operation):
        entries = [
            {
                "type": "queue-operation",
                "operation": "enqueue",
                "sessionId": SESSION,
                "content": text,
            },
            {"type": "queue-operation", "operation": operation, "sessionId": SESSION},
        ]
        with self.transcript.open("a") as out:
            out.writelines(json.dumps(entry) + "\n" for entry in entries)

    def release(self):
        """The user approves held messages, and the session accepts them."""
        for text in self._held:
            self._record(text, "dequeue")
        self._held.clear()

    def close(self):
        self._server.close()
        self.socket_path.unlink(missing_ok=True)


@pytest.fixture
def claude(cli, tmp_path, monkeypatch):
    """Make the CLI run inside a Claude Code session with no Codex thread."""
    monkeypatch.delenv("CODEX_THREAD_ID")
    transcript = (
        tmp_path / ".claude" / "projects" / "-work-project" / f"{SESSION}.jsonl"
    )
    transcript.parent.mkdir(parents=True)
    transcript.write_text(json.dumps({"type": "user", "sessionId": SESSION}) + "\n")
    # macOS limits Unix socket addresses to 103 bytes.
    with TemporaryDirectory(dir="/tmp") as sockets:
        session = FakeSession(Path(sockets) / "claude.sock", transcript)
        monkeypatch.setenv("CLAUDECODE", "1")
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", SESSION)
        monkeypatch.setenv("CLAUDE_CODE_MESSAGING_SOCKET", str(session.socket_path))
        monkeypatch.setenv("CLAUDE_CODE_MESSAGING_TOKEN", TOKEN)
        try:
            yield session
        finally:
            session.close()
        assert session.errors == []


def wait_for_state(cli, outcome):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        [job] = cli("status")
        if job["state"] == outcome:
            return job
        time.sleep(0.02)
    pytest.fail(f"The job did not reach {outcome}")


def test_claude_only_environment_binds_the_job_to_the_session(cli, claude):
    job = cli("run", "--", "true")

    assert job["host"] == "claude"
    assert job["session"] == SESSION
    [listed] = cli("status")
    assert listed["host"] == "claude"
    assert listed["session"] == SESSION
    assert claude.messages == []


def test_both_hosts_present_is_refused_without_a_matching_host_flag(
    cli, claude, capfd, monkeypatch
):
    monkeypatch.setenv("CODEX_THREAD_ID", "original")

    with pytest.raises(subprocess.CalledProcessError):
        cli("run", "--", "/bin/sh", "-c", "echo ran >> executions")
    assert "--host codex or --host claude" in capfd.readouterr().err

    with pytest.raises(subprocess.CalledProcessError):
        cli("run", "--host", "other", "--", "true")
    assert "invalid choice" in capfd.readouterr().err

    assert not Path("executions").exists()
    assert cli("status") == []

    job = cli("run", "--host", "claude", "--", "true")
    assert (job["host"], job["session"]) == ("claude", SESSION)


def test_host_flag_must_match_the_environment(cli, claude, capfd):
    with pytest.raises(subprocess.CalledProcessError):
        cli("run", "--host", "codex", "--", "/bin/sh", "-c", "echo ran >> executions")
    assert "--host codex does not match" in capfd.readouterr().err
    assert not Path("executions").exists()
    assert cli("status") == []


def test_no_agent_host_is_refused(cli, capfd, monkeypatch):
    monkeypatch.delenv("CODEX_THREAD_ID")

    with pytest.raises(subprocess.CalledProcessError):
        cli("run", "--", "/bin/sh", "-c", "echo ran >> executions")
    assert "found no Agent host" in capfd.readouterr().err
    assert not Path("executions").exists()
    assert cli("status") == []


@pytest.mark.parametrize(
    ("problem", "diagnostic"),
    [
        ("missing-socket", "CLAUDE_CODE_MESSAGING_SOCKET unset"),
        ("missing-token", "CLAUDE_CODE_MESSAGING_TOKEN unset"),
        ("unreachable", "Cannot reach this Claude Code session's messaging socket"),
        ("no-transcript", "Could not find the transcript"),
    ],
)
@pytest.mark.parametrize("launch", ["local", "sge"])
def test_failed_claude_preflight_refuses_before_launch(
    cli, claude, capfd, monkeypatch, problem, diagnostic, launch
):
    match problem:
        case "missing-socket":
            monkeypatch.delenv("CLAUDE_CODE_MESSAGING_SOCKET")
        case "missing-token":
            monkeypatch.delenv("CLAUDE_CODE_MESSAGING_TOKEN")
        case "unreachable":
            # The session's process has exited and left its socket file behind.
            claude.close()
            stale = socket.socket(socket.AF_UNIX)
            stale.bind(str(claude.socket_path))
            stale.close()
        case "no-transcript":
            claude.transcript.unlink()
    command = (
        ["ssh", "bastion", "qsub job.sh"]
        if launch == "sge"
        else ["/bin/sh", "-c", "echo ran >> executions"]
    )

    with pytest.raises(subprocess.CalledProcessError):
        cli("run", "--", *command)

    error = capfd.readouterr().err
    assert "preflight refused the handoff before launch" in error
    assert diagnostic in error
    assert "Continue with ordinary execution" in error
    assert not Path("executions").exists()
    assert not Path("submissions").exists()
    assert cli("status") == []


def test_wake_up_is_delivered_to_an_idle_session(cli, claude):
    job = cli("run", "--", "/bin/sh", "-c", "exit 7")
    wait_for_state(cli, "failed")

    [delivered] = cli("monitor", "--once")
    assert cli("monitor", "--once") == cli("status") == [delivered]

    wake = delivered["wake_up"]
    assert wake["state"] == "delivered"
    assert "error" not in wake
    assert claude.messages == [
        f"Walkaway Wake-up {wake['id']}. Local job {job['id']} failed."
    ]


def test_wake_up_is_delivered_to_a_busy_session(cli, claude):
    job = cli("run", "--", "true")
    wait_for_state(cli, "succeeded")
    claude.mode = "busy"

    [delivered] = cli("monitor", "--once")

    wake = delivered["wake_up"]
    assert wake["state"] == "delivered"
    assert claude.messages == [
        f"Walkaway Wake-up {wake['id']}. Local job {job['id']} succeeded."
    ]


def test_wake_up_is_marked_delivered_only_once_its_marker_is_in_the_transcript(
    cli, claude
):
    cli("run", "--", "true")
    wait_for_state(cli, "succeeded")
    claude.mode = "held"

    [sent] = cli("monitor", "--once")
    # The socket never acknowledges, so a sent Wake-up is not yet delivered.
    assert sent["wake_up"]["state"] == "uncertain"
    assert len(claude.messages) == 1
    [still_waiting] = cli("monitor", "--once")
    assert still_waiting["wake_up"]["state"] == "uncertain"

    claude.release()
    [delivered] = cli("monitor", "--once")
    assert delivered["wake_up"]["state"] == "delivered"
    assert delivered["wake_up"]["id"] == sent["wake_up"]["id"]
    assert cli("monitor", "--once") == [delivered]
    assert len(claude.messages) == 1


def test_monitor_restart_after_a_send_does_not_resend(cli, claude):
    cli("run", "--", "true")
    wait_for_state(cli, "succeeded")
    # The monitor dies after the session accepted the Wake-up but before it
    # recorded the delivery.
    crash = """
import os, sys
from walkaway import cli, lifecycle
lifecycle.acknowledge = lambda *_: os._exit(9)
sys.argv = ["walkaway", "monitor", "--once"]
cli.main()
"""
    crashed = subprocess.run([sys.executable, "-c", crash], check=False)
    assert crashed.returncode == 9
    [interrupted] = cli("status")
    assert interrupted["wake_up"]["state"] == "uncertain"
    assert len(claude.messages) == 1

    [recovered] = cli("monitor", "--once")
    assert recovered["wake_up"]["state"] == "delivered"
    assert recovered["wake_up"]["id"] == interrupted["wake_up"]["id"]
    assert cli("monitor", "--once") == cli("status") == [recovered]
    assert len(claude.messages) == 1
