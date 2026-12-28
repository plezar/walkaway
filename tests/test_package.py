"""Exercise the wheel through its installed command, outside the source tree."""

import fcntl
import json
import os
import plistlib
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import pytest
from real_claude import ClaudeCode, LoopbackAnthropic, wait_until

from walkaway import claude, codex, lifecycle
from walkaway.codex import RPCError, connect, text_input

pytest_plugins = ["test_cli"]


@pytest.fixture
def installed_python(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path / "dist"), str(root)],
        check=True,
        capture_output=True,
    )
    environment = tmp_path / "tool"
    subprocess.run(
        ["uv", "venv", "--python", sys.executable, str(environment)],
        check=True,
        capture_output=True,
    )
    (wheel,) = (tmp_path / "dist").glob("*.whl")
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(environment / "bin/python"),
            str(wheel),
        ],
        check=True,
        capture_output=True,
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.setenv("PATH", f"{environment / 'bin'}:{os.environ['PATH']}")
    return environment / "bin/python"


@pytest.fixture
def setup_installed_monitor(installed_python, tmp_path):
    launchctl = tmp_path / "launchctl"
    launchctl.write_text("""#!/bin/sh
case "$1" in
  print) test -f loaded ;;
  bootstrap) touch loaded; echo bootstrap >> service-events ;;
  bootout) rm -f loaded; echo bootout >> service-events ;;
esac
""")
    launchctl.chmod(0o700)
    driver = """
import subprocess
import sys
from walkaway.cli import main
run = subprocess.run
launchctl = sys.argv[1]
def platform_run(argv, **kwargs):
    if argv[0] == '/bin/launchctl':
        argv = [launchctl, *argv[1:]]
    return run(argv, **kwargs)
subprocess.run = platform_run
sys.platform = 'darwin'
sys.argv = ['walkaway', 'setup']
main()
"""

    def setup():
        return json.loads(
            subprocess.check_output(
                [str(installed_python), "-c", driver, str(launchctl)], text=True
            )
        )

    return setup


def test_installed_command(cli, installed_python, setup_installed_monitor, tmp_path):
    # Setup reaches the installed CLI and reports a missing prerequisite.
    original_codex = (tmp_path / "codex").read_text()
    (tmp_path / "codex").write_text(
        "#!/bin/sh\necho 'Codex daemon unavailable' >&2\nexit 1\n"
    )
    setup = subprocess.run(
        ["walkaway", "setup"], check=False, capture_output=True, text=True
    )
    assert setup.returncode != 0
    assert "Walkaway setup failed" in setup.stderr
    (tmp_path / "codex").write_text(original_codex)
    setup_results = [setup_installed_monitor() for _ in range(2)]
    assert setup_results[0] == setup_results[1]
    assert setup_results[0]["monitor"].startswith("io.walkaway.monitor.")
    assert Path(setup_results[0]["log"]) == tmp_path / "monitor.log"
    assert (tmp_path / "service-events").read_text() == "bootstrap\n"
    (config,) = (tmp_path / "Library/LaunchAgents").glob("*.plist")
    assert plistlib.loads(config.read_bytes())["ProgramArguments"] == [
        str(installed_python),
        "-I",
        "-m",
        "walkaway",
        "monitor",
    ]
    assert cli("status") == []
    job = cli("run", "--", "/bin/sh", "-c", "pwd; printf 'installed-output\\n'")
    assert_completed_job(cli, job, tmp_path)


def test_claude_setup_without_codex_daemon(
    cli, installed_python, setup_installed_monitor, tmp_path, monkeypatch
):
    monkeypatch.delenv("CODEX_THREAD_ID")
    monkeypatch.setenv("CLAUDECODE", "1")
    (tmp_path / "codex").write_text("#!/bin/sh\nexit 1\n")
    result = setup_installed_monitor()
    assert result["monitor"].startswith("io.walkaway.monitor.")
    assert (tmp_path / "service-events").read_text() == "bootstrap\n"
    assert setup_installed_monitor() == result


def test_claude_setup_preserves_existing_codex_environment(
    cli, installed_python, setup_installed_monitor, tmp_path, monkeypatch
):
    initial = setup_installed_monitor()
    (config,) = (tmp_path / "Library/LaunchAgents").glob("*.plist")
    old_env = plistlib.loads(config.read_bytes())["EnvironmentVariables"]
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.delenv("CODEX_THREAD_ID")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "other"))
    monkeypatch.setenv("PATH", str(tmp_path / "claude-bin"))
    assert setup_installed_monitor() == initial
    new_env = plistlib.loads(config.read_bytes())["EnvironmentVariables"]
    assert new_env["CODEX_HOME"] == old_env["CODEX_HOME"]
    assert set(old_env["PATH"].split(os.pathsep)) <= set(
        new_env["PATH"].split(os.pathsep)
    )


