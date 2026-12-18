# Claude Code cross-session messaging verification

Ran [issue #41](https://github.com/plezar/walkaway/issues/41) on December 18,
2026 (UTC) on macOS arm64 with Claude Code 2.1.352. This note checks the
Claude Code behaviour that
[ADR 0002](../adr/0002-deliver-claude-code-wake-ups-through-cross-session-messaging.md)
relies on. Rows marked **pending** need a person at a terminal and are not yet
observed.

The receiving session was a backgrounded Claude Code session
(`CLAUDE_CODE_SESSION_ATTENDED=0`, daemon backend) in auto mode, with no
`crossSessionInbound` setting in user or project settings. A Python script
connected to the session's `CLAUDE_CODE_MESSAGING_SOCKET` as a plain local
process. It did not use a Claude Code peer identity or permission mode.

## Wire format

Each connection sends newline-delimited JSON. The first line is the auth line.
Every later line is a message body:

```text
{"type":"auth","token":"<CLAUDE_CODE_MESSAGING_TOKEN>"}
{"type":"user","message":{"role":"user","content":"<text>"}}
```

The Claude Code binary prints the same format in its own help text, as a
`socat` example. A plain-text line after the auth line is dropped silently:
nothing is queued and nothing is returned.

## What the socket returns

| Case | Bytes returned | Delivered |
| --- | --- | --- |
| Correct token, valid body | none; the connection closes (EOF) as soon as the sender shuts down its write side | yes |
| Wrong token, valid body | none; the connection stays open until the sender closes it | **yes** |
| No auth line, valid body | none; EOF after the write side shuts | **yes** |
| Correct token, plain-text body | none; EOF | no |

The socket sends no acknowledgement, hold notice or refusal. A sender
can't tell accepted, held and dropped messages apart from the socket alone.

In this session the token was not enforced. Claude Code identified the sender
by its process ID: each delivered message is recorded with
`"origin":{"kind":"peer","from":"unknown","verifiedPeerPid":<pid>}`.

## Delivery record in the transcript

The session transcript `~/.claude/projects/<project>/<session-id>.jsonl`
records each received message with its full text:

- `{"type":"queue-operation","operation":"enqueue","content":"<text>"}` when the
  message is accepted.
- Busy session: `{"operation":"remove","reason":"absorbed_mid_turn",...}`, then an
  `attachment` of type `queued_command` with the text and the `origin` above.
- Idle session: `{"operation":"dequeue"}`, then a `user` message beginning
  `Another Claude session sent a message:` followed by the text.

Searching the transcript for `Walkaway Wake-up <id>` therefore confirms that a
Wake-up was delivered. This is the only delivery evidence found.

## Results

| Scenario | Observation |
| --- | --- |
| Busy session | Three messages sent during a tool call were queued at once and shown to the agent with that tool call's result, as a `system-reminder` saying another Claude session sent a message. They arrived between tool calls; the turn kept running. |
| Idle session | A detached process sent `Walkaway Wake-up probe-idle-41.` 30 seconds after the turn ended. It was queued and dequeued within 2 ms and started a new turn, with the message as that turn's user prompt. |
| Backgrounded (`/bg`-style) session | The idle result above was in a backgrounded, unattended session. **Pending:** start an interactive session, run `/bg`, close its terminal, then send a message. |
| Default `crossSessionInbound` | No approval dialog and no hold in this session. **Pending:** the same check in an interactive session that prompts for permissions. The binary says messages are held for review when the receiver bypasses permission prompts and the sender did not state its permission mode. It also says held messages are dropped after 5 minutes by default (`dialogExpiry`), and that non-interactive and desktop sessions cannot show the dialog. |
| `crossSessionInbound: "accept"` | **Pending.** |
| Resume | Headless `claude -p --session-id <id>`, then `claude -p --resume <id>`: same `CLAUDE_CODE_SESSION_ID`, new socket (`/tmp/cc-socks/<pid>.sock`, named after the new process). **Pending:** the same check with interactive `claude --resume`. |

## Contradictions with ADR 0002

- The ADR and #40 treat the token as the socket's authentication. In this
  session the token was ignored; Claude Code checked the sender's process ID.
  Walkaway should still send the token, but it is not an access control here.
- #40 expected acknowledgement semantics from the socket. There are none, so
  at-most-once delivery can't rely on the socket. Reconciliation must instead
  look for the Wake-up marker in the session transcript, or accept that a
  restart after sending may cause a duplicate.
- A Wake-up sent to a session that holds messages can be dropped after the
  dialog expires, and the sender is not told. Walkaway can't tell a held
  Wake-up from a delivered one until it shows up in the transcript.

## Reproduce

```sh
python3 - "$CLAUDE_CODE_MESSAGING_SOCKET" "$CLAUDE_CODE_MESSAGING_TOKEN" <<'EOF'
import json, socket, sys
s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1])
s.sendall((json.dumps({"type": "auth", "token": sys.argv[2]}) + "\n"
           + json.dumps({"type": "user", "message": {"role": "user",
                         "content": "Walkaway Wake-up probe."}}) + "\n").encode())
s.shutdown(socket.SHUT_WR); s.settimeout(4); print(repr(s.recv(65536)))
EOF
```

To probe another session, run the script from a shell with that session's
socket and token instead of your own.
