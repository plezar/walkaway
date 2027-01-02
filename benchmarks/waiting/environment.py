"""Prepare and retire a private daemon and (when assigned) Walkaway monitor."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

from walkaway.service import launch_agent

if __package__:
    from .native_trial import APPROVAL, EFFORT, MODEL, SANDBOX
    from .storage import is_held, waiting
else:
    from native_trial import APPROVAL, EFFORT, MODEL, SANDBOX
    from storage import is_held, waiting

BASE_PATH = "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin"
# Searched first, for a machine whose usual `codex` cannot run. See the README.
if directory := os.environ.get("WAITING_BENCHMARK_CODEX_DIR"):
    BASE_PATH = f"{directory}:{BASE_PATH}"


class EnvironmentDrift(RuntimeError):
    """The actual environment differs from the frozen plan."""

    def __init__(self, expected, observed):
        self.expected = {
            key: value for key, value in expected.items() if observed.get(key) != value
        }
        self.observed = {key: observed.get(key) for key in self.expected}
        super().__init__(
            "Environment differs from the frozen plan: "
            + ", ".join(
                f"{key} expected {value!r}, found {self.observed[key]!r}"
                for key, value in self.expected.items()
            )
        )


def verify(expected, observed):
    if any(observed.get(key) != value for key, value in expected.items()):
        raise EnvironmentDrift(expected, observed)


def codex_installation():
    return Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))


def daemon_package(release=None):
    packages = codex_installation() / "packages/app-server-daemon"
    if release is not None:
        return (packages / "releases" / release).resolve(strict=True)
    return (packages / "current").resolve(strict=True)


def installed_versions(release=None):
    """Read the versions a trial would get, with None for whatever is missing."""

    def output(command, path):
        try:
            return subprocess.check_output(
                command, text=True, timeout=30, env={**os.environ, "PATH": path}
            ).strip()
        except (OSError, subprocess.SubprocessError):
            return None

    try:
        package = daemon_package(release)
        daemon = json.loads((package / "codex-package.json").read_text())["version"]
        name = package.name
    except (OSError, ValueError, KeyError):
        name = daemon = None
    walkaway = str(Path(sys.executable).with_name("walkaway"))
    return {
        # Trials find Codex on their own search path, not on the caller's.
        "codex_version": output(["codex", "--version"], BASE_PATH),
        "walkaway_version": output([walkaway, "--version"], os.environ["PATH"]),
        "daemon_release": name,
        "daemon_version": daemon,
    }


def trial_environment(directory):
    """The variables for a trial's own Codex home, tools and Walkaway state."""
    environment = dict(
        os.environ,
        CODEX_HOME=str(directory / "codex"),
        WALKAWAY_HOME=str(directory / "walkaway-state"),
        PATH=f"{directory / 'tools'}:{BASE_PATH}",
        WAITING_BENCHMARK_ISOLATED="1",
    )
    for key in (
        "OPENAI_API_KEY",
        "CODEX_API_KEY",
        "CODEX_THREAD_ID",
        "CODEX_INTERNAL_ORIGINATOR_OVERRIDE",
        "WALKAWAY_JOB_ID",
        "WALKAWAY_LAUNCH_STDOUT",
        "WALKAWAY_LAUNCH_EXIT_CODE",
        "CLAUDE_CODE_SESSION_ID",
    ):
        environment.pop(key, None)
    return environment


