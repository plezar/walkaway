import json
import os
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from time import monotonic

from websockets.exceptions import WebSocketException
from websockets.sync.client import unix_connect

from . import lifecycle

NAME = "codex"
ERRORS = (
    OSError,
    WebSocketException,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    subprocess.SubprocessError,
)


class RPCError(ValueError):
    pass


class TurnRejected(RPCError, lifecycle.DeliveryRejected):
    pass


@dataclass
class Thread:
    # Jobs saved before the shared daemon wake through the dedicated server.

    home: Path
    thread_id: str
    backend: str | None = "daemon"

    @staticmethod
    def detected():
        return bool(os.getenv("CODEX_THREAD_ID"))

    @classmethod
    def originating(cls, home):
        thread_id = os.getenv("CODEX_THREAD_ID")
        if not thread_id:
            raise SystemExit(
                "Run inside the originating Codex CLI or Desktop conversation"
            )
        return cls(home, thread_id)

    @classmethod
    def from_record(cls, home, job):
        return cls(home, job["thread"], job.get("codex_backend"))

    def address(self):
        address = {"thread": self.thread_id}
        if self.backend is not None:
            address["codex_backend"] = self.backend
        return address

    def socket(self):
        if self.backend in {"daemon", "desktop"}:
            return daemon_socket(start=True)
        return self.home / "server.sock"

    def describe(self):
        return f"Codex thread {self.thread_id}"

    def process(self):
        return None

    def preflight(self):
        self.backend = verify_thread(self.socket(), self.thread_id)

    def deliver(self, wake_id, message, before_send):
        if self.backend == "desktop":
            with connect(self.socket(), experimental=True) as call:
                before_send()
                try:
                    result = enqueue(call, self.thread_id, wake_id, message)
                except RPCError as error:
                    # A server failure can follow a successful queue write. Only
                    # request-level rejections establish that a retry is safe.
                    if error.args[0]["code"] not in {-32700, -32600, -32601, -32602}:
                        raise
                    raise TurnRejected(*error.args) from error
                return queue_receipt(result["queuedSubmission"], wake_id)

        with connect(self.socket()) as call:
            # A busy conversation takes the Wake-up into its running turn.
            running_turn_id = None
            if thread_status(call, self.thread_id, resume=True) == "active":
                running_turn_id = active_turn_id(call, self.thread_id)
                if running_turn_id is None:
                    return None
            before_send()
            try:
                if running_turn_id is None:
                    result = start_turn(call, self.thread_id, message)
                    return delivery_turn_id(result["turn"]["id"])
                result = steer_turn(call, self.thread_id, running_turn_id, message)
                return delivery_turn_id(result["turnId"])
            except RPCError as error:
                raise TurnRejected(*error.args) from error

    def reconcile(self, wake_id, *, queued=False):
        with connect(self.socket(), experimental=self.backend == "desktop") as call:
            turn_id = find_delivery(
                call, self.thread_id, lifecycle.wake_up_marker(wake_id)
            )
            if turn_id or self.backend != "desktop":
                return turn_id
            submission = find_submission(call, self.thread_id, wake_id)
            if not queued:
                return submission
            if submission:
                resume_queued(call, self.thread_id)
            return None


@contextmanager
def connect(path, *, experimental=False):
    with unix_connect(str(path), open_timeout=5, close_timeout=2) as socket:
        ids = count(1)

        def call(method, **params):
            number = next(ids)
            socket.send(json.dumps({"id": number, "method": method, "params": params}))
            deadline = monotonic() + 15
            while True:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"Timed out waiting for {method}")
                reply = json.loads(socket.recv(timeout=remaining))
                if reply.get("id") == number and "method" not in reply:
                    error = reply.get("error")
                    if (
                        isinstance(error, dict)
                        and type(error.get("code")) is int
                        and isinstance(error.get("message"), str)
                        and "result" not in reply
                    ):
                        raise RPCError(error)
                    if "error" in reply:
                        raise ValueError(f"Invalid error reply for {method}")
                    return reply["result"]

        call(
            "initialize",
            capabilities={"experimentalApi": experimental},
            clientInfo={"name": "walkaway", "version": "0.1"},
        )
        socket.send(json.dumps({"method": "initialized"}))
        yield call


