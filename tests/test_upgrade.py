"""Exercise plugin upgrades through the CLI with isolated service boundaries."""

import json
import os
import plistlib
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from threading import Thread

import pytest
from test_cli import idle_daemon_responder
from websockets.sync.server import unix_serve

pytest_plugins = ["test_cli"]

RELEASE = json.loads(
    (Path(__file__).resolve().parents[1] / ".codex-plugin/runtime.json").read_text()
)
TARGET_VERSION = RELEASE["version"]


@pytest.fixture
def deploy(cli, tmp_path):
    driver = """
import subprocess
import sys
from walkaway.cli import main
run = subprocess.run
def platform_run(argv, **kwargs):
    if argv[0] == '/bin/launchctl':
        argv = ['./launchctl', *argv[1:]]
    return run(argv, **kwargs)
subprocess.run = platform_run
sys.platform = 'darwin'
sys.argv = ['walkaway', 'setup', *sys.argv[1:]]
main()
"""
    (tmp_path / "launchctl").write_text("#!/bin/sh\nexit 1\n")
    (tmp_path / "launchctl").chmod(0o700)
    (tmp_path / "bin").mkdir()
    old_bin = tmp_path / "old-bin"
    old_bin.mkdir()
    python = shlex.quote(sys.executable)
    (old_bin / "python").write_text(
        f"""#!/bin/sh
if [ "$2" = "-c" ]; then
    printf '0.1.0\n'
else
    exec {python} "$@"
fi
"""
    )
    (old_bin / "python").chmod(0o700)
    (old_bin / "walkaway").write_text(f'#!/bin/sh\nexec {python} -I -m walkaway "$@"\n')
    (old_bin / "walkaway").chmod(0o700)
    (tmp_path / "bin/walkaway").symlink_to(old_bin / "walkaway")

    def setup(*compatible, repair=False, check=True):
        manifest = {
            "compatible": list(compatible),
            "version": TARGET_VERSION,
            "source": RELEASE["source"],
        }
        Path("bin/release.json").write_text(json.dumps(manifest))
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                driver,
                "--deployment",
                "bin/release.json",
                "--bin-dir",
                "bin",
                *(["--repair"] if repair else []),
            ],
            check=False,
            capture_output=True,
            text=True,
        )

        if check:
            assert result.returncode == 0, result.stderr
        return result

    return setup


@pytest.mark.parametrize(
    ("compatible", "action"),
    [(True, "reuse"), (False, "ordinary execution and polling")],
)
def test_busy_runtime_defers_upgrade(deploy, cli, compatible, action):
    job = {
        "id": "watch",
        "state": "watching",
        "kind": "watch",
        "wake_up": None,
    }
    Path("watch.json").write_text(json.dumps(job))
    result = json.loads(
        deploy(
            TARGET_VERSION, *(["0.1.0"] if compatible else []), repair=compatible
        ).stdout
    )
    assert result["status"] == "deferred"
    assert result["installed_version"] == "0.1.0"
    assert result["target_version"] == TARGET_VERSION
    assert result["outstanding"] == ["watch"]
    assert action in result["guidance"]
    assert cli("status") == [job]
    assert Path("bin/walkaway").resolve() == Path("old-bin/walkaway").resolve()


@pytest.mark.parametrize(
    ("state", "wake", "policy"),
    [
        ("running", "delivered", True),
        ("succeeded", None, True),
        ("succeeded", "pending", False),
        ("succeeded", "uncertain", False),
        ("condition-met", "uncertain", True),
        ("uncertain", None, False),
    ],
)
def test_other_outstanding_work_also_defers_upgrade(deploy, state, wake, policy):
    job = {
        "id": "saved",
        "state": state,
        "wake_up": {"id": "original-wake", "state": wake} if wake else None,
    }
    if policy:
        job["policy_executable"] = "/old-project/rendezvous"
    Path("saved.json").write_text(json.dumps(job))
    result = json.loads(deploy(TARGET_VERSION).stdout)
    assert result["status"] == "deferred"
    assert result["outstanding"] == ["saved"]
    assert json.loads(Path("saved.json").read_text()) == job


