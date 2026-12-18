"""Run a published Claude Code release offline, for the compatibility checks.

A loopback endpoint stands in for the Anthropic API and answers every turn
with a short reply, so a session can take turns without an account. A
SessionStart hook records the session's ID, transcript and messaging
environment, which is how a running session tells Walkaway where it is.
"""

import json
import os
import pty
import shlex
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

API_KEY = "sk-ant-walkaway-compatibility-fixture"
SESSION_VARIABLES = (
    "CLAUDECODE",
    "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_MESSAGING_SOCKET",
    "CLAUDE_CODE_MESSAGING_TOKEN",
)


def wait_until(condition, timeout, failure):
    deadline = time.monotonic() + timeout
    while not (result := condition()):
        if time.monotonic() >= deadline:
            raise AssertionError(failure() if callable(failure) else failure)
        time.sleep(0.1)
    return result


class LoopbackAnthropic:
    """Answers each Messages API call with "ok" and records its request body."""

    def __init__(self):
        self.requests: list[dict] = []
        requests = self.requests

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):
                pass

            def reply(self, body: bytes, content_type="application/json"):
                self.send_response(200)
                self.send_header("content-type", content_type)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self.reply(b"{}")

            def do_POST(self):
                length = int(self.headers.get("content-length", 0))
                request = json.loads(self.rfile.read(length) or b"{}")
                if not self.path.startswith("/v1/messages"):
                    return self.reply(b"{}")
                if "count_tokens" in self.path:
                    return self.reply(b'{"input_tokens": 1}')
                requests.append(request)
                message = {
                    "id": f"msg_{len(requests)}",
                    "type": "message",
                    "role": "assistant",
                    "model": request.get("model", "fixture"),
                    "content": [{"type": "text", "text": "ok"}],
                    "stop_reason": "end_turn",
                    "stop_sequence": None,
                    "usage": {"input_tokens": 1, "output_tokens": 1},
                }
                if not request.get("stream"):
                    return self.reply(json.dumps(message).encode())
                start = {**message, "content": [], "stop_reason": None}
                events = [
                    ("message_start", {"message": start}),
                    (
                        "content_block_start",
                        {"index": 0, "content_block": {"type": "text", "text": ""}},
                    ),
                    (
                        "content_block_delta",
                        {"index": 0, "delta": {"type": "text_delta", "text": "ok"}},
                    ),
                    ("content_block_stop", {"index": 0}),
                    (
                        "message_delta",
                        {
                            "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                            "usage": {"output_tokens": 1},
                        },
                    ),
                    ("message_stop", {}),
                ]
                self.reply(
                    b"".join(
                        f"event: {name}\ndata: {json.dumps({'type': name, **data})}\n\n".encode()
                        for name, data in events
                    ),
                    "text/event-stream",
                )

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        self._worker = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._worker.start()

    def saw(self, text: str) -> bool:
        """Whether a turn sent to the model included the text."""
        return any(text in json.dumps(request) for request in list(self.requests))

    def close(self):
        self._server.shutdown()
        self._server.server_close()
        self._worker.join()


def prepare_home(home: Path, project: Path):
    """Accept Claude Code's first-run prompts, as a configured user has."""
    state_path = home / ".claude.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    state.update(
        hasCompletedOnboarding=True,
        theme="dark",
        bypassPermissionsModeAccepted=True,
        customApiKeyResponses={"approved": [API_KEY[-20:]], "rejected": []},
    )
    state.setdefault("projects", {}).setdefault(str(project.resolve()), {}).update(
        hasTrustDialogAccepted=True
    )
    state_path.write_text(json.dumps(state))
    settings = home / ".claude" / "settings.json"
    settings.parent.mkdir(exist_ok=True)
    settings.write_text(json.dumps({"skipDangerousModePermissionPrompt": True}))


