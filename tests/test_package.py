"""Exercise the wheel through its installed command, outside the source tree."""

import fcntl
import json
import os
import plistlib
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import pytest

from walkaway.codex import connect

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
def offline_provider():
    class RejectRequest(BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_error(
                400, "Model intentionally unavailable in compatibility test"
            )

    with HTTPServer(("127.0.0.1", 0), RejectRequest) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1"
        finally:
            server.shutdown()
            worker.join()


@pytest.mark.skipif(
    not os.environ.get("WALKAWAY_TEST_CODEX"),
    reason="Set WALKAWAY_TEST_CODEX to an absolute Codex release binary",
)
def test_installed_command_with_stable_codex(
    setup_installed_monitor, tmp_path, monkeypatch, offline_provider
):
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
                event["thread_id"]
                for event in events
                if event["type"] == "thread.started"
            ]
            assert len(threads) == 1, (seed.stdout, seed.stderr)
            (thread_id,) = threads
            with connect(Path(info["socketPath"])) as call:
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
        finally:
            subprocess.run([*daemon, "stop"], timeout=30, check=True)
