# In-progress status for handed-off Conversations

Researched on December 18, 2026 (UTC) on macOS arm64 with Claude Code
2.1.352 and Codex CLI 0.179.0. Codex source was read at tag `rust-v0.179.0`
(commit [`def35dc`](https://github.com/openai/codex/tree/def35dcf1e9d26e96d542cbe87d9db15d088cb6b)).
Claude Code documentation was read from code.claude.com on the same day.

**Question.** After an agent hands off a Delegated job and ends its turn,
its host lists the Conversation as idle, ready or done, even though a Wake-up
is still due. Can either Agent host show it as in progress instead, and should
Walkaway do that?

**Short answer.**

- **Codex:** no. A thread's status comes only from state inside the app
  server: a running turn, a pending approval or user-input request, or a
  system error. No client method sets it. The only things that keep a thread
  looking busy also run the model.
- **Claude Code:** yes, through a documented route that's limited to
  agent view. A session reads `working` in agent view while it has an
  in-flight background task: a shell, subagent, monitor, workflow or MCP task.
  A pending session-scoped scheduled wakeup counts too. A background
  `sleep` kept a backgrounded session `working` after its turn ended (seen
  below). No API lets an outside process set the state, and the
  `~/.claude/jobs/<id>/state.json` files are documented as unstable and
  overwritten.

Facts below are marked **Verified** (doc, source or local probe) or
**Inference**. Claims not checked are under [Not verified](#not-verified).

## Codex

### Verified

| Fact | Source |
| --- | --- |
| A thread's runtime status is `notLoaded`, `idle`, `systemError` or `active { activeFlags }`. The only flags are `waitingOnApproval` and `waitingOnUserInput`. | [`thread.rs` L1865-L1882](https://github.com/openai/codex/blob/def35dcf1e9d26e96d542cbe87d9db15d088cb6b/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L1865-L1882); [app-server docs, Read a stored thread](https://developers.openai.com/codex/app-server#read-a-stored-thread-without-resuming) |
| The status comes from `RuntimeFacts { is_loaded, running, pending_permission_requests, pending_user_input_requests, has_system_error }`. A thread is `active` only while a turn is running or a request is pending, and otherwise `idle`. | [`thread_status.rs` L432-L463](https://github.com/openai/codex/blob/def35dcf1e9d26e96d542cbe87d9db15d088cb6b/codex-rs/app-server/src/thread_status.rs#L432-L463) |
| `thread/status/changed` is a server-to-client notification. The documented method list has no method that sets status. | [app-server docs, Track thread status changes](https://developers.openai.com/codex/app-server#track-thread-status-changes); [method table in `common.rs`](https://github.com/openai/codex/blob/def35dcf1e9d26e96d542cbe87d9db15d088cb6b/codex-rs/app-server-protocol/src/protocol/common.rs#L604-L1024) |
| The experimental `thread/increment_elicitation` "pause[s] timeout accounting while a user approval or other elicitation is pending outside the app-server request flow". It doesn't feed thread status: `thread_status.rs` never reads the counter. | [`common.rs` L651-L669](https://github.com/openai/codex/blob/def35dcf1e9d26e96d542cbe87d9db15d088cb6b/codex-rs/app-server-protocol/src/protocol/common.rs#L651-L669); [`thread_processor.rs` L2118-L2135](https://github.com/openai/codex/blob/def35dcf1e9d26e96d542cbe87d9db15d088cb6b/codex-rs/app-server/src/request_processors/thread_processor.rs#L2118-L2135) |
| Background terminals (unified exec) outlive the turn. When a turn ends, Codex records how many are still running, and lists them through the experimental `thread/backgroundTerminals/list`. They don't affect thread status. | [`tasks/mod.rs` L1107-L1111](https://github.com/openai/codex/blob/def35dcf1e9d26e96d542cbe87d9db15d088cb6b/codex-rs/core/src/tasks/mod.rs#L1107-L1111); [app-server docs, Clean background terminals](https://developers.openai.com/codex/app-server#clean-background-terminals) |
| The TUI reports its own program status (`Idle`, `Working`, `Blocked`, `Done`, `Error`) to the terminal through OSC 7501 and iTerm2 session status. It reports `Working` while a user turn is pending or running, or after a turn finishes while the thread **goal** is `active`. | [`terminal_program_status.rs` L84-L91](https://github.com/openai/codex/blob/def35dcf1e9d26e96d542cbe87d9db15d088cb6b/codex-rs/tui/src/terminal_program_status.rs#L84-L91); [`status_surfaces.rs` L333-L348](https://github.com/openai/codex/blob/def35dcf1e9d26e96d542cbe87d9db15d088cb6b/codex-rs/tui/src/chatwidget/status_surfaces.rs#L333-L348); [`goal_status.rs` L22-L24](https://github.com/openai/codex/blob/def35dcf1e9d26e96d542cbe87d9db15d088cb6b/codex-rs/tui/src/chatwidget/goal_status.rs#L22-L24) |
| An external client can set goals with `thread/goal/set`. An `active` goal makes Codex continue on its own: "It continues only when the thread is idle and the Goal is active and within budget". A `blocked` goal shows a footer indicator but not `Working`. | [app-server docs, Manage a thread goal](https://developers.openai.com/codex/app-server#manage-a-thread-goal); [Using Goals in Codex](https://developers.openai.com/cookbook/examples/codex/using_goals_in_codex); [`goal_status.rs` L45-L66](https://github.com/openai/codex/blob/def35dcf1e9d26e96d542cbe87d9db15d088cb6b/codex-rs/tui/src/chatwidget/goal_status.rs#L45-L66) |
| A turn can stay open only while the model is working. A unified-exec poll (`write_stdin`) waits at most `background_terminal_max_timeout`, 300,000 ms by default. A long wait therefore costs a model request every 5 minutes or less. | [`unified_exec/mod.rs` L69-L74](https://github.com/openai/codex/blob/def35dcf1e9d26e96d542cbe87d9db15d088cb6b/codex-rs/core/src/unified_exec/mod.rs#L69-L74); [`config/mod.rs` L1231-L1233](https://github.com/openai/codex/blob/def35dcf1e9d26e96d542cbe87d9db15d088cb6b/codex-rs/core/src/config/mod.rs#L1231-L1233) |

### Inference

- Codex has no "waiting on background work" state, and no external client
  can make a thread read `active` without starting a turn or opening an
  approval or user-input request. Walkaway's shared-daemon connection
  ([ADR 0001](../adr/0001-use-codex-shared-daemon.md)) is just another
  client, so it can't either.
- Setting an `active` goal would make Codex keep working toward it and use
  tokens. A `blocked` goal would replace any real goal the user set. Neither
  is a status label.

## Claude Code

### Verified from documentation

| Fact | Source |
| --- | --- |
| In `claude agents --json`, `state` (background sessions) is `working`, `blocked`, `done`, `failed` or `stopped`. `working` means "a turn is running, or the session is between steps of work it drives on its own, such as a `/loop` iteration or a wait on CI". `done` means "ready for your next prompt". `status` (`busy`, `waiting`, `idle`) is per process. | [Agent view, Read session state from a script](https://code.claude.com/docs/en/agent-view#read-session-state-from-a-script); [List sessions as JSON](https://code.claude.com/docs/en/agent-view#list-sessions-as-json) |
| "A running subagent, workflow, monitor, or MCP task counts as working, and so does a pending session-scoped scheduled task, such as a `/loop` wakeup." Such a session's process is also not stopped for being idle. | [Agent view, The supervisor process](https://code.claude.com/docs/en/agent-view#the-supervisor-process) |
| "The files under `~/.claude/jobs/<id>/` are not a stable interface. Values that a session or another program writes to `state`, `detail`, `tempo`, or `needs` are replaced on the next update." | [Agent view, Read session state from a script](https://code.claude.com/docs/en/agent-view#read-session-state-from-a-script) |
| Stop hook input carries `background_tasks` (types `shell`, `subagent`, `monitor`, `workflow`, `MCP task`, …) and `session_crons`, "so hooks [can] distinguish 'session is done' from 'session is paused waiting for background work to wake it back up'". | [Hooks, Stop input](https://code.claude.com/docs/en/hooks#stop-input) |
| A Stop hook can return `decision: "block"` to keep Claude working, but each continuation is another model turn. Claude Code ends the turn after 8 consecutive continuations. | [Hooks, Stop input](https://code.claude.com/docs/en/hooks#stop-input); [Stop decision control](https://code.claude.com/docs/en/hooks#stop-decision-control) |
| A hook's output has no field that sets agent-view state or a desktop session status. `terminalSequence` allows only OSC 0/1/2/9/99/777 and BEL. | [Hooks, JSON output](https://code.claude.com/docs/en/hooks#json-output); [Emit terminal notifications](https://code.claude.com/docs/en/hooks#emit-terminal-notifications) |
| A background Bash command (`run_in_background`) started by the main conversation "keeps running after a final response". Local terminal, desktop and VS Code sessions have no time limit for it. Unattended sessions (`-p`, Agent SDK, CI, cloud) give it 30 minutes by default and 2 hours at most, unless raised with `BASH_MAX_TIMEOUT_MS`. | [Tools reference, When a background command stops](https://code.claude.com/docs/en/tools-reference#when-a-background-command-stops); [Time limit for background commands](https://code.claude.com/docs/en/tools-reference#time-limit-for-background-commands) |
| Background shell commands carry over when a session is backgrounded and when its process restarts. They aren't restarted on `--resume` or `--continue`. | [Agent view, What carries over](https://code.claude.com/docs/en/agent-view#what-carries-over-when-you-background); [The supervisor process](https://code.claude.com/docs/en/agent-view#the-supervisor-process); [Scheduled tasks, Limitations](https://code.claude.com/docs/en/scheduled-tasks#limitations) |
| Every Monitor watch has a deadline: 5 minutes by default, 30 at most. Monitors stop when a session is backgrounded. | [Tools reference, Monitor tool](https://code.claude.com/docs/en/tools-reference#monitor-tool); [Agent view, What carries over](https://code.claude.com/docs/en/agent-view#what-carries-over-when-you-background) |
| A plugin monitor runs for the whole session (`when: "always"`), or from the first run of a named skill (`on-skill-invoke:<skill>`). | [Plugin manifest, `monitors`](https://code.claude.com/docs/en/plugins/manifest-reference#monitors); [Plugin components, Monitors](https://code.claude.com/docs/en/plugins/components#monitors) |
| An MCP server can answer a `tools/call` with an MCP task. Claude's call then returns, the footer shows `1 MCP task`, and the task has no Claude Code time limit by default. A task on a stdio server ends when Claude Code exits. The server must use protocol revision 2026-07-28 with the tasks extension. | [MCP, MCP tasks that run on the server](https://code.claude.com/docs/en/mcp#mcp-tasks-that-run-on-the-server); [Time limits on MCP tasks](https://code.claude.com/docs/en/mcp#time-limits-on-mcp-tasks); [What a call needs to become an MCP task](https://code.claude.com/docs/en/mcp#requirements-for-mcp-tasks) |
| Session-scoped scheduled tasks (`CronCreate`, `ScheduleWakeup`, `/loop`) run a prompt, which means a model turn, each time they fire. They fire only while Claude Code is running and idle. | [Scheduled tasks, How session-scoped scheduled tasks run](https://code.claude.com/docs/en/scheduled-tasks#how-session-scoped-scheduled-tasks-run); [Limitations](https://code.claude.com/docs/en/scheduled-tasks#limitations) |
| The desktop app lists background shell commands, subagents and workflows in its Background tasks pane. It sends an OS notification when a session "finishes a task". | [Desktop, Watch background tasks](https://code.claude.com/docs/en/desktop#watch-background-tasks); [Get notified when a session finishes](https://code.claude.com/docs/en/desktop#get-notified-when-a-session-finishes) |

### Verified by local probe

A session was started with `claude --bg --model haiku --allowed-tools "Bash(sleep *)"`
in this checkout. It was told to start `sleep 240` with `run_in_background: true`
and end its turn at once. We polled `claude agents --json` and the session's
`~/.claude/jobs/<id>/state.json` every 15 seconds, then removed the session.

| Time (UTC) | Turn | `status` / `state` | `inFlight` in `state.json` |
| --- | --- | --- | --- |
| 15:03:10 | Ended ("started"); the footer read "Worked for 7s · done … · 1 shell still running" | — | — |
| 15:03:20 – 15:04:49 | Idle (`tempo: "idle"`) | `busy` / `working` | `tasks: 1, kinds: ["local_bash"]` |
| 15:07:07 | The sleep exited. A `<task-notification>` was queued and dequeued, and it started a new turn ("finished") without any input | — | — |
| 15:07:45 | Idle | `idle` / `done` | `tasks: 0, kinds: []` |

So in a backgrounded session, an in-flight background shell keeps the agent
view state at `working` after the turn ends. The docs' list in [The supervisor
process](https://code.claude.com/docs/en/agent-view#the-supervisor-process)
doesn't name shells, but the probe shows they count. When the shell exits,
Claude Code itself starts a turn.

### Inference

- The only documented, host-supported way to look in progress in Claude Code
  is to leave a background task running. There's no lighter-weight status API.
- In a background session, a running task also keeps the supervisor from
  stopping an idle process after an hour unattended. That keeps the messaging
  socket that Walkaway's Wake-up uses
  ([ADR 0002](../adr/0002-deliver-claude-code-wake-ups-through-cross-session-messaging.md))
  alive. Today such a Wake-up can stay pending until the user replies.
- A task's exit starts its own turn, so any background-task design produces
  two signals: the task notification and Walkaway's Wake-up. Unless they're
  ordered, the agent may wake twice.

## Options

| Option | Host | Shows in progress? | Cost | Fragility |
| --- | --- | --- | --- | --- |
| Do nothing; show pending work in Walkaway's own surfaces (`walkaway top`, `status`, notifications) | Both | No (host) | None | None |
| Write `state`/`detail` in `~/.claude/jobs/<id>/state.json` | Claude Code | Briefly, until overwritten | Low | Documented as unstable and overwritten; rejected |
| Set a Codex thread goal (`active` or `blocked`) | Codex | `active`: TUI `Working` | `active` triggers autonomous continuation turns | Misuses goals and can replace the user's goal; rejected |
| Keep the turn open: the agent polls `walkaway wait` | Both | Yes, a real running turn | A model request at least every 5 min in Codex. Context grows, the user can only steer or interrupt, and a crash or Esc ends it | Uses supported features, but costs grow with job length; rejected for multi-hour jobs |
| Stop hook that blocks stopping | Claude Code | Yes, while it loops | A model turn per continuation, capped at 8 | Supported but wasteful; rejected |
| `/loop` or `ScheduleWakeup` polling | Claude Code | Yes, `working` while a wakeup is pending | A model turn per fire, 1 minute to 1 hour apart | Supported; duplicates Walkaway and costs tokens |
| Monitor tool | Claude Code | Yes | Re-arming after each ≤30-min deadline needs a turn; lost on `/bg` | Not suited to long jobs |
| Plugin monitor | Claude Code | Yes, for the rest of the session, jobs or not | Low | Can't be tied to one job; misleading once jobs finish |
| **Background Bash `walkaway wait <id>`** started by the agent after handoff | Claude Code | **Yes in agent view (probe); listed in the desktop Background tasks pane and footer** | Small: one tool call. Its exit starts a turn | Uses supported features; no time limit in local sessions. Unattended limits and interactive behaviour not verified |
| MCP task from a Walkaway MCP server (`await_job`) | Claude Code | Yes, documented as working | Larger: a new MCP server using the 2026-07-28 tasks extension | Newer, flag-gated feature; ends on exit for stdio servers |

## Assessment

**User value.** Modest and partly cosmetic. Walkaway already wakes the
Conversation and shows jobs in `walkaway top`. The real gains are an agent
view list that doesn't call a waiting session `done`, and, for background
Claude Code sessions, a process kept alive so the Wake-up socket stays up.

**Codex.** Not worth implementing. The host offers no mechanism. Everything
that keeps a thread `active` either spends model turns or misuses goals, and
anything relying on unexposed status logic would break silently.

**Claude Code.** Worth at most a small, opt-in spike, not a core feature.
The cheapest supported option is a new `walkaway wait <id>` command, which the
skill would tell the agent to start with `run_in_background: true` after a
successful handoff. The command blocks until the job's Wake-up is delivered
or the job is cancelled, then exits quietly. Before adopting it, settle:

1. How an exit and a Wake-up are ordered. The task notification starts a
   turn, so `walkaway wait` should exit only once the Wake-up marker is in
   the transcript, and the notification should tell the agent to ignore it.
2. Whether background sessions count as "unattended" for the 30-minute and
   2-hour background-command limits. If the command is stopped at a limit,
   the agent is woken with a stop notice and the session shows `done` again.
3. What interactive sessions, the desktop sidebar and claude.ai/code show
   while a background shell runs.
4. Whether `/bg` forks and `--resume` keep or drop the command. The docs say
   it carries over on backgrounding but isn't restarted on resume.

**Recommendation.** Don't implement in-progress status for Codex. For
Claude Code, defer it. If users ask for it, run the spike above behind a
skill instruction rather than changing delivery. Don't depend on
`~/.claude/jobs` files, goals, Stop-hook loops or polling turns. Durable
delivery (ADRs 0001 and 0002) stays the source of truth either way.

## Not verified

- What the Codex desktop app and IDE extension show for a thread with
  background terminals or pending work. They aren't open source. A search
  snippet mentioned "improved status indicators for running threads" in a
  Codex changelog entry, but we didn't read that entry.
- Whether Codex shows anything when a background terminal exits after its
  turn ended, or starts a turn for it.
- `status` in `claude agents --json`, and the Claude Code desktop sidebar,
  claude.ai/code and Remote Control lists, for an *interactive* session with a
  running background shell. Only a backgrounded session was probed.
- Whether a background `claude --bg` session counts as unattended for
  background-command time limits. The probe ran 4 minutes, under every limit.
- Whether a finished MCP task starts a turn by itself. The docs say "Ask
  Claude for the result".
- Whether an `asyncRewake` hook counts as an in-flight task. Hook timeouts
  still apply to it.
- Whether Codex supports MCP tasks.

## Reproduce

```sh
cd <a trusted project directory>
claude --bg --model haiku --allowed-tools "Bash(sleep *)" -n status-probe \
  "Use the Bash tool with run_in_background: true to run exactly: sleep 240 . \
Do not wait for it. End your turn with the word: started. When notified it \
finished, reply with the word: finished."
# Prints the short session ID. Then, every 15 s:
claude agents --json --all
python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(d['state'], d['inFlight'])" \
  ~/.claude/jobs/<id>/state.json
# Clean up:
claude rm <id>
```