class ClaudeCode:
    """A real Claude Code session, headless or interactive.

    The headless session reads user turns from stream-json input and stays
    open, and idle, between them. The interactive one runs in a pseudo-terminal.
    """

    def __init__(
        self,
        binary: Path,
        home: Path,
        project: Path,
        api: LoopbackAnthropic,
        *,
        args=(),
        interactive=False,
        settings=None,
    ):
        self.project = project
        self.record_path = project / ".claude" / "session-start.json"
        (project / ".claude").mkdir(parents=True, exist_ok=True)
        prepare_home(home, project)
        hook = project / ".claude" / "record-session"
        hook.write_text(f"""#!{sys.executable}
import json, os, sys
record = {{"input": json.load(sys.stdin),
           "env": {{name: os.environ.get(name) for name in {SESSION_VARIABLES!r}}}}}
with open({str(self.record_path)!r} + ".tmp", "w") as out:
    json.dump(record, out)
os.replace({str(self.record_path)!r} + ".tmp", {str(self.record_path)!r})
""")
        hook.chmod(0o700)
        (project / ".claude" / "settings.json").write_text(
            json.dumps(
                {
                    **(settings or {}),
                    "hooks": {
                        "SessionStart": [
                            {
                                "hooks": [
                                    {
                                        "type": "command",
                                        "command": shlex.quote(str(hook)),
                                    }
                                ]
                            }
                        ]
                    },
                }
            )
        )
        environment = {
            name: value
            for name, value in os.environ.items()
            if not name.startswith(("CLAUDE", "CODEX_", "ANTHROPIC_"))
        }
        environment.update(
            HOME=str(home),
            TERM="xterm-256color",
            ANTHROPIC_API_KEY=API_KEY,
            ANTHROPIC_BASE_URL=api.url,
            DISABLE_AUTOUPDATER="1",
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
        )
        self.output = bytearray()
        self.interactive = interactive
        if interactive:
            self._terminal, child = pty.openpty()
            self.process = subprocess.Popen(
                [str(binary), *args],
                cwd=project,
                env=environment,
                stdin=child,
                stdout=child,
                stderr=child,
                start_new_session=True,
            )
            os.close(child)
            threading.Thread(target=self._drain, daemon=True).start()
        else:
            self.process = subprocess.Popen(
                [
                    str(binary),
                    "-p",
                    *args,
                    "--input-format",
                    "stream-json",
                    "--output-format",
                    "stream-json",
                    "--verbose",
                ],
                cwd=project,
                env=environment,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            assert self.process.stdin and self.process.stdout
            self._input, self._output = self.process.stdin, self.process.stdout
            threading.Thread(target=self._read, daemon=True).start()
        self.record = wait_until(
            self._started, 60, lambda: f"Claude Code did not start:\n{self.screen()}"
        )
        self.session_id = self.record["input"]["session_id"]
        self.transcript = Path(self.record["input"]["transcript_path"])
        self.socket = self.record["env"]["CLAUDE_CODE_MESSAGING_SOCKET"]
        self.token = self.record["env"]["CLAUDE_CODE_MESSAGING_TOKEN"]

    def _drain(self):
        while True:
            try:
                chunk = os.read(self._terminal, 65536)
            except OSError:
                return
            if not chunk:
                return
            self.output += chunk

    def _read(self):
        for line in self._output:
            self.output += line

    def _started(self):
        if self.process.poll() is not None:
            raise AssertionError(
                f"Claude Code exited with {self.process.returncode}:\n{self.screen()}"
            )
        try:
            return json.loads(self.record_path.read_text())
        except FileNotFoundError:
            return None

    def screen(self) -> str:
        return bytes(self.output[-4000:]).decode(errors="replace")

    def events(self) -> list[dict]:
        """The headless session's stream-json output."""
        events = []
        for line in bytes(self.output).splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                continue
        return events

    def press(self, keys: bytes):
        """Press keys in the interactive session."""
        os.write(self._terminal, keys)

    def prompt(self, text: str, timeout=60):
        """Take one headless user turn and wait for its result."""
        finished = len([e for e in self.events() if e.get("type") == "result"])
        line = {"type": "user", "message": {"role": "user", "content": text}}
        self._input.write(json.dumps(line).encode() + b"\n")
        self._input.flush()
        wait_until(
            lambda: (
                len([e for e in self.events() if e.get("type") == "result"]) > finished
            ),
            timeout,
            lambda: f"The turn did not finish:\n{self.screen()}",
        )

    def entries(self) -> list[dict]:
        if not self.transcript.exists():
            return []
        entries = []
        for line in self.transcript.read_bytes().splitlines():
            try:
                entries.append(json.loads(line))
            except ValueError:
                continue  # A line still being written.
        return entries

    def environment(self) -> dict[str, str]:
        """What a process launched from this session inherits."""
        return {name: value for name, value in self.record["env"].items() if value}

    def close(self):
        # A headless session ends with its input; an interactive one never does.
        if self.interactive:
            self.process.terminate()
        else:
            self._input.close()
        try:
            self.process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        if self.interactive:
            os.close(self._terminal)
