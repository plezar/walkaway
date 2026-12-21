"""Observe one native Codex background-exit probe on an isolated shared daemon."""

import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from websockets.sync.client import unix_connect


def run(mode, output, model):
    daemon = json.loads(
        subprocess.check_output(
            ["codex", "app-server", "daemon", "version"], timeout=10
        )
    )
    if daemon["status"] != "running":
        raise RuntimeError("Start the isolated Codex daemon first")
    with tempfile.TemporaryDirectory(prefix="native-probe-") as directory:
        cwd = Path(directory).resolve()

        def private_log(path, flags):
            return os.open(path, flags, 0o600)

        with (
            unix_connect(daemon["socketPath"]) as socket,
            open(output, "x", opener=private_log) as log,
        ):

            def record(kind, value):
                log.write(
                    json.dumps({"at": time.time(), "kind": kind, "value": value}) + "\n"
                )
                log.flush()

            def receive(timeout):
                message = json.loads(socket.recv(timeout=timeout))
                record("rpc", message)
                return message

            next_id = 0

            def call(method, **params):
                nonlocal next_id
                next_id += 1
                socket.send(
                    json.dumps({"id": next_id, "method": method, "params": params})
                )
                deadline = time.monotonic() + 15
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError(f"Timed out waiting for {method}")
                    message = receive(remaining)
                    if message.get("id") == next_id and "method" not in message:
                        if "error" in message:
                            raise RuntimeError(message["error"])
                        return message["result"]

            call("initialize", clientInfo={"name": "native-wait-probe", "version": "1"})
            socket.send(json.dumps({"method": "initialized"}))
            account = call("account/read")
            if account.get("account", {}).get("type") != "chatgpt":
                raise RuntimeError("Subscription auth required")
            started = call(
                "thread/start",
                cwd=str(cwd),
                model=model,
                modelProvider="openai",
                approvalPolicy="never",
                sandbox="workspace-write",
                config={"model_reasoning_effort": "low"},
            )
            if (
                started["instructionSources"]
                or started["modelProvider"] != "openai"
                or started["model"] != model
                or started["reasoningEffort"] != "low"
            ):
                raise RuntimeError("Unexpected instructions or model provider")
            thread = started["thread"]["id"]
            delay = 25 if mode == "idle" else 30
            command = (
                "python3 -c 'import os,time,pathlib; "
                'pathlib.Path("pid").write_text(str(os.getpid())); '
                f"time.sleep({delay}); "
                'pathlib.Path("finished").write_text(str(time.time())); print("PROBE_EXIT",flush=True)\''
            )
            instruction = (
                "Immediately call the standalone clock.sleep tool with duration_ms=55000 once. "
                "It is a direct tool, not nested under functions.exec. If the tool is unavailable, "
                "report SLEEP_UNAVAILABLE and end the turn without substituting a timer. Do not poll the "
                "terminal during that sleep. When sleep returns, read finished and "
                "reply OBSERVED if it exists, otherwise reply MISSING."
                if mode == "active"
                else "End this turn immediately with STARTED, leaving the command running. "
                "If its exit ever autonomously starts another turn, read finished and reply OBSERVED."
            )
            prompt = (
                f"Native Codex behavior probe. Launch exactly this command using the native "
                f"exec_command tool with yield_time_ms=1000 so it remains a background process: "
                f"{command}\n{instruction} No other waiting mechanism or follow-up automation."
            )
            record("submission", {"mode": mode, "delay": delay, "prompt": prompt})
            call(
                "turn/start",
                threadId=thread,
                effort="low",
                input=[{"type": "text", "text": prompt, "text_elements": []}],
            )
            deadline = time.monotonic() + (85 if mode == "active" else 60)
            last_state = None
            while time.monotonic() < deadline:
                pid_file, finished = cwd / "pid", cwd / "finished"
                pid_text = pid_file.read_text() if pid_file.exists() else ""
                pid = int(pid_text) if pid_text.isdecimal() else None
                alive = False
                if pid is not None:
                    try:
                        os.kill(pid, 0)
                        alive = True
                    except ProcessLookupError:
                        pass
                marker = finished.read_text() if finished.exists() else ""
                state = (pid, alive, marker or None)
                if state != last_state:
                    record("process", state)
                    last_state = state
                try:
                    receive(0.25)
                except TimeoutError:
                    pass
            call("thread/read", threadId=thread, includeTurns=True)
            record("observation_end", mode)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["active", "idle"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", default="gpt-6-luna")
    args = parser.parse_args()
    run(args.mode, args.output, args.model)
