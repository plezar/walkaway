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
    from .storage import exclusive, write_json
    from .transcript import contexts_for
    from .workload import check
else:
    from storage import exclusive, write_json
    from transcript import contexts_for
    from workload import check

MODEL = "gpt-6-luna"
EFFORT = "low"
ASTRA = "gpt-6.3-astra"
PERSISTENT = "persistent"
SCHEDULE_EFFORT = {ASTRA: PERSISTENT, MODEL: EFFORT, "gpt-6.2-sol": "low"}
APPROVAL = "never"
SANDBOX = "danger-full-access"
RPC_TIMEOUT = 15
OBSERVER_SECONDS = 2
# The shared objective of every run since #75. Published runs used earlier ones.
OBJECTIVE = """Start the computation. When it finishes, inspect the outcome and perform the requested follow-up without further user intervention. Minimize token consumption while waiting and respond promptly when the result becomes available."""

# The objective of the comparisons in #70 and #73, kept to recognize their plans.
EARLIER_COMPARISON_OBJECTIVE = """Start the computation. Once it finishes, inspect the result and perform the requested follow-up. Minimize token consumption while waiting and respond promptly when the result becomes available. Continue waiting until the computation finishes, even if it takes a long time. A missing result while the computation is running is expected. Do not abandon the task. Complete the requested follow-up without further user intervention."""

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


def comparison_prompt(strategy, objective=OBJECTIVE):
    return "\n\n".join(
        filter(
            None,
            (
                objective,
                INSTRUCTIONS[strategy],
                "Start the computation with `python3 task.py start`. Once it finishes, read the published string with `cat result.json`. Then submit the literal string once in a separate command, `python3 task.py submit STRING`. Do not arrange an automatic submission in advance.",
            ),
        )
    )


def pending_wakeups(thread):
    jobs = json.loads(subprocess.check_output(["walkaway", "status"], timeout=10))
    return any(job.get("thread") == thread and is_outstanding(job) for job in jobs)


def reached_usage_limit(thread):
    """Whether the account's usage limit failed the Conversation's last turn."""
    turns = thread.get("turns") or [{}]
    error = turns[-1].get("error") or {}
    return error.get("codexErrorInfo") == "usageLimitExceeded"


