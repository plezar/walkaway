import fcntl
import json
import os
import plistlib
import signal
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import pytest
from websockets.sync.server import unix_serve


@pytest.fixture
def cli(tmp_path, monkeypatch):
    # Test the package installed for this interpreter, not a source tree or a
    # Walkaway found elsewhere on the caller's path.
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CODEX_THREAD_ID", "original")
    monkeypatch.delenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", raising=False)
    # The suite may itself run inside a Claude Code session.
    for name in list(os.environ):
        if name == "CLAUDECODE" or name.startswith(("CLAUDE_CODE_", "CLAUDE_CONFIG")):
            monkeypatch.delenv(name)
    monkeypatch.setenv("WALKAWAY_HOME", ".")
    installed = Path(sys.executable).parent
    monkeypatch.setenv("PATH", f"{tmp_path}:{installed}:{os.environ['PATH']}")
    Path("ssh").write_text("""#!/bin/bash
set -eu
case "${!#}" in
  *qsub*) echo "${!#}" >> submissions; printf '413\n' ;;
  *"test -s walkaway-demo-413.txt"*) test -s walkaway-demo-413.txt ;;
  *qdel*)
    echo "${!#}" >> deletions
    walkaway status > before-delete
    cat deletion ;;
  *qstat*)
    echo check >> queue-checks
    if [ -f offline ]; then exit 255; fi
    cat queue ;;
  *tail*) if [ -f output ]; then cat output; fi ;;
  *bash*)
    script=$(cat)
    if [[ -f fail-last-batch && "$script" == *".out.65;"* ]]; then exit 255; fi
    /bin/bash <<< "$script" ;;
  *) exit 1 ;;
esac
""")
    Path("ssh").chmod(0o700)
    Path("job.sh").write_text("printf result > artifact\nexit 0\n")
    Path("queue").write_text(
        "<job_info><queue_info><job_list><JB_job_number>413</JB_job_number><state>r</state></job_list></queue_info></job_info>"
    )

    from walkaway.service import launch_agent

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / ".codex"))
    _, config = launch_agent(tmp_path)
    config.parent.mkdir(parents=True)
    # macOS limits Unix socket addresses to 103 bytes.
    short_dir = TemporaryDirectory(dir="/tmp")
    short_home = Path(short_dir.name) / "state"
    short_home.symlink_to(tmp_path, target_is_directory=True)
    daemon_path = short_home / "daemon.sock"
    daemon_info = json.dumps(
        {"status": "running", "socketPath": str(daemon_path), "version": "999.0.0"}
    )
    Path("codex").write_text(f"""#!/bin/sh
case "$*" in
  'app-server daemon start') exit 0 ;;
  'app-server daemon version') printf '%s\n' '{daemon_info}' ;;
  *) exit 1 ;;
esac
""")
    Path("codex").chmod(0o700)

    def invoke(*args, now=None, continuous=False, hangup=False):
        if hangup:
            result = subprocess.run(
                ["/bin/sh", "-c", 'walkaway "$@" && kill -HUP 0', "submitter", *args],
                stdout=subprocess.PIPE,
                start_new_session=True,
                timeout=10,
                check=False,
            )
            assert result.returncode == -signal.SIGHUP
            return json.loads(result.stdout)
        if now is None:
            return json.loads(subprocess.check_output(["walkaway", *args]))
        # Enter through the CLI with a fixed clock. For continuous mode, stop
        # at the monitor's first sleep so a test can drive individual scheduled
        # passes. subprocess also sleeps, while a finished command exits.
        driver = """
import sys
import time
from walkaway.cli import main
_, now, continuous, *args = sys.argv
sys.argv = ["walkaway", *args]
time.time = lambda: float(now)
if continuous == "True":
    wait = time.sleep
    def sleep(seconds):
        if sys._getframe(1).f_globals["__name__"] == "walkaway.cli":
            sys.exit(0)
        wait(seconds)
    time.sleep = sleep
main()
"""
        output = subprocess.check_output(
            [sys.executable, "-c", driver, str(now), str(continuous), *args]
        )
        return json.loads(output) if output else None

    def run(
        *args,
        now=None,
        continuous=False,
        monitor="running",
        thread="active",
        rpc_override=None,
        delivery_error=None,
        hangup=False,
    ):
        if args[0] != "run":
            return invoke(*args, now=now, continuous=continuous)
        if monitor == "missing":
            return invoke(*args, now=now, continuous=continuous)
        config.write_bytes(
            plistlib.dumps(
                {"EnvironmentVariables": {"CODEX_HOME": os.environ["CODEX_HOME"]}}
            )
        )
        if monitor == "offline":
            return invoke(*args, now=now, continuous=continuous)

        def respond(connection):
            for raw in connection:
                request = json.loads(raw)
                if request["method"] in {"turn/start", "thread/queue/add"}:
                    if request["method"] == "thread/queue/add":
                        assert request["params"]["clientUserMessageId"]
                    assert request["params"]["threadId"] == ""
                    assert request["params"]["input"][0]["type"] == "text"
                    code, message = delivery_error or (
                        -32600,
                        "invalid thread id: empty",
                    )
                    connection.send(
                        json.dumps(
                            {
                                "id": request["id"],
                                "error": {"code": code, "message": message},
                            }
                        )
                    )
                    continue
                match request["method"]:
                    case "initialized":
                        continue
                    case "initialize":
                        result = {"userAgent": "codex/999.0.0"}
                    case "thread/read":
                        assert request["params"]["threadId"] == "original"
                        result = {
                            "thread": {"id": "original", "status": {"type": thread}}
                        }
                    case "thread/queue/list" | "thread/turns/list":
                        result = {"data": [], "nextCursor": None}
                    case _:
                        pytest.fail(f"Unexpected preflight RPC: {request}")
                if rpc_override:
                    result = rpc_override(request, result)
                connection.send(json.dumps({"id": request["id"], "result": result}))

        with Path("monitor.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if daemon_path.exists():
                return invoke(*args, now=now, continuous=continuous)
            try:
                with unix_serve(respond, str(daemon_path)) as server:
                    Thread(target=server.serve_forever, daemon=True).start()
                    return invoke(*args, now=now, continuous=continuous, hangup=hangup)
            finally:
                daemon_path.unlink(missing_ok=True)

    with short_dir:
        yield run


@pytest.mark.parametrize(
    ("monitor", "thread", "diagnostic"),
    [
        ("missing", "active", "Run walkaway setup"),
        ("offline", "active", "The Walkaway monitor is offline"),
        ("running", "systemError", "Codex reported a system error"),
        ("running", "notLoaded", "The current conversation is not loaded"),
    ],
)
def test_failed_preflight_leaves_sge_untouched(cli, capfd, monitor, thread, diagnostic):
    with socket.socket(socket.AF_UNIX) as legacy:
        legacy.bind("server.sock")
        with pytest.raises(subprocess.CalledProcessError):
            cli(
                "run",
                "--",
                "ssh",
                "bastion",
                "qsub job.sh",
                monitor=monitor,
                thread=thread,
            )
    error = capfd.readouterr().err
    assert "preflight refused the handoff before launch" in error
    assert diagnostic in error
    assert not Path("submissions").exists()
    assert not Path("queue-checks").exists()
    assert cli("status") == []


@pytest.mark.parametrize(
    ("override", "diagnostic"),
    [
        (
            lambda request, result: (
                {"data": None} if request["method"] == "thread/turns/list" else result
            ),
            "Codex returned an invalid turn history response",
        ),
        (
            lambda request, result: (
                None if request["method"] == "thread/read" else result
            ),
            "Codex returned an invalid thread response",
        ),
        (
            lambda request, result: (
                {"thread": {"id": "other", "status": {"type": "active"}}}
                if request["method"] == "thread/read"
                else result
            ),
            "Codex returned a different thread",
        ),
    ],
)
def test_malformed_preflight_refuses_before_scheduler_launch(
    cli, capfd, override, diagnostic
):
    with socket.socket(socket.AF_UNIX) as legacy:
        legacy.bind("server.sock")
        with pytest.raises(subprocess.CalledProcessError):
            cli("run", "--", "ssh", "bastion", "qsub job.sh", rpc_override=override)
    error = capfd.readouterr().err
    assert "preflight refused the handoff before launch" in error
    assert diagnostic in error
    assert not Path("submissions").exists()
    assert not Path("queue-checks").exists()
    assert cli("status") == []


def test_untested_codex_version_is_accepted_when_capabilities_work(cli):
    with socket.socket(socket.AF_UNIX) as legacy:
        legacy.bind("server.sock")
        job = cli("run", "--", "echo", "work")
    assert job["state"] == "running"


@pytest.mark.parametrize(
    "error",
    [
        (-32601, "Method not found"),
        (-32600, "Invalid request: unknown variant `turn/start`"),
        (-32602, "Invalid params: unsupported input type"),
    ],
)
def test_missing_delivery_capability_refuses_before_scheduler_launch(cli, capfd, error):
    with socket.socket(socket.AF_UNIX) as legacy:
        legacy.bind("server.sock")
        with pytest.raises(subprocess.CalledProcessError):
            cli(
                "run",
                "--",
                "ssh",
                "bastion",
                "qsub job.sh",
                delivery_error=error,
            )
    assert "Codex does not support Wake-up delivery" in capfd.readouterr().err
    assert not Path("submissions").exists()
    assert not Path("queue-checks").exists()
    assert cli("status") == []


def test_submit_is_retired(cli, capfd):
    with pytest.raises(subprocess.CalledProcessError):
        cli("submit", "job.sh")
    assert "invalid choice: 'submit'" in capfd.readouterr().err
    assert not Path("submissions").exists()
    assert cli("status") == []


def legacy_sge_job(
    *, scheduler_id="413", array_range=None, policy=None, wake_on_cancel=False
):
    """Seed the on-disk record and workload of a pre-upgrade installation."""
    from uuid import uuid4

    job_id = uuid4().hex
    outcomes = list(policy or ["succeeded", "failed"])
    if wake_on_cancel:
        outcomes.append("cancelled")
    script = Path("job.sh").read_text()
    job = {
        "id": job_id,
        "submitted_at_ns": time.time_ns(),
        "thread": "original",
        "codex_backend": "daemon",
        "script": script,
        "options": ["-t", array_range] if array_range else [],
        "policy": outcomes,
        "scheduler_id": scheduler_id,
        "state": "accepted" if scheduler_id else "uncertain",
        "stdout": f"walkaway-{job_id}.out",
        "wake_up": None,
    }
    marker_args = '"$JOB_ID"'
    if array_range:
        first, _, rest = array_range.partition("-")
        last, _, stride = (rest or first).partition(":")
        job["array_range"] = array_range
        job["stdout"] += ".$TASK_ID"
        if scheduler_id:
            job["tasks"] = {
                str(task): {"state": "accepted"}
                for task in range(int(first), int(last) + 1, int(stride or 1))
            }
        marker_args += ' "$SGE_TASK_ID"'
    Path(f"{job_id}.json").write_text(json.dumps(job))
    Path("wrapper").write_text(
        f"/bin/bash -s <<'SCRIPT'\n{script}SCRIPT\n"
        f'rc=$?\necho\necho WALKAWAY {job_id} {marker_args} "$rc"\nexit "$rc"\n'
    )
    return job


def finish_job(number="413", prefix=b"", exit_code=0):
    Path("queue").write_text("<job_info/>")
    run = subprocess.run(
        ["bash", "wrapper"],
        env={**os.environ, "JOB_ID": number},
        capture_output=True,
        check=False,
    )
    assert run.returncode == exit_code
    Path("output").write_bytes(prefix + run.stdout)


def test_legacy_uncertain_submission_is_recovered_from_queue(cli):
    intent = legacy_sge_job(scheduler_id=None)
    Path("queue").write_text(
        "<job_info><job_list><JB_job_number>413</JB_job_number>"
        f"<JB_name>wa{intent['id']}</JB_name>"
        "<state>r</state></job_list></job_info>"
    )
    [recovered] = cli("monitor", "--once")
    assert recovered["id"] == intent["id"]
    assert recovered["scheduler_id"] == "413"
    assert recovered["state"] == "running"
    assert recovered["wake_up"] is None
    assert not Path("submissions").exists()


def test_lost_reply_is_recovered_from_the_finished_jobs_marker(cli):
    intent = legacy_sge_job(scheduler_id=None)
    finish_job()
    original_output = Path("output").read_bytes()
    Path("output").write_bytes(
        original_output.replace(intent["id"].encode(), b"unrelated")
    )
    [uncertain] = cli("monitor", "--once")
    assert uncertain["state"] == "uncertain"
    assert uncertain["wake_up"] is None

    Path("output").write_bytes(original_output)
    [recovered] = cli("monitor", "--once")
    assert recovered["id"] == intent["id"]
    assert recovered["scheduler_id"] == "413"
    assert recovered["state"] == "succeeded"
    assert recovered["wake_up"] is not None
    assert not Path("submissions").exists()


@pytest.mark.parametrize(
    ("persisted", "exit_code", "outcome", "wakes"),
    [
        (["succeeded", "failed"], 7, "failed", True),
        (["succeeded"], 0, "succeeded", True),
        (["succeeded"], 7, "failed", False),
        (["failed"], 0, "succeeded", False),
        (["failed"], 7, "failed", True),
    ],
)
def test_legacy_sge_rendezvous_policy(cli, persisted, exit_code, outcome, wakes):
    Path("job.sh").write_text(f"exit {exit_code}\n")
    submitted = legacy_sge_job(policy=persisted)
    finish_job(exit_code=exit_code)
    cli("monitor", "--once")
    [result] = cli("status")
    assert result["policy"] == persisted
    assert result["state"] == outcome
    assert submitted["submitted_at_ns"] <= result["finished_at_ns"] <= time.time_ns()
    assert result["evidence"] == f"WALKAWAY {submitted['id']} 413 {exit_code}"
    assert (result["wake_up"] is not None) == wakes

    Path("output").write_bytes(b"")
    [again] = cli("monitor", "--once")
    assert again == result


def test_only_matching_marker_creates_durable_wake_up(cli):
    job = legacy_sge_job()
    for number in ("414", "413"):
        finish_job(number)
        assert Path("artifact").read_text() == "result"
        [result] = cli("monitor", "--once")
        if number == "414":
            assert result["wake_up"] is None
    assert result["state"] == "succeeded"
    assert job["id"] in result["evidence"]
    assert result["wake_up"]["state"] == "pending"
    [again] = cli("monitor", "--once")
    assert again["wake_up"]["id"] == result["wake_up"]["id"]


def test_local_command_continues_after_submitting_session_hangs_up(cli):
    Path("walkaway.py").write_text("raise RuntimeError('project module')\n")
    submitted = cli(
        "run",
        "--",
        sys.executable,
        "-c",
        """
import time
from pathlib import Path

deadline = time.monotonic() + 10
while not Path("continue").exists():
    if time.monotonic() >= deadline:
        raise SystemExit("submitter did not release the command")
    time.sleep(0.02)
print("finished after hangup")
""",
        hangup=True,
    )
    [active] = cli("status")
    assert active["id"] == submitted["id"]
    assert active["state"] == "running"

    Path("continue").touch()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        [done] = cli("status")
        if done["state"] == "succeeded":
            break
        time.sleep(0.02)
    else:
        pytest.fail("Local command did not finish after the submitting session hung up")
    assert done["exit_code"] == 0
    assert Path(done["stdout"]).read_text() == "finished after hangup\n"


def test_local_command_without_exit_evidence_is_unresolved_and_never_restarted(cli):
    submitted = cli(
        "run",
        "--",
        sys.executable,
        "-c",
        """
import os
import time
from pathlib import Path

with Path("executions").open("a") as output:
    output.write("ran\\n")
Path("process-group.tmp").write_text(str(os.getpgrp()))
Path("process-group.tmp").rename("process-group")
time.sleep(15)
""",
    )
    group = Path("process-group")
    deadline = time.monotonic() + 5
    while not group.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert group.exists()
    pgid = int(group.read_text())
    assert pgid != os.getpgrp()
    try:
        [active] = cli("monitor", "--once")
        assert active["state"] == "running"
    finally:
        os.killpg(pgid, signal.SIGKILL)

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        [result] = cli("monitor", "--once")
        if result["state"] == "unresolved":
            break
        time.sleep(0.02)
    else:
        pytest.fail("The monitor kept reporting a lost command as running")
    assert result["id"] == submitted["id"]
    assert "result" in result["unresolved_reason"]
    assert result["wake_up"] is None
    assert result.get("exit_code") is None
    assert cli("monitor", "--once") == cli("status") == [result]
    assert Path("executions").read_text() == "ran\n"
    assert not Path("queue-checks").exists()


def idle_daemon_responder(turns, turn_id, *, drop_reply=False):
    def respond(connection):
        for raw in connection:
            request = json.loads(raw)
            if (
                request["method"] == "turn/start"
                and request["params"]["threadId"] == ""
            ):
                connection.send(
                    json.dumps(
                        {
                            "id": request["id"],
                            "error": {
                                "code": -32600,
                                "message": "invalid thread id: empty",
                            },
                        }
                    )
                )
                continue
            match request["method"]:
                case "initialized":
                    continue
                case "initialize":
                    result = {"userAgent": "codex"}
                case "thread/read":
                    assert request["params"]["threadId"] == "original"
                    result = {"thread": {"id": "original", "status": {"type": "idle"}}}
                case "thread/turns/list":
                    history = []
                    if drop_reply and turns:
                        history = [
                            {
                                "id": turn_id,
                                "items": [
                                    {
                                        "type": "userMessage",
                                        "content": turns[0]["input"],
                                    }
                                ],
                            }
                        ]
                    result = {"data": history, "nextCursor": None}
                case "turn/start":
                    turns.append(request["params"])
                    if drop_reply and len(turns) == 1:
                        return
                    result = {"turn": {"id": turn_id}}
                case _:
                    pytest.fail(f"Unexpected Codex RPC: {request}")
            connection.send(json.dumps({"id": request["id"], "result": result}))

    return respond


@pytest.mark.parametrize(("exit_code", "outcome"), [(0, "succeeded"), (7, "failed")])
@pytest.mark.parametrize(
    ("policy", "wake_outcomes"),
    [
        (None, {"succeeded", "failed"}),
        ("success-or-failure", {"succeeded", "failed"}),
        ("success-only", {"succeeded"}),
        ("failure-only", {"failed"}),
    ],
)
def test_local_command_records_output_and_applies_rendezvous_policy(
    cli, exit_code, outcome, policy, wake_outcomes
):
    turns = []

    respond = idle_daemon_responder(turns, "local-turn")

    with unix_serve(respond, "daemon.sock") as server:
        Thread(target=server.serve_forever, daemon=True).start()
        selection = ["--wake-on", policy] if policy else []
        submitted = cli(
            "run",
            *selection,
            "--",
            sys.executable,
            "-c",
            "import sys; print(sys.argv[1:]); print('stderr', file=sys.stderr); "
            "raise SystemExit(int(sys.argv[1]))",
            str(exit_code),
            "two words",
            "--",
            "",
        )
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            [done] = cli("status")
            if done["state"] == outcome:
                break
            time.sleep(0.02)
        else:
            pytest.fail("Local command result was not recorded")
        [delivered] = cli("monitor", "--once")
        assert cli("monitor", "--once") == [delivered]

    assert done["id"] == submitted["id"]
    assert done["exit_code"] == exit_code
    assert set(Path(done["stdout"]).read_text().splitlines()) == {
        "stderr",
        repr([str(exit_code), "two words", "--", ""]),
    }
    assert delivered["state"] == outcome
    assert submitted["submitted_at_ns"] <= done["finished_at_ns"] <= time.time_ns()
    assert delivered["finished_at_ns"] == done["finished_at_ns"]
    assert set(delivered["policy"]) == wake_outcomes
    assert cli("status") == [delivered]
    if outcome in wake_outcomes:
        [turn] = turns
        assert turn["threadId"] == "original"
        assert f"Local job {done['id']} {outcome}." in turn["input"][0]["text"]
        assert delivered["wake_up"]["turn_id"] == "local-turn"
    else:
        assert turns == []
        assert delivered["wake_up"] is None
    assert not Path("queue-checks").exists()


def test_sge_run_wakes_when_remote_result_appears(cli):
    policy = Path(__file__).resolve().parents[1] / "examples/check-crc-demo"
    turns = []
    with unix_serve(idle_daemon_responder(turns, "sge-turn"), "daemon.sock") as server:
        Thread(target=server.serve_forever, daemon=True).start()
        cli(
            "run",
            "--policy",
            str(policy),
            "--",
            "ssh",
            "bastion",
            "qsub -terse -cwd -S /bin/bash -pe smp 1 -l h_rt=300 ./demo.sh",
        )
        deadline = time.monotonic() + 5
        while True:
            [launch] = cli("status")
            if launch.get("exit_code") == 0:
                break
            assert time.monotonic() < deadline, "SGE launch result was not recorded"
            time.sleep(0.02)

        [waiting] = cli("monitor", "--once")
        assert waiting["wake_up"] is None
        assert "policy_error" not in waiting
        assert turns == []

        Path("walkaway-demo-413.txt").write_text("complete\n")
        [delivered] = cli("monitor", "--once")
        assert delivered["wake_up"]["turn_id"] == "sge-turn"
        assert cli("monitor", "--once") == [delivered]

    [turn] = turns
    assert turn["threadId"] == "original"
    assert Path("submissions").read_text().splitlines() == [
        "qsub -terse -cwd -S /bin/bash -pe smp 1 -l h_rt=300 ./demo.sh",
    ]
    assert not Path("queue-checks").exists()


def test_executable_rendezvous_policy_survives_monitor_restarts(cli):
    turns = []

    respond = idle_daemon_responder(turns, "policy-turn")

    policy = Path("check-condition")
    policy.write_text("""#!/bin/sh
printf 'check\n' >> checks
[ "$WALKAWAY_LAUNCH_EXIT_CODE" = 7 ] || exit 2
[ "$(cat "$WALKAWAY_LAUNCH_STDOUT")" = 'remote:job/123' ] || exit 2
[ ! -f offline ] || { echo 'service unavailable' >&2; exit 3; }
test -f ready
""")
    policy.chmod(0o700)

    with unix_serve(respond, "daemon.sock") as server:
        Thread(target=server.serve_forever, daemon=True).start()
        submitted = cli(
            "run",
            "--policy",
            "./check-condition",
            "--",
            "/bin/sh",
            "-c",
            "echo launched >> launches; echo remote:job/123; echo diagnostic >&2; exit 7",
        )
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            [job] = cli("status")
            if job.get("exit_code") == 7:
                break
            time.sleep(0.02)
        else:
            pytest.fail("Launcher result was not recorded")

        [waiting] = cli("monitor", "--once")
        assert waiting["wake_up"] is None
        assert "policy_error" not in waiting
        Path("offline").touch()
        [errored] = cli("monitor", "--once")
        assert errored["wake_up"] is None
        assert "service unavailable" in errored["policy_error"]
        assert cli("status") == [errored]
        assert turns == []

        Path("offline").unlink()
        Path("ready").touch()
        [delivered] = cli("monitor", "--once")
        assert delivered["id"] == submitted["id"]
        assert delivered["wake_up"]["turn_id"] == "policy-turn"
        assert "policy_error" not in delivered
        assert cli("monitor", "--once") == [delivered]

    [turn] = turns
    assert turn["threadId"] == "original"
    assert "met its Rendezvous condition" in turn["input"][0]["text"]
    assert Path("launches").read_text() == "launched\n"
    assert Path("checks").read_text().splitlines() == ["check"] * 3
    assert not Path("queue-checks").exists()


def test_executable_policy_errors_clear_on_unsatisfied_retry(cli, monkeypatch):
    policy = Path("check-condition")
    policy.write_text("#!/bin/sh\nexit 1\n")
    policy.chmod(0o700)
    cli("run", "--policy", "./check-condition")
    policy.unlink()

    [missing] = cli("monitor", "--once")
    assert "No such file or directory" in missing["policy_error"]
    assert missing["wake_up"] is None
    assert cli("monitor", "--once") == [missing]

    policy.write_text("""#!/bin/sh
touch evaluated-in-recorded-directory
sleep 60 &
echo $! > policy-child
wait
""")
    policy.chmod(0o700)
    monkeypatch.setenv("WALKAWAY_HOME", str(Path.cwd()))
    Path("monitor-directory").mkdir()
    # Exercise the real timeout and process-group cleanup, shortening only
    # the wait. A busy host needs seconds to start a new script.
    result = subprocess.check_output(
        [
            sys.executable,
            "-c",
            (
                "from walkaway import cli, rendezvous; "
                "rendezvous.POLICY_TIMEOUT = 4; cli.main()"
            ),
            "monitor",
            "--once",
        ],
        cwd="monitor-directory",
    )
    [timed_out] = json.loads(result)
    assert "timed out" in timed_out["policy_error"]
    assert timed_out["wake_up"] is None
    assert Path("evaluated-in-recorded-directory").exists()
    assert not Path("monitor-directory/evaluated-in-recorded-directory").exists()

    policy.write_text("#!/bin/sh\nexit 1\n")
    [waiting] = cli("monitor", "--once")
    assert "policy_error" not in waiting
    assert waiting["state"] == "watching"
    assert waiting["wake_up"] is None
    assert cli("status") == [waiting]
    child = int(Path("policy-child").read_text())
    deadline = time.monotonic() + 5
    with pytest.raises(ProcessLookupError):
        while time.monotonic() < deadline:
            os.kill(child, 0)
            time.sleep(0.02)


def test_watch_existing_operation_wakes_while_it_is_active(cli, monkeypatch):
    policy = Path("check-condition")
    policy.write_text("""#!/bin/sh
[ "${WALKAWAY_LAUNCH_STDOUT+x}${WALKAWAY_LAUNCH_EXIT_CODE+x}" = "" ] || exit 2
test -f report.ready
""")
    policy.chmod(0o700)
    monkeypatch.setenv("WALKAWAY_LAUNCH_STDOUT", "/unrelated")
    monkeypatch.setenv("WALKAWAY_LAUNCH_EXIT_CODE", "0")
    turns = []
    with (
        subprocess.Popen(
            ["/bin/sh", "-c", "read -r line && touch report.ready && read -r line"],
            stdin=subprocess.PIPE,
            text=True,
        ) as external,
        unix_serve(idle_daemon_responder(turns, "watch-turn"), "daemon.sock") as server,
    ):
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            submitted = cli("run", "--policy", "./check-condition")
            [waiting] = cli("monitor", "--once")
            assert waiting["id"] == submitted["id"]
            assert waiting["state"] == "watching"
            assert waiting["wake_up"] is None
            assert "policy_error" not in waiting
            assert turns == []

            assert external.stdin is not None
            external.stdin.write("publish report\n")
            external.stdin.flush()
            deadline = time.monotonic() + 5
            while not Path("report.ready").exists():
                assert time.monotonic() < deadline, "External operation did not publish"
                time.sleep(0.02)

            [delivered] = cli("monitor", "--once")
            assert delivered["id"] == submitted["id"]
            assert delivered["state"] == "condition-met"
            assert (
                submitted["submitted_at_ns"]
                <= delivered["finished_at_ns"]
                <= time.time_ns()
            )
            assert delivered["wake_up"]["turn_id"] == "watch-turn"
            assert external.poll() is None
            assert cli("monitor", "--once") == [delivered]
        finally:
            external.terminate()

    [turn] = turns
    assert turn["threadId"] == "original"
    assert (
        f"Watch {submitted['id']} met its Rendezvous condition"
        in turn["input"][0]["text"]
    )
    assert not Path("queue-checks").exists()


@pytest.mark.parametrize("outcome", ["succeeded", "failed"])
def test_watch_existing_local_workload_once(cli, outcome):
    policy = Path(__file__).resolve().parents[1] / "skills/walkaway/check-local-outcome"
    turns = []
    # The producer has its own lifecycle and publishes its terminal result
    # atomically, after the watch has been registered.
    with (
        subprocess.Popen(
            [
                "/bin/sh",
                "-c",
                (
                    "echo started >> starts; read -r outcome && "
                    'printf "%s\\n" "$outcome" > outcome.tmp && mv outcome.tmp outcome'
                ),
            ],
            stdin=subprocess.PIPE,
            text=True,
        ) as producer,
        unix_serve(
            idle_daemon_responder(turns, "local-watch-turn"), "daemon.sock"
        ) as server,
    ):
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            deadline = time.monotonic() + 5
            while not Path("starts").exists():
                assert time.monotonic() < deadline, "Producer did not start"
                time.sleep(0.02)
            submitted = cli(
                "run", "--label", "Watch local workload", "--policy", str(policy)
            )
            [waiting] = cli("monitor", "--once")
            assert waiting["state"] == "watching"
            assert waiting["wake_up"] is None
            assert turns == []
            assert producer.poll() is None

            producer.communicate(outcome + "\n", timeout=5)
            assert producer.returncode == 0
            [delivered] = cli("monitor", "--once")
            assert delivered["id"] == submitted["id"]
            assert delivered["state"] == "condition-met"
            assert delivered["wake_up"]["state"] == "delivered"
            assert delivered["wake_up"]["turn_id"] == "local-watch-turn"
            assert cli("monitor", "--once") == [delivered]
        finally:
            if producer.poll() is None:
                producer.kill()

    [turn] = turns
    assert turn["threadId"] == "original"
    assert (
        f'Watch {submitted["id"]} "Watch local workload" met its Rendezvous condition'
        in turn["input"][0]["text"]
    )
    assert Path("starts").read_text() == "started\n"
    assert Path("outcome").read_text() == outcome + "\n"


def test_run_requires_a_command_or_policy(cli):
    result = subprocess.run(
        ["walkaway", "run"], check=False, capture_output=True, text=True
    )
    assert result.returncode == 2
    assert "specify --policy EXECUTABLE or -- COMMAND" in result.stderr
    assert cli("status") == []


@pytest.mark.parametrize("policy", ["missing", "non-executable", "."])
@pytest.mark.parametrize("command", [[], ["--", "touch", "launched"]])
def test_run_requires_an_executable_policy(cli, policy, command):
    Path("non-executable").touch()
    result = subprocess.run(
        ["walkaway", "run", "--policy", policy, *command],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert "--policy must point to an executable file" in result.stderr
    assert cli("status") == []
    assert not Path("launched").exists()


@pytest.mark.parametrize(
    "command",
    [
        ["--", "true"],
        ["--wake-on", "success-only", "--", "true"],
        ["--policy", "./check-condition", "--", "true"],
        ["--policy", "./check-condition"],
    ],
)
def test_accepted_handoff_tells_the_agent_that_walkaway_owns_the_wait(cli, command):
    policy = Path("check-condition")
    policy.write_text("#!/bin/sh\nexit 1\n")
    policy.chmod(0o700)

    response = cli("run", *command)

    guidance = response.pop("next_step")
    assert "Walkaway owns the wait" in guidance
    assert "resume this conversation" in guidance
    assert "end your turn" in guidance
    assert "unless the user explicitly asked" in guidance
    # The guidance belongs to this response, not to the job.
    [job] = cli("status")
    assert job["id"] == response["id"]
    assert set(response) <= set(job)
    assert "next_step" not in job


@pytest.mark.parametrize("refusal", ["monitor", "conversation", "worker"])
def test_unconfirmed_handoff_gives_no_waiting_guidance(cli, tmp_path, refusal):
    options = {
        "monitor": {"monitor": "offline"},
        "conversation": {"delivery_error": (-32601, "Method not found")},
        "worker": {},
    }[refusal]
    if refusal == "worker":
        # Local jobs start through this interpreter, which now cannot be run.
        driver = tmp_path / "walkaway"
        driver.write_text(
            f"#!{sys.executable}\n"
            "import sys\n"
            "from walkaway import cli\n"
            "sys.executable = '/nonexistent/python'\n"
            "cli.main()\n"
        )
        driver.chmod(0o700)
    with pytest.raises(subprocess.CalledProcessError) as error:
        cli("run", "--", "touch", "launched", **options)
    assert not error.value.output
    assert not Path("launched").exists()
    assert [job["state"] for job in cli("status")] == (
        ["unresolved"] if refusal == "worker" else []
    )


def test_new_jobs_record_their_agent_host(cli):
    policy = Path("check-condition")
    policy.write_text("#!/bin/sh\nexit 1\n")
    policy.chmod(0o700)

    launched = cli("run", "--", "true")
    watching = cli("run", "--policy", "./check-condition")

    assert launched["host"] == watching["host"] == "codex"
    assert {job["host"] for job in cli("status")} == {"codex"}


def test_saved_watch_delivers_pending_wake_up_after_upgrade(cli):
    # A watch saved by the retired CLI after its condition became true.
    saved = {
        "id": "legacy",
        "submitted_at_ns": 1,
        "thread": "original",
        "policy": [],
        "wake_up": {"id": "pending-wake", "state": "pending"},
        "kind": "watch",
        "state": "condition-met",
        "codex_backend": "daemon",
        "policy_executable": str(Path("old-check").absolute()),
        "policy_cwd": str(Path.cwd()),
    }
    Path("legacy.json").write_text(json.dumps(saved))
    turns = []
    with unix_serve(
        idle_daemon_responder(turns, "saved-turn"), "daemon.sock"
    ) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        [delivered] = cli("monitor", "--once")
        assert cli("monitor", "--once") == [delivered]

    assert delivered["wake_up"] == {
        "id": "pending-wake",
        "state": "delivered",
        "turn_id": "saved-turn",
    }
    [turn] = turns
    assert turn["threadId"] == "original"


def test_executable_policy_can_wake_before_local_command_exits(cli):
    policy = Path("check-condition")
    policy.write_text("""#!/bin/sh
[ "${WALKAWAY_LAUNCH_EXIT_CODE+x}" != x ] || exit 2
grep -qx ready "$WALKAWAY_LAUNCH_STDOUT"
""")
    policy.chmod(0o700)
    turns = []
    with unix_serve(
        idle_daemon_responder(turns, "early-turn"), "daemon.sock"
    ) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        job = cli(
            "run",
            "--policy",
            str(policy),
            "--",
            "/bin/sh",
            "-c",
            "echo ready; for i in $(seq 1 250); do test -f finish && exit 0; sleep 0.05; done; exit 1",
        )
        try:
            deadline = time.monotonic() + 5
            while not Path(job["stdout"]).read_text().strip():
                assert time.monotonic() < deadline, "No output from the command"
                time.sleep(0.02)
            [active] = cli("monitor", "--once")
            assert active["state"] == "running"
            assert active["wake_up"]["turn_id"] == "early-turn"
        finally:
            Path("finish").touch()
        deadline = time.monotonic() + 5
        while True:
            [done] = cli("status")
            if done["state"] == "succeeded":
                break
            assert time.monotonic() < deadline, "Local command result was not recorded"
            time.sleep(0.02)
        assert cli("monitor", "--once") == [done]
    assert job["submitted_at_ns"] <= active["finished_at_ns"] <= time.time_ns()
    assert done["finished_at_ns"] == active["finished_at_ns"]
    assert done["wake_up"] == active["wake_up"]
    assert len(turns) == 1


def test_policy_preserves_command_completion_during_evaluation(cli):
    policy = Path("check-condition")
    policy.write_text("""#!/bin/sh
[ "${WALKAWAY_LAUNCH_EXIT_CODE+x}" != x ] || exit 2
touch policy-started
for i in $(seq 1 200); do
    test ! -f allow-policy-finish || exit 0
    sleep 0.05
done
exit 2
""")
    policy.chmod(0o700)
    turns = []
    with unix_serve(idle_daemon_responder(turns, "race-turn"), "daemon.sock") as server:
        Thread(target=server.serve_forever, daemon=True).start()
        submitted = cli(
            "run",
            "--policy",
            "./check-condition",
            "--label",
            "Race",
            "--",
            "/bin/sh",
            "-c",
            "for i in $(seq 1 200); do "
            "if test -f policy-started; then echo result; exit 7; fi; "
            "sleep 0.05; done; exit 2",
        )
        with subprocess.Popen(
            ["walkaway", "monitor", "--once"], stdout=subprocess.PIPE, text=True
        ) as monitor:
            try:
                deadline = time.monotonic() + 5
                while True:
                    [completed] = cli("status")
                    if completed.get("exit_code") == 7:
                        break
                    assert time.monotonic() < deadline, (
                        "Worker could not save completion"
                    )
                    time.sleep(0.02)
                assert completed["wake_up"] is None
                assert monitor.poll() is None
            finally:
                Path("allow-policy-finish").touch()
            output, _ = monitor.communicate(timeout=5)
            assert monitor.returncode == 0
        [delivered] = json.loads(output)
        assert delivered["wake_up"]["turn_id"] == "race-turn"
        assert delivered["id"] == submitted["id"]
        assert delivered["label"] == "Race"
        assert delivered["state"] == "failed"
        assert delivered["exit_code"] == 7
        assert delivered["evidence"] == "local process exit"
        assert delivered["finished_at_ns"] == completed["finished_at_ns"]
        assert delivered["stdout"] == completed["stdout"]
        assert delivered["stderr"] == completed["stderr"]
        assert Path(delivered["stdout"]).read_text() == "result\n"
        assert cli("monitor", "--once") == [delivered]
    assert len(turns) == 1


@pytest.mark.parametrize(("exit_code", "outcome"), [(0, "succeeded"), (7, "failed")])
@pytest.mark.parametrize("mode", ["single", "array", "array-log-error"])
def test_wake_up_waits_for_idle_when_turn_cannot_be_steered(
    cli, exit_code, outcome, mode
):
    turns = []
    steers = []
    status = "active"

    def respond(socket):
        for raw in socket:
            request = json.loads(raw)
            method = request["method"]
            if method == "initialized":
                continue
            if method == "initialize":
                result = {"userAgent": "codex"}
            elif method == "thread/read":
                result = {
                    "thread": {
                        "id": request["params"]["threadId"],
                        "status": {"type": status},
                    }
                }
            elif method == "thread/turns/list":
                turn = {"id": "review-turn", "status": "inProgress", "items": []}
                result = {"data": [turn], "nextCursor": None}
            elif method == "turn/steer":
                # A review turn cannot be steered, so the Wake-up waits for idle.
                steers.append(request["params"])
                error = {"code": -32600, "message": "active turn is not steerable"}
                socket.send(json.dumps({"id": request["id"], "error": error}))
                continue
            else:
                assert method == "turn/start"
                turns.append(request["params"])
                result = {"turn": {"id": "new-turn"}}
            socket.send(json.dumps({"id": request["id"], "result": result}))

    Path("job.sh").write_text(f"exit {exit_code}\n")
    if mode == "array":
        job = legacy_sge_job(array_range="1-2")
        Path("queue").write_text("<job_info/>")
        for task in ("1", "2"):
            run = subprocess.run(
                ["bash", "wrapper"],
                env={**os.environ, "JOB_ID": "413", "SGE_TASK_ID": task},
                capture_output=True,
                check=False,
            )
            assert run.returncode == exit_code
            Path(job["stdout"].replace("$TASK_ID", task)).write_bytes(run.stdout)
    else:
        submitted = legacy_sge_job()
        with subprocess.Popen(["walkaway", "monitor"]) as monitor:
            try:
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    [running] = cli("status")
                    if running["state"] == "running":
                        break
                    time.sleep(0.05)
                else:
                    pytest.fail("Monitor did not observe the running job")
            finally:
                monitor.terminate()
        finish_job(exit_code=exit_code)
    with unix_serve(respond, "daemon.sock") as server:
        Thread(target=server.serve_forever, daemon=True).start()
        [busy] = cli("monitor", "--once")
        assert not turns
        assert [steer["expectedTurnId"] for steer in steers] == ["review-turn"]
        assert busy["wake_up"]["state"] == "pending"
        assert "not steerable" in busy["wake_up"]["error"]
        if mode == "array-log-error":
            legacy_sge_job(array_range="65", scheduler_id="414")
            Path("fail-last-batch").touch()
        status = "idle"
        cli("monitor", "--once")
        jobs = cli("monitor", "--once")
        done = next(job for job in jobs if job["scheduler_id"] == "413")
    [turn] = turns
    if mode != "array":
        assert done["id"] == submitted["id"]
    assert turn["threadId"] == "original"
    message = turn["input"][0]["text"]
    assert busy["wake_up"]["id"] in message
    assert f"CRC job 413 {outcome}." in message
    assert done["wake_up"]["turn_id"] == "new-turn"


def test_legacy_wake_up_recovers_after_dedicated_server_restart(cli):
    job = legacy_sge_job()
    # Simulate a job persisted before backend selection existed.
    del job["codex_backend"]
    Path(f"{job['id']}.json").write_text(json.dumps(job))
    finish_job()
    [offline] = cli("monitor", "--once")
    assert offline["wake_up"]["state"] == "pending"
    assert cli("status") == [offline]

    turns = []
    statuses = {"original": "notLoaded", "unrelated": "active"}

    def respond(socket):
        for raw in socket:
            request = json.loads(raw)
            method = request["method"]
            if method == "initialized":
                continue
            if method == "initialize":
                result = {"userAgent": "codex"}
            else:
                thread_id = request["params"]["threadId"]
                if method == "turn/start":
                    assert statuses[thread_id] == "idle"
                    turns.append(request["params"])
                    result = {"turn": {"id": "recovered-turn"}}
                else:
                    assert method in {"thread/read", "thread/resume"}
                    if method == "thread/resume":
                        statuses[thread_id] = "idle"
                    result = {
                        "thread": {
                            "id": thread_id,
                            "status": {"type": statuses[thread_id]},
                        }
                    }
            socket.send(json.dumps({"id": request["id"], "result": result}))

    with unix_serve(respond, "server.sock") as server:
        Thread(target=server.serve_forever, daemon=True).start()
        [recovered] = cli("monitor", "--once")
        assert cli("monitor", "--once") == [recovered]
    [turn] = turns
    assert turn["threadId"] == "original"
    wake_id = offline["wake_up"]["id"]
    assert wake_id in turn["input"][0]["text"]
    assert recovered["wake_up"] == {
        "id": wake_id,
        "state": "delivered",
        "turn_id": "recovered-turn",
    }


@pytest.mark.parametrize("unloaded", [False, True])
def test_wake_up_starts_a_fresh_turn_after_a_conversation_error(cli, unloaded):
    policy = Path("ready")
    policy.write_text("#!/bin/sh\ntest -f complete\n")
    policy.chmod(0o700)
    job = cli("run", "--policy", "./ready", "--label", "Results")
    turns = []
    history = [{"id": "submitting-turn", "status": "failed", "items": []}]

    def respond(socket):
        for raw in socket:
            request = json.loads(raw)
            params = request.get("params", {})
            if "threadId" in params:
                assert params["threadId"] == "original"
            match request["method"]:
                case "initialized":
                    continue
                case "initialize":
                    result = {"userAgent": "codex"}
                case "thread/read" | "thread/resume":
                    status = "systemError"
                    if unloaded and request["method"] == "thread/read":
                        status = "notLoaded"
                    result = {"thread": {"id": "original", "status": {"type": status}}}
                case "thread/turns/list":
                    result = {"data": history, "nextCursor": None}
                case "turn/start":
                    turns.append(params)
                    result = {"turn": {"id": "wake-turn", "status": "inProgress"}}
                case _:
                    pytest.fail(f"Unexpected Codex RPC: {request}")
            socket.send(json.dumps({"id": request["id"], "result": result}))

    with unix_serve(respond, "daemon.sock") as server:
        Thread(target=server.serve_forever, daemon=True).start()
        [waiting] = cli("monitor", "--once")
        assert waiting["wake_up"] is None
        assert not turns
        Path("complete").touch()
        [done] = cli("monitor", "--once")
        wake_id = done["wake_up"]["id"]
        assert done["wake_up"] == {
            "id": wake_id,
            "state": "delivered",
            "turn_id": "wake-turn",
        }
        [turn] = turns
        assert turn["threadId"] == "original"
        assert turn["input"][0]["text"] == (
            f'Walkaway Wake-up {wake_id}. Watch {job["id"]} "Results" '
            "met its Rendezvous condition."
        )
        history.append(
            {
                "id": "wake-turn",
                "status": "failed",
                "items": [{"type": "userMessage", "content": turn["input"]}],
            }
        )
        assert cli("monitor", "--once") == cli("status") == [done]
        assert len(turns) == 1


@pytest.mark.parametrize(
    ("reply", "kind", "status"),
    [
        ("rejected", "sge", "idle"),
        ("rejected", "sge", "systemError"),
        ("in-history", "sge", "idle"),
        ("in-history", "sge", "systemError"),
        ("ambiguous", "sge", "idle"),
        ("malformed-error", "sge", "idle"),
        ("invalid-history-id", "sge", "idle"),
        ("in-history", "local", "idle"),
        ("in-history", "labelled-local", "idle"),
    ],
)
def test_wake_up_reconciles_after_monitor_restart(cli, reply, kind, status):
    if kind in {"local", "labelled-local"}:
        label = ["--label", "Recover training"] if kind == "labelled-local" else []
        job = cli(
            "run",
            *label,
            "--wake-on",
            "success-only",
            "--",
            "/bin/sh",
            "-c",
            "echo ran >> executions",
        )
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            [saved] = cli("status")
            if saved["state"] == "succeeded":
                break
            time.sleep(0.02)
        else:
            pytest.fail("The local result was not saved while the monitor was down")
        assert saved["exit_code"] == 0
    else:
        job = legacy_sge_job()
        finish_job()
    [offline] = cli("monitor", "--once")
    wake_id = offline["wake_up"]["id"]
    attempts = []
    history = []

    def respond(socket):
        for raw in socket:
            request = json.loads(raw)
            method = request["method"]
            if method == "initialized":
                continue
            response = {"id": request["id"]}
            if method == "initialize":
                result = {"userAgent": "codex"}
            elif method == "thread/read":
                assert request["params"]["threadId"] == "original"
                result = {
                    "thread": {
                        "id": "original",
                        "status": {"type": status},
                    }
                }
            elif method == "thread/turns/list":
                assert request["params"]["threadId"] == "original"
                assert request["params"]["itemsView"] == "full"
                cursor = request["params"].get("cursor")
                if history and cursor is None:
                    result = {
                        "data": [
                            {
                                "id": "newer-turn",
                                "items": [
                                    {
                                        "type": "agentMessage",
                                        "text": f"Walkaway Wake-up {wake_id}.",
                                    }
                                ],
                            }
                        ],
                        "nextCursor": "older",
                    }
                else:
                    assert cursor == ("older" if history else None)
                    result = {"data": history, "nextCursor": None}
            else:
                assert method == "turn/start"
                assert request["params"]["threadId"] == "original"
                content = request["params"]["input"]
                attempts.append(content)
                if len(attempts) == 1:
                    if reply == "rejected":
                        response["error"] = {
                            "code": -32600,
                            "message": "Thread not found",
                        }
                        socket.send(json.dumps(response))
                        continue
                    if reply == "malformed-error":
                        socket.send(json.dumps({**response, "error": {"code": -32600}}))
                        continue
                    if reply in {"in-history", "invalid-history-id"}:
                        history.append(
                            {
                                "id": "accepted-turn" if reply == "in-history" else 123,
                                "items": [{"type": "userMessage", "content": content}],
                            }
                        )
                    return
                result = {"turn": {"id": "retry-turn"}}
            socket.send(json.dumps({**response, "result": result}))

    with unix_serve(respond, "daemon.sock") as server:
        Thread(target=server.serve_forever, daemon=True).start()
        [first] = cli("monitor", "--once")
        assert first["wake_up"]["state"] == (
            "pending" if reply == "rejected" else "uncertain"
        )
        assert first["wake_up"]["id"] == wake_id
        [recovered] = cli("monitor", "--once")
        assert cli("monitor", "--once") == cli("status") == [recovered]

    assert recovered["wake_up"]["id"] == wake_id
    if reply in {"ambiguous", "malformed-error", "invalid-history-id"}:
        assert recovered["wake_up"]["state"] == "uncertain"
        assert len(attempts) == 1
    else:
        assert recovered["wake_up"]["state"] == "delivered"
        assert "error" not in recovered["wake_up"]
        if reply == "rejected":
            assert recovered["wake_up"]["turn_id"] == "retry-turn"
            assert len(attempts) == 2
            assert attempts[0] == attempts[1]
        else:
            assert recovered["wake_up"]["turn_id"] == "accepted-turn"
            assert len(attempts) == 1
    if kind in {"local", "labelled-local"}:
        subject = f"Local job {job['id']}"
        if kind == "labelled-local":
            subject += ' "Recover training"'
        assert (
            attempts[0][0]["text"]
            == f"Walkaway Wake-up {wake_id}. {subject} succeeded."
        )
        assert Path("executions").read_text() == "ran\n"


def busy_daemon_responder(steers, *, drop_reply=False):
    """A Codex daemon whose original thread is mid-turn in `active-turn`."""

    def respond(socket):
        for raw in socket:
            request = json.loads(raw)
            params = request.get("params", {})
            match request["method"]:
                case "initialized":
                    continue
                case "initialize":
                    result = {"userAgent": "codex"}
                case "thread/read":
                    assert params["threadId"] == "original"
                    status = {"type": "active", "activeFlags": []}
                    result = {"thread": {"id": "original", "status": status}}
                case "thread/turns/list":
                    assert params["threadId"] == "original"
                    items = [{"type": "agentMessage", "text": "Working."}]
                    items += [
                        {"type": "userMessage", "content": steer["input"]}
                        for steer in steers
                    ]
                    turn = {"id": "active-turn", "status": "inProgress", "items": items}
                    result = {"data": [turn], "nextCursor": None}
                case "turn/steer":
                    assert params["threadId"] == "original"
                    steers.append(params)
                    if drop_reply and len(steers) == 1:
                        return
                    result = {"turnId": params["expectedTurnId"]}
                case _:
                    pytest.fail(f"Unexpected Codex RPC: {request}")
            socket.send(json.dumps({"id": request["id"], "result": result}))

    return respond


def test_busy_thread_receives_wake_up_mid_turn(cli):
    legacy_sge_job()
    finish_job()
    steers = []
    with unix_serve(busy_daemon_responder(steers), "daemon.sock") as server:
        Thread(target=server.serve_forever, daemon=True).start()
        [delivered] = cli("monitor", "--once")
        assert cli("monitor", "--once") == [delivered]
    [steer] = steers
    assert steer["expectedTurnId"] == "active-turn"
    wake_id = delivered["wake_up"]["id"]
    assert steer["input"][0]["text"].startswith(f"Walkaway Wake-up {wake_id}.")
    assert "CRC job 413 succeeded." in steer["input"][0]["text"]
    assert delivered["wake_up"] == {
        "id": wake_id,
        "state": "delivered",
        "turn_id": "active-turn",
    }


def test_dropped_steer_reply_is_reconciled_after_monitor_restart(cli):
    legacy_sge_job()
    finish_job()
    steers = []
    responder = busy_daemon_responder(steers, drop_reply=True)
    with unix_serve(responder, "daemon.sock") as server:
        Thread(target=server.serve_forever, daemon=True).start()
        [uncertain] = cli("monitor", "--once")
        assert uncertain["wake_up"]["state"] == "uncertain"
        [recovered] = cli("monitor", "--once")
        assert cli("monitor", "--once") == cli("status") == [recovered]
    assert len(steers) == 1
    assert recovered["wake_up"] == {
        "id": uncertain["wake_up"]["id"],
        "state": "delivered",
        "turn_id": "active-turn",
    }


def test_stdout_tail_can_start_mid_character(cli):
    legacy_sge_job()
    finish_job(prefix=b"\x80")
    [job] = cli("monitor", "--once")
    assert job["state"] == "succeeded"


@pytest.mark.parametrize(
    ("policy", "exit_code", "outcome", "wakes"),
    [
        ("success-only", 0, "succeeded", True),
        ("failure-only", 7, "failed", True),
        ("success-only", 7, "failed", False),
    ],
)
def test_array_waits_for_every_task(cli, policy, exit_code, outcome, wakes):
    Path("job.sh").write_text(f'if [ "$SGE_TASK_ID" = 6 ]; then exit {exit_code}; fi\n')
    job = legacy_sge_job(
        array_range="2-6:2",
        policy=[{"success-only": "succeeded", "failure-only": "failed"}[policy]],
    )
    assert list(job["tasks"]) == ["2", "4", "6"]
    assert job["scheduler_id"] == "413"
    assert job["stdout"].endswith(".$TASK_ID")

    def queue(*rows):
        Path("queue").write_text(
            "<job_info>"
            + "".join(
                "<job_list><JB_job_number>413</JB_job_number>"
                f"<JB_name>wa{job['id']}</JB_name>"
                f"<state>{state}</state><tasks>{tasks}</tasks></job_list>"
                for tasks, state in rows
            )
            + "</job_info>"
        )

    def finish(task, log_task):
        run = subprocess.run(
            ["bash", "wrapper"],
            env={**os.environ, "JOB_ID": "413", "SGE_TASK_ID": str(task)},
            capture_output=True,
            check=False,
        )
        assert run.returncode == (exit_code if task == 6 else 0)
        Path(job["stdout"].replace("$TASK_ID", str(log_task))).write_bytes(run.stdout)

    queue(("2", "r"), ("4-6:2", "qw"))
    [active] = cli("monitor", "--once")
    assert [task["state"] for task in active["tasks"].values()] == [
        "running",
        "queued",
        "queued",
    ]

    queue(("4", "r"))
    finish(2, 2)
    finish(4, 6)
    [partial] = cli("monitor", "--once")
    assert partial["tasks"]["2"]["state"] == "succeeded"
    assert partial["tasks"]["6"]["state"] == "awaiting evidence"
    assert partial["wake_up"] is None

    Path(job["stdout"].replace("$TASK_ID", "2")).unlink()
    queue()
    finish(4, 4)
    finish(6, 6)
    [done] = cli("monitor", "--once")
    assert [task["state"] for task in done["tasks"].values()] == [
        "succeeded",
        "succeeded",
        outcome,
    ]
    assert done["state"] == outcome
    assert (done["wake_up"] is not None) == wakes
    assert cli("monitor", "--once") == [done]


@pytest.mark.parametrize(
    ("last_exit", "wake_on_cancel", "outcome", "wakes"),
    [
        (0, False, "cancelled", False),
        (0, True, "cancelled", True),
        (7, False, "failed", True),
    ],
)
def test_cancel_whole_array_after_a_task_finishes(
    cli, last_exit, wake_on_cancel, outcome, wakes
):
    Path("queue").write_text("<job_info/>")
    job = legacy_sge_job(array_range="1-5", wake_on_cancel=wake_on_cancel)
    first_log = Path(job["stdout"].replace("$TASK_ID", "1"))
    first_log.write_text(f"WALKAWAY {job['id']} 413 1 0\n")
    [partial] = cli("monitor", "--once")
    first_log.unlink()

    deletion = Path("deletion")
    deletion.write_text(
        "owner has deleted job-array task 413.1\n"
        "owner has deleted job-array tasks 2-3 of job 413\n"
        "owner has deleted job-array task 413.4\n"
        "owner has deleted job 413\n"
        "owner has deleted job-array task 414.5\n"
        "owner has registered the job-array task 413.5 for deletion\n"
    )
    requested = cli("cancel", job["id"])
    [before] = json.loads(Path("before-delete").read_text())
    assert before["cancellation"]["status"] == "uncertain"
    assert requested["cancellation"]["status"] == "accepted"
    assert requested["tasks"] == partial["tasks"]
    deletion.unlink()
    assert cli("cancel", job["id"]) == requested
    assert Path("deletions").read_text().splitlines() == [f"qdel wa{job['id']} 2>&1"]

    Path(job["stdout"].replace("$TASK_ID", "2")).write_text(
        f"WALKAWAY {job['id']} 413 2 0\n"
    )
    [waiting] = cli("monitor", "--once")
    assert waiting["tasks"]["1"] == partial["tasks"]["1"]
    assert [task["state"] for task in waiting["tasks"].values()] == [
        "succeeded",
        "succeeded",
        "cancelled",
        "cancelled",
        "awaiting evidence",
    ]
    assert waiting["state"] == "awaiting evidence"
    assert waiting["wake_up"] is None

    Path(job["stdout"].replace("$TASK_ID", "5")).write_text(
        f"WALKAWAY {job['id']} 413 5 {last_exit}\n"
    )
    [done] = cli("monitor", "--once")
    assert done["state"] == outcome
    assert done["cancellation"] == requested["cancellation"]
    assert bool(done["wake_up"]) is wakes
    assert cli("monitor", "--once") == [done]


@pytest.mark.parametrize("wake_on_cancel", [False, True])
def test_matching_terminal_deletion_confirms_cancellation(cli, wake_on_cancel):
    submitted = legacy_sge_job(wake_on_cancel=wake_on_cancel)
    Path("deletion").write_text("owner has deleted job 413\n")
    result = cli("cancel", submitted["id"])
    [before] = json.loads(Path("before-delete").read_text())
    assert before["cancellation"]["status"] == "uncertain"
    assert result["cancellation"]["status"] == "accepted"
    assert result["state"] == "accepted"
    Path("queue").write_text("<job_info/>")
    Path("output").write_bytes(b"")
    [confirmed] = cli("monitor", "--once")
    assert confirmed["state"] == "cancelled"
    assert submitted["submitted_at_ns"] <= confirmed["finished_at_ns"] <= time.time_ns()
    assert confirmed["evidence"] == "owner has deleted job 413"
    assert bool(confirmed["wake_up"]) is wake_on_cancel
    assert cli("monitor", "--once") == [confirmed]


@pytest.mark.parametrize(
    "response",
    ["owner has registered the job 413 for deletion", "owner has deleted job 414"],
)
def test_unconfirmed_deletion_leaves_outcome_unresolved(cli, response):
    submitted = legacy_sge_job(wake_on_cancel=True)
    Path("deletion").write_text(response + "\n")
    cli("cancel", submitted["id"])
    Path("queue").write_text(Path("queue").read_text().replace(">r<", ">dr<"))
    [active] = cli("monitor", "--once")
    assert active["scheduler_state"] == "dr"
    assert active["wake_up"] is None
    Path("queue").write_text("<job_info/>")
    Path("output").write_bytes(b"exit status 137\n")
    [absent] = cli("monitor", "--once")
    assert absent["state"] == "awaiting evidence"
    assert absent["wake_up"] is None
    assert absent["cancellation"]["response"] == response


def test_confirmed_completion_wins_cancellation_race(cli):
    submitted = legacy_sge_job(wake_on_cancel=True)
    Path("deletion").write_text("owner has deleted job 413\n")
    cli("cancel", submitted["id"])
    finish_job()
    [result] = cli("monitor", "--once")
    assert result["state"] == "succeeded"
    assert result["cancellation"]["status"] == "accepted"
    assert result["wake_up"]["state"] == "pending"


def test_array_retains_completed_batches_after_ssh_failure(cli):
    job = legacy_sge_job(array_range="1-65")
    Path("queue").write_text(
        "<job_info><job_list><JB_job_number>413</JB_job_number>"
        f"<JB_name>wa{job['id']}</JB_name><state>r</state><tasks>65</tasks>"
        "</job_list></job_info>"
    )
    [running] = cli("monitor", "--once")
    assert running["tasks"]["65"]["state"] == "running"
    Path("queue").write_text("<job_info/>")
    first_log = Path(job["stdout"].replace("$TASK_ID", "1"))
    first_log.write_text(f"WALKAWAY {job['id']} 413 1 0\n")
    Path("fail-last-batch").touch()

    [partial] = cli("monitor", "--once")
    assert partial["observation_error"]
    assert partial["tasks"]["1"]["state"] == "succeeded"
    assert partial["crc_reachable"] is False
    assert partial["tasks"]["65"]["state"] == "running"
    assert partial["tasks"]["65"]["scheduler_state"] == "r"
    assert partial["wake_up"] is None

    first_log.unlink()
    Path("fail-last-batch").unlink()
    [resumed] = cli("monitor", "--once")
    assert resumed["tasks"]["1"] == partial["tasks"]["1"]
    assert resumed["tasks"]["65"]["state"] == "awaiting evidence"
    assert "observation_error" not in resumed


@pytest.mark.parametrize("legacy", [False, True])
def test_range_mismatch_cannot_be_recovered_from_job_name(cli, legacy):
    job = legacy_sge_job(array_range="1-2", scheduler_id=None)
    job["error"] = "qsub accepted an unexpected array range: 413.1-3:1"
    if not legacy:
        job["reported_array_range"] = "1-3:1"
    Path(f"{job['id']}.json").write_text(json.dumps(job))
    Path("queue").write_text(
        "<job_info><job_list><JB_job_number>413</JB_job_number>"
        f"<JB_name>wa{job['id']}</JB_name>"
        "<state>r</state><tasks>1</tasks></job_list></job_info>"
    )

    [observed] = cli("monitor", "--once")
    assert observed == job
    assert not Path("submissions").exists()


def test_reused_job_number_does_not_hide_array_marker(cli):
    job = legacy_sge_job(array_range="1")
    Path("queue").write_text(
        "<job_info><job_list><JB_job_number>413</JB_job_number>"
        "<JB_name>unrelated</JB_name><state>r</state><tasks>1</tasks>"
        "</job_list></job_info>"
    )
    Path(job["stdout"].replace("$TASK_ID", "1")).write_text(
        f"WALKAWAY {job['id']} 413 1 0\n"
    )
    [confirmed] = cli("monitor", "--once")
    assert confirmed["state"] == "succeeded"
    assert confirmed["wake_up"]["state"] == "pending"


def test_unreadable_array_log_does_not_hide_sibling_marker(cli):
    Path("queue").write_text("<job_info/>")
    job = legacy_sge_job(array_range="1-2")
    tail = Path("tail")
    tail.write_text(
        '#!/bin/bash\nif [[ "${!#}" == *".out.1" ]]; then exit 1; fi\n'
        'exec /usr/bin/tail "$@"\n'
    )
    tail.chmod(0o700)
    for task in ("1", "2"):
        Path(job["stdout"].replace("$TASK_ID", task)).write_text(
            f"WALKAWAY {job['id']} 413 {task} 0\n"
        )

    [partial] = cli("monitor", "--once")
    assert partial["observation_error"] == "Could not read stdout for array tasks: 1"
    assert partial["tasks"]["1"]["state"] == "awaiting evidence"
    assert partial["tasks"]["2"]["state"] == "succeeded"
    assert partial["wake_up"] is None


def test_ssh_outage_preserves_observation_and_recovers_same_job(cli):
    submitted = legacy_sge_job()
    [running] = cli("monitor", "--once")
    Path("offline").touch()
    cli("monitor", now=1000, continuous=True)
    [offline] = cli("status")
    assert offline["crc_reachable"] is False
    assert offline["state"] == running["state"] == "running"
    assert offline["scheduler_state"] == running["scheduler_state"] == "r"
    assert offline["wake_up"] is None

    checks = Path("queue-checks").read_text()
    cli("monitor", now=1030, continuous=True)
    assert Path("queue-checks").read_text() == checks
    cli("monitor", now=1060, continuous=True)
    assert (
        len(Path("queue-checks").read_text().splitlines())
        == len(checks.splitlines()) + 1
    )

    finish_job()
    Path("offline").unlink()
    checks = Path("queue-checks").read_text()
    cli("monitor", now=1120, continuous=True)
    assert Path("queue-checks").read_text() == checks
    cli("monitor", now=1180, continuous=True)
    [recovered] = cli("status")
    assert recovered["id"] == submitted["id"]
    assert recovered["scheduler_id"] == submitted["scheduler_id"]
    assert recovered["thread"] == submitted["thread"]
    assert "crc_reachable" not in recovered
    assert recovered["state"] == "succeeded"
    assert recovered["wake_up"]["state"] == "pending"
    assert not Path("submissions").exists()


@pytest.mark.parametrize(
    ("log", "reason"),
    [
        ("", "missing completion marker"),
        ("WALKAWAY {id} 414 0\n", "mismatched completion marker"),
        (
            "WALKAWAY {id} 413 0\nWALKAWAY {id} 413 7\n",
            "conflicting completion markers",
        ),
    ],
)
def test_reconcile_late_matching_evidence_after_grace_period(cli, log, reason):
    job = legacy_sge_job(policy=["failed"])
    Path("queue").write_text("<job_info/>")
    Path("output").write_text(log.format(id=job["id"]))
    [awaiting] = cli("monitor", "--once", now=1000)
    assert awaiting["state"] == "awaiting evidence"
    assert awaiting["wake_up"] is None

    cli("monitor", now=1120, continuous=True)
    [unresolved] = cli("status")
    assert unresolved["state"] == "unresolved"
    assert unresolved["unresolved_reason"] == reason
    assert unresolved["wake_up"] is None

    Path("output").write_text(f"WALKAWAY {job['id']} 413 7\n")
    checks = Path("queue-checks").read_text()
    cli("monitor", now=1150, continuous=True)
    assert Path("queue-checks").read_text() == checks
    assert cli("status") == [unresolved]

    cli("monitor", now=1420, continuous=True)
    [done] = cli("status")
    assert done["state"] == "failed"
    assert "unresolved_reason" not in done
    assert done["wake_up"]["state"] == "pending"


def test_label_is_saved_and_included_in_local_wake_up(cli):
    turns = []
    with unix_serve(
        idle_daemon_responder(turns, "label-turn"), "daemon.sock"
    ) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        submitted = cli("run", "--label", "Train ResNet-50, 4 epochs", "--", "true")
        deadline = time.monotonic() + 5
        while True:
            [job] = cli("status")
            if job["state"] == "succeeded":
                break
            assert time.monotonic() < deadline
            time.sleep(0.02)
        [delivered] = cli("monitor", "--once")
    assert (
        submitted["label"]
        == job["label"]
        == delivered["label"]
        == "Train ResNet-50, 4 epochs"
    )
    [turn] = turns
    assert turn["input"][0]["text"] == (
        f"Walkaway Wake-up {delivered['wake_up']['id']}. "
        f'Local job {job["id"]} "Train ResNet-50, 4 epochs" succeeded.'
    )


@pytest.mark.parametrize("launch", [False, True])
def test_label_with_executable_policy(cli, launch):
    policy = Path("check-condition")
    policy.write_text("#!/bin/sh\nexit 0\n")
    policy.chmod(0o700)
    command = ["--", "ssh", "bastion", "qsub -terse ./job.sh"] if launch else []
    turns = []
    with unix_serve(
        idle_daemon_responder(turns, "policy-label"), "daemon.sock"
    ) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        submitted = cli(
            "run", "--policy", "./check-condition", "--label", "Check results", *command
        )
        if launch:
            deadline = time.monotonic() + 5
            while True:
                [job] = cli("status")
                if job.get("exit_code") == 0:
                    break
                assert time.monotonic() < deadline
                time.sleep(0.02)
            assert Path("submissions").read_text() == "qsub -terse ./job.sh\n"
        [delivered] = cli("monitor", "--once")
        assert cli("status") == [delivered]
    assert submitted["label"] == delivered["label"] == "Check results"
    [turn] = turns
    subject = "Local job" if launch else "Watch"
    assert turn["input"][0]["text"] == (
        f"Walkaway Wake-up {delivered['wake_up']['id']}. "
        f'{subject} {submitted["id"]} "Check results" met its Rendezvous condition.'
    )


@pytest.mark.parametrize(
    "label", ["", "   ", "a" * 81, "a\nb", "\ta", "a\x7fb", "a\u0085b", "a\u2028b"]
)
@pytest.mark.parametrize("mode", ["local", "watch", "crc"])
def test_invalid_label_refuses_handoff(cli, label, mode):
    policy = Path("check-condition")
    policy.write_text("#!/bin/sh\ntouch checked\n")
    policy.chmod(0o700)
    args = {
        "local": ["--", "touch", "launched"],
        "watch": ["--policy", "./check-condition"],
        "crc": [
            "--policy",
            "./check-condition",
            "--",
            "ssh",
            "bastion",
            "qsub ./job.sh",
        ],
    }[mode]
    with pytest.raises(subprocess.CalledProcessError) as error:
        cli("run", "--label", label, *args)
    assert error.value.returncode == 2
    assert cli("status") == []
    assert not Path("launched").exists()
    assert not Path("checked").exists()
    assert not Path("submissions").exists()
    assert not list(Path(".").glob("*.worker.lock"))


def test_top_empty(cli, monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    assert subprocess.check_output(["walkaway", "top"], text=True).strip() == (
        "no jobs · walkaway run -- <command>"
    )


def test_top_snapshot(cli, monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("COLUMNS", "120")
    now = time.time_ns()
    hour = 3600 * 10**9
    records = [
        {
            "id": "aaaa1111" * 4,
            "kind": "local",
            "label": "Train model",
            "argv": ["/bin/sh", "-c", "echo training"],
            "state": "running",
        },
        {
            "id": "bbbb2222" * 4,
            "kind": "watch",
            "policy_executable": "/tmp/check",
            "policy": [],
            "state": "watching",
            "policy_error": "bad condition",
        },
        {
            "id": "cccc3333" * 4,
            "state": "failed",
            "finished_at_ns": now - hour,
            "wake_up": {"state": "pending", "error": "offline"},
        },
        {"id": "dddd4444" * 4, "state": "succeeded", "wake_up": {"state": "delivered"}},
        {
            "id": "eeee5555" * 4,
            "state": "succeeded",
            "submitted_at_ns": now - 48 * hour,
            "wake_up": {"state": "delivered"},
        },
    ]
    for i, data in enumerate(records):
        job: dict = {
            "submitted_at_ns": now - (i + 1) * hour,
            "thread": "12345678-original",
            "state": "accepted",
            "scheduler_id": "413",
            "script": "echo CRC",
            "policy": ["succeeded", "failed"],
            "stdout": "output.txt",
            "wake_up": None,
        }
        job.update(data)
        Path(job["id"] + ".json").write_text(json.dumps(job))
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in Path().glob("*.json")}
    output = subprocess.check_output(["walkaway", "top"], text=True, timeout=5)
    for value in (
        "walkaway",
        "last 24h",
        "ID",
        "JOB",
        "STATE",
        "WAKE-UP",
        "CONVERSATION",
        "Train model",
        "◠ running",
        "⌁ check",
        "✗ failed",
        "! unreachable",
        "✓ delivered",
        "—",
        "CRC 413",
        "aaaa1111" * 4,
        "12345678-original",
        "echo training",
        "success-or-failure",
        "output.txt",
    ):
        assert value in output
    assert (
        output.index("aaaa1111")
        < output.index("bbbb2222")
        < output.index("cccc3333")
        < output.index("dddd4444")
    )
    assert "eeee5555" not in output
    assert before == {
        p: (p.read_bytes(), p.stat().st_mtime_ns) for p in Path().glob("*.json")
    }
    assert not Path("queue-checks").exists()
    monkeypatch.setenv("COLUMNS", "60")
    narrow = subprocess.check_output(["walkaway", "top"], text=True, timeout=5)
    for value in ("ID", "JOB", "STATE", "WAKE-UP", "◠ running"):
        assert value in narrow
    assert "CONVERSATION" not in narrow
    assert "1h" not in narrow
    monkeypatch.setenv("COLUMNS", "40")
    compact = subprocess.check_output(["walkaway", "top"], text=True, timeout=5)
    for value in ("ID", "JOB", "STATE", "WAKE-UP", "aaaa1111"):
        assert value in compact


def test_top_wake_states_and_recent_finish(cli, monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("COLUMNS", "110")
    now = time.time_ns()
    hour = 3600 * 10**9
    shared = {
        "host": "claude",
        "session": "abcdef01-full-session",
        "kind": "local",
        "argv": ["/bin/sh", "-c", "echo fallback"],
        "stdout": "local.out",
        "policy": ["succeeded", "failed"],
    }
    records = [
        {
            "id": "sending1" * 4,
            "state": "queued",
            "submitted_at_ns": now - hour,
            "wake_up": {
                "state": "uncertain",
                "notified": ["held"],
                "sent_to": "new-process",
                "sent_at": time.time(),
            },
        },
        {
            "id": "heldwake" * 4,
            "state": "succeeded",
            "submitted_at_ns": now - 2 * hour,
            "wake_up": {
                "state": "uncertain",
                "sent_to": "old-process",
                "sent_at": time.time() - 20,
            },
        },
        {
            "id": "oldfinis" * 4,
            "state": "failed",
            "submitted_at_ns": now - 48 * hour,
            "finished_at_ns": now - hour,
            "policy": ["succeeded"],
            "wake_up": None,
            "label": "Long label " * 7,
        },
    ]
    for record in records:
        Path(f"{record['id']}.json").write_text(json.dumps({**shared, **record}))
    cancellation = Path("cancellations")
    cancellation.mkdir()
    (cancellation / f"{records[0]['id']}.json").write_text(
        json.dumps({"status": "accepted"})
    )
    output = subprocess.check_output(["walkaway", "top"], text=True, timeout=5)
    for value in (
        "echo fallback",
        "· queued",
        "↻ sending",
        "! held",
        "oldfinis",
        "⌁ Long label",
        "…",
        "claude abcdef01",
        "abcdef01-full-session",
        "Cancellation  accepted",
    ):
        assert value in output
    assert "· waiting" not in output
    assert (
        output.index("sending1") < output.index("heldwake") < output.index("oldfinis")
    )


@pytest.mark.parametrize("quit_key", ["q", "interrupt"])
def test_top_live(cli, monkeypatch, quit_key):
    import pty
    import select
    import termios

    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setenv("COLUMNS", "120")
    monkeypatch.setenv("LINES", "40")
    job = {
        "id": "aaaa1111" * 4,
        "submitted_at_ns": time.time_ns(),
        "kind": "local",
        "argv": ["echo", "first"],
        "thread": "first-conversation",
        "state": "running",
        "policy": ["succeeded", "failed"],
    }
    path = Path(job["id"] + ".json")
    path.write_text(json.dumps(job))
    for identifier, age, state, conversation in [
        ("bbbb2222" * 4, 10, "running", "second-conversation"),
        ("cccc3333" * 4, 48 * 3600, "succeeded", "old-conversation"),
    ]:
        other = {
            **job,
            "id": identifier,
            "submitted_at_ns": time.time_ns() - age * 10**9,
            "state": state,
            "thread": conversation,
            "wake_up": {"state": "delivered"},
        }
        Path(identifier + ".json").write_text(json.dumps(other))
    master, slave = pty.openpty()
    before = termios.tcgetattr(slave)
    # A suite started as a background job would pass on its ignored SIGINT.
    inherited = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        process = subprocess.Popen(
            ["walkaway", "top"], stdin=slave, stdout=slave, stderr=slave
        )
    finally:
        signal.signal(signal.SIGINT, inherited)

    def wait_for(value):
        output = b""
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if select.select([master], [], [], 0.1)[0]:
                output += os.read(master, 65536)
                if value.encode() in output:
                    return output
        pytest.fail(f"Missing {value!r} in {output!r}")

    try:
        initial = wait_for("first-conversation")
        assert b"last 24h" in initial
        assert b"cccc3333" not in initial
        job["label"] = "Updated label"
        path.write_text(json.dumps(job))
        wait_for("Updated label")
        os.write(master, b"j")
        wait_for("second-conversation")
        os.write(master, b"\x1b[A")
        wait_for("first-conversation")
        os.write(master, b"a")
        assert b"all" in wait_for("cccc3333")
        if quit_key == "q":
            os.write(master, b"q")
        else:
            process.send_signal(signal.SIGINT)
        output = wait_for("\x1b[?25h")
        assert b"Traceback" not in output
        assert process.wait(timeout=5) == 0
        assert termios.tcgetattr(slave) == before
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        os.close(master)
        os.close(slave)


def test_monitor_delivers_local_wake_ups_between_external_checks(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from walkaway import cli as command
    from walkaway import lifecycle, sge

    now = 0
    queue_checks = []
    deliveries = []
    policy_log = tmp_path / "policy-checks"
    policy = tmp_path / "policy"
    policy.write_text("#!/bin/sh\necho check >> policy-checks\nexit 1\n")
    policy.chmod(0o700)

    lifecycle.save(
        tmp_path,
        {
            "id": "scheduler",
            "scheduler_id": "413",
            "state": "running",
            "wake_up": None,
        },
    )
    lifecycle.save(
        tmp_path,
        {
            "id": "policy",
            "kind": "watch",
            "state": "watching",
            "wake_up": None,
            "policy_executable": str(policy),
            "policy_cwd": str(tmp_path),
        },
    )

    def queue():
        queue_checks.append(now)
        return [sge.QueueJob("413", "", "r", (None,))]

    def deliver(home, job_id):
        deliveries.append((now, job_id))
        job = lifecycle.read_job(lifecycle.job_path(home, job_id))
        job["wake_up"]["state"] = "delivered"
        lifecycle.save(home, job)

    class StopMonitor(Exception):
        pass

    def sleep(seconds):
        nonlocal now
        assert seconds == 5
        now += seconds
        if now == 5:
            lifecycle.save(
                tmp_path,
                {
                    "id": "local",
                    "kind": "local",
                    "state": "succeeded",
                    "wake_up": {"state": "pending"},
                },
            )
        if now > 30:
            raise StopMonitor

    monkeypatch.setattr(
        command,
        "time",
        SimpleNamespace(monotonic=lambda: now, sleep=sleep, time=time.time),
    )
    monkeypatch.setattr(sge, "queue", queue)
    monkeypatch.setattr(command.delivery, "deliver", deliver)

    with pytest.raises(StopMonitor):
        command.monitor(tmp_path, once=False)

    assert deliveries == [(5, "local")]
    assert queue_checks == [0, 30]
    assert policy_log.read_text().splitlines() == ["check", "check"]


@contextmanager
def desktop_server(cli, *, reply="accepted", owner="open"):
    from types import SimpleNamespace

    desktop = SimpleNamespace(
        queue=[],
        history=[],
        attempts=[],
        resumes=[],
        released=[],
        queue_available=True,
        history_available=True,
    )

    def respond(connection):
        for raw in connection:
            request = json.loads(raw)
            params = request.get("params", {})
            match request["method"]:
                case "initialized":
                    continue
                case "initialize":
                    assert params["capabilities"]["experimentalApi"]
                    result = {"userAgent": "codex"}
                case "thread/queue/add":
                    assert params["threadId"] == "original"
                    [saved] = cli("status")
                    assert saved["wake_up"]["state"] == "uncertain"
                    entry = {
                        "id": "entry",
                        "input": params["input"],
                        "clientUserMessageId": params["clientUserMessageId"],
                    }
                    desktop.attempts.append(entry)
                    if reply == "rejected" and len(desktop.attempts) == 1:
                        error = {"code": -32602, "message": "invalid input"}
                        connection.send(
                            json.dumps({"id": request["id"], "error": error})
                        )
                        return
                    desktop.queue.append(entry)
                    if reply == "internal-error":
                        error = {"code": -32603, "message": "internal error"}
                        connection.send(
                            json.dumps({"id": request["id"], "error": error})
                        )
                        return
                    if reply == "lost-reply":
                        return
                    result = {"queuedSubmission": entry}
                case "thread/queue/list":
                    assert params["threadId"] == "original"
                    if not desktop.queue_available:
                        return
                    if params.get("cursor") is None:
                        result = {
                            "data": [{"id": "other", "clientUserMessageId": "other"}],
                            "nextCursor": "more",
                        }
                    else:
                        assert params["cursor"] == "more"
                        result = {"data": desktop.queue, "nextCursor": None}
                case "thread/resume":
                    desktop.resumes.append(params)
                    if owner == "exits" and len(desktop.resumes) == 2:
                        result = {
                            "thread": {"id": "original", "status": {"type": "idle"}}
                        }
                        connection.send(
                            json.dumps({"id": request["id"], "result": result})
                        )
                        continue
                    error = {
                        "code": -32600,
                        "message": "thread original already has an active writer",
                    }
                    if owner == "blocked":
                        error["message"] = "saved permission profile unavailable"
                        if len(desktop.resumes) == 1:
                            error = {
                                "code": -32603,
                                "message": "temporarily unavailable",
                            }
                    connection.send(json.dumps({"id": request["id"], "error": error}))
                    continue
                case "thread/unsubscribe":
                    desktop.released.append(params["threadId"])
                    result = {"status": "unsubscribed"}
                case "thread/turns/list":
                    assert params["threadId"] == "original"
                    if not desktop.history_available:
                        return
                    result = {"data": desktop.history, "nextCursor": None}
                case _:
                    pytest.fail(f"Unexpected Desktop RPC: {request}")
            connection.send(json.dumps({"id": request["id"], "result": result}))

    with unix_serve(respond, "daemon.sock") as server:
        Thread(target=server.serve_forever, daemon=True).start()
        yield desktop


@pytest.mark.parametrize(
    "scenario,owner",
    [
        ("watch", "open"),
        ("local", "open"),
        ("lost-reply", "open"),
        ("rejected", "open"),
        ("internal-error", "open"),
        ("local", "blocked"),
        ("watch", "exits"),
    ],
)
def test_desktop_waits_for_user_message_in_original_conversation(
    cli, monkeypatch, scenario, owner
):
    monkeypatch.setenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")
    if scenario == "watch":
        policy = Path("ready")
        policy.write_text("#!/bin/sh\ntest -f complete\n")
        policy.chmod(0o700)
        job = cli(
            "run", "--policy", "./ready", "--label", "Results", thread="notLoaded"
        )
        [waiting] = cli("monitor", "--once")
        assert waiting["wake_up"] is None
        Path("complete").touch()
        outcome = "condition-met"
        subject = f'Watch {job["id"]} "Results" met its Rendezvous condition.'
    else:
        job = cli("run", "--label", "Results", "--", "true", thread="notLoaded")
        deadline = time.monotonic() + 5
        while cli("status")[0]["state"] == "running":
            assert time.monotonic() < deadline
            time.sleep(0.02)
        outcome = "succeeded"
        subject = f'Local job {job["id"]} "Results" succeeded.'
    assert job["codex_backend"] == "desktop"
    monkeypatch.delenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE")
    monkeypatch.setenv("CODEX_THREAD_ID", "unrelated")
    notifier = Path("osascript")
    notifier.write_text("""#!/bin/sh
if [ -f fail-once ]; then rm fail-once; exit 1; fi
for text; do :; done
echo "$text" >> notices
""")
    notifier.chmod(0o700)
    if owner == "blocked":
        Path("fail-once").touch()
    with desktop_server(cli, reply=scenario, owner=owner) as desktop:
        history = desktop.history
        if scenario == "local":
            history.append({"id": "submitting", "status": "inProgress", "items": []})

        [queued] = cli("monitor", "--once")
        if scenario == "rejected":
            assert queued["wake_up"]["state"] == "pending"
            [queued] = cli("monitor", "--once")
            assert desktop.attempts[0] == desktop.attempts[1]
        if scenario in {"lost-reply", "internal-error"}:
            assert queued["wake_up"]["state"] == "uncertain"
            assert "uncertain" in subprocess.check_output(
                ["walkaway", "top"], text=True
            )
            [queued] = cli("monitor", "--once")
        assert queued["state"] == outcome
        wake = queued["wake_up"]
        assert wake["state"] == "queued"
        assert wake["submission_id"] == "entry"
        assert "· queued" in subprocess.check_output(["walkaway", "top"], text=True)
        if owner != "blocked":
            assert "error" not in wake
        assert "turn_id" not in wake
        resume = {
            "threadId": "original",
            "excludeTurns": True,
            "config": {"thread_unload_delay_secs": 1},
        }
        assert desktop.resumes == [resume]
        assert not Path("notices").exists()
        if owner == "blocked":
            assert Path("fail-once").exists()
            assert "temporarily unavailable" in wake["error"]
            [retry] = cli("monitor", "--once")
            assert not Path("fail-once").exists()
            assert "Reopen" in retry["wake_up"]["error"]
            [queued] = cli("monitor", "--once")
            assert queued["wake_up"]["submission_id"] == "entry"
            assert queued["exit_code"] == 0
        assert cli("monitor", "--once") == [queued]
        attempts = 4 if owner == "blocked" else 2
        assert desktop.resumes == [resume] * attempts
        assert desktop.released == (["original"] if owner == "exits" else [])
        [entry] = desktop.queue
        assert entry["clientUserMessageId"] == wake["id"]
        assert entry["input"][0]["text"] == f"Walkaway Wake-up {wake['id']}. {subject}"
        if history:
            history[0]["status"] = "completed"
        desktop.queue.clear()
        # After pickup the resume error clears while history catches up.
        queued["wake_up"].pop("error", None)
        if scenario == "lost-reply":
            desktop.history_available = False
            [offline] = cli("monitor", "--once")
            assert offline["wake_up"]["state"] == "queued"
            assert offline["wake_up"]["error"]
            desktop.history_available = True
        history.append(
            {
                "id": "busy",
                "items": [
                    {"type": "agentMessage", "text": entry["input"][0]["text"]},
                    {
                        "type": "userMessage",
                        "content": [{"type": "text", "text": "other"}],
                    },
                ],
            }
        )
        assert cli("monitor", "--once") == [queued]
        history.append(
            {
                "id": "pickup",
                "items": [{"type": "userMessage", "content": entry["input"]}],
            }
        )
        [done] = cli("monitor", "--once")
        assert desktop.resumes == [resume] * attempts
        expected = {
            "submission_id": "entry",
            "id": wake["id"],
            "state": "delivered",
            "turn_id": "pickup",
        }
        if owner == "blocked":
            [notice] = Path("notices").read_text().splitlines()
            assert subject in notice
            assert "Reopen" in notice and "original" in notice and "Desktop" in notice
            expected["notified"] = ["unreachable"]
        else:
            assert not Path("notices").exists()
        assert done["wake_up"] == expected
        assert cli("monitor", "--once") == [done]
        assert desktop.queue == []
        assert len(desktop.attempts) == (2 if scenario == "rejected" else 1)


def test_desktop_restart_after_dequeue_and_before_delivery_receipt(cli, monkeypatch):
    monkeypatch.setenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")
    job = cli(
        "run",
        "--label",
        "Once",
        "--",
        "sh",
        "-c",
        "echo run >> launches",
        thread="notLoaded",
    )
    monkeypatch.delenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE")
    monkeypatch.setenv("CODEX_THREAD_ID", "unrelated")
    deadline = time.monotonic() + 5
    while cli("status")[0]["state"] == "running":
        assert time.monotonic() < deadline
        time.sleep(0.02)
    with desktop_server(cli, reply="lost-reply") as desktop:
        [sent] = cli("monitor", "--once")
        assert sent["wake_up"]["state"] == "uncertain"
        entry = desktop.queue.pop()
        desktop.queue_available = False
        [offline] = cli("monitor", "--once")
        assert offline["wake_up"]["state"] == "uncertain"
        assert offline["wake_up"]["error"]
        desktop.queue_available = True
        desktop.history.append(
            {
                "id": "other",
                "items": [
                    {
                        "type": "userMessage",
                        "content": [
                            {"type": "text", "text": "Walkaway Wake-up other."}
                        ],
                    }
                ],
            }
        )
        for _ in range(2):
            [gap] = cli("monitor", "--once")
            assert gap["wake_up"]["state"] == "uncertain"
        desktop.history.append(
            {
                "id": "pickup",
                "items": [{"type": "userMessage", "content": entry["input"]}],
            }
        )
        # Stop at the filesystem boundary after the receipt is written but
        # before it replaces the last durable job record.
        interrupt = """
import json, os, sys
from pathlib import Path
from walkaway.cli import main

def interrupt_save(event, args):
    if event == 'os.rename' and str(args[1]).endswith('.json'):
        record = json.loads(Path(args[0]).read_text())
        if (record.get('wake_up') or {}).get('state') == 'delivered':
            os._exit(77)

sys.addaudithook(interrupt_save)
sys.argv = ['walkaway', 'monitor', '--once']
main()
"""
        result = subprocess.run(
            [sys.executable, "-c", interrupt], check=False, timeout=5
        )
        assert result.returncode == 77
        assert cli("status") == [gap]
        [done] = cli("monitor", "--once")
        assert done["id"] == job["id"]
        assert done["wake_up"] == {
            "id": sent["wake_up"]["id"],
            "state": "delivered",
            "turn_id": "pickup",
        }
        assert cli("monitor", "--once") == [done]
        assert len(desktop.attempts) == 1
        assert Path("launches").read_text() == "run\n"


@pytest.mark.parametrize("origin", ["Codex VS Code", "codex_cli_rs", "unknown"])
def test_unloaded_saved_editor_thread_is_insufficient(cli, monkeypatch, origin, capfd):
    monkeypatch.setenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", origin)

    def editor_source(request, result):
        if request["method"] == "thread/read":
            result["thread"]["source"] = "vscode"
        return result

    with pytest.raises(subprocess.CalledProcessError):
        cli(
            "run",
            "--",
            "touch",
            "started",
            thread="notLoaded",
            rpc_override=editor_source,
        )
    assert "Codex Desktop" in capfd.readouterr().err
    assert not Path("started").exists()
    assert cli("status") == []


@pytest.mark.parametrize(
    "failure, command, diagnostic",
    [
        ("thread/queue/list", ["--", "ssh", "bastion", "qsub job.sh"], "queue"),
        ("thread/queue/add", ["--", "touch", "started"], "queue"),
        ("thread/turns/list", ["--policy", "/usr/bin/true"], "history"),
        ("thread/read", ["--", "touch", "started"], "different thread"),
    ],
)
def test_desktop_refuses_before_acceptance(
    cli, monkeypatch, capfd, failure, command, diagnostic
):
    monkeypatch.setenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")

    def unsupported(request, result):
        if request["method"] == failure:
            if failure == "thread/read":
                result["thread"]["id"] = "same-project-neighbor"
            elif failure == "thread/turns/list":
                return {"data": [{"id": "hidden", "itemsView": "notLoaded"}]}
            else:
                return {"data": None}
        return result

    error = (-32601, "Method not found") if failure == "thread/queue/add" else None
    with pytest.raises(subprocess.CalledProcessError):
        cli(
            "run",
            *command,
            thread="notLoaded",
            rpc_override=unsupported,
            delivery_error=error,
        )
    reason = capfd.readouterr().err
    assert "before launch" in reason
    assert diagnostic in reason
    assert not Path("started").exists()
    assert not Path("submissions").exists()
    assert cli("status") == []


def test_loaded_desktop_stays_on_daemon(cli, monkeypatch):
    monkeypatch.setenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")
    job = cli("run", "--policy", "/usr/bin/true", thread="active")
    assert job["codex_backend"] == "daemon"
