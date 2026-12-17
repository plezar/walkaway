"""Install a plugin-declared CLI beside the old runtime, then switch over."""

import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

from . import service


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


def candidate_runtime(bin_dir: Path, source: str, version: str) -> Path:
    runtimes = bin_dir / ".walkaway-runtimes"
    runtimes.mkdir(mode=0o700, exist_ok=True)
    generation = Path(mkdtemp(prefix=f"{version}-", dir=runtimes))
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
            guidance = (
                "Continue to reuse the installed CLI if its ordinary preflight passes."
                if reusable
                else "Continue with ordinary execution and polling under your project's resource rules."
            )
            return {
                **result,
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

        if outstanding := service.outstanding_work(home):
            return deferred(outstanding)

        candidate = candidate_runtime(bin_dir, source, version)

        # Older CLI releases do not acquire setup.lock on admission. Recheck
        # after staging so they can keep handing off while uv runs.
        if outstanding := service.outstanding_work(home):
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
                return deferred(error.job_ids)
        return {
            **alignment,
            **result,
            "installed_version": version,
            "status": "aligned",
        }