def running_versions(environment):
    """Ask a trial's daemon for its versions, with None where it cannot say."""
    try:
        daemon = json.loads(
            subprocess.check_output(
                ["codex", "app-server", "daemon", "version"],
                env=environment,
                timeout=30,
            )
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        daemon = None
    if not isinstance(daemon, dict) or daemon.get("status") != "running":
        return {"codex_version": None, "daemon_version": None}
    return {
        "codex_version": f"codex-cli {daemon.get('cliVersion')}",
        "daemon_version": daemon.get("appServerVersion"),
    }


def retire(directory):
    """Stop a trial's own monitor and daemon and remove its copied credentials."""
    directory = directory.resolve()
    label, plist = launch_agent(directory / "walkaway-state")
    if plist.exists():
        subprocess.run(
            ["/bin/launchctl", "bootout", f"gui/{os.getuid()}/{label}"], check=False
        )
        plist.unlink(missing_ok=True)
    try:
        subprocess.run(
            ["codex", "app-server", "daemon", "stop"],
            env=trial_environment(directory),
            check=False,
        )
    finally:
        (directory / "codex/auth.json").unlink(missing_ok=True)


@contextmanager
def prepared(directory, strategy, frozen=None):
    """Yield the environment of a trial's running daemon and retire it afterwards.

    The running daemon is first checked against a frozen plan, if there is one.
    """
    directory = directory.resolve()
    if directory.stat().st_mode & 0o077:
        raise ValueError("Trial directory must be private")
    if shutil.which("walkaway", path=BASE_PATH):
        raise RuntimeError("Base PATH exposes Walkaway")
    package = daemon_package(frozen["daemon_release"] if frozen else None)
    home = directory / "codex"
    home.mkdir(mode=0o700)
    tools = directory / "tools"
    tools.mkdir()
    state = directory / "walkaway-state"
    state.mkdir(mode=0o700)
    if strategy == "walkaway":
        command = Path(sys.executable).with_name("walkaway")
        if not command.is_file():
            raise RuntimeError("Run with the repository virtual environment")
        (tools / "walkaway").symlink_to(command)
        skill = Path(__file__).resolve().parents[2] / "skills/walkaway"
        shutil.copytree(skill, home / "skills/walkaway")
    environment = trial_environment(directory)
    model = (frozen or {}).get("model", MODEL)
    effort = (frozen or {}).get("effort", EFFORT)
    config = f"""model = "{model}"
model_provider = "openai"
model_reasoning_effort = "{effort}"
approval_policy = "{APPROVAL}"
sandbox_mode = "{SANDBOX}"
forced_login_method = "chatgpt"
allow_login_shell = false
[shell_environment_policy]
inherit = "core"
set = {{ PATH = {json.dumps(environment["PATH"])}, CODEX_HOME = {json.dumps(str(home))}, WALKAWAY_HOME = {json.dumps(str(state))} }}
[features]
sleep_tool = true
unified_exec = true
hooks = false
"""
    (home / "config.toml").write_text(config)
    packages = home / "packages/app-server-daemon"
    packages.mkdir(parents=True)
    (packages / "current").symlink_to(package)
    try:
        auth = home / "auth.json"
        shutil.copyfile(codex_installation() / "auth.json", auth)
        auth.chmod(0o600)
        # A daemon that cannot start cannot confirm the frozen versions either.
        # That stops the stage instead of using up its scheduled trials.
        subprocess.run(
            ["codex", "app-server", "daemon", "start"],
            env=environment,
            check=frozen is None,
        )
        if frozen:
            observed = running_versions(environment)
            verify({key: frozen[key] for key in observed}, observed)
        if strategy == "walkaway":
            subprocess.run(["walkaway", "setup"], env=environment, check=True)
        yield environment
    finally:
        retire(directory)


def _launch_lock(directory):
    return directory / "launch.lock"


def being_observed(directory):
    """Whether a trial's launcher or observer is alive, even if its runner is not."""
    return is_held(_launch_lock(directory))


def wait_for_observer(directory):
    """Return once neither the launcher nor the observer of a trial is alive."""
    if _launch_lock(directory).exists():
        with waiting(_launch_lock(directory)):
            pass


def launch(
    directory,
    seconds,
    strategy,
    *,
    validation=None,
    literal=False,
    frozen=None,
    verify_turns=False,
):
    """Run one trial, after checking its running daemon against a frozen plan."""
    directory = directory.resolve()
    with (
        waiting(_launch_lock(directory)) as lock,
        prepared(directory, strategy, frozen) as environment,
    ):
        args = [
            sys.executable,
            str(Path(__file__).with_name("native_trial.py")),
            str(directory),
            "--seconds",
            str(seconds),
            "--strategy",
            strategy,
        ]
        if frozen and "model" in frozen and "effort" in frozen:
            args.extend(["--model", frozen["model"], "--effort", frozen["effort"]])
        if verify_turns:
            args.append("--verify-turns")
        if literal:
            args.append("--literal")
        if validation:
            args.extend(["--validation", validation])
        # The observer inherits the lock, which then outlives a killed runner.
        subprocess.run(args, env=environment, check=True, pass_fds=(lock.fileno(),))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seconds", type=float, required=True)
    parser.add_argument(
        "--strategy", choices=["native", "native-sleep", "walkaway"], required=True
    )
    parser.add_argument("--validation", choices=["idle", "active"])
    args = parser.parse_args()
    launch(
        args.directory,
        args.seconds,
        args.strategy,
        validation=args.validation,
    )