@pytest.fixture(scope="module")
def release_wheel(tmp_path_factory):
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / ".codex-plugin/runtime.json").read_text())
    plugin = json.loads((root / ".codex-plugin/plugin.json").read_text())
    assert manifest["version"] == plugin["version"]
    directory = tmp_path_factory.mktemp("wheel")
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(directory), str(root)],
        check=True,
        capture_output=True,
    )
    (wheel,) = directory.glob("*.whl")
    return wheel


@pytest.fixture
def controlled_services(deploy, release_wheel, tmp_path, monkeypatch):
    # Substitute the pinned GitHub download with a wheel. uv still creates
    # and installs into an actual persistent tool environment.
    uv = shlex.quote(str(shutil.which("uv")))
    wheel = shlex.quote(str(release_wheel))
    (tmp_path / "uv").write_text(
        f"""#!/bin/sh
set -eu
test "$*" = 'tool install --python >=3.12 --from {RELEASE["source"]} walkaway'
exec {uv} tool install --python '>=3.12' --from {wheel} walkaway
"""
    )
    (tmp_path / "uv").chmod(0o700)
    launchctl = tmp_path / "launchctl"
    launchctl.write_text(
        f"""#!{sys.executable}
import os
import plistlib
import signal
import subprocess
import sys
from pathlib import Path

pid = Path("monitor.pid")
action = sys.argv[1]
if action == "print":
    sys.exit(0 if pid.exists() else 1)
if action == "bootout":
    if not pid.exists():
        sys.exit(1)
    os.kill(int(pid.read_text()), signal.SIGTERM)
    pid.unlink()
    sys.exit(0)
assert action == "bootstrap" and not pid.exists()
agent = plistlib.loads(Path(sys.argv[3]).read_bytes())
command = agent["ProgramArguments"]
if "runtimes" in command[0] and Path("fail-start").exists():
    sys.exit(1)
env = {{**os.environ, **agent["EnvironmentVariables"]}}
with open(agent["StandardOutPath"], "ab") as log:
    process = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL,
                               stdout=log, stderr=log, start_new_session=True)
pid.write_text(str(process.pid))
"""
    )
    monkeypatch.delenv("PYTHONPATH", raising=False)
    try:
        yield launchctl
    finally:
        if Path("monitor.pid").exists():
            subprocess.run([launchctl, "bootout"], check=True)


def test_compatible_cli_is_retained_without_repair(deploy, controlled_services):
    initial = json.loads(deploy("0.1.0", TARGET_VERSION).stdout)
    pid = Path("monitor.pid").read_text()
    repeated = json.loads(deploy("0.1.0", TARGET_VERSION).stdout)
    assert initial == repeated
    assert initial["status"] == "reused"
    assert initial["installed_version"] == "0.1.0"
    assert Path("monitor.pid").read_text() == pid
    assert not Path("bin/.walkaway-runtimes").exists()


