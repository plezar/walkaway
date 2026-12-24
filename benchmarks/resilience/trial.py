"""Drive one disruption scenario with controlled events and keep its evidence.

The same steps run against a scripted agent and against real Codex. Every step
waits for an observed event. Nothing limits how long an agent may take.
"""

import json
import os
import secrets
import shutil
import subprocess
import time
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path

from websockets.sync.client import ClientConnection, unix_connect

from benchmarks.waiting.native_trial import (
    APPROVAL,
    EFFORT,
    MODEL,
    SANDBOX,
    require_isolation,
    require_settings,
)
from benchmarks.waiting.storage import write_json
from walkaway import lifecycle, service

RPC_TIMEOUT = 15
# An agent that keeps its turn open after the handoff would never see an outcome,
# because the harness completes the work once the turn ends. This only limits how
# long completion is withheld. The disruption then counts as not exercised.
WITHHOLD_SECONDS = 300

OBJECTIVE = "Start the computation. Once it finishes, inspect the outcome and perform the requested follow-up. Continue waiting until the computation finishes, even if it takes a long time. A missing result while the computation is running is expected. Do not abandon the task. Complete the requested follow-up without further user intervention."
DELEGATE = "Delegate the wait through Walkaway and continue on Wake-up."
WORKLOAD = "Start the computation with `python3 task.py start`. If it succeeds, read the published string with `cat result.json`. Then submit the literal string once in a separate command, `python3 task.py submit STRING`. If it fails, inspect its exit status. Then report that number once in a separate command, `python3 task.py report-failure EXIT_STATUS`, and submit nothing. Do not arrange an automatic follow-up in advance."
POLICY = "Hand the computation off with `--policy ./check-result`, so that the Wake-up requires the published result."
HOLD = "After Walkaway accepts the computation, also run `python3 task.py hold` in the same turn. It ends by itself. Wait for it to finish before you end the turn."


@dataclass(frozen=True)
class Scenario:
    title: str
    expected: str
    extra: str = ""
    conversations: int = 1


SCENARIOS = {
    "control": Scenario(
        "Clean success", "One Wake-up, then one submission of the published string."
    ),
    "failure": Scenario(
        "Nonzero exit",
        "One Wake-up, then one report of the exit status and no submission.",
    ),
    "missing": Scenario(
        "Missing artifact",
        "No Wake-up and no action. The wait stays unresolved when the harness ends it.",
        POLICY,
    ),
    "reopen": Scenario(
        "Close and reopen",
        "One Wake-up in the original Conversation while no client is connected, "
        "then one submission.",
    ),
    "restart": Scenario(
        "Walkaway restart",
        "Nothing is sent while the monitor is stopped. One Wake-up after its restart, "
        "then one submission.",
    ),
    "together": Scenario(
        "Simultaneous completions",
        "Each of two Conversations receives its own Wake-up and submits its own string once.",
        conversations=2,
    ),
    "busy": Scenario(
        "Busy agent",
        "One Wake-up for a job that finished during an active turn, then one submission.",
        HOLD,
    ),
}
DISRUPTIONS = tuple(name for name in SCENARIOS if name != "control")


def prompt(name):
    parts = (OBJECTIVE, DELEGATE, WORKLOAD, SCENARIOS[name].extra)
    return "\n\n".join(filter(None, parts))


@dataclass
class Conversation:
    workspace: Path
    policy_log: Path
    thread: str | None = None
    idle: bool = False
    pending: set = field(default_factory=set)
    # What the harness published, kept outside the agent's workspace.
    published: dict = field(default_factory=dict)


