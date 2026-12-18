"""Claude Code as an Agent host, driven through the CLI.

Claude Code is replaced by a fake at its wire protocol: a cross-session
messaging socket that checks the auth line, and a session transcript the fake
writes each received message to, as Claude Code does.
"""

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from test_cli import idle_daemon_responder
from websockets.sync.server import unix_serve

from walkaway.codex import daemon_socket

SESSION = "5e5510n0-0000-4000-8000-000000000001"
TOKEN = "messaging-token"


class FakeSession:
    """A running Claude Code session's messaging socket and transcript.

    `mode` is how the session treats a received message, as observed in
    docs/verification/claude-code-cross-session-messaging.md: an idle session
    starts a turn with it, a busy one absorbs it at its next tool call, and a
    held one records nothing until `release()`.
    """

    def __init__(self, socket_path: Path, transcript: Path, token: str = TOKEN):
        self.socket_path = socket_path
        self.transcript = transcript
        self.token = token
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
        if auth != {"type": "auth", "token": self.token}:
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
    # The notifier is stubbed: each notification's text, its last argument,
    # is appended to a file.
    Path("osascript").write_text(
        "#!/bin/sh\nfor text; do :; done\nprintf '%s\\n' \"$text\" >> notifications\n"
    )
    Path("osascript").chmod(0o700)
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


def new_process(claude, name):
    """The same session continued by a new Claude Code process, such as after
    `claude --resume`: a new socket and token, the same transcript."""
    return FakeSession(
        claude.socket_path.with_name(f"{name}.sock"),
        claude.transcript,
        token=f"{name}-token",
    )


def session_start(session, source="resume", session_id=SESSION):
    """Run the SessionStart hook as Claude Code would in `session`'s process."""
    hook_input = {
        "session_id": session_id,
        "transcript_path": str(session.transcript),
        "cwd": str(Path.cwd()),
        "hook_event_name": "SessionStart",
        "source": source,
    }
    env = {
        **os.environ,
        "CLAUDE_CODE_SESSION_ID": session_id,
        "CLAUDE_CODE_MESSAGING_SOCKET": str(session.socket_path),
        "CLAUDE_CODE_MESSAGING_TOKEN": session.token,
    }
    result = subprocess.run(
        ["walkaway", "session-start"],
        input=json.dumps(hook_input),
        capture_output=True,
        text=True,
        env=env,
        check=True,
        timeout=10,
    )
    assert (result.stdout, result.stderr) == ("", "")


def notifications():
    path = Path("notifications")
    return path.read_text().splitlines() if path.exists() else []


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


def test_session_start_records_the_new_process_and_is_silent(cli, claude):
    job = cli("run", "--", "/bin/sh", "-c", "until [ -f finish ]; do sleep 0.02; done")
    # The user closes the terminal and resumes the session in a new process.
    claude.close()
    resumed = new_process(claude, "resumed")
    try:
        session_start(resumed)
        assert resumed.messages == []
        assert cli("status")[0]["wake_up"] is None

        Path("finish").touch()
        wait_for_state(cli, "succeeded")
        [delivered] = cli("monitor", "--once")
    finally:
        resumed.close()

    wake = delivered["wake_up"]
    assert wake["state"] == "delivered"
    assert resumed.messages == [
        f"Walkaway Wake-up {wake['id']}. Local job {job['id']} succeeded."
    ]
    assert claude.messages == []
    assert notifications() == []


def test_unreachable_session_keeps_the_wake_up_until_it_is_resumed(cli, claude):
    job = cli("run", "--", "/bin/sh", "-c", "echo evidence; exit 3")
    wait_for_state(cli, "failed")
    # The user closed the terminal without backgrounding the session.
    claude.close()

    [pending] = cli("monitor", "--once")
    assert pending["wake_up"]["state"] == "pending"
    assert "error" in pending["wake_up"]
    assert pending["state"] == "failed"
    assert pending["exit_code"] == 3
    assert Path(pending["stdout"]).read_text() == "evidence\n"
    [still_pending] = cli("monitor", "--once")
    assert still_pending["wake_up"]["state"] == "pending"
    [notification] = notifications()
    assert SESSION in notification
    assert "claude --resume" in notification

    resumed = new_process(claude, "resumed")
    try:
        session_start(resumed)
        wake = pending["wake_up"]
        assert resumed.messages == [
            f"Walkaway Wake-up {wake['id']}. Local job {job['id']} failed."
        ]
        [delivered] = cli("status")
        assert delivered["wake_up"]["state"] == "delivered"
        assert delivered["wake_up"]["id"] == wake["id"]
        assert "error" not in delivered["wake_up"]
    finally:
        resumed.close()

    # A later start of the session does not deliver it again.
    later = new_process(claude, "later")
    try:
        session_start(later)
        assert cli("monitor", "--once") == [delivered]
    finally:
        later.close()
    assert later.messages == []
    assert len(resumed.messages) == 1
    assert len(notifications()) == 1