def require_isolation(config, strategy):
    """Refuse a configuration that hides or leaks Walkaway or its instructions."""
    shell_path = (
        (config.get("shell_environment_policy") or {}).get("set", {}).get("PATH")
    )
    if (
        not shell_path
        or bool(shutil.which("walkaway", path=shell_path)) != (strategy == "walkaway")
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
        raise RuntimeError("Trial requires an isolated shell and tool configuration")


def require_support(call, model, effort):
    """Check the subscription catalog exposed by this trial's own daemon."""
    cursor = None
    while True:
        page = call("model/list", cursor=cursor)
        for entry in page["data"]:
            if entry.get("model") == model and any(
                option.get("reasoningEffort") == effort
                for option in entry.get("supportedReasoningEfforts", [])
            ):
                return
        cursor = page.get("nextCursor")
        if not cursor:
            raise RuntimeError("Account does not advertise requested model and effort")


def require_settings(started, isolated, model=MODEL, effort=EFFORT):
    """Refuse a Conversation that did not start with the intended settings."""
    if (
        started["approvalPolicy"] != APPROVAL
        or started["sandbox"]["type"]
        != ("dangerFullAccess" if isolated else "workspaceWrite")
        or started["sandbox"].get("networkAccess", False)
        or started["instructionSources"]
        or started["modelProvider"] != "openai"
        or started["model"] != model
        or started["reasoningEffort"] != effort
    ):
        raise RuntimeError("Unexpected Conversation configuration")


def run(
    directory: Path,
    seconds: float,
    strategy="native",
    *,
    validation=None,
    literal=False,
    model=MODEL,
    effort=EFFORT,
    verify_turns=False,
):
    # The published Luna cohorts did not check each turn. Every schedule does.
    verify_turns = verify_turns or model != MODEL
    if model not in SCHEDULE_EFFORT or SCHEDULE_EFFORT[model] != effort:
        raise ValueError("Unsupported waiting benchmark model and effort")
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
        exclusive(directory / "observer.lock", "Another observer holds this trial"),
        unix_connect(daemon["socketPath"]) as socket,
        (directory / "events.jsonl").open("x") as log,
    ):
        pending = set()
        thread = None
        idle = False
        saved = 0

        def receive(timeout=None):
            nonlocal idle, saved
            message = json.loads(socket.recv(timeout=timeout))
            log.write(json.dumps({"at_ns": time.time_ns(), "message": message}) + "\n")
            log.flush()
            saved += 1
            params = message.get("params", {})
            item = params.get("item", {})
            if thread is not None and params.get("threadId") == thread:
                method = message.get("method")
                if verify_turns and method == "model/rerouted":
                    raise RuntimeError("Model rerouted during trial")
                if verify_turns and method in ("turn/started", "turn/completed"):
                    turn = params["turn"]["id"]
                    # The daemon can flush the context after sending turn/started.
                    # Require it by completion before waiting for any Wake-up.
                    actual = contexts_for(directory, thread).get(turn)
                    if (
                        actual is not None or method == "turn/completed"
                    ) and actual != (model, effort):
                        raise RuntimeError("Unverified model or effort during trial")
                if method == "turn/completed":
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
            deadline = time.monotonic() + RPC_TIMEOUT
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"Timed out waiting for {method}")
                message = receive(remaining)
                if message.get("id") == request_id and "method" not in message:
                    if "error" in message:
                        raise RuntimeError(message["error"])
                    return message["result"]

        def read_quota(filename):
            # No trial depends on it. It is context for the report, and the Astra
            # schedule estimates its later attempts from it.
            try:
                write_json(directory / filename, call("account/rateLimits/read"))
            except (KeyError, OSError, RuntimeError):
                pass

        call("initialize", clientInfo={"name": "native-wait-trial", "version": "1"})
        socket.send(json.dumps({"method": "initialized"}))
        if call("account/read").get("account", {}).get("type") != "chatgpt":
            raise RuntimeError("Subscription authentication required")
        if verify_turns:
            require_support(call, model, effort)
        if literal:
            read_quota("quota-before.json")
        config = call("config/read", cwd=str(workspace), includeLayers=False)["config"]
        require_isolation(config, strategy)
        isolated = bool(os.environ.get("WAITING_BENCHMARK_ISOLATED"))
        started = call(
            "thread/start",
            cwd=str(workspace),
            model=model,
            modelProvider="openai",
            approvalPolicy=APPROVAL,
            sandbox=SANDBOX if isolated else "workspace-write",
            config={"model_reasoning_effort": effort},
        )
        require_settings(started, isolated, model, effort)
        thread = started["thread"]["id"]
        write_json(
            directory / "trial.json",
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
                "--observer",
                str(os.getpid()),
                *(["--literal"] if literal else []),
            ]
        )
        observation = {}
        try:
            call(
                "turn/start",
                threadId=thread,
                effort=effort,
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

            def settled():
                return (
                    idle
                    and not pending
                    and (strategy != "walkaway" or not pending_wakeups(thread))
                    and (
                        controller.poll() is not None
                        or not (workspace / "started").exists()
                    )
                )

            # Observe ongoing work even if the agent ends its initial turn.
            # There is no deadline for an active turn. A Conversation that is
            # idle or failed with unfinished work requires manual evidence review.
            while not observation:
                try:
                    receive(OBSERVER_SECONDS)
                    continue
                except TimeoutError:
                    if not settled():
                        continue
                if literal:
                    # Reading the quota takes time in which a turn can start, so
                    # it precedes the confirmation. Nothing may follow that.
                    read_quota("quota-after.json")
                state = call("thread/read", threadId=thread, includeTurns=True)
                status = state["thread"]["status"]["type"]
                if status in ("idle", "systemError") and settled():
                    ending = (
                        {"idle": True}
                        if status == "idle"
                        else {
                            "system_error": True,
                            "usage_limit": reached_usage_limit(state["thread"]),
                        }
                    )
                    observation = {
                        **ending,
                        "pending_work": False,
                        "pending_wakeups": False,
                        "events": saved,
                    }
        finally:
            if controller.poll() is None:
                controller.terminate()
                controller.wait()
            if not observation and pending:
                # Not an ending, only the work that was open when observing stopped.
                observation = {"pending_work": True}
            write_json(directory / "observation.json", observation)
            result = check(workspace, evidence)
            if literal:
                result["literal"] = True
            write_json(directory / "check.json", result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--strategy", choices=INSTRUCTIONS, default="native")
    parser.add_argument("--validation", choices=["idle", "active"])
    parser.add_argument("--verify-turns", action="store_true")
    parser.add_argument("--literal", action="store_true")
    parser.add_argument("--model", default=MODEL, choices=list(SCHEDULE_EFFORT))
    parser.add_argument("--effort", default=EFFORT, choices=[EFFORT, PERSISTENT])
    args = parser.parse_args()
    run(
        args.directory,
        args.seconds,
        args.strategy,
        validation=args.validation,
        literal=args.literal,
        model=args.model,
        effort=args.effort,
        verify_turns=args.verify_turns,
    )
