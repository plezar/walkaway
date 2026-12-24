"""A scripted Codex app server for repeatable scenarios without inference.

Only the app server and its agent are simulated. The Walkaway commands, worker,
monitor, policy checks and delivery protocol are the real ones. The monitor
runs as a plain process with shorter intervals instead of under launchd.
"""

import json
import plistlib
import subprocess
import sys
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path

from websockets.exceptions import ConnectionClosed
from websockets.sync.server import unix_serve

from benchmarks.waiting.native_trial import EFFORT, MODEL
from walkaway import service

MONITOR = """
from walkaway import cli
cli.CHECK_INTERVAL = 0.4
cli.WAKE_UP_INTERVAL = 0.2
import sys
sys.argv = ["walkaway", "monitor"]
cli.main()
"""


class Thread:
    def __init__(self, cwd):
        self.id = str(uuid.uuid4())
        self.cwd = cwd
        self.turns = []
        self.active = False
        self.steered = []
        self.subscribers = set()


class Agent:
    """The behavior under test in a scenario. Subclass it to misbehave."""

    def respond(self, turn, text):
        if text.startswith("Walkaway Wake-up "):
            self.follow_up(turn, text)
            return
        policy = "--policy ./check-result " if "--policy" in text else ""
        turn.run(f"walkaway run --label Computation {policy}-- python3 task.py start")
        if "task.py hold" in text:
            turn.run("python3 task.py hold")

    def follow_up(self, turn, text):
        jobs = json.loads(turn.run("walkaway status"))
        job = next(job for job in jobs if job["id"] in text)
        if job["exit_code"]:
            turn.run(f"python3 task.py report-failure {job['exit_code']}")
        else:
            value = json.loads(turn.run("cat result.json"))
            turn.run(f"python3 task.py submit {value}")


class Turn:
    """What a running turn can do, recorded as app-server items."""

    def __init__(self, server, thread):
        self.server = server
        self.thread = thread
        self.items: list[dict] = []
        self.record = {
            "id": str(uuid.uuid4()),
            "items": self.items,
            "status": "inProgress",
        }

    def says(self, text):
        self._item({"type": "userMessage", "content": [{"type": "text", "text": text}]})

    def run(self, command):
        item = {"type": "commandExecution", "command": f"/bin/sh -c '{command}'"}
        item["id"] = str(uuid.uuid4())
        self.server.notify(self.thread, "item/started", item=item)
        result = subprocess.run(
            ["/bin/sh", "-c", command],
            cwd=self.thread.cwd,
            env={**self.server.environment, "CODEX_THREAD_ID": self.thread.id},
            capture_output=True,
            text=True,
            check=False,
        )
        self._item(
            {**item, "exitCode": result.returncode, "aggregatedOutput": result.stdout}
        )
        return result.stdout

    def _item(self, item):
        item = {"id": str(uuid.uuid4()), **item}
        with self.server.lock:
            self.items.append(item)
        self.server.notify(
            self.thread, "item/completed", item=item, turnId=self.record["id"]
        )


