import fcntl
import hashlib
import os
import plistlib
import subprocess
import sys
from pathlib import Path

from . import codex


def codex_home():
    return str(Path(os.getenv("CODEX_HOME", "~/.codex")).expanduser().resolve())


def launch_agent(home):
    suffix = hashlib.sha256(os.fsencode(home.resolve())).hexdigest()[:12]
    label = f"io.walkaway.monitor.{suffix}"
    return label, Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"


def monitor_running(home):
    with (home / "monitor.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


def install(home):
    if sys.platform != "darwin":
        raise ValueError("Walkaway setup requires macOS")
    with (home / "setup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _install(home)


def _install(home):
    label, path = launch_agent(home)
    domain = f"gui/{os.getuid()}"
    launchctl = "/bin/launchctl"
    target = f"{domain}/{label}"
    loaded = (
        subprocess.run(
            [launchctl, "print", target], check=False, capture_output=True, timeout=10
        ).returncode
        == 0
    )
    if not loaded and monitor_running(home):
        raise ValueError("Stop the existing Walkaway monitor before running setup")

    codex.daemon_socket(start=True)

    environment = {
        "PATH": os.getenv("PATH", os.defpath),
        "CODEX_HOME": codex_home(),
        "WALKAWAY_HOME": str(home),
    }
    agent = {
        "Label": label,
        "ProgramArguments": [sys.executable, "-m", "walkaway", "monitor"],
        "EnvironmentVariables": environment,
        "KeepAlive": True,
        "StandardOutPath": str(home / "monitor.log"),
        "StandardErrorPath": str(home / "monitor.log"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    data = plistlib.dumps(agent)
    previous = path.read_bytes() if path.exists() else None
    bootstrap = [launchctl, "bootstrap", domain, str(path)]
    if previous != data:
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes(data)
        try:
            if loaded:
                subprocess.run([launchctl, "bootout", target], check=True, timeout=15)
            try:
                temporary.replace(path)
                subprocess.run(bootstrap, check=True, timeout=15)
            except (OSError, subprocess.SubprocessError):
                if previous is not None:
                    temporary.write_bytes(previous)
                    temporary.replace(path)
                else:
                    path.unlink(missing_ok=True)
                if loaded:
                    subprocess.run(bootstrap, check=True, timeout=15)
                raise
        finally:
            temporary.unlink(missing_ok=True)
    elif not loaded:
        subprocess.run(bootstrap, check=True, timeout=15)
    return {"monitor": label, "log": agent["StandardErrorPath"]}


def require_monitor(home):
    _, path = launch_agent(home)
    if not path.is_file():
        raise ValueError(
            "Run walkaway setup to enable Wake-ups from regular Codex sessions"
        )
    with path.open("rb") as config:
        installed_home = plistlib.load(config)["EnvironmentVariables"]["CODEX_HOME"]
    if installed_home != codex_home():
        raise ValueError("Run walkaway setup with the current CODEX_HOME")
    if not monitor_running(home):
        raise ValueError(
            "The Walkaway monitor is offline. Run walkaway setup and check monitor.log"
        )