def test_held_wake_up_is_not_resent_and_asks_once_for_approval(cli, claude):
    cli("run", "--", "true")
    wait_for_state(cli, "succeeded")
    claude.mode = "held"

    [sent] = cli("monitor", "--once")
    assert sent["wake_up"]["state"] == "uncertain"
    # Passes long after the send still wait on the same process.
    later = time.time() + 600
    for _ in range(3):
        [held] = cli("monitor", "--once", now=later)
        assert held["wake_up"]["state"] == "uncertain"
    assert len(claude.messages) == 1
    [notification] = notifications()
    assert "Approve" in notification
    assert SESSION in notification

    # The user approves it in the session.
    claude.release()
    [delivered] = cli("monitor", "--once", now=later)
    assert delivered["wake_up"]["state"] == "delivered"
    assert delivered["wake_up"]["id"] == sent["wake_up"]["id"]
    session_start(claude, source="startup")
    assert len(claude.messages) == 1
    assert len(notifications()) == 1


def test_held_wake_up_is_resent_to_a_new_process_of_the_session(cli, claude):
    job = cli("run", "--", "true")
    wait_for_state(cli, "succeeded")
    claude.mode = "held"
    [sent] = cli("monitor", "--once")
    assert sent["wake_up"]["state"] == "uncertain"
    # The held message dies with its process; the user resumes the session.
    claude.close()

    resumed = new_process(claude, "resumed")
    try:
        session_start(resumed)
        [delivered] = cli("status")
    finally:
        resumed.close()

    wake = delivered["wake_up"]
    assert wake["state"] == "delivered"
    assert wake["id"] == sent["wake_up"]["id"]
    message = f"Walkaway Wake-up {wake['id']}. Local job {job['id']} succeeded."
    assert claude.messages == resumed.messages == [message]


def test_a_new_process_reusing_the_socket_path_receives_a_held_wake_up(cli, claude):
    cli("run", "--", "true")
    wait_for_state(cli, "succeeded")
    claude.mode = "held"
    [sent] = cli("monitor", "--once")
    assert sent["wake_up"]["state"] == "uncertain"
    # Claude Code names sockets by PID, which the resumed process reuses.
    claude.close()
    resumed = FakeSession(claude.socket_path, claude.transcript, token="resumed")
    try:
        session_start(resumed)
        [delivered] = cli("status")
    finally:
        resumed.close()

    assert delivered["wake_up"]["state"] == "delivered"
    assert len(resumed.messages) == 1


def test_held_wake_up_whose_process_exits_asks_to_resume_not_approve(cli, claude):
    cli("run", "--", "true")
    wait_for_state(cli, "succeeded")
    claude.mode = "held"
    [sent] = cli("monitor", "--once")
    assert sent["wake_up"]["state"] == "uncertain"
    # The user closes the terminal before approving the message.
    claude.close()

    [waiting] = cli("monitor", "--once", now=time.time() + 600)
    assert waiting["wake_up"]["state"] == "uncertain"
    [notification] = notifications()
    assert "claude --resume" in notification
    assert "Approve" not in notification
    assert len(claude.messages) == 1


def new_fork(parent, session_id, *, job_link=True):
    transcript = parent.transcript.with_name(f"{session_id}.jsonl")
    fork = FakeSession(
        parent.socket_path.with_name(f"{session_id[:8]}.sock"), transcript
    )
    if job_link:
        state = Path.home() / ".claude" / "jobs" / session_id[:8] / "state.json"
        state.parent.mkdir(parents=True)
        state.write_text(json.dumps({"movedFromSessionId": parent.transcript.stem}))
    return fork


def test_pending_wake_up_follows_repeated_forks(cli, claude):
    cli("run", "--", "/bin/sh", "-c", "until [ -f finish ]; do sleep 0.02; done")
    fork_id = "11111111-0000-4000-8000-000000000001"
    later_id = "22222222-0000-4000-8000-000000000001"
    fork = new_fork(claude, fork_id)
    later = new_fork(fork, later_id)
    try:
        claude.close()
        session_start(fork, "fork", fork_id)
        fork.close()
        session_start(later, "fork", later_id)
        Path("finish").touch()
        wait_for_state(cli, "succeeded")
        [job] = cli("monitor", "--once")
        assert job["wake_up"]["state"] == "delivered"
        assert len(later.messages) == 1
        assert not claude.messages and not fork.messages
    finally:
        later.close()
        fork.close()


def test_missing_fork_link_waits_for_transcript(cli, claude):
    cli("run", "--", "true")
    wait_for_state(cli, "succeeded")
    fork_id = "11111111-0000-4000-8000-000000000001"
    fork = new_fork(claude, fork_id, job_link=False)
    try:
        claude.close()
        session_start(fork, "fork", fork_id)
        for _ in range(2):
            [job] = cli("monitor", "--once")
            assert job["wake_up"]["state"] == "pending"
        assert not fork.messages
        assert len(notifications()) == 1
        fork.transcript.write_text(
            json.dumps(
                {"type": "derived-from", "sessions": [{"id": SESSION, "via": "fork"}]}
            )
            + "\n"
        )
        [job] = cli("monitor", "--once")
        assert job["wake_up"]["state"] == "delivered"
        assert len(fork.messages) == 1
    finally:
        fork.close()