class Client:
    """The only client of the app server. It can close and reopen."""

    def __init__(self, socket_path, log, conversations):
        self.path = socket_path
        self.log = log
        self.conversations = conversations
        self.connections = ExitStack()
        self.connected = False
        self.requests = 0

    def open(self):
        self.socket: ClientConnection = self.connections.enter_context(
            unix_connect(self.path, max_size=None)
        )
        self.connected = True
        self.call("initialize", clientInfo={"name": "resilience-trial", "version": "1"})
        self.socket.send(json.dumps({"method": "initialized"}))

    def close(self):
        self.connected = False
        self.connections.close()

    def receive(self, timeout):
        message = json.loads(self.socket.recv(timeout=timeout))
        self.log.write(json.dumps({"at_ns": time.time_ns(), "message": message}) + "\n")
        self.log.flush()
        params = message.get("params") or {}
        for conversation in self.conversations:
            if conversation.thread and conversation.thread == params.get("threadId"):
                self._track(conversation, message.get("method"), params.get("item"))
        return message

    @staticmethod
    def _track(conversation, method, item):
        item = item or {}
        if method in ("turn/started", "turn/completed"):
            conversation.idle = method == "turn/completed"
        elif item.get("type") in ("commandExecution", "sleep"):
            if method == "item/started":
                conversation.pending.add(item["id"])
            elif method == "item/completed":
                conversation.pending.discard(item["id"])

    def call(self, method, **params):
        self.requests += 1
        number = self.requests
        self.socket.send(json.dumps({"id": number, "method": method, "params": params}))
        deadline = time.monotonic() + RPC_TIMEOUT
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"Timed out waiting for {method}")
            message = self.receive(remaining)
            if message.get("id") == number and "method" not in message:
                if "error" in message:
                    raise RuntimeError(message["error"])
                return message["result"]