def test_eligible_upgrade_aligns_installed_command_and_monitor(
    deploy, controlled_services, tmp_path
):
    initial = json.loads(deploy("0.1.0", TARGET_VERSION).stdout)
    previous_pid = Path("monitor.pid").read_text()
    policy = tmp_path / "old-policy"
    policy.write_text("#!/bin/sh\ntest -s evidence.txt\n")
    policy.chmod(0o700)
    evidence = tmp_path / "evidence.txt"
    evidence.write_text("saved result\n")
    job = {
        "id": "saved",
        "kind": "local",
        "state": "succeeded",
        "thread": "original",
        "codex_backend": "daemon",
        "policy": [],
        "policy_executable": str(policy),
        "policy_cwd": str(tmp_path),
        "stdout": str(evidence),
        "exit_code": 0,
        "wake_up": {"id": "original-wake", "state": "delivered", "turn_id": "old-turn"},
    }
    Path("saved.json").write_text(json.dumps(job))
    result = json.loads(deploy(TARGET_VERSION).stdout)
    assert result["status"] == "aligned"
    assert result["installed_version"] == TARGET_VERSION
    assert result["monitor"] == initial["monitor"]
    pid = Path("monitor.pid").read_text()
    assert pid != previous_pid
    (plist,) = Path("Library/LaunchAgents").glob("*.plist")
    agent = plistlib.loads(plist.read_bytes())
    command = Path("bin/walkaway").resolve()
    assert command.is_relative_to(tmp_path / "bin/.walkaway-runtimes")
    assert agent["ProgramArguments"][0] == str(command.with_name("python"))
    assert agent["EnvironmentVariables"]["CODEX_HOME"] == os.environ["CODEX_HOME"]
    assert json.loads(subprocess.check_output([command, "status"])) == [job]
    assert Path(job["stdout"]).read_text() == "saved result\n"
    assert json.loads(deploy(TARGET_VERSION).stdout)["status"] == "reused"
    assert Path("monitor.pid").read_text() == pid

    # Resume a saved policy and deliver its Wake-up with the installed CLI.
    subprocess.run([controlled_services, "bootout"], check=True)
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import fcntl
with open('monitor.lock', 'a') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
""",
        ],
        check=True,
        timeout=5,
    )
    job["wake_up"] = None
    Path("saved.json").write_text(json.dumps(job))
    turns = []
    with unix_serve(
        idle_daemon_responder(turns, "recovered-turn", drop_reply=True), "daemon.sock"
    ) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        [uncertain] = json.loads(
            subprocess.check_output([command, "monitor", "--once"])
        )
        assert uncertain["wake_up"]["state"] == "uncertain"
        [saved] = json.loads(subprocess.check_output([command, "monitor", "--once"]))
        assert saved["wake_up"]["id"] == uncertain["wake_up"]["id"]
        assert json.loads(subprocess.check_output([command, "monitor", "--once"])) == [
            saved
        ]
    assert saved["wake_up"]["state"] == "delivered"
    assert saved["wake_up"]["turn_id"] == "recovered-turn"
    assert len(turns) == 1


def test_failed_activation_restores_previous_monitor_and_command(
    deploy, controlled_services
):
    initial = json.loads(deploy("0.1.0", TARGET_VERSION).stdout)
    (plist,) = Path("Library/LaunchAgents").glob("*.plist")
    previous = plist.read_bytes()
    Path("fail-start").touch()
    result = deploy(TARGET_VERSION, check=False)
    assert result.returncode != 0
    assert "Walkaway setup failed" in result.stderr
    assert "monitor.log" in result.stderr
    assert plist.read_bytes() == previous
    assert Path("bin/walkaway").resolve() == Path("old-bin/walkaway").resolve()
    assert json.loads(deploy("0.1.0", TARGET_VERSION).stdout) == initial


def test_busy_home_can_reuse_its_monitor_runtime_when_public_command_has_changed(
    deploy, controlled_services, tmp_path
):
    json.loads(deploy("0.1.0", TARGET_VERSION).stdout)
    command = tmp_path / "other-bin/walkaway"
    command.parent.mkdir()
    command.touch(mode=0o700)
    interpreter = command.with_name("python")
    interpreter.write_text(f"#!/bin/sh\nprintf '{TARGET_VERSION}\\n'\n")
    interpreter.chmod(0o700)
    public = Path("bin/walkaway")
    public.unlink()
    public.symlink_to(command)
    Path("saved.json").write_text(
        json.dumps(
            {
                "id": "saved",
                "kind": "watch",
                "state": "watching",
                "wake_up": None,
            }
        )
    )

    result = json.loads(deploy("0.1.0", TARGET_VERSION).stdout)
    assert result["status"] == "deferred"
    assert result["outstanding"] == ["saved"]
    assert result["installed_version"] == "0.1.0"
    assert Path(result["installed_command"]) == tmp_path / "old-bin/walkaway"
    assert public.resolve() == command
