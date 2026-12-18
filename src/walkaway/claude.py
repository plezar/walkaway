"""Claude Code as an Agent host, over cross-session messaging (ADR 0002).

A Wake-up is sent to the session's messaging socket. The socket never
acknowledges, so the session transcript is the delivery record: a Wake-up is
delivered once its marker appears there in an accepted message.
"""

import hashlib
import json
import os
import socket
import time
from dataclasses import dataclass
from pathlib import Path

from . import lifecycle

NAME = "claude"
# How long a delivery pass watches the transcript after sending.
CONFIRM_WINDOW = 1.0
SOCKET_TIMEOUT = 5


def config_dir() -> Path:
    return Path(os.getenv("CLAUDE_CONFIG_DIR", "~/.claude")).expanduser()


def sessions_dir(home: Path) -> Path:
    return home / "claude-sessions"


def endpoint_path(home: Path, session_id: str) -> Path:
    return sessions_dir(home) / f"{session_id}.json"


def record_endpoint(home: Path, session_id: str, endpoint: dict):
    """Record the process now hosting a session; the latest one wins."""
    directory = sessions_dir(home)
    directory.mkdir(mode=0o700, exist_ok=True)
    directory.chmod(0o700)
    path = endpoint_path(home, session_id)
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    # The file holds the session's messaging token.
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as out:
        json.dump(endpoint, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(temporary, path)


def read_endpoint(home: Path, session_id: str) -> dict:
    try:
        return json.loads(endpoint_path(home, session_id).read_text())
    except FileNotFoundError:
        raise lifecycle.Unreachable(
            f"No running Claude Code process is recorded for session {session_id}. "
            f"{resume_hint(session_id)}"
        ) from None


def record_session_start(home: Path, hook_input: dict) -> str | None:
    """Record the process a SessionStart hook runs in; return its session ID.

    Returns None when the process has no cross-session messaging, so nothing
    can be delivered to it.
    """
    session_id = hook_input.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        raise ValueError("The SessionStart hook input has no session_id")
    path = os.getenv("CLAUDE_CODE_MESSAGING_SOCKET")
    token = os.getenv("CLAUDE_CODE_MESSAGING_TOKEN")
    if not path or not token:
        return None
    transcript = hook_input.get("transcript_path")
    if not isinstance(transcript, str) or not transcript:
        try:
            transcript = str(find_transcript(session_id))
        except ValueError:
            return None
    record_endpoint(
        home, session_id, {"socket": path, "token": token, "transcript": transcript}
    )
    return session_id


def process_of(endpoint: dict) -> str:
    """Name the Claude Code process an endpoint belongs to.

    Socket paths are named by PID, which a later process can reuse, so the
    per-process token tells processes apart. Only a digest of it is kept.
    """
    digest = hashlib.sha256(endpoint["token"].encode()).hexdigest()[:12]
    return f"{endpoint['socket']}#{digest}"


def resume_hint(session_id: str) -> str:
    return f"Resume it with `claude --resume {session_id}` to receive the Wake-up."


def find_transcript(session_id: str) -> Path:
    candidates = list((config_dir() / "projects").glob(f"*/{session_id}.jsonl"))
    if not candidates:
        raise ValueError(
            f"Could not find the transcript of Claude Code session {session_id} "
            f"under {config_dir() / 'projects'}; Walkaway confirms Wake-ups from it"
        )
    return max(candidates, key=lambda path: path.stat().st_mtime)


def transcript_has(transcript: Path, marker: str) -> bool:
    """Whether the session accepted a message that starts with the marker."""
    try:
        lines = transcript.open("rb")
    except FileNotFoundError:
        return False  # A new session writes its transcript late.
    with lines:
        for raw in lines:
            if marker.encode() not in raw:
                continue
            try:
                entry = json.loads(raw)
            except ValueError:
                continue  # A line still being written.
            if (
                isinstance(entry, dict)
                and entry.get("type") == "queue-operation"
                and entry.get("operation") == "enqueue"
                and isinstance(entry.get("content"), str)
                and entry["content"].startswith(marker)
            ):
                return True
    return False


def connect(path: str) -> socket.socket:
    connection = socket.socket(socket.AF_UNIX)
    connection.settimeout(SOCKET_TIMEOUT)
    try:
        connection.connect(path)
    except OSError:
        connection.close()
        raise
    return connection


def send(connection: socket.socket, token: str, text: str):
    lines = [
        {"type": "auth", "token": token},
        {"type": "user", "message": {"role": "user", "content": text}},
    ]
    connection.sendall(b"".join(json.dumps(line).encode() + b"\n" for line in lines))
    connection.shutdown(socket.SHUT_WR)
    # Claude Code closes once it has read the message; it never replies.
    try:
        while connection.recv(4096):
            pass
    except TimeoutError:
        pass


@dataclass(frozen=True)
class Session:
    home: Path
    session_id: str

    @staticmethod
    def detected():
        return bool(os.getenv("CLAUDECODE"))

    @classmethod
    def originating(cls, home):
        session_id = os.getenv("CLAUDE_CODE_SESSION_ID")
        if not session_id:
            raise SystemExit(
                "Claude Code did not provide CLAUDE_CODE_SESSION_ID; "
                "run walkaway from the originating Claude Code session"
            )
        return cls(home, session_id)

    @classmethod
    def from_record(cls, home, job):
        return cls(home, job["session"])

    def address(self):
        return {"session": self.session_id}

    def describe(self):
        return f"Claude Code session {self.session_id}"

    def process(self):
        """The running process now holding the session, by its identity."""
        endpoint = read_endpoint(self.home, self.session_id)
        self.reach(endpoint).close()
        return process_of(endpoint)

    def reach(self, endpoint) -> socket.socket:
        try:
            return connect(endpoint["socket"])
        except (FileNotFoundError, ConnectionRefusedError) as error:
            # The process exited; a later SessionStart records its successor.
            raise lifecycle.Unreachable(
                f"Claude Code session {self.session_id} is not running "
                f"({error}). {resume_hint(self.session_id)}"
            ) from error

    def preflight(self):
        """Check that this session can receive a Wake-up, then record its process."""
        missing = [
            name
            for name in ("CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN")
            if not os.getenv(name)
        ]
        if missing:
            raise ValueError(
                f"This Claude Code session has no cross-session messaging "
                f"({' and '.join(missing)} unset). Wake-ups need Claude Code "
                "v2.1.224 or later with cross-session messaging enabled"
            )
        path = os.environ["CLAUDE_CODE_MESSAGING_SOCKET"]
        try:
            connect(path).close()
        except OSError as error:
            raise ValueError(
                f"Cannot reach this Claude Code session's messaging socket {path}: {error}"
            ) from error
        transcript = find_transcript(self.session_id)
        record_endpoint(
            self.home,
            self.session_id,
            {
                "socket": path,
                "token": os.environ["CLAUDE_CODE_MESSAGING_TOKEN"],
                "transcript": str(transcript),
            },
        )

    def deliver(self, wake_id, message, before_send):
        # The transcript, not this record, says whether it was delivered.
        if receipt := self.reconcile(wake_id):
            return receipt
        endpoint = read_endpoint(self.home, self.session_id)
        with self.reach(endpoint) as connection:
            before_send(process_of(endpoint))
            send(connection, endpoint["token"], message)
        deadline = time.monotonic() + CONFIRM_WINDOW
        while True:
            if receipt := self.reconcile(wake_id):
                return receipt
            if time.monotonic() >= deadline:
                # Possibly held or not yet written; later passes reconcile.
                return None
            time.sleep(0.05)

    def reconcile(self, wake_id):
        endpoint = read_endpoint(self.home, self.session_id)
        marker = lifecycle.wake_up_marker(wake_id)
        if transcript_has(Path(endpoint["transcript"]), marker):
            return self.session_id
        return None
