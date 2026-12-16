import json
from itertools import count
from time import monotonic

from websockets.sync.client import unix_connect


def deliver(path, thread_id, scheduler_id, outcome, wake_id, before_send):
    with unix_connect(str(path), open_timeout=5, close_timeout=2) as socket:
        ids = count(1)

        def call(method, **params):
            number = next(ids)
            socket.send(json.dumps({"id": number, "method": method, "params": params}))
            deadline = monotonic() + 15
            while True:
                reply = json.loads(socket.recv(timeout=deadline - monotonic()))
                if reply.get("id") == number and "method" not in reply:
                    if "error" in reply:
                        raise ValueError(reply["error"])
                    return reply["result"]

        call("initialize", clientInfo={"name": "walkaway", "version": "0.1"})
        socket.send(json.dumps({"method": "initialized"}))
        thread = call("thread/read", threadId=thread_id)["thread"]
        if thread["id"] != thread_id or thread["status"]["type"] != "idle":
            return None
        message = f"Walkaway Wake-up {wake_id}. CRC job {scheduler_id} {outcome}."
        before_send()
        result = call(
            "turn/start",
            threadId=thread_id,
            input=[{"type": "text", "text": message, "text_elements": []}],
        )
        return result["turn"]["id"]
