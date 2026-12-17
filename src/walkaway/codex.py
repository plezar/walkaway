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


def thread_status(call, thread_id, *, resume=False):
    result = call("thread/read", threadId=thread_id)
    if not isinstance(result, dict) or not isinstance(result.get("thread"), dict):
        raise TypeError("Codex returned an invalid thread response")
    thread = result["thread"]
    if not isinstance(thread.get("id"), str):
        raise TypeError("Codex returned an invalid thread ID")
    if thread["id"] != thread_id:
        raise ValueError("Codex returned a different thread")
    status = thread.get("status")
    if not isinstance(status, dict) or status.get("type") not in {
        "active",
        "idle",
        "notLoaded",
    }:
        raise ValueError("Codex returned an invalid thread status")
    if resume and thread["status"]["type"] == "notLoaded":
        result = call("thread/resume", threadId=thread_id, excludeTurns=True)
        if not isinstance(result, dict) or not isinstance(result.get("thread"), dict):
            raise ValueError("Codex returned an invalid resumed thread response")
        thread = result["thread"]
        if not isinstance(thread.get("id"), str):
            raise ValueError("Codex returned an invalid resumed thread ID")
        if thread["id"] != thread_id:
            raise ValueError("Codex resumed a different thread")
        status = thread.get("status")
        if not isinstance(status, dict) or status.get("type") not in {"active", "idle"}:
            raise ValueError("Codex returned an invalid resumed thread status")
    return thread["status"]["type"]


def verify_thread(path, thread_id):
    with connect(path) as call:
        try:
            # Omitting required params validates method support without starting a turn.
            call("turn/start")
        except RPCError as error:
            if error.args[0].get("code") != -32602:
                raise ValueError("Codex does not support Wake-up delivery") from error
        else:
            raise ValueError("Codex accepted an unsafe Wake-up capability probe")
        if thread_status(call, thread_id) not in {"active", "idle"}:
            raise ValueError("The current thread is not loaded on Codex's local daemon")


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
            result = call(
                "turn/start",
                threadId=thread_id,
                input=[{"type": "text", "text": message, "text_elements": []}],
            )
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
        page = call(
            "thread/turns/list",
            threadId=thread_id,
            itemsView="full",
            limit=10,
            cursor=cursor,
        )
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