def daemon_socket(*, start=False):
    command = ["codex", "app-server", "daemon"]
    if start:
        subprocess.run(
            [*command, "start"], check=True, timeout=30, stdout=subprocess.DEVNULL
        )
    info = json.loads(subprocess.check_output([*command, "version"], timeout=10))
    if info.get("status") != "running" or not info.get("socketPath"):
        raise ValueError("Codex's local daemon is unavailable")
    path = Path(info["socketPath"])
    if not path.is_absolute():
        raise ValueError("Codex returned an invalid daemon socket path")
    return path


def read_thread_status(call, method, thread_id, **params):
    result = call(method, threadId=thread_id, **params)
    if not isinstance(result, dict) or not isinstance(result.get("thread"), dict):
        raise TypeError(f"Codex returned an invalid thread response for {method}")
    thread = result["thread"]
    if not isinstance(thread.get("id"), str):
        raise TypeError(f"Codex returned an invalid thread ID for {method}")
    if thread["id"] != thread_id:
        raise ValueError(f"Codex returned a different thread for {method}")
    status = thread.get("status")
    kind = status.get("type") if isinstance(status, dict) else None
    if not isinstance(kind, str) or kind not in {
        "active",
        "idle",
        "notLoaded",
        "systemError",
    }:
        raise ValueError(f"Codex returned an invalid thread status for {method}")
    return kind


def thread_status(call, thread_id, *, resume=False):
    status = read_thread_status(call, "thread/read", thread_id)
    if resume and status == "notLoaded":
        status = read_thread_status(call, "thread/resume", thread_id, excludeTurns=True)
        if status == "notLoaded":
            raise ValueError("Codex did not load the resumed thread")
    return status


def text_input(message):
    return [{"type": "text", "text": message, "text_elements": []}]


def start_turn(call, thread_id, message):
    return call("turn/start", threadId=thread_id, input=text_input(message))


def steer_turn(call, thread_id, turn_id, message):
    return call(
        "turn/steer",
        threadId=thread_id,
        expectedTurnId=turn_id,
        input=text_input(message),
    )


def active_turn_id(call, thread_id):
    """The thread's running turn, or None if it has just finished."""
    page = turn_page(
        call, thread_id, limit=1, items_view="notLoaded", sort_direction="desc"
    )
    for turn in page["data"]:
        if turn["status"] not in {"completed", "interrupted", "failed", "inProgress"}:
            raise ValueError("Codex returned an invalid turn status")
        if turn["status"] == "inProgress":
            return delivery_turn_id(turn["id"])
    return None


def turn_page(
    call, thread_id, *, limit, cursor=None, items_view="full", sort_direction=None
):
    result = call(
        "thread/turns/list",
        threadId=thread_id,
        itemsView=items_view,
        limit=limit,
        cursor=cursor,
        sortDirection=sort_direction,
    )
    if not isinstance(result, dict) or not isinstance(result.get("data"), list):
        raise TypeError("Codex returned an invalid turn history response")
    if result.get("nextCursor") is not None and not isinstance(
        result["nextCursor"], str
    ):
        raise ValueError("Codex returned an invalid turn history cursor")
    return result


def enqueue(call, thread_id, wake_id, message):
    return call(
        "thread/queue/add",
        threadId=thread_id,
        clientUserMessageId=wake_id,
        input=text_input(message),
    )


def queue_receipt(entry, wake_id):
    submission_id = entry["id"]
    if (
        entry["clientUserMessageId"] != wake_id
        or not isinstance(submission_id, str)
        or not submission_id
    ):
        raise ValueError("Invalid Codex queue receipt")
    return lifecycle.Queued(submission_id)


def queue_page(call, thread_id, *, limit, cursor=None):
    page = call("thread/queue/list", threadId=thread_id, limit=limit, cursor=cursor)
    if not isinstance(page, dict) or not isinstance(page.get("data"), list):
        raise TypeError("Codex returned an invalid Desktop queue")
    return page