def installed_cli(*args):
    return json.loads(subprocess.check_output(["walkaway", *args], timeout=30))


def assert_completed_job(cli, job, tmp_path):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        (saved,) = cli("status")
        if saved["state"] == "succeeded":
            break
        time.sleep(0.05)
    assert saved["state"] == "succeeded"
    assert saved["exit_code"] == 0
    assert Path(saved["stdout"]).read_text() == f"{tmp_path}\ninstalled-output\n"
    assert saved["id"] == job["id"]


@pytest.fixture
def offline_provider(request):
    class ModelRequest(BaseHTTPRequestHandler):
        def do_POST(self):
            if getattr(request, "param", "reject") == "reject":
                self.send_error(
                    400, "Model intentionally unavailable in compatibility test"
                )
                return
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            message = {
                "type": "message",
                "id": "m1",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "OK"}],
            }
            for event in [
                {"type": "response.created", "response": {"id": "r1"}},
                {"type": "response.output_item.done", "item": message},
                {
                    "type": "response.completed",
                    "response": {"id": "r1", "status": "completed", "output": []},
                },
            ]:
                self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())

    with HTTPServer(("127.0.0.1", 0), ModelRequest) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1"
        finally:
            server.shutdown()
            worker.join()


@pytest.fixture
def installed_daemon(setup_installed_monitor, tmp_path, monkeypatch, offline_provider):
    if not os.environ.get("WALKAWAY_TEST_CODEX"):
        pytest.skip("Set WALKAWAY_TEST_CODEX to an absolute Codex release binary")
    codex = Path(os.environ["WALKAWAY_TEST_CODEX"])
    assert codex.is_absolute() and codex.name == "codex" and codex.is_file()
    monkeypatch.setenv("PATH", f"{codex.parent}:{os.environ['PATH']}")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("WALKAWAY_HOME", str(tmp_path))
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    # Keep the real daemon's Unix socket address within the macOS length limit.
    with TemporaryDirectory(prefix="wa-", dir="/tmp") as directory:
        monkeypatch.setenv("CODEX_HOME", directory)
        daemon_state = Path(directory) / "app-server-daemon"
        daemon_state.mkdir()
        # Keep the daemon pinned to the release under test, including during teardown.
        (daemon_state / "settings.json").write_text(
            json.dumps({"updater": {"autoUpdateEnabled": False}})
        )
        (Path(directory) / "config.toml").write_text(f"""
model_provider = "fixture"
[features]
plugins = false
apps = false
[model_providers.fixture]
name = "Offline test provider"
base_url = "{offline_provider}"
request_max_retries = 0
stream_max_retries = 0
""")
        daemon = [str(codex), "app-server", "daemon"]
        cli_version = subprocess.check_output([codex, "--version"], text=True).split()[
            -1
        ]
        try:
            setup_installed_monitor()
            info = json.loads(subprocess.check_output([*daemon, "version"], timeout=15))
            print(f"Codex CLI {cli_version}; daemon {info['appServerVersion']}")
            assert info["appServerVersion"] == cli_version
            yield Path(info["socketPath"])
        finally:
            subprocess.run([*daemon, "stop"], timeout=30, check=True)


