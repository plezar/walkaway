"""Exercise the wheel through its installed command, outside the source tree."""

import os
import subprocess
import time
from pathlib import Path

pytest_plugins = ["test_cli"]


def test_installed_command(cli, tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path / "dist"), str(root)],
        check=True,
        capture_output=True,
    )
    environment = tmp_path / "tool"
    subprocess.run(["uv", "venv", str(environment)], check=True, capture_output=True)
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
    monkeypatch.delenv("PYTHONPATH")
    monkeypatch.setenv("PATH", f"{environment / 'bin'}:{os.environ['PATH']}")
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
    assert cli("status") == []
    job = cli("run", "--", "/bin/sh", "-c", "pwd; printf 'installed-output\\n'")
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