def find_submission(call, thread_id, wake_id):
    cursor = None
    while True:
        page = queue_page(call, thread_id, limit=10, cursor=cursor)
        for entry in page["data"]:
            if entry["clientUserMessageId"] == wake_id:
                return queue_receipt(entry, wake_id)
        cursor = page.get("nextCursor")
        if cursor is None:
            return None
        if not isinstance(cursor, str):
            raise TypeError("Codex returned an invalid Desktop queue cursor")


def resume_queued(call, thread_id):
    fallback = (
        f"Reopen conversation {thread_id} in Codex Desktop to receive its Wake-up."
    )
    try:
        status = read_thread_status(
            call,
            "thread/resume",
            thread_id,
            excludeTurns=True,
            config={"thread_unload_delay_secs": 1},
        )
    except RPCError as error:
        reply = error.args[0]
        if reply["code"] not in {-32600, -32602}:
            # A transient daemon failure can clear on the next monitor pass.
            raise
        if reply["message"] == f"thread {thread_id} already has an active writer":
            return
        raise lifecycle.Unreachable(fallback) from error
    call("thread/unsubscribe", threadId=thread_id)
    if status in {"notLoaded", "systemError"}:
        raise lifecycle.Unreachable(fallback)


def verify_desktop_queue(call, thread_id, history):
    # A history page with unloaded items cannot confirm queue pickup.
    try:
        for turn in history["data"]:
            delivery_turn_id(turn["id"])
            list(user_texts(turn))
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Codex returned unreadable Desktop turn history") from error
    try:
        queue_page(call, thread_id, limit=1)
    except RPCError as error:
        raise ValueError(f"Codex could not read the Desktop queue: {error}") from error


def verify_thread(path, thread_id):
    desktop = os.getenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE") == "Codex Desktop"
    with connect(path, experimental=desktop) as call:
        status = thread_status(call, thread_id)
        if status == "systemError":
            raise ValueError("Codex reported a system error in the thread")
        requires_queue = status == "notLoaded"
        if requires_queue and not desktop:
            raise ValueError(
                "The current conversation is not loaded on Codex's local daemon and "
                "the launching environment does not identify Codex Desktop. "
                "Use Codex Desktop or the shared-daemon CLI"
            )
        try:
            history = turn_page(call, thread_id, limit=1)
        except RPCError as error:
            raise ValueError(
                f"Codex could not read Wake-up recovery history: {error}"
            ) from error
        if requires_queue:
            verify_desktop_queue(call, thread_id, history)
        try:
            # The delivery payload must parse, but an empty ID cannot target a thread.
            if requires_queue:
                method = "thread/queue/add"
                enqueue(call, "", "walkaway-probe", "Walkaway capability probe.")
            else:
                method = "turn/start"
                start_turn(call, "", "Walkaway capability probe.")
        except RPCError as error:
            reply = error.args[0]
            if reply["code"] not in {-32600, -32602} or not reply["message"].startswith(
                "invalid thread id:"
            ):
                raise ValueError(
                    f"Codex does not support Wake-up delivery via {method}: {error}"
                ) from error
        else:
            raise ValueError(
                f"Codex unexpectedly accepted {method} with an empty thread ID"
            )
        return "desktop" if requires_queue else "daemon"


def delivery_turn_id(turn_id):
    if not isinstance(turn_id, str) or not turn_id:
        raise ValueError("Invalid delivery turn ID")
    return turn_id


def user_texts(turn):
    if not isinstance(turn["items"], list):
        raise TypeError("Invalid Codex turn items")
    for item in turn["items"]:
        if item["type"] == "userMessage":
            for part in item["content"]:
                if part["type"] == "text":
                    if not isinstance(part["text"], str):
                        raise TypeError("Invalid Codex user message")
                    yield part["text"]


def find_delivery(call, thread_id, marker):
    cursor = None
    while True:
        page = turn_page(call, thread_id, limit=10, cursor=cursor)
        for turn in page["data"]:
            if any(text.startswith(marker) for text in user_texts(turn)):
                return delivery_turn_id(turn["id"])
        cursor = page.get("nextCursor")
        if cursor is None:
            return None