def test_installed_command_with_stable_codex(installed_daemon, tmp_path, monkeypatch):
    codex = Path(os.environ["WALKAWAY_TEST_CODEX"])
    # The model call fails offline, but Codex persists the user turn.
    seed = subprocess.run(
        [codex, "exec", "--skip-git-repo-check", "--json", "Walkaway fixture"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    events = [json.loads(line) for line in seed.stdout.splitlines()]
    threads = [
        event["thread_id"] for event in events if event["type"] == "thread.started"
    ]
    assert len(threads) == 1, (seed.stdout, seed.stderr)
    (thread_id,) = threads
    with connect(installed_daemon) as call:
        call("thread/resume", threadId=thread_id, excludeTurns=True)
    monkeypatch.setenv("CODEX_THREAD_ID", thread_id)
    assert installed_cli("status") == []
    # Hold the monitor lock as in the CLI fixture. Real launchd and
    # Wake-up delivery belong to the interactive host smoke.
    with (tmp_path / "monitor.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        job = installed_cli(
            "run",
            "--wake-on",
            "failure-only",
            "--",
            "/bin/sh",
            "-c",
            "pwd; printf 'installed-output\\n'",
        )
        assert_completed_job(installed_cli, job, tmp_path)


@contextmanager
def desktop_server(binary):
    root = Path(os.environ["CODEX_HOME"])
    socket = root / "desktop.sock"
    socket.unlink(missing_ok=True)
    with subprocess.Popen(
        [binary, "app-server", "--listen", f"unix://{socket}"],
        cwd=root,
        stdin=subprocess.DEVNULL,
    ) as process:
        try:
            wait_until(socket.exists, 10, "Desktop server did not start")
            with connect(socket, experimental=True) as call:
                yield call
        finally:
            process.terminate()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()


@pytest.mark.skipif(
    not os.environ.get("WALKAWAY_TEST_DESKTOP"),
    reason="Set WALKAWAY_TEST_DESKTOP to the Codex Desktop runtime binary",
)
@pytest.mark.parametrize("offline_provider", ["respond"], indirect=True)
@pytest.mark.parametrize("exit_before_pickup", [False, True])
def test_installed_desktop_pickup(
    installed_daemon, tmp_path, monkeypatch, exit_before_pickup
):
    desktop = Path(os.environ["WALKAWAY_TEST_DESKTOP"])
    print(subprocess.check_output([desktop, "--version"], text=True).strip())
    monkeypatch.setenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")
    with connect(installed_daemon, experimental=True) as daemon, ExitStack() as owner:
        app = owner.enter_context(desktop_server(desktop))
        seed = app(
            "thread/start",
            cwd=str(tmp_path),
            approvalPolicy="never",
            sandbox="read-only",
        )
        thread = seed["thread"]["id"]
        monkeypatch.setenv("CODEX_THREAD_ID", thread)
        app("turn/start", threadId=thread, input=text_input("Seed the conversation"))

        def status(call, target):
            return call("thread/read", threadId=target)["thread"]["status"]["type"]

        wait_until(lambda: status(app, thread) == "idle", 15, "Seed turn failed")
        with pytest.raises(RPCError, match="already has an active writer"):
            daemon("thread/resume", threadId=thread, excludeTurns=True)
        with (tmp_path / "monitor.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            job = installed_cli("run", "--label", "Desktop test", "--", "true")
            assert job["codex_backend"] == "desktop"
            wait_until(
                lambda: installed_cli("status")[0]["state"] == "succeeded",
                10,
                "Job failed",
            )
        monkeypatch.delenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE")
        monkeypatch.delenv("CODEX_THREAD_ID")
        [saved] = installed_cli("monitor", "--once")
        wake = saved["wake_up"]
        assert wake["state"] == "queued" and "error" not in wake
        if exit_before_pickup:
            owner.close()
            [entry] = daemon("thread/queue/list", threadId=thread)["data"]
            assert entry["id"] == wake["submission_id"]
            control = daemon("thread/start", cwd=str(tmp_path))["thread"]["id"]
            daemon("thread/unsubscribe", threadId=control)
            installed_cli("monitor", "--once")
            wait_until(
                lambda: (
                    status(daemon, thread) == "notLoaded"
                    and not daemon("thread/queue/list", threadId=thread)["data"]
                ),
                10,
                "Writer held after pickup",
            )
            assert status(daemon, control) == "idle"
            # Inspect the actual daemon turn before Desktop can restore its settings.
            rollout = daemon("thread/read", threadId=thread)["thread"]["path"]
            contexts = [
                row["payload"]
                for line in Path(rollout).read_text().splitlines()
                if (row := json.loads(line))["type"] == "turn_context"
            ]
            assert len(contexts) >= 2
            assert contexts[-1]["approval_policy"] == "never"
            assert contexts[-1]["sandbox_policy"]["type"] == "read-only"
            app = owner.enter_context(desktop_server(desktop))
            reopened = app("thread/resume", threadId=thread, excludeTurns=True)
            for field in ("sandbox", "approvalPolicy"):
                assert reopened[field] == seed[field]
        wait_until(
            lambda: (
                not app("thread/queue/list", threadId=thread)["data"]
                and status(app, thread) == "idle"
            ),
            15,
            "Desktop did not pick up the Wake-up",
        )
        turns = app("thread/turns/list", threadId=thread, limit=10)["data"]
        assert len(turns) == 2
        [pickup] = [
            turn
            for turn in turns
            if any(
                text.startswith(lifecycle.wake_up_marker(wake["id"]))
                for text in codex.user_texts(turn)
            )
        ]
        assert pickup["status"] == "completed"
        if exit_before_pickup:
            assert contexts[-1]["turn_id"] == pickup["id"]
        [done] = installed_cli("monitor", "--once")
        assert done["wake_up"]["state"] == "delivered"
        assert done["wake_up"]["turn_id"] == pickup["id"]
        assert installed_cli("monitor", "--once") == [done]


@pytest.fixture
def claude_release():
    binary = Path(os.environ["WALKAWAY_TEST_CLAUDE"])
    assert binary.is_absolute() and binary.name == "claude" and binary.is_file()
    version = subprocess.check_output([binary, "--version"], text=True).split()[0]
    print(f"Claude Code {version}")
    return binary


@pytest.fixture
def loopback_anthropic():
    api = LoopbackAnthropic()
    try:
        yield api
    finally:
        api.close()


def marker_entries(session, marker):
    """The transcript entries carrying the marker, by kind."""
    enqueued, delivered = [], []
    for entry in session.entries():
        if (
            entry.get("type") == "queue-operation"
            and entry.get("operation") == "enqueue"
            and str(entry.get("content", "")).startswith(marker)
        ):
            enqueued.append(entry)
        # An idle session starts a turn with it, a busy one attaches it.
        elif entry.get("type") in ("user", "attachment") and marker in json.dumps(
            entry
        ):
            delivered.append(entry)
    return enqueued, delivered


needs_claude = pytest.mark.skipif(
    not os.environ.get("WALKAWAY_TEST_CLAUDE"),
    reason="Set WALKAWAY_TEST_CLAUDE to an absolute Claude Code release binary",
)


@needs_claude
def test_installed_command_with_stable_claude_code(
    cli,
    installed_python,
    setup_installed_monitor,
    tmp_path,
    monkeypatch,
    claude_release,
    loopback_anthropic,
):
    monkeypatch.delenv("CODEX_THREAD_ID")
    setup_installed_monitor()
    # Keep Claude Code's state out of Walkaway's home, where job records live.
    home = tmp_path / "claude-home"
    home.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    session = ClaudeCode(claude_release, home, tmp_path / "project", loopback_anthropic)
    try:
        # A session hands off work after it has taken a turn.
        session.prompt("Walkaway fixture")
        for name, value in session.environment().items():
            monkeypatch.setenv(name, value)
        # Hold the monitor lock as in the CLI fixture; the test sends the
        # Wake-up itself below, in place of launchd's monitor.
        with (tmp_path / "monitor.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            job = installed_cli(
                "run", "--", "/bin/sh", "-c", "pwd; printf 'installed-output\\n'"
            )
            assert (job["host"], job["session"]) == ("claude", session.session_id)
            assert_completed_job(installed_cli, job, tmp_path)

        def delivered():
            [checked] = installed_cli("monitor", "--once")
            return checked if checked["wake_up"]["state"] == "delivered" else None

        woken = wait_until(delivered, 30, lambda: session.screen())
        marker = lifecycle.wake_up_marker(woken["wake_up"]["id"])
        enqueued, _ = marker_entries(session, marker)
        assert len(enqueued) == 1
        assert enqueued[0]["content"] == (f"{marker} Local job {job['id']} succeeded.")
        wait_until(
            lambda: loopback_anthropic.saw(marker),
            30,
            "The session did not start a turn with the Wake-up",
        )
        assert installed_cli("monitor", "--once") == [woken]
        assert len(marker_entries(session, marker)[0]) == 1
    finally:
        session.close()


HELD_WINDOW = 15


def walkaway_confirms(session, marker):
    """Whether Walkaway would count the message as delivered."""
    return session.transcript.exists() and claude.transcript_has(
        session.transcript, marker
    )


def watch_held(session, marker):
    deadline = time.monotonic() + HELD_WINDOW
    while time.monotonic() < deadline:
        if marker_entries(session, marker)[1]:
            return "delivered"
        time.sleep(0.2)
    return "enqueued, not delivered" if walkaway_confirms(session, marker) else "held"


@needs_claude
@pytest.mark.parametrize(
    ("receiver", "interactive", "args", "settings"),
    [
        ("bypass-permissions", True, ["--dangerously-skip-permissions"], None),
        ("standing hold", False, [], {"crossSessionInbound": "hold"}),
    ],
)
def test_held_message_writes_no_enqueue_entry(
    tmp_path, claude_release, loopback_anthropic, receiver, interactive, args, settings
):
    """Whether a held Wake-up reaches the transcript as enqueue before approval.

    Walkaway confirms delivery from the enqueue entry (ADR 0002). If Claude
    Code wrote it for a message it still holds, confirmation would have to
    look for a later entry instead.
    """
    home = tmp_path / "home"
    home.mkdir()
    session = ClaudeCode(
        claude_release,
        home,
        tmp_path / "project",
        loopback_anthropic,
        args=args,
        interactive=interactive,
        settings=settings,
    )
    try:
        wake_id = "compatibility-probe"
        marker = lifecycle.wake_up_marker(wake_id)
        with claude.connect(session.socket) as connection:
            claude.send(
                connection,
                session.token,
                lifecycle.wake_up_message(wake_id, "Local job probe", "succeeded"),
            )
        before = watch_held(session, marker)
        observation = {
            "delivered": "not held; delivered at once",
            "held": "held, with no enqueue entry",
            "enqueued, not delivered": "held AFTER writing enqueue",
        }[before]
        if before == "held" and interactive:
            # Choose "Deliver this message to Claude" in the hold dialog.
            wait_until(
                lambda: b"Deliver" in session.output,
                15,
                lambda: f"No hold dialog:\n{session.screen()}",
            )
            session.press(b"\x1b[B")
            time.sleep(0.5)
            session.press(b"\r")
            after = watch_held(session, marker)
            observation += (
                "; approved, then enqueued and delivered"
                if after == "delivered" and walkaway_confirms(session, marker)
                else f"; approved, then {after}"
            )
        observation = f"{receiver} receiver: {observation}"
        print(observation)
        if path := os.environ.get("WALKAWAY_CLAUDE_OBSERVATIONS"):
            with open(path, "a") as out:
                out.write(f"- {observation}\n")
        assert before != "enqueued, not delivered", (
            "Claude Code records a held message as enqueued before it is "
            "approved. Confirm Wake-ups from a later transcript entry instead."
        )
        if before == "held" and interactive:
            assert after == "delivered" and walkaway_confirms(session, marker), (
                "An approved Wake-up was not confirmed from the transcript:\n"
                + session.screen()
            )
        if settings:
            assert before == "held", session.screen()
    finally:
        session.close()


@needs_claude
def test_installed_command_follows_real_background_fork(
    cli,
    installed_python,
    setup_installed_monitor,
    tmp_path,
    monkeypatch,
    claude_release,
    loopback_anthropic,
):
    monkeypatch.delenv("CODEX_THREAD_ID")
    setup_installed_monitor()
    home = tmp_path / "claude-home"
    home.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    session = ClaudeCode(
        claude_release,
        home,
        tmp_path / "project",
        loopback_anthropic,
        interactive=True,
        settings={"crossSessionInbound": "accept"},
    )
    fork = None
    try:
        session.press(b"Walkaway fixture")
        session.press(b"\r")
        wait_until(
            lambda: loopback_anthropic.saw("Walkaway fixture"), 30, session.screen
        )
        wait_until(lambda: b"ok" in session.output, 30, session.screen)
        for name, value in session.environment().items():
            monkeypatch.setenv(name, value)
        with (tmp_path / "monitor.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            job = installed_cli("run", "--", "true")
            wait_until(
                lambda: installed_cli("status")[0]["state"] == "succeeded",
                10,
                "Local job did not finish",
            )
        session.press(b"/bg")
        time.sleep(0.5)
        session.press(b"\r")

        def fork_started():
            record = json.loads(session.record_path.read_text())
            if record["input"]["source"] == "fork":
                return record
            return None

        fork = wait_until(fork_started, 45, session.screen)
        fork_id = fork["input"]["session_id"]
        assert fork_id != session.session_id
        subprocess.run(
            ["walkaway", "session-start"],
            input=json.dumps(fork["input"]),
            text=True,
            check=True,
            env={**os.environ, **{k: v for k, v in fork["env"].items() if v}},
            timeout=30,
        )
        [woken] = installed_cli("status")
        assert woken["wake_up"]["state"] == "delivered"
        assert woken["wake_up"]["turn_id"] == fork_id
        marker = lifecycle.wake_up_marker(woken["wake_up"]["id"])
        wait_until(lambda: loopback_anthropic.saw(marker), 30, session.screen)
        assert installed_cli("monitor", "--once") == [woken]
        assert job["id"] == woken["id"]
    finally:
        session.close()
        if fork:
            # Background processes outlive the interactive terminal.
            subprocess.run(
                [str(claude_release), "stop", fork["input"]["session_id"][:8]],
                env={**os.environ, "HOME": str(home)},
                capture_output=True,
                timeout=15,
                check=False,
            )
