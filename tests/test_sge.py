import os
import subprocess

from walkaway import sge


def test_large_script_runs_and_reports_its_exit_code(monkeypatch):
    header = "#!/bin/bash\n"
    body = "\nprintf 'application ran\\n'\nexit 7\n"
    script = header + "#" + "x" * (1024**2 - len(header) - len(body) - 1) + body
    assert len(script.encode()) == 1024**2

    submitted = {}

    def stub_ssh(command, stdin):
        submitted["command"] = command
        submitted["wrapper"] = stdin
        return b"413\n"

    monkeypatch.setattr(sge, "ssh", stub_ssh)
    sge.submit(
        {
            "id": "demo",
            "stdout": "demo.out",
            "options": [],
            "script": script,
        }
    )

    result = subprocess.run(
        ["bash"],
        input=submitted["wrapper"],
        text=True,
        capture_output=True,
        env={**os.environ, "JOB_ID": "413"},
        check=False,
    )

    assert result.returncode == 7
    assert "application ran" in result.stdout.splitlines()
    assert "WALKAWAY demo 413 7" in result.stdout.splitlines()
