# Walkaway reference

## Setup

For [Codex Desktop](#codex-desktop-and-cli), use the source build below.
These CLI installation commands install v0.4.3.

Install the plugin from this GitHub repository in Codex CLI:

```sh
codex plugin marketplace add plezar/walkaway --ref v0.4.3
codex plugin add walkaway@walkaway
```

Or install the Claude Code plugin:

```sh
claude plugin marketplace add plezar/walkaway
claude plugin install walkaway@walkaway
```

Then ask: **“Use the Walkaway skill to set up Walkaway on this Mac.”**
The plugin bundles both Walkaway and Rendezvous policy skills. Its setup
script reads the [runtime declaration](../.codex-plugin/runtime.json) and installs
the pinned GitHub release into a persistent uv tool environment when needed.
This is GitHub distribution. Public marketplace listing and PyPI distribution
are outside the setup workflow.

Supported: macOS with a logged-in graphical session, Python 3.12+, uv, and
an authenticated Codex CLI supporting the shared local daemon or Claude Code
CLI supporting cross-session messaging. Codex Desktop also needs the Codex
CLI on PATH and a daemon with persistent queue support. Linux, native
Windows, and other agent hosts are outside the supported scope. See the
[compatibility results](verification/plugin-installation.md#codex-release-coverage)
for tested Codex combinations and
[Claude Code messaging verification](verification/claude-code-cross-session-messaging.md).
An untested version of either host can delegate when its capability checks pass.
Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and
the [Codex CLI](https://developers.openai.com/codex/cli/) or the Claude Code CLI if
missing. If Python is missing, run `uv python install 3.12`. Setup prints actionable prerequisite
errors. The Walkaway repository is public. Local jobs require no SSH or
scheduler setup.

Setup prints the PATH export for the current agent shell. For Codex it starts or reuses
the shared daemon. For both hosts it registers one launchd monitor per WALKAWAY_HOME against the
persistent interpreter. Setup stages an eligible replacement alongside the
older installation, starts the monitor on the new interpreter, and then
switches the public `walkaway` command. Keep the tool environments and
WALKAWAY_HOME available for existing jobs and recovery.

Rerun the installed plugin's `scripts/setup.sh` after updating the plugin or
to repair monitor registration. Pass `--repair` when a compatibility diagnosis
calls for the pinned CLI release. A new Agent host version or an available CLI
release alone does not trigger an upgrade. If setup reports `deferred`, wait
for the listed jobs, watches, and Wake-ups to clear. Follow the returned
guidance for new work. See the [Walkaway skill](../skills/walkaway/SKILL.md).

Use plain `walkaway status` for JSON job status, including each job's Agent host.
Setup prints the service label and log path (normally `~/.walkaway/monitor.log`). Inspect the service:

```sh
launchctl print "gui/$(id -u)/<monitor-label>"
```

The monitor runs on your Mac and pauses while it is powered off. Saved
watches and pending Wake-ups can recover after restart. See [Local commands](#local-commands)
for recovery when a local command is interrupted.

### Local data and stopping the monitor

Walkaway runs commands and executable policies with your macOS user permissions.
The monitor checks for newly saved local command outcomes and pending Wake-ups
every 5 seconds. It checks remote UGE jobs and executable Rendezvous policies
normally every 30 seconds. Slow remote or policy checks can delay the next pass.
The state directory, `~/.walkaway` by default, stores command arguments,
captured output, job status, conversation identifiers and Claude Code messaging
credentials. Keep it private, and avoid passing secrets in command arguments
or printing them in job output.

To stop the monitor, use the service label reported by setup:

```sh
label='io.walkaway.monitor.<actual-suffix>'
launchctl bootout "gui/$(id -u)/$label"
```

Replace the example label with your own. Stopping the monitor pauses Wake-ups
and policy checks. Local commands and external work may continue running.
To resume monitoring, rerun the plugin setup script. To prevent automatic
loading at the next login, move the corresponding
`~/Library/LaunchAgents/<monitor-label>.plist` out of that directory.
The current `walkaway cancel` command supports legacy SGE submissions only.

Before launching work, Walkaway verifies monitor and originating-conversation
access. If preflight fails, the agent should report the diagnostic and
continue ordinary execution and polling under applicable resource rules.
Reconcile an uncertain handoff before retrying to avoid duplicate work.

### Codex Desktop and CLI

For Desktop support before the first release containing #88, run these
commands from a checkout containing the change. Keep the installed tool and
monitor on the same build. If setup reports outstanding jobs, follow its
recovery instructions before switching versions.

```sh
uv tool install --reinstall .
walkaway setup
walkaway status
```

Start the CLI with plain `codex` for shared-daemon support. In Desktop, run
Walkaway directly from the original conversation and leave it open. Walkaway
uses the shared daemon for a conversation already loaded there. Otherwise it
checks the Desktop launch environment, the exact conversation ID, queue
access and readable turn history. A saved editor source can also belong to
VS Code. If origin or capability checks fail, the command, scheduler launcher
or watch is refused before acceptance. Use an open Desktop conversation with
compatible Codex versions or a CLI conversation on the shared daemon.

Desktop checks its queue when idle. A busy conversation finishes the current
turn first. Check `wake_up.state` in `walkaway status` separately from the job
outcome. A job can show `succeeded` while its Wake-up is still waiting.

- `uncertain` means the monitor started a send and lacks confirmation. It checks
  the original conversation’s history and queue after a lost reply or restart.
- `queued` means Codex accepted the message. This state persists while Desktop
  takes it off the queue and before it appears in history.
- `delivered` means the monitor found the matching user message in that
  conversation and saved its turn ID. Verify the agent’s follow-up separately.

If Desktop closes before pickup, the shared daemon can resume the same
conversation with its saved permissions subject to current policy. Walkaway
releases its subscription and requests a one-second idle unload delay for
that resume so you can reopen the conversation promptly after the turn.

Walkaway retries temporary errors on the next monitor pass. If the daemon
needs your help, Walkaway posts a macOS notification naming
the job and conversation. Reopen that conversation in Codex Desktop and let
it finish the current turn. The queued Wake-up and job evidence are saved.
Use `walkaway status` to check delivery and inspect the agent’s follow-up
separately. Leave the existing job in place. Only an explicit rejection lets the
monitor retry the same Wake-up. Resubmitting the job could repeat the work.

### Claude Code permissions and compatibility

Claude Code must provide a reachable cross-session messaging socket and its
token, as well as the originating session ID and transcript. Cross-session
messaging was introduced in Claude Code v2.1.224. Walkaway checks the actual
capabilities before launch, including on newer releases.

For example, if both the messaging socket and token are missing, the command
reports:

```text
Walkaway preflight refused the handoff before launch: This Claude Code session has no cross-session messaging (CLAUDE_CODE_MESSAGING_SOCKET and CLAUDE_CODE_MESSAGING_TOKEN unset). Wake-ups need Claude Code v2.1.224 or later with cross-session messaging enabled
Continue with ordinary execution and polling under your project's resource rules.
```

An unreachable socket produces a similar diagnostic naming the socket and
connection error. The agent reports the error, runs the work directly and
polls for its result, using the scheduler when required. You can continue
the task in the current Claude Code conversation.

During setup, the agent checks whether you use bypass-permissions mode.
In that mode, incoming Walkaway messages can be held for approval and expire.
You can opt in to `"crossSessionInbound": "accept"` in your user settings
(`~/.claude/settings.json`, or `$CLAUDE_CONFIG_DIR/settings.json`).
This lets any program running as your user start turns in such sessions.
The agent asks for explicit consent before enabling it. If you decline,
messages can still arrive and require your approval. When a project or
organization sets `hold`, setup warns you and leaves that configuration
alone. Other permission modes need no change.

### Claude Code Wake-ups

When your Rendezvous policy is satisfied, an open idle conversation receives
a Wake-up as an incoming message. A busy conversation receives it between
tool calls. On the first successful handoff in each session, the agent
reminds you that `/bg` backgrounds Claude Code so the conversation can act
on its Wake-up while you are away. Walkaway follows the backgrounded
conversation through the plugin's SessionStart hook when Claude Code records
the link to the original session. If Walkaway cannot identify that link,
it keeps the Wake-up pending and posts a notification.

If you close Claude Code without using `/bg`, Walkaway keeps the Wake-up
pending and posts a macOS notification with the job outcome and a resume
hint. Resume the originating conversation with `claude --resume SESSION_ID`, using
the session ID in the notification. The hook records the new process and delivers the pending Wake-up.
It runs silently when there is nothing pending.

If Claude holds a message for approval, Walkaway preserves the job evidence
and watches for the Wake-up to appear in a session transcript belonging to
the originating conversation. It
posts a notification asking you to approve the message. If the held message
expires or its process exits, the Wake-up can be sent again when you resume
the conversation in a new process. Walkaway records delivery once the
Wake-up marker appears in the transcript.

The plugin format and Git marketplace commands are documented in
[OpenAI's plugin packaging guide](https://developers.openai.com/plugins/build/plugins)
and [Codex's developer commands](https://learn.chatgpt.com/docs/developer-commands).
See [installed-package verification](verification/plugin-installation.md).
For Claude Code, see the [plugin manifest](../.claude-plugin/plugin.json) and
[messaging verification](verification/claude-code-cross-session-messaging.md).

For development only, use `uv sync --no-editable` from this checkout and
`.venv/bin/walkaway setup`.

## Local commands

From the originating agent conversation, run a command with its arguments.
Walkaway detects the Agent host automatically. If Claude Code is running
inside a Codex terminal and both hosts are detected, pass `--host claude` or
`--host codex` before `--` to select the originating host.

```sh
walkaway run --label "Run test suite" -- python -m pytest -q
```

Pass an optional `--label TEXT` before `--` to describe the job’s purpose.
Labels work with commands, executable policies, watches, and scheduler launches.
They must be non-blank after trimming, at most 80 characters, and contain no
newlines or control characters. Invalid labels are rejected before launch.
Walkaway includes the Label in `walkaway status` and quotes it in the Wake-up.

Walkaway returns a job record with a stable `id`. Once it has accepted the job,
the response also has a `next_step`, which tells the agent that Walkaway owns
the wait: report the job ID, finish independent work and end the turn. A refused
or uncertain handoff has none, and `walkaway status` never shows it.

The command inherits the
working directory and environment, runs without terminal input, and continues
after the submitting terminal closes. Use `walkaway status` to find the
job's `state`, `exit_code`, and absolute `stdout` path, which contains both
standard output and standard error. A negative exit code identifies the
signal that terminated the command. By default, confirmed success and failure
both trigger a Wake-up in the original conversation. Put `--wake-on success-only`
or `--wake-on failure-only` before `--` to wake only on that outcome.
`walkaway status` shows the confirmed result even when the policy suppresses the
Wake-up.

After a restart, the monitor uses the saved result to deliver any pending
Wake-up. If Walkaway loses contact with the local worker before it saves a
result, status shows `unresolved`. Walkaway skips the Wake-up and leaves the
original execution attempt as-is.
Local jobs submitted before worker tracking was added can show `unresolved`
until their worker saves a result.

## Executable Rendezvous policies

The [Rendezvous policy-writing skill](../skills/rendezvous-policy/SKILL.md)
includes scheduler and existing-work examples with local checks.

```sh
walkaway run --policy ./check-result -- ./launch-work
```

The monitor can run the policy executable while the command is active.
It runs without arguments in the directory where you invoked `run`. The policy
inherits the monitor's environment and receives two additional variables.

- `WALKAWAY_LAUNCH_STDOUT` is the absolute path to the launcher's standard
  output. The policy can read any job reference directly from that file.
  Launcher standard error is recorded separately at the job's `stderr` path.
- `WALKAWAY_LAUNCH_EXIT_CODE` is the launcher's exit status. It is negative
  for a signal, empty if the command could not start, and unset until the
  launch result is recorded. A policy that needs the final launch result can
  exit 1 while this variable is unset.

Exit 0 to trigger one Wake-up in the originating conversation, or exit 1 to
keep watching. Other exits, invocation failures, and checks that exceed 30
seconds are reported in `walkaway status` as `policy_error` and retried on a
later monitor pass. Write diagnostic details to the policy's standard error.
The job's `state` still describes the launch attempt. A restart resumes the
watch from the saved launch result. Choose either `--policy` or `--wake-on`.

### Watch existing work

Use `run --policy` in the originating conversation if an operation is already
running or you are waiting for an artifact. Save this example as `check-report`
and make it executable with `chmod +x check-report`.

```sh
#!/bin/sh
test -s results/report.csv
```

```sh
walkaway run --policy ./check-report
```

Walkaway saves the watch and runs the policy from the directory where you
invoked `run`. Use the policy to identify the operation or artifact, for
example by reading a saved job ID or checking a path. Both launch variables
are unset. Status shows `watching` until the condition becomes true, then
`condition-met` along with the Wake-up delivery state. The external operation
can continue after the Wake-up.

### Watch CI checks

For example, ask your agent to monitor a GitHub pull request with these
conditions:

> Watch the required GitHub Actions checks for my pull request. Pin the watch to
> the current head commit. Wake up if all required checks pass, a check fails or
> is cancelled, the head changes, or 30 minutes pass. If a check fails, inspect
> the logs and fix the problem. If all pass, review the diff for regressions.

The agent can register a policy-only watch that checks the remote state and
the deadline. The policy returns success when any of the specified conditions
warrants a Wake-up, and the agent determines its next action from the outcome.

## Launch an SGE job

Use your site's scheduler command as the launcher and an executable policy
to check the workload. For example, from the originating conversation on a
Mac with noninteractive access to Notre Dame CRC, run this from the checkout.

```sh
walkaway run --policy ./examples/check-crc-demo -- \
  ssh -T -oBatchMode=yes bastion \
  'qsub -terse -cwd -S /bin/bash -pe smp 1 -l h_rt=300 ./demo.sh'
```

Place `examples/demo.sh` at `./demo.sh` in your remote SSH working directory
before running the example. The policy reads the numeric job ID
from launcher stdout and checks for `walkaway-demo-<job-id>.txt` in the same
remote working directory. For your own jobs, adapt the policy to check
scheduler accounting or validate an artifact, and put scheduler flags and the
remote script path in the launch command. Use the scheduler directly for
cancellation of new jobs.

`walkaway status` shows the launch attempt and the saved stdout and stderr
paths. A successful `qsub` means SGE accepted the job. The policy determines
when the workload warrants a Wake-up. If acceptance is unclear, check the
scheduler before trying another launch. To follow up on a job you found,
use `walkaway run --policy ./check-existing-job` with a policy that already
knows its job reference.

### Upgrade existing SGE tracking

1. Run the installed plugin's setup script with the same `WALKAWAY_HOME`
   and `CODEX_HOME`. Follow its deferral guidance while jobs or Wake-ups
   remain outstanding. If setup reports an unregistered monitor and the
   state is idle, stop that monitor in its terminal and rerun setup.
   Use `walkaway status` before and after setup to check IDs and delivery states.
2. Keep the previous state directory, original Codex threads, CRC SSH route,
   and remote stdout logs available. The new monitor continues reading the
   saved SGE records and looking for matching scheduler and completion
   evidence, including for arrays and uncertain submissions. Existing
   outcome selection and `walkaway cancel WALKAWAY_ID` still apply to those
   records. Leave active legacy jobs with the monitor to avoid duplicate
   launches or Wake-ups.
3. Keep the existing delivery backend available while legacy jobs can still
   create Wake-ups and until all pending Wake-ups are delivered. Older jobs
   that use the dedicated server still connect to
   `server.sock` in the state directory. Jobs recorded with the daemon
   backend continue to use the shared daemon.
4. Use `walkaway run --policy EXECUTABLE -- COMMAND [ARG ...]` for new
   submissions. Move the resource flags into your scheduler command and
   encode the desired Wake-up condition in the executable policy.

Keep the state directory private because it contains scripts and thread IDs.
Use `walkaway monitor --once` to check immediately while the monitor is stopped.

Pending Wake-ups survive monitor and Codex restarts. For direct daemon
delivery, Walkaway reopens the original thread if needed. An idle thread receives the Wake-up as a new turn
(`turn/start`). A busy thread receives it inside the running turn
(`turn/steer`), so the agent sees it at its next step instead of after the
turn ends. Codex refuses to steer a review or compaction turn; that Wake-up
stays pending and is retried. A rejected turn start or steer is retried with
the same Wake-up ID. If the reply is lost, Walkaway looks for the Wake-up in
the original thread's history, where a started and a steered Wake-up both
appear as a user message. Until it finds a match, status shows `uncertain`
and the monitor leaves the send on hold.

Codex checks thread status and accepts the turn start in separate requests.
If another turn starts in the original thread between those requests, Codex
can add the Wake-up to that active turn. Walkaway then records it as delivered
in the original thread, where it appears as part of the turn already underway.
If the running turn ends before a steer arrives, Codex rejects the steer and
the next pass starts a new turn. A turn waiting on an approval takes the
steered Wake-up once it resumes. Codex holds steered input until the turn's
next step. Walkaway has not yet verified against a live daemon what happens
if the turn is interrupted before that step.
[Codex App Server protocol](https://github.com/openai/codex/blob/main/codex-rs/app-server-protocol/schema/json/v2/TurnStartParams.json)

Run checks with `uv run --no-editable pytest` and `uv run --no-editable ty check`.
After editing source, rebuild with `uv sync --no-editable --reinstall-package walkaway`.

If the checkout is in a folder synced by iCloud Drive, such as `~/Documents`,
iCloud marks every file under `.venv` as hidden. Python 3.13 skips hidden
`.pth` files, so an editable install can't import `walkaway`. Keep the
environment out of iCloud by pointing `.venv` at a `.nosync` folder before
the first sync:

```sh
mkdir .venv.nosync && ln -s .venv.nosync .venv && uv sync
```

## Job dashboard

Run `walkaway top` for a read-only dashboard of Delegated jobs. It lists
outstanding jobs first, followed by jobs finished in the last 24 hours.
Each row shows the short Walkaway ID, job Label or command, state and time,
Wake-up state, and originating Conversation. The selected row's detail panel
includes the full ID, Rendezvous policy, output path and recorded errors.

In an interactive terminal, the dashboard refreshes in place. Use ↑/↓ or
`j`/`k` to select a job, `a` to toggle between the last 24 hours and all jobs,
and `q` or Ctrl-C to quit and leave the final frame in scrollback.

When stdout is piped or captured by an agent, the command prints one snapshot
and exits. It uses a compact layout in narrow terminals and respects
`NO_COLOR`. Use `walkaway status` for JSON, including the recorded
`finished_at_ns` timestamp (wall-clock nanoseconds) after an outcome is
confirmed. Older records may omit this timestamp.
