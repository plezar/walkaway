"""Install a plugin-declared CLI beside the old runtime, then switch over."""

import fcntl
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

from . import lifecycle, service


def installed_version(python: Path) -> str:
    return subprocess.check_output(
        [
            str(python),
            "-I",
            "-c",
            "from importlib.metadata import version; print(version('walkaway'))",
        ],
        text=True,
        timeout=10,
    ).strip()


def candidate_runtime(generation: Path, source: str, version: str) -> Path:
    environment = {
        **os.environ,
        "UV_TOOL_DIR": str(generation / "tools"),
        "UV_TOOL_BIN_DIR": str(generation / "bin"),
    }
    subprocess.run(
        ["uv", "tool", "install", "--python", ">=3.12", "--from", source, "walkaway"],
        env=environment,
        check=True,
        stdout=sys.stderr,
        timeout=90,
    )
    command = (generation / "bin" / "walkaway").resolve(strict=True)
    if installed_version(command.with_name("python")) != version:
        raise ValueError(
            f"{source} did not install Walkaway {version}; check the plugin release"
        )
    return command


def deploy(home: Path, manifest: Path, bin_dir: Path, *, repair: bool) -> dict:
    release = json.loads(manifest.read_text())
    version = release["version"]
    compatible = release["compatible"]
    source = release["source"]
    if (
        not isinstance(version, str)
        or not isinstance(compatible, list)
        or version not in compatible
        or source != f"git+https://github.com/plezar/walkaway.git@v{version}"
        or not all(part.isdecimal() for part in version.split("."))
    ):
        raise ValueError("Invalid plugin release declaration; reinstall the plugin")

    bin_dir = bin_dir.expanduser().resolve()
    bin_dir.mkdir(parents=True, exist_ok=True)
    public = bin_dir / "walkaway"
    with (
        (bin_dir / ".walkaway-setup.lock").open("a") as bin_lock,
        service.setup_lock(home),
    ):
        fcntl.flock(bin_lock, fcntl.LOCK_EX)
        if public.exists() and not public.is_symlink():
            raise ValueError(f"Move the unmanaged executable at {public} before setup")
        current = public.resolve(strict=True) if public.exists() else None
        previous = installed_version(current.with_name("python")) if current else None
        result = {"installed_version": previous, "target_version": version}
        reusable = previous in compatible

        def deferred(outstanding):
            command = current
            runtime_version = previous
            interpreter = service.registered_interpreter(home)
            if interpreter is not None and (
                current is None or interpreter.parent != current.parent
            ):
                command = interpreter.with_name("walkaway")
                runtime_version = (
                    installed_version(interpreter) if command.is_file() else None
                )
            guidance = (
                "Continue to reuse installed_command if its ordinary preflight passes."
                if runtime_version in compatible
                else "Continue with ordinary execution and polling under your project's resource rules."
            )
            return {
                **result,
                "installed_version": runtime_version,
                "installed_command": str(command)
                if runtime_version in compatible
                else None,
                "status": "deferred",
                "outstanding": outstanding,
                "guidance": guidance,
            }

        if reusable and (not repair or previous == version):
            assert current is not None
            try:
                alignment = service.align(home, current.with_name("python"), wait=True)
            except service.OutstandingWork as error:
                return deferred(error.job_ids)
            return {**result, "status": "reused", **alignment}

        if outstanding := lifecycle.outstanding_work(home):
            return deferred(outstanding)

        runtimes = bin_dir / ".walkaway-runtimes"
        runtimes.mkdir(mode=0o700, exist_ok=True)
        generation = Path(mkdtemp(prefix=f"{version}-", dir=runtimes))
        try:
            candidate = candidate_runtime(generation, source, version)
        except (OSError, ValueError, subprocess.SubprocessError):
            shutil.rmtree(generation, ignore_errors=True)
            raise

        # An older CLI can still write job records while uv is staging.
        if outstanding := lifecycle.outstanding_work(home):
            shutil.rmtree(generation)
            return deferred(outstanding)

        # Prepare the replacement beside the public link so publishing uses a
        # single rename. Retain the old environment for rollback and other homes.
        with TemporaryDirectory(prefix=".walkaway-link-", dir=bin_dir) as directory:
            staged_link = Path(directory) / "walkaway"
            staged_link.symlink_to(candidate)
            try:
                alignment = service.align(
                    home,
                    candidate.with_name("python"),
                    publish=lambda: staged_link.replace(public),
                    wait=True,
                )
            except service.OutstandingWork as error:
                shutil.rmtree(generation)
                return deferred(error.job_ids)
        return {
            **alignment,
            **result,
            "installed_version": version,
            "status": "aligned",
        }