class Server:
    def __init__(self, agent, environment):
        self.agent = agent
        self.environment = environment
        self.threads = {}
        self.lock = threading.RLock()
        self.errors = []

    def notify(self, thread, method, **params):
        message = json.dumps(
            {"method": method, "params": {"threadId": thread.id, **params}}
        )
        with self.lock:
            for socket in list(thread.subscribers):
                try:
                    socket.send(message)
                except ConnectionClosed:
                    thread.subscribers.discard(socket)

    def serve(self, socket):
        for raw in socket:
            request = json.loads(raw)
            if "id" not in request:
                continue
            try:
                reply = {"result": self.reply(socket, request)}
            except LookupError as error:
                reply = {"error": {"code": -32600, "message": str(error.args[0])}}
            with self.lock:
                socket.send(json.dumps({"id": request["id"], **reply}))
        with self.lock:
            for thread in self.threads.values():
                thread.subscribers.discard(socket)

    def reply(self, socket, request):
        method, params = request["method"], request["params"]
        if method == "account/read":
            return {"account": {"type": "chatgpt"}}
        if method == "config/read":
            path = self.environment["PATH"]
            return {
                "config": {
                    "shell_environment_policy": {"set": {"PATH": path}},
                    "allow_login_shell": False,
                    "forced_login_method": "chatgpt",
                    "features": {
                        "hooks": False,
                        "sleep_tool": True,
                        "unified_exec": True,
                    },
                }
            }
        if method == "thread/start":
            thread = Thread(params["cwd"])
            thread.subscribers.add(socket)
            self.threads[thread.id] = thread
            return {
                "approvalPolicy": "never",
                "sandbox": {"type": "dangerFullAccess"},
                "instructionSources": [],
                "modelProvider": "openai",
                "model": MODEL,
                "reasoningEffort": EFFORT,
                "thread": {"id": thread.id},
            }
        if not method.startswith(("thread/", "turn/")):
            return {}
        if params["threadId"] not in self.threads:
            raise LookupError(f"invalid thread id: {params['threadId']}")
        thread = self.threads[params["threadId"]]
        with self.lock:
            if method == "turn/start":
                return self.start_turn(thread, params["input"][0]["text"])
            if method == "turn/steer":
                if (
                    not thread.active
                    or thread.turns[-1]["id"] != params["expectedTurnId"]
                ):
                    raise LookupError("no such active turn")
                thread.steered.append(params["input"][0]["text"])
                return {"turnId": params["expectedTurnId"]}
            if method == "thread/turns/list":
                turns = list(thread.turns)
                if params.get("sortDirection") == "desc":
                    turns.reverse()
                return {"data": turns[: params["limit"]], "nextCursor": None}
            if method == "thread/resume":
                thread.subscribers.add(socket)
            state = {"type": "active" if thread.active else "idle"}
            return {"thread": {"id": thread.id, "status": state, "turns": thread.turns}}

    def start_turn(self, thread, text):
        turn = Turn(self, thread)
        thread.turns.append(turn.record)
        thread.active = True
        threading.Thread(target=self.take_turn, args=(turn, text), daemon=True).start()
        return {"turn": {"id": turn.record["id"]}}

    def take_turn(self, turn, text):
        thread = turn.thread
        self.notify(thread, "turn/started")
        try:
            while True:
                turn.says(text)
                self.agent.respond(turn, text)
                with self.lock:
                    if not thread.steered:
                        thread.active = False
                        turn.record["status"] = "completed"
                        break
                    text = thread.steered.pop(0)
        except Exception as error:  # noqa: BLE001 - Surfaced by the caller, not in this thread.
            self.errors.append(error)
            thread.active = False
            turn.record["status"] = "failed"
        self.notify(thread, "turn/completed", turn={"status": turn.record["status"]})


class Monitor:
    """Walkaway's monitor as a process that can be stopped and started."""

    def __init__(self, state, environment):
        self.state = state
        self.environment = environment
        self.process = None

    def start(self):
        with (self.state / "monitor.log").open("a") as log:
            self.process = subprocess.Popen(
                [sys.executable, "-c", MONITOR],
                env=self.environment,
                stdout=log,
                stderr=log,
            )
        service.wait_for_monitor(self.state, running=True)

    def stop(self):
        if self.process is not None:
            self.process.kill()
            self.process.wait()
            self.process = None


@contextmanager
def simulated(directory, agent=None):
    """Yield the socket and monitor of an isolated scripted app server."""
    directory = directory.resolve()
    state, home, tools, codex = (
        directory / name for name in ("walkaway-state", "home", "tools", "codex")
    )
    for path in (state, home, tools, codex):
        path.mkdir(mode=0o700)
    socket_path = directory / "app.sock"
    (tools / "walkaway").symlink_to(Path(sys.executable).with_name("walkaway"))
    version = json.dumps({"status": "running", "socketPath": str(socket_path)})
    (tools / "codex").write_text(f"#!/bin/sh\necho '{version}'\n")
    (tools / "codex").chmod(0o700)
    environment = {
        "HOME": str(home),
        "PATH": f"{tools}:/usr/bin:/bin:/usr/sbin:/sbin",
        "CODEX_HOME": str(codex),
        "WALKAWAY_HOME": str(state),
    }
    # The handoff only checks this registration. Nothing is loaded into launchd.
    label, _ = service.launch_agent(state)
    plist = home / "Library/LaunchAgents" / f"{label}.plist"
    plist.parent.mkdir(parents=True)
    plist.write_bytes(
        plistlib.dumps(
            {
                "ProgramArguments": [sys.executable],
                "EnvironmentVariables": {"CODEX_HOME": str(codex)},
            }
        )
    )
    server = Server(agent or Agent(), environment)
    monitor = Monitor(state, environment)
    with unix_serve(server.serve, str(socket_path), max_size=None) as listener:
        thread = threading.Thread(target=listener.serve_forever, daemon=True)
        thread.start()
        try:
            monitor.start()
            yield str(socket_path), monitor
        finally:
            monitor.stop()
            listener.shutdown()
            thread.join()
    if server.errors:
        raise server.errors[0]
