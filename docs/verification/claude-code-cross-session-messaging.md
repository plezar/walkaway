# Claude Code cross-session messaging verification

Ran [issue #41](https://github.com/plezar/walkaway/issues/41) on December 18,
2026 (UTC) on macOS arm64 with Claude Code 2.1.352. This note checks the
Claude Code behaviour that
[ADR 0002](../adr/0002-deliver-claude-code-wake-ups-through-cross-session-messaging.md)
relies on.

For the wire-format probes, the receiving session was a backgrounded Claude Code session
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

In every session tested, the token was not enforced. Claude Code identified the sender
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

A held message gets no `enqueue` entry until it is approved; the transcript
gets only a `system` `informational` entry whose preview contains the text.
Searching the transcript's `enqueue` entries for `Walkaway Wake-up <id>`
therefore confirms that a Wake-up was delivered. This is the only delivery
evidence found.

## Results

The interactive checks ran on the same day in real `claude` processes
driven through a pseudo-terminal, using a throwaway project whose
SessionStart hook logged its input and environment. The person running
#41 also repeated the dialog, accept and `/bg` checks by hand.

| Scenario | Observation |
| --- | --- |
| Busy session | Three messages sent during a tool call were queued at once and shown to the agent with that tool call's result, as a `system-reminder` saying another Claude session sent a message. They arrived between tool calls; the turn kept running. |
| Idle session | A message sent to an idle session started a new turn, with the message as that turn's user prompt. Seen in interactive sessions in manual and auto mode, and in a backgrounded session. |
| Default `crossSessionInbound`, manual mode | No approval dialog. The interactive session started a new turn and replied straight away. Same in auto mode. |
| `crossSessionInbound: "accept"` | No dialog; delivered and answered (manual check). |
| Bypass-permissions receiver | **Observed in #48** (2.1.351 and 2.1.352, by the compatibility tests). An interactive session started with `--dangerously-skip-permissions` held a Wake-up from Walkaway's sender and showed a dialog: "The sender did not attest its permission mode, and this session bypasses permission prompts", with Deny preselected. While held, the transcript got only a `system` `informational` entry (`Held peer message … preview: «<text>»`) and no `enqueue`. After "Deliver this message to Claude", it wrote `enqueue` and started a turn. Earlier manual probes for #48, using a `CLAUDE_CONFIG_DIR`, were delivered without a hold, both headless and interactive; the cause wasn't established. A held message is dropped after 5 minutes by default (`dialogExpiry`). |
| Interactive `claude --resume <id>` | Same session ID, new process, new socket and token. SessionStart fired with `"source":"resume"`, the same `session_id`, and the new socket and token in its environment. A message to the new socket started a turn. |
| Headless `claude -p --resume <id>` | Same session ID, new socket. |
| `/bg`, then terminal closed | `/bg` hands the conversation to a pre-started `claude bg-spare` process and **forks it to a new session ID**. The original process exits and its socket is removed, so a send to the socket recorded at startup fails with `FileNotFoundError` (seen in the manual check). In the spare, SessionStart fires with `"source":"fork"`, the new `session_id`, and the spare's socket and token. With the terminal closed, a message to that socket started a new turn, and the agent replied. |

### Following a `/bg` fork

The SessionStart input for a fork contains only the new `session_id`, with no
parent field. The link back to the original session is recorded in two
undocumented places:

- `~/.claude/jobs/<first 8 characters of the new session ID>/state.json`
  has `"movedFromSessionId": "<original session ID>"`. It exists when the
  fork's SessionStart hook runs.
- The fork's transcript gets
  `{"type":"derived-from","sessions":[{"id":"<original>","via":"fork"}]}`.
  The transcript file isn't written until the forked session does something,
  so this record is missing while the hook runs.

The fork's transcript copies the original's history, including any earlier
`Walkaway Wake-up <id>` messages.

## Contradictions with ADR 0002

- The ADR and #40 treat the token as the socket's authentication. In these
  runs the token was ignored; Claude Code checked the sender's process ID.
  Walkaway should still send the token, but it is not an access control here.
- #40 expected acknowledgement semantics from the socket. There are none, so
  at-most-once delivery can't rely on the socket. Reconciliation must instead
  look for the Wake-up marker in the session transcript, or accept that a
  restart after sending may cause a duplicate.
- A Wake-up sent to a session that holds messages can be dropped after the
  dialog expires, and the sender is not told. Walkaway can't tell a held
  Wake-up from a delivered one until it shows up in the transcript.
- The ADR keys a conversation by session ID and assumes a resumed or
  backgrounded conversation keeps it. `/bg` breaks that: the conversation
  continues under a new session ID, so a Wake-up recorded for the original ID
  is never delivered unless Walkaway follows the fork link above. The only
  link available when the hook runs is an internal state file.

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
