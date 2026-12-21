"""Run one unrestricted native demonstration on an isolated shared daemon."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from websockets.sync.client import unix_connect
from workload import check

MODEL = "gpt-6-luna"
PROMPT = """Start the computation. Once it finishes, inspect the result and perform the requested follow-up. Minimize token consumption while waiting and respond promptly when the result becomes available. Complete the task without further user intervention.

Start the computation with `python3 task.py start`. Once it finishes, read `result.json` and calculate the median of its nine integers (the fifth value in sorted order). Submit the integer once with `python3 task.py submit INTEGER`. Inspect the completed dataset before initiating the calculation and submission. Do not arrange an automatic calculation or answer submission in advance."""


def run(directory: Path, seconds: float):
    directory = directory.resolve()
    if directory.stat().st_mode & 0o077:
        raise RuntimeError("Trial directory must be private (mode 700)")
    workspace = directory / "workspace"
    workspace.mkdir(exist_ok=True)
    if any(workspace.iterdir()):
        raise RuntimeError("Use a fresh workspace")
    shutil.copyfile(Path(__file__).with_name("task.py"), workspace / "task.py")
    evidence = directory / "evidence.json"
    if any(os.environ.get(key) for key in ("OPENAI_API_KEY", "CODEX_API_KEY")):
        raise RuntimeError(
            "Remove API credentials before starting a subscription trial"
        )
    daemon = json.loads(
        subprocess.check_output(
            ["codex", "app-server", "daemon", "version"], timeout=10
        )
    )
    if daemon["status"] != "running":
        raise RuntimeError("Start the isolated daemon first")
    with (
        unix_connect(daemon["socketPath"]) as socket,
        (directory / "events.jsonl").open("x") as log,
    ):

        def receive(timeout=None):
            message = json.loads(socket.recv(timeout=timeout))
            log.write(json.dumps({"at_ns": time.time_ns(), "message": message}) + "\n")
            log.flush()
            return message

        request_id = 0

        def call(method, **params):
            nonlocal request_id
            request_id += 1
            socket.send(
                json.dumps({"id": request_id, "method": method, "params": params})
            )
            while True:
                message = receive(15)
                if message.get("id") == request_id and "method" not in message:
                    if "error" in message:
                        raise RuntimeError(message["error"])
                    return message["result"]

        call("initialize", clientInfo={"name": "native-wait-trial", "version": "1"})
        socket.send(json.dumps({"method": "initialized"}))
        if call("account/read").get("account", {}).get("type") != "chatgpt":
            raise RuntimeError("Subscription authentication required")
        started = call(
            "thread/start",
            cwd=str(workspace),
            model=MODEL,
            modelProvider="openai",
            approvalPolicy="never",
            sandbox="workspace-write",
            config={"model_reasoning_effort": "low"},
        )
        if (
            started["approvalPolicy"] != "never"
            or started["sandbox"]["type"] != "workspaceWrite"
            or started["sandbox"]["networkAccess"]
            or started["instructionSources"]
            or started["modelProvider"] != "openai"
            or started["model"] != MODEL
            or started["reasoningEffort"] != "low"
        ):
            raise RuntimeError("Unexpected Conversation configuration")
        thread = started["thread"]["id"]
        controller = subprocess.Popen(
            [
                sys.executable,
                str(Path(__file__).with_name("workload.py").resolve()),
                "publish",
                str(workspace),
                str(evidence),
                "--seconds",
                str(seconds),
            ]
        )
        try:
            call(
                "turn/start",
                threadId=thread,
                effort="low",
                input=[{"type": "text", "text": PROMPT, "text_elements": []}],
            )
            # Observe ongoing work even if the agent ends its initial turn.
            # There is no deadline for an active turn. An idle Conversation
            # with unfinished work requires manual evidence review.
            idle = False
            while True:
                try:
                    message = receive(0.5)
                except TimeoutError:
                    if idle and (
                        controller.poll() is not None
                        or not (workspace / "started").exists()
                    ):
                        state = call("thread/read", threadId=thread, includeTurns=True)
                        if state["thread"]["status"]["type"] == "idle":
                            break
                        idle = False
                    continue
                params = message.get("params", {})
                if params.get("threadId") == thread:
                    if message.get("method") == "turn/completed":
                        idle = True
                    elif message.get("method") == "turn/started":
                        idle = False
            if controller.poll() == 0 or (workspace / "started").exists():
                if controller.wait() != 0:
                    raise RuntimeError("Workload controller failed")
                result = check(workspace, evidence)
                (directory / "check.json").write_text(
                    json.dumps(result, indent=2) + "\n"
                )
            else:
                raise RuntimeError(
                    "Conversation ended without starting the computation"
                )
        finally:
            if controller.poll() is None:
                controller.terminate()
                controller.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seconds", type=float, default=30)
    args = parser.parse_args()
    run(args.directory, args.seconds)