def test_fork_hook_delivers_a_pending_wake_up(cli, claude):
    cli("run", "--", "true")
    wait_for_state(cli, "succeeded")
    fork_id = "11111111-0000-4000-8000-000000000001"
    fork = new_fork(claude, fork_id)
    try:
        claude.close()
        session_start(fork, "fork", fork_id)
        [job] = cli("status")
        assert job["wake_up"]["state"] == "delivered"
        assert len(fork.messages) == 1
    finally:
        fork.close()


def test_latest_started_session_receives_wake_up(cli, claude):
    cli("run", "--", "/bin/sh", "-c", "until [ -f finish ]; do sleep 0.02; done")
    fork_id = "11111111-0000-4000-8000-000000000001"
    fork = new_fork(claude, fork_id)
    resumed = new_process(claude, "resumed")
    try:
        session_start(fork, "fork", fork_id)
        session_start(resumed)
        Path("finish").touch()
        wait_for_state(cli, "succeeded")
        [job] = cli("monitor", "--once")
        assert job["wake_up"]["state"] == "delivered"
        assert not fork.messages
        assert len(resumed.messages) == 1
        cli("monitor", "--once")
        assert len(resumed.messages) == 1
    finally:
        fork.close()
        resumed.close()


def test_fork_copied_marker_confirms_a_previous_send(cli, claude):
    cli("run", "--", "true")
    wait_for_state(cli, "succeeded")
    claude.mode = "held"
    [job] = cli("monitor", "--once")
    assert job["wake_up"]["state"] == "uncertain"
    claude.release()
    fork_id = "11111111-0000-4000-8000-000000000001"
    fork = new_fork(claude, fork_id)
    try:
        fork.transcript.write_bytes(claude.transcript.read_bytes())
        claude.transcript.unlink()
        claude.close()
        session_start(fork, "fork", fork_id)
        [job] = cli("status")
        assert job["wake_up"]["state"] == "delivered"
        assert not fork.messages
    finally:
        fork.close()


def test_held_wake_up_waits_for_original_live_process(cli, claude):
    cli("run", "--", "true")
    wait_for_state(cli, "succeeded")
    claude.mode = "held"
    [job] = cli("monitor", "--once")
    assert job["wake_up"]["state"] == "uncertain"
    fork_id = "11111111-0000-4000-8000-000000000001"
    fork = new_fork(claude, fork_id)
    try:
        session_start(fork, "fork", fork_id)
        [job] = cli("monitor", "--once")
        assert job["wake_up"]["state"] == "uncertain"
        assert not fork.messages
        assert len(claude.messages) == 1
        claude.close()
        [job] = cli("monitor", "--once")
        assert job["wake_up"]["state"] == "delivered"
        assert len(fork.messages) == 1
    finally:
        fork.close()


def test_transcript_link_survives_loss_of_fork_history(cli, claude):
    cli("run", "--", "/bin/sh", "-c", "until [ -f finish ]; do sleep 0.02; done")
    fork_id = "11111111-0000-4000-8000-000000000001"
    fork = new_fork(claude, fork_id, job_link=False)
    try:
        state = Path.home() / ".claude" / "jobs" / fork_id[:8] / "state.json"
        state.parent.mkdir(parents=True)
        state.write_text("malformed")
        claude.close()
        session_start(fork, "fork", fork_id)
        fork.transcript.write_text(
            json.dumps(
                {"type": "derived-from", "sessions": [{"id": SESSION, "via": "fork"}]}
            )
            + "\n"
        )
        session_start(fork, "resume", fork_id)
        fork.transcript.unlink()
        Path("finish").touch()
        wait_for_state(cli, "succeeded")
        [job] = cli("monitor", "--once")
        assert job["wake_up"]["state"] == "delivered"
        assert len(fork.messages) == 1
    finally:
        fork.close()


def test_one_monitor_delivers_wake_ups_for_both_agent_hosts(cli, claude, monkeypatch):
    claude_job = cli("run", "--", "true")
    monkeypatch.setenv("CODEX_THREAD_ID", "original")
    codex_job = cli("run", "--host", "codex", "--", "true")
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if all(job["state"] == "succeeded" for job in cli("status")):
            break
        time.sleep(0.02)
    else:
        pytest.fail("Both jobs did not succeed")

    turns = []
    socket_path = daemon_socket()
    with unix_serve(
        idle_daemon_responder(turns, "codex-turn"), str(socket_path)
    ) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        delivered = {job["id"]: job for job in cli("monitor", "--once")}
    assert delivered[codex_job["id"]]["wake_up"]["state"] == "delivered"
    assert delivered[claude_job["id"]]["wake_up"]["state"] == "delivered"
    assert len(turns) == len(claude.messages) == 1
