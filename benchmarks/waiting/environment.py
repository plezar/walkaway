"""Prepare and retire a private daemon and (when assigned) Walkaway monitor."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from walkaway.service import launch_agent


def daemon_package(release=None):
    original = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    packages = original / "packages/app-server-daemon"
    if release is not None:
        return (packages / "releases" / release).resolve(strict=True)
    return (packages / "current").resolve(strict=True)


def launch(
    directory, seconds, strategy, *, validation=None, literal=False, daemon_release=None
):
    directory = directory.resolve()
    if directory.stat().st_mode & 0o077:
        raise ValueError("Trial directory must be private")
    original = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    home = directory / "codex"
    home.mkdir(mode=0o700)
    tools = directory / "tools"
    tools.mkdir()
    state = directory / "walkaway-state"
    state.mkdir(mode=0o700)
    path = "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin"
    if shutil.which("walkaway", path=path):
        raise RuntimeError("Base PATH exposes Walkaway")
    if strategy == "walkaway":
        command = Path(sys.executable).with_name("walkaway")
        if not command.is_file():
            raise RuntimeError("Run with the repository virtual environment")
        (tools / "walkaway").symlink_to(command)
        skill = Path(__file__).resolve().parents[2] / "skills/walkaway"
        shutil.copytree(skill, home / "skills/walkaway")
    path = f"{tools}:{path}"
    environment = dict(
        os.environ,
        CODEX_HOME=str(home),
        WALKAWAY_HOME=str(state),
        PATH=path,
        WAITING_BENCHMARK_ISOLATED="1",
    )
    for key in (
        "OPENAI_API_KEY",
        "CODEX_API_KEY",
        "CODEX_THREAD_ID",
        "CLAUDE_CODE_SESSION_ID",
    ):
        environment.pop(key, None)
    config = f"""model = "gpt-6-luna"
model_provider = "openai"
model_reasoning_effort = "low"
approval_policy = "never"
sandbox_mode = "danger-full-access"
forced_login_method = "chatgpt"
allow_login_shell = false
[shell_environment_policy]
inherit = "core"
set = {{ PATH = {json.dumps(path)}, CODEX_HOME = {json.dumps(str(home))}, WALKAWAY_HOME = {json.dumps(str(state))} }}
[features]
sleep_tool = true
unified_exec = true
hooks = false
"""
    (home / "config.toml").write_text(config)
    package = home / "packages/app-server-daemon"
    package.mkdir(parents=True)
    (package / "current").symlink_to(daemon_package(daemon_release))
    auth = home / "auth.json"
    shutil.copyfile(original / "auth.json", auth)
    auth.chmod(0o600)
    label, plist = launch_agent(state)
    try:
        subprocess.run(
            ["codex", "app-server", "daemon", "start"], env=environment, check=True
        )
        if strategy == "walkaway":
            subprocess.run(["walkaway", "setup"], env=environment, check=True)
        args = [
            sys.executable,
            str(Path(__file__).with_name("native_trial.py")),
            str(directory),
            "--seconds",
            str(seconds),
            "--strategy",
            strategy,
        ]
        if literal:
            args.append("--literal")
        if validation:
            args.extend(["--validation", validation])
        subprocess.run(args, env=environment, check=True)
    finally:
        if strategy == "walkaway":
            subprocess.run(
                ["/bin/launchctl", "bootout", f"gui/{os.getuid()}/{label}"], check=False
            )
            plist.unlink(missing_ok=True)
        subprocess.run(
            ["codex", "app-server", "daemon", "stop"], env=environment, check=False
        )
        auth.unlink(missing_ok=True)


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
