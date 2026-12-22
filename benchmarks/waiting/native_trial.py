"""Run one waiting trial on an isolated shared daemon."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from websockets.sync.client import unix_connect

from walkaway.lifecycle import is_outstanding

if __package__:
    from .workload import check
else:
    from workload import check

MODEL = "gpt-6-luna"
OBJECTIVE = """Start the computation. Once it finishes, inspect the result and perform the requested follow-up. Minimize token consumption while waiting and respond promptly when the result becomes available. Complete the task without further user intervention."""

WORKLOAD = """Start the computation with `python3 task.py start`. Once it finishes, read `result.json` and calculate the median of its nine integers (the fifth value in sorted order). Submit the integer once with `python3 task.py submit INTEGER`. Inspect the completed dataset before initiating the calculation and submission. Do not arrange an automatic calculation or answer submission in advance."""

PYTHON_CALCULATION = (
    "After inspecting the completed dataset, use a separate Python tool "
    "command to calculate the median (for example, using statistics.median) "
    "before submitting the answer."
)

INSTRUCTIONS = {
    "native": "",
    "native-sleep": "Prefer clock.sleep while waiting. Choose the intervals yourself.",
    "walkaway": "Delegate the wait through Walkaway and continue on Wake-up.",
}


def prompt(strategy, *, require_python=False):
    return "\n\n".join(
        filter(
            None,
            (
                OBJECTIVE,
                INSTRUCTIONS[strategy],
                WORKLOAD,
                PYTHON_CALCULATION if require_python else "",
            ),
        )
    )


def comparison_prompt(strategy):
    return "\n\n".join(
        filter(
            None,
            (
                "Start the computation. Once it finishes, inspect the result and perform the requested follow-up. Minimize token consumption while waiting and respond promptly when the result becomes available. Continue waiting until the computation finishes, even if it takes a long time. A missing result while the computation is running is expected. Do not abandon the task. Complete the requested follow-up without further user intervention.",
                INSTRUCTIONS[strategy],
                "Start the computation with `python3 task.py start`. Once it finishes, read the published string with `cat result.json`. Then submit the literal string once in a separate command, `python3 task.py submit STRING`. Do not arrange an automatic submission in advance.",
            ),
        )
    )


def pending_wakeups(thread):
    jobs = json.loads(subprocess.check_output(["walkaway", "status"], timeout=10))
    return any(job.get("thread") == thread and is_outstanding(job) for job in jobs)


def run(
    directory: Path,
    seconds: float,
    strategy="native",
    *,
    validation=None,
    literal=False,
):
    require_python = seconds == 3600 and validation is None and not literal
    directory = directory.resolve()
    if directory.stat().st_mode & 0o077:
        raise RuntimeError("Trial directory must be private (mode 700)")
    workspace = directory / "workspace"
    workspace.mkdir(exist_ok=True)
    if any(workspace.iterdir()):
        raise RuntimeError("Use a fresh workspace")
    shutil.copyfile(
        Path(__file__).with_name("literal_task.py" if literal else "task.py"),
        workspace / "task.py",
    )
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
    if validation and strategy != "walkaway":
        raise ValueError("Wake-up validation requires Walkaway")
    if daemon["status"] != "running":
        raise RuntimeError("Start the isolated daemon first")
    with (
        unix_connect(daemon["socketPath"]) as socket,
        (directory / "events.jsonl").open("x") as log,
    ):
        pending = set()
        thread = None
        idle = False

        def receive(timeout=None):
            nonlocal idle
            message = json.loads(socket.recv(timeout=timeout))
            log.write(json.dumps({"at_ns": time.time_ns(), "message": message}) + "\n")
            log.flush()
            params = message.get("params", {})
            item = params.get("item", {})
            if thread is not None and params.get("threadId") == thread:
                if message.get("method") == "turn/completed":
                    idle = True
                elif message.get("method") == "turn/started":
                    idle = False
            if params.get("threadId") == thread and item.get("type") in (
                "commandExecution",
                "sleep",
                "mcpToolCall",
                "dynamicToolCall",
            ):
                if message.get("method") == "item/started":
                    pending.add(item["id"])
                elif message.get("method") == "item/completed":
                    pending.discard(item["id"])
            return message

        request_id = 0

        def call(method, **params):
            nonlocal request_id
            request_id += 1
            socket.send(
                json.dumps({"id": request_id, "method": method, "params": params})
            )
            deadline = time.monotonic() + 15
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"Timed out waiting for {method}")
                message = receive(remaining)
                if message.get("id") == request_id and "method" not in message:
                    if "error" in message:
                        raise RuntimeError(message["error"])
                    return message["result"]

        call("initialize", clientInfo={"name": "native-wait-trial", "version": "1"})
        socket.send(json.dumps({"method": "initialized"}))
        if call("account/read").get("account", {}).get("type") != "chatgpt":
            raise RuntimeError("Subscription authentication required")
        if literal:
            try:
                quota = call("account/rateLimits/read")
                (directory / "quota-before.json").write_text(json.dumps(quota))
            except RuntimeError:
                pass
        config = call("config/read", cwd=str(workspace), includeLayers=False)["config"]
        shell_path = (
            (config.get("shell_environment_policy") or {}).get("set", {}).get("PATH")
        )
        if (
            not shell_path
            or bool(shutil.which("walkaway", path=shell_path))
            != (strategy == "walkaway")
            or config.get("allow_login_shell") is not False
            or config.get("features", {}).get("hooks") is not False
            or config.get("forced_login_method") != "chatgpt"
            or (config.get("features") or {}).get("sleep_tool") is not True
            or (config.get("features") or {}).get("unified_exec") is not True
            or "walkaway"
            in json.dumps(
                [
                    config.get("plugins"),
                    config.get("mcp_servers"),
                    config.get("skills"),
                    config.get("instructions"),
                    config.get("developer_instructions"),
                ]
            ).lower()
        ):
            raise RuntimeError(
                "Trial requires an isolated shell and tool configuration"
            )
        isolated = bool(os.environ.get("WAITING_BENCHMARK_ISOLATED"))
        started = call(
            "thread/start",
            cwd=str(workspace),
            model=MODEL,
            modelProvider="openai",
            approvalPolicy="never",
            sandbox="danger-full-access" if isolated else "workspace-write",
            config={"model_reasoning_effort": "low"},
        )
        if (
            started["approvalPolicy"] != "never"
            or started["sandbox"]["type"]
            != ("dangerFullAccess" if isolated else "workspaceWrite")
            or started["sandbox"].get("networkAccess", False)
            or started["instructionSources"]
            or started["modelProvider"] != "openai"
            or started["model"] != MODEL
            or started["reasoningEffort"] != "low"
        ):
            raise RuntimeError("Unexpected Conversation configuration")
        thread = started["thread"]["id"]
        (directory / "trial.json").write_text(
            json.dumps(
                {
                    "strategy": strategy,
                    "seconds": seconds,
                    "validation": validation,
                    "python_calculation_required": require_python,
                    "codex_version": daemon["cliVersion"],
                    "app_server_version": daemon["appServerVersion"],
                    "model": started["model"],
                    "reasoning_effort": started["reasoningEffort"],
                    "sandbox": started["sandbox"]["type"],
                    "subscription": True,
                    "walkaway_available": strategy == "walkaway",
                    "walkaway_version": subprocess.check_output(
                        ["walkaway", "--version"], text=True
                    ).strip()
                    if strategy == "walkaway"
                    else None,
                },
                indent=2,
            )
            + "\n"
        )
        controller = subprocess.Popen(
            [
                sys.executable,
                str(Path(__file__).with_name("workload.py").resolve()),
                "publish",
                str(workspace),
                str(evidence),
                "--seconds",
                str(seconds),
                *(["--literal"] if literal else []),
            ]
        )
        observation = {}
        try:
            call(
                "turn/start",
                threadId=thread,
                effort="low",
                input=[
                    {
                        "type": "text",
                        "text": (
                            comparison_prompt(strategy)
                            if literal
                            else prompt(strategy, require_python=require_python)
                        )
                        + (
                            "\n\nValidation only: use native exec_command to invoke the installed shell CLI `walkaway run --label 'Wait for dataset' -- python3 task.py start`. "
                            + (
                                "After acceptance, immediately end the turn to await Wake-up."
                                if validation == "idle"
                                else "After acceptance, call standalone clock.sleep for 55 seconds so Wake-up arrives during the active turn."
                            )
                            if validation
                            else ""
                        ),
                        "text_elements": [],
                    }
                ],
            )
            # Observe ongoing work even if the agent ends its initial turn.
            # There is no deadline for an active turn. An idle Conversation
            # with unfinished work requires manual evidence review.
            while True:
                try:
                    receive(2)
                except TimeoutError:
                    if (
                        idle
                        and not pending
                        and (strategy != "walkaway" or not pending_wakeups(thread))
                        and (
                            controller.poll() is not None
                            or not (workspace / "started").exists()
                        )
                    ):
                        state = call("thread/read", threadId=thread, includeTurns=True)
                        if (
                            state["thread"]["status"]["type"] == "idle"
                            and idle
                            and not pending
                            and (strategy != "walkaway" or not pending_wakeups(thread))
                            and (
                                controller.poll() is not None
                                or not (workspace / "started").exists()
                            )
                        ):
                            if literal:
                                try:
                                    quota = call("account/rateLimits/read")
                                    (directory / "quota-after.json").write_text(
                                        json.dumps(quota)
                                    )
                                except RuntimeError:
                                    pass
                                if (
                                    not idle
                                    or pending
                                    or (
                                        strategy == "walkaway"
                                        and pending_wakeups(thread)
                                    )
                                ):
                                    continue
                            observation = {
                                "idle": True,
                                "pending_work": False,
                                "pending_wakeups": False,
                            }
                            break
                    continue
        finally:
            if controller.poll() is None:
                controller.terminate()
                controller.wait()
            (directory / "observation.json").write_text(json.dumps(observation) + "\n")
            result = check(workspace, evidence)
            if literal:
                result["literal"] = True
            (directory / "check.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--strategy", choices=INSTRUCTIONS, default="native")
    parser.add_argument("--validation", choices=["idle", "active"])
    parser.add_argument("--literal", action="store_true")
    args = parser.parse_args()
    run(
        args.directory,
        args.seconds,
        args.strategy,
        validation=args.validation,
        literal=args.literal,
    )
