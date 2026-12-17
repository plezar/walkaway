import json
import subprocess
from contextlib import contextmanager
from itertools import count
from pathlib import Path
from time import monotonic

from websockets.sync.client import unix_connect


class RPCError(ValueError):
    pass


class TurnRejected(RPCError):
    pass


@contextmanager
def connect(path):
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

        call("initialize", clientInfo={"name": "walkaway", "version": "0.1"})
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
    if status == "systemError":
        raise ValueError("Codex reported a system error in the thread")
    return status


def start_turn(call, thread_id, message):
    return call(
        "turn/start",
        threadId=thread_id,
        input=[{"type": "text", "text": message, "text_elements": []}],
    )


def turn_page(call, thread_id, *, limit, cursor=None):
    result = call(
        "thread/turns/list",
        threadId=thread_id,
        itemsView="full",
        limit=limit,
        cursor=cursor,
    )
    if not isinstance(result, dict) or not isinstance(result.get("data"), list):
        raise TypeError("Codex returned an invalid turn history response")
    if result.get("nextCursor") is not None and not isinstance(
        result["nextCursor"], str
    ):
        raise ValueError("Codex returned an invalid turn history cursor")
    return result


def verify_thread(path, thread_id):
    with connect(path) as call:
        if thread_status(call, thread_id) not in {"active", "idle"}:
            raise ValueError("The current thread is not loaded on Codex's local daemon")
        try:
            turn_page(call, thread_id, limit=1)
        except RPCError as error:
            raise ValueError(
                f"Codex could not read Wake-up recovery history: {error}"
            ) from error
        try:
            # The delivery payload must parse, but an empty ID cannot target a thread.
            start_turn(call, "", "Walkaway capability probe.")
        except RPCError as error:
            reply = error.args[0]
            if reply["code"] not in {-32600, -32602} or not reply["message"].startswith(
                "invalid thread id:"
            ):
                raise ValueError(
                    f"Codex does not support Wake-up delivery: {error}"
                ) from error
        else:
            raise ValueError(
                "Codex unexpectedly accepted a turn with an empty thread ID"
            )


def deliver(path, thread_id, job_label, outcome, wake_id, before_send, *, reconcile):
    marker = f"Walkaway Wake-up {wake_id}."
    message = f"{marker} {job_label} {outcome}."
    with connect(path) as call:
        if reconcile:
            return find_delivery(call, thread_id, marker)
        if thread_status(call, thread_id, resume=True) != "idle":
            return None
        before_send()
        try:
            result = start_turn(call, thread_id, message)
        except RPCError as error:
            raise TurnRejected(*error.args) from error
        return delivery_turn_id(result["turn"])


def delivery_turn_id(turn):
    turn_id = turn["id"]
    if not isinstance(turn_id, str) or not turn_id:
        raise ValueError("Invalid delivery turn ID")
    return turn_id


def find_delivery(call, thread_id, marker):
    cursor = None
    while True:
        page = turn_page(call, thread_id, limit=10, cursor=cursor)
        for turn in page["data"]:
            for item in turn["items"]:
                if item["type"] == "userMessage" and any(
                    part["type"] == "text" and part["text"].startswith(marker)
                    for part in item["content"]
                ):
                    return delivery_turn_id(turn)
        cursor = page.get("nextCursor")
        if cursor is None:
            return None
