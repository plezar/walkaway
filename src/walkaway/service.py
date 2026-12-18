import fcntl
import hashlib
import os
import plistlib
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from . import claude, codex, lifecycle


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


@contextmanager
def setup_lock(home):
    with (home / "setup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


class OutstandingWork(ValueError):
    def __init__(self, job_ids: list[str]):
        self.job_ids = job_ids
        super().__init__(
            f"Monitor replacement deferred for outstanding work: {', '.join(job_ids)}"
        )


def wait_for_monitor(home, *, running):
    deadline = time.monotonic() + 5
    while monitor_running(home) != running:
        if time.monotonic() >= deadline:
            action = "start" if running else "stop"
            raise ValueError(
                f"Monitor did not {action}; inspect {home / 'monitor.log'}"
            )
        time.sleep(0.05)


def install(home):
    with setup_lock(home):
        return align(home, sys.executable)


def align(home, python, *, publish=None, wait=False):
    if sys.platform != "darwin":
        raise ValueError("Walkaway setup requires macOS")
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

    previous = path.read_bytes() if path.exists() else None
    previous_env = (
        plistlib.loads(previous).get("EnvironmentVariables", {}) if previous else {}
    )
    claude_setup = claude.Session.detected()
    # Either host may have been launched with a different executable search
    # path. Keep earlier directories available to the shared monitor.
    search_path = os.getenv("PATH", os.defpath).split(os.pathsep)
    if previous_path := previous_env.get("PATH"):
        search_path.extend(previous_path.split(os.pathsep))
    environment = {
        "PATH": os.pathsep.join(dict.fromkeys(search_path)),
        "CODEX_HOME": previous_env.get("CODEX_HOME", codex_home())
        if claude_setup
        else codex_home(),
        "WALKAWAY_HOME": str(home),
    }
    agent = {
        "Label": label,
        "ProgramArguments": [str(python), "-I", "-m", "walkaway", "monitor"],
        "EnvironmentVariables": environment,
        "KeepAlive": True,
        "StandardOutPath": str(home / "monitor.log"),
        "StandardErrorPath": str(home / "monitor.log"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    data = plistlib.dumps(agent)
    bootstrap = [launchctl, "bootstrap", domain, str(path)]
    if loaded and previous == data:
        if wait and not monitor_running(home):
            if not claude_setup:
                codex.daemon_socket(start=True)
            subprocess.run([launchctl, "kickstart", target], check=True, timeout=15)
            wait_for_monitor(home, running=True)
        if publish is not None:
            publish()
    else:
        if loaded and previous is None:
            raise ValueError(
                f"Restore the missing launchd configuration at {path} before setup"
            )
        if not claude_setup:
            codex.daemon_socket(start=True)
        replacing = previous != data and (previous is not None or publish is not None)
        if replacing and (outstanding := lifecycle.outstanding_work(home)):
            raise OutstandingWork(outstanding)
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes(data)
        stopped = False
        attempted_start = False
        try:
            if loaded:
                subprocess.run([launchctl, "bootout", target], check=True, timeout=15)
                stopped = True
                if wait:
                    wait_for_monitor(home, running=False)
                if outstanding := lifecycle.outstanding_work(home):
                    raise OutstandingWork(outstanding)
            temporary.replace(path)
            attempted_start = True
            subprocess.run(bootstrap, check=True, timeout=15)
            if wait:
                wait_for_monitor(home, running=True)
            if publish is not None:
                publish()
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            try:
                if attempted_start:
                    try:
                        subprocess.run(
                            [launchctl, "bootout", target], check=False, timeout=15
                        )
                    finally:
                        if previous is not None:
                            temporary.write_bytes(previous)
                            temporary.replace(path)
                        else:
                            path.unlink(missing_ok=True)
            except (OSError, subprocess.SubprocessError) as rollback_error:
                raise ValueError(
                    f"{error}. Could not stop the candidate monitor: {rollback_error}. "
                    f"Inspect launchctl print {target} and rerun setup."
                ) from rollback_error
            finally:
                if stopped:
                    try:
                        subprocess.run(bootstrap, check=True, timeout=15)
                        if wait:
                            wait_for_monitor(home, running=True)
                    except (
                        OSError,
                        ValueError,
                        subprocess.SubprocessError,
                    ) as rollback_error:
                        raise ValueError(
                            f"{error}. Could not restart the previous monitor: {rollback_error}. "
                            f"Inspect launchctl print {target} and rerun setup."
                        ) from rollback_error
            raise
        finally:
            temporary.unlink(missing_ok=True)
    return {"monitor": label, "log": agent["StandardErrorPath"]}


def registered_interpreter(home):
    _, path = launch_agent(home)
    if path.is_file():
        arguments = plistlib.loads(path.read_bytes()).get("ProgramArguments")
        if arguments:
            return Path(arguments[0])
    return None


def require_monitor(home, conversation):
    _, path = launch_agent(home)
    if not path.is_file():
        raise ValueError(
            "Run walkaway setup to enable Wake-ups from Agent host sessions"
        )
    with path.open("rb") as config:
        agent = plistlib.load(config)
    arguments = agent.get("ProgramArguments")
    if (
        arguments
        and Path(arguments[0]).parent.resolve() != Path(sys.executable).parent.resolve()
    ):
        raise ValueError(
            "The monitor uses a different Walkaway environment. Run the plugin setup script"
        )
    if (
        isinstance(conversation, codex.Thread)
        and agent["EnvironmentVariables"].get("CODEX_HOME") != codex_home()
    ):
        raise ValueError("Run walkaway setup with the current CODEX_HOME")
    if not monitor_running(home):
        raise ValueError(
            "The Walkaway monitor is offline. Run walkaway setup and check monitor.log"
        )
