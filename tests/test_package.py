"""Exercise the wheel through its installed command, outside the source tree."""

import json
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
    # Exercise successful setup with only the launchd OS boundary replaced.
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
    setup_results = [
        json.loads(
            subprocess.check_output(
                [str(environment / "bin/python"), "-c", driver, str(launchctl)],
                text=True,
            )
        )
        for _ in range(2)
    ]
    assert setup_results[0] == setup_results[1]
    assert setup_results[0]["monitor"].startswith("io.walkaway.monitor.")
    assert Path(setup_results[0]["log"]) == tmp_path / "monitor.log"
    assert (tmp_path / "service-events").read_text() == "bootstrap\n"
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
