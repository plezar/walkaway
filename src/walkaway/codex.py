import json
from itertools import count
from time import monotonic

from websockets.sync.client import unix_connect


class RPCError(ValueError):
    pass


class TurnRejected(RPCError):
    pass


def deliver(path, thread_id, scheduler_id, outcome, wake_id, before_send, *, reconcile):
    message = f"Walkaway Wake-up {wake_id}. CRC job {scheduler_id} {outcome}."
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
                    if isinstance(error, dict) and isinstance(error.get("code"), int):
                        raise RPCError(error)
                    return reply["result"]

        call("initialize", clientInfo={"name": "walkaway", "version": "0.1"})
        socket.send(json.dumps({"method": "initialized"}))
        thread = call("thread/read", threadId=thread_id, includeTurns=reconcile)[
            "thread"
        ]
        if thread["id"] != thread_id:
            return None
        if reconcile:
            return find_delivery(thread, message)
        if thread["status"]["type"] == "notLoaded":
            thread = call("thread/resume", threadId=thread_id, excludeTurns=True)[
                "thread"
            ]
        if thread["id"] != thread_id or thread["status"]["type"] != "idle":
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
        turn_id = result["turn"]["id"]
        if not isinstance(turn_id, str) or not turn_id:
            raise ValueError("Invalid turn/start acknowledgement")
        return turn_id


def find_delivery(thread, message):
    for turn in thread["turns"]:
        for item in turn["items"]:
            if item["type"] == "userMessage" and any(
                part["type"] == "text" and part["text"] == message
                for part in item["content"]
            ):
                return turn["id"]
    return None