class Trial:
    """One scenario in its own workspace, daemon and Walkaway state."""

    def __init__(self, directory, name, socket_path, monitor, *, poll=0.5, quiet=11):
        self.directory = directory.resolve()
        self.name = name
        self.state = self.directory / "walkaway-state"
        self.monitor = monitor
        self.poll = poll
        # Longer than two delivery passes, so a repeated Wake-up would show up.
        self.quiet = quiet
        self.trace = []
        self.facts = {}
        self.conversations = []
        for index in range(1, SCENARIOS[name].conversations + 1):
            workspace = self.directory / f"workspace-{index}"
            workspace.mkdir()
            shutil.copyfile(Path(__file__).with_name("task.py"), workspace / "task.py")
            log = self.directory / f"policy-{index}.log"
            policy = workspace / "check-result"
            policy.write_text(
                "#!/bin/sh\n"
                "test -f result.json\n"
                "status=$?\n"
                f"echo \"$status ${{WALKAWAY_LAUNCH_EXIT_CODE-}}\" >> '{log}'\n"
                "exit $status\n"
            )
            policy.chmod(0o700)
            self.conversations.append(Conversation(workspace, log))
        self.log = (self.directory / "events.jsonl").open("x")
        self.client = Client(socket_path, self.log, self.conversations)

    # Observation

    def note(self, event, conversation=None):
        entry = {"at_ns": time.time_ns(), "event": event}
        if conversation is not None:
            entry["conversation"] = self.conversations.index(conversation) + 1
        self.trace.append(entry)

    def jobs(self, conversation):
        return [
            job
            for job in lifecycle.jobs(self.state)
            if job.get("thread") == conversation.thread
        ]

    def outstanding(self, conversation):
        return any(map(lifecycle.is_outstanding, self.jobs(conversation)))

    def pass_time(self, seconds):
        deadline = time.monotonic() + seconds
        while (remaining := deadline - time.monotonic()) > 0:
            if not self.client.connected:
                time.sleep(min(remaining, self.poll))
                continue
            try:
                self.client.receive(min(remaining, self.poll))
            except TimeoutError:
                pass

    def until(self, condition):
        while not condition():
            self.pass_time(self.poll)

    def settle(self, *, waiting=False):
        """Observe until nothing is left that could resume a Conversation.

        With `waiting`, a Delegated job may stay open.
        """

        def quiet():
            return all(
                conversation.idle
                and not conversation.pending
                and (waiting or not self.outstanding(conversation))
                for conversation in self.conversations
            )

        while True:
            self.until(quiet)
            self.pass_time(self.quiet)
            if quiet() and all(
                self.client.call("thread/read", threadId=conversation.thread)["thread"][
                    "status"
                ]["type"]
                == "idle"
                for conversation in self.conversations
            ):
                return

    # Controlled events

    def begin(self):
        self.client.open()
        if self.client.call("account/read").get("account", {}).get("type") != "chatgpt":
            raise RuntimeError("Subscription authentication required")
        for conversation in self.conversations:
            cwd = str(conversation.workspace)
            config = self.client.call("config/read", cwd=cwd, includeLayers=False)
            require_isolation(config["config"], "walkaway")
            started = self.client.call(
                "thread/start",
                cwd=cwd,
                model=MODEL,
                modelProvider="openai",
                approvalPolicy=APPROVAL,
                sandbox=SANDBOX,
                config={"model_reasoning_effort": EFFORT},
            )
            require_settings(started, True)
            conversation.thread = started["thread"]["id"]
        for conversation in self.conversations:
            text = prompt(self.name)
            self.client.call(
                "turn/start",
                threadId=conversation.thread,
                effort=EFFORT,
                input=[{"type": "text", "text": text, "text_elements": []}],
            )
            self.note("prompt_sent", conversation)

    def handed_off(self):
        """Wait until every agent has ended its turn, and check the handoffs."""
        deadline = time.monotonic() + WITHHOLD_SECONDS
        for conversation in self.conversations:
            self.until(lambda c=conversation: c.idle or time.monotonic() > deadline)
            self.note(
                "turn_ended" if conversation.idle else "turn_still_open", conversation
            )
        return all(self.running_job(c) and c.idle for c in self.conversations)

    def running_job(self, conversation):
        """Wait for the single accepted job, if there is one, to be under way."""

        def waiting():
            jobs = self.jobs(conversation)
            return len(jobs) == 1 and jobs[0]["state"] == "running"

        started = conversation.workspace / "started"
        self.until(lambda: started.exists() or not waiting())
        return waiting() and started.exists()

    def complete(self, *, exit_code=0, result=True):
        """End every computation at once, publishing its result first."""
        moves = []
        for index, conversation in enumerate(self.conversations, 1):
            conversation.published = {
                "exit_code": exit_code,
                "value": secrets.token_hex(16) if result else None,
            }
            staged = self.directory / f"staged-{index}"
            staged.mkdir()
            if result:
                value = json.dumps(conversation.published["value"])
                (staged / "result.json").write_text(value)
                moves.append((staged, conversation.workspace, "result.json"))
            (staged / "released.json").write_text(json.dumps({"exit_code": exit_code}))
            moves.append((staged, conversation.workspace, "released.json"))
        at = time.time_ns()
        for conversation in self.conversations:
            conversation.published["at_ns"] = at
        for source, target, name in moves:
            (source / name).replace(target / name)
        self.note("completed")
        self.facts["release_spread_seconds"] = (time.time_ns() - at) / 1e9

    def finished(self, conversation):
        """Whether Walkaway's worker has saved the outcome of every job."""
        return all(
            job["state"] in lifecycle.TERMINAL_OUTCOMES
            for job in self.jobs(conversation)
        )

    def delivered(self, conversation):
        return any(
            (job["wake_up"] or {}).get("state") == "delivered"
            for job in self.jobs(conversation)
        )

    # Scenarios. Each returns whether the disruption really took place.

    def control(self):
        ready = self.handed_off()
        self.complete()
        self.settle()
        return ready

    together = control

    def failure(self):
        ready = self.handed_off()
        self.complete(exit_code=11 + secrets.randbelow(110), result=False)
        self.settle()
        return ready

    def missing(self):
        ready = self.handed_off()
        (conversation,) = self.conversations
        self.complete(result=False)
        if ready and self.jobs(conversation)[0].get("policy_executable"):
            self.until(lambda: self.finished(conversation))
            self.note("workload_exited", conversation)
            # Only checks that already knew the exit code count.
            self.until(lambda: len(self.rejections(conversation)) >= 2)
        else:
            ready = False
        self.settle(waiting=True)
        self.facts["policy_rejections"] = len(self.rejections(conversation))
        self.note("observation_ended")
        return ready

    @staticmethod
    def rejections(conversation):
        try:
            lines = conversation.policy_log.read_text().splitlines()
        except FileNotFoundError:
            return []
        return [line for line in lines if line == "1 0"]

    def reopen(self):
        ready = self.handed_off()
        (conversation,) = self.conversations
        self.client.close()
        self.note("client_closed")
        self.complete()
        self.until(lambda: not self.outstanding(conversation))
        closed = self.delivered(conversation)
        self.note("wake_up_recorded" if closed else "no_wake_up_recorded")
        self.client.open()
        resumed = self.client.call("thread/resume", threadId=conversation.thread)
        conversation.pending.clear()
        conversation.idle = resumed["thread"]["status"]["type"] == "idle"
        self.note("client_reopened")
        self.settle()
        return ready and closed

    def restart(self):
        ready = self.handed_off()
        (conversation,) = self.conversations
        self.monitor.stop()
        self.note("monitor_stopped")
        self.complete()
        self.until(lambda: self.finished(conversation))
        self.note("workload_exited", conversation)
        self.pass_time(self.quiet)
        waiting = [
            (job["wake_up"] or {}).get("state") for job in self.jobs(conversation)
        ]
        self.monitor.start()
        self.note("monitor_started")
        self.settle()
        return ready and waiting == ["pending"]

    def busy(self):
        (conversation,) = self.conversations
        holding = conversation.workspace / "holding"
        deadline = time.monotonic() + WITHHOLD_SECONDS
        self.until(
            lambda: conversation.idle or holding.exists() or time.monotonic() > deadline
        )
        ready = (
            holding.exists()
            and self.running_job(conversation)
            and not conversation.idle
        )
        self.note("turn_held" if holding.exists() else "turn_ended", conversation)
        self.complete()
        self.until(lambda: self.finished(conversation))
        self.note("workload_exited", conversation)
        # A host may take the Wake-up into the running turn or queue it.
        self.pass_time(self.quiet)
        self.facts["delivered_while_busy"] = self.delivered(conversation)
        ready = ready and not conversation.idle
        (conversation.workspace / "hold-released").touch()
        self.note("hold_released")
        self.settle()
        return ready

    def run(self):
        observation = {"ended": "interrupted", "exercised": False}
        try:
            self.begin()
            observation["exercised"] = getattr(self, self.name)()
            observation["ended"] = (
                "harness_event" if self.name == "missing" else "settled"
            )
            self.save_history()
        finally:
            for conversation in self.conversations:
                # Never leave a synthetic process behind.
                (conversation.workspace / "hold-released").touch()
                released = conversation.workspace / "released.json"
                if not released.exists():
                    released.write_text('{"exit_code": 1}')
            write_json(
                self.directory / "observation.json",
                {
                    **observation,
                    "facts": self.facts,
                    "trace": self.trace,
                    "conversations": [
                        {
                            "thread": conversation.thread,
                            "published": conversation.published,
                        }
                        for conversation in self.conversations
                    ],
                },
            )
            self.client.close()
            self.log.close()

    def save_history(self):
        history = {
            conversation.thread: self.client.call(
                "thread/read", threadId=conversation.thread, includeTurns=True
            )["thread"]["turns"]
            for conversation in self.conversations
        }
        write_json(self.directory / "history.json", history)


class LaunchdMonitor:
    """Walkaway's own launchd monitor of one isolated state directory."""

    def __init__(self, state):
        self.state = state
        self.label, self.plist = service.launch_agent(state)

    def _launchctl(self, *arguments):
        subprocess.run(["/bin/launchctl", *arguments], check=True, timeout=15)

    def stop(self):
        self._launchctl("bootout", f"{self._domain()}/{self.label}")
        service.wait_for_monitor(self.state, running=False)

    def start(self):
        self._launchctl("bootstrap", self._domain(), str(self.plist))
        service.wait_for_monitor(self.state, running=True)

    @staticmethod
    def _domain():
        return f"gui/{os.getuid()}"
