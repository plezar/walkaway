# Walkaway

Walkaway lets your coding agent launch work that takes a while, stop waiting,
and automatically continue in the original Codex CLI conversation when a
condition is met. You describe the task; your agent handles the commands.

## Use Walkaway through your agent

Start by asking your agent:

> Set up Walkaway on this Mac and verify that it can resume this Codex
> conversation.

The agent can perform the setup below and explain any session restart or
human intervention it needs. The current setup uses Codex CLI on macOS.

Then ask for the outcome you want, including what should happen after the wait:

> Run the full test suite. Use Walkaway if it will take a while. When it
> finishes, investigate any failures and fix them.

> Submit this experiment to CRC. When it finishes or fails, inspect the
> results and prepare the plots if the results are valid.

> Watch for the report file. Once it is ready, summarize it.

Your agent launches the work or attaches a watch to existing work, confirms
that Walkaway accepted the handoff, finishes any independent work, and ends
its turn. When the condition is met, Walkaway sends a **Wake-up** to the
original conversation. The agent inspects the evidence and continues your
task. A Wake-up does not itself prove the work succeeded.

You can close the submitting terminal. Keep the Mac awake and connected for
timely monitoring and continuation. Pending Wake-ups survive monitor and
Codex restarts. Walkaway's core notification is the resumed conversation;
it does not provide email or text notifications.

Ask your agent for progress whenever you want. If you want to stop, specify
whether you mean the watch, the underlying workload, or both. For new
scheduler jobs, workload cancellation uses the scheduler. A resumed agent
continues under its host's permissions and your instructions; a Wake-up
does not grant additional authorization.

A useful standing instruction for your agent is:

> Use Walkaway for commands expected to take more than two minutes. When
> command completion alone does not capture when to resume, use the
> Rendezvous policy skill to write and test the condition. After a successful
> handoff, finish independent work and end your turn. When resumed, verify
> the result and continue toward my original goal.

### Decide when the agent should resume

A **Rendezvous policy** defines the condition that warrants a Wake-up.
Without a custom policy, Walkaway wakes when the launched command finishes
with confirmed success or failure. Your agent can instead select success-only
or failure-only with `--wake-on`.

There is no separate built-in workload-completion policy for new scheduler
submissions. If the launched command is `qsub`, its successful exit means the
scheduler accepted the job. To wait for the actual workload, your agent
supplies a custom policy that checks scheduler evidence or output artifacts.
Existing legacy SGE records retain their built-in tracking.

The [Rendezvous policy skill](.agents/skills/rendezvous-policy/SKILL.md)
teaches your agent to write and test these checks. You describe the condition
in ordinary language; you do not need to write the policy yourself. For example:

> Use the Rendezvous policy skill to watch this existing job. Resume when
> it finishes, fails, or makes no progress for 20 minutes.

The agent should include relevant failure conditions so a failed workload
does not leave it waiting indefinitely for an output. A failure of the check
itself is recorded as `policy_error` and retried; it does not trigger a Wake-up.
Each watch produces one Wake-up. If more monitoring is needed afterward, the
agent creates a fresh watch with an appropriate condition.

## Setup

Install the plugin from this GitHub repository in Codex CLI:

```sh
codex plugin marketplace add plezar/walkaway --ref v0.2.0
codex plugin add walkaway@walkaway
```

Then ask: **“Use the Walkaway skill to set up Walkaway on this Mac.”**
The plugin bundles both Walkaway and Rendezvous policy skills. Its setup
script reads the [runtime declaration](.codex-plugin/runtime.json) and installs
the pinned GitHub release into a persistent uv tool environment when needed.
This is GitHub distribution. Public marketplace listing and PyPI distribution
are outside the setup workflow.

Supported: macOS with a logged-in graphical session, Python 3.12+, uv, and
an authenticated Codex CLI supporting the shared local daemon. Linux, native
Windows, and other agent hosts are outside the supported scope. See the
[compatibility results](docs/verification/plugin-installation.md#codex-release-coverage)
for tested combinations. An untested Codex version can delegate when its
capability checks pass.
Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and
[Codex CLI](https://developers.openai.com/codex/cli/) if missing. If Python is
missing, run `uv python install 3.12`. Setup prints actionable prerequisite
errors. Configure authenticated HTTPS Git access to the private GitHub
repository before setup. Local jobs require no SSH or scheduler setup.

Setup prints the PATH export for the current agent shell. It starts or reuses
Codex's daemon and registers one launchd monitor per WALKAWAY_HOME against the
persistent interpreter. Setup stages an eligible replacement alongside the
older installation, starts the monitor on the new interpreter, and then
switches the public `walkaway` command. Keep the tool environments and
WALKAWAY_HOME available for existing jobs and recovery.

Rerun the installed plugin's `scripts/setup.sh` after updating the plugin or
to repair monitor registration. Pass `--repair` when a compatibility diagnosis
calls for the pinned CLI release. A new Codex version or an available CLI
release alone does not trigger an upgrade. If setup reports `deferred`, wait
for the listed jobs, watches, and Wake-ups to clear. Follow the returned
guidance for new work. See the [Walkaway skill](.agents/skills/walkaway/SKILL.md).

Use plain `walkaway status` for JSON job status. Setup prints the service
label and log path (normally `~/.walkaway/monitor.log`). Inspect the service:

```sh
launchctl print "gui/$(id -u)/<monitor-label>"
```

Before launching work, Walkaway verifies monitor and originating-thread
access. If preflight fails, the agent should report the diagnostic and
continue ordinary execution and polling under applicable resource rules.
Reconcile an uncertain handoff before retrying to avoid duplicate work.
Start Codex with plain `codex` for shared-daemon support.

The plugin format and Git marketplace commands are documented in
[OpenAI's plugin packaging guide](https://developers.openai.com/plugins/build/plugins)
and [Codex's developer commands](https://learn.chatgpt.com/docs/developer-commands).
See [installed-package verification](docs/verification/plugin-installation.md).

For development only, use `uv sync --no-editable` from this checkout and
`.venv/bin/walkaway setup`.

## Local commands

From the originating Codex thread, run a command with its arguments:

```sh
walkaway run -- python -m pytest -q
```

Walkaway returns a job record with a stable `id`. The command inherits the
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

The [Rendezvous policy-writing skill](.agents/skills/rendezvous-policy/SKILL.md)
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

Use `run --policy` in the originating Codex thread if an operation is already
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

## Launch an SGE job

Use your site's scheduler command as the launcher and an executable policy
to check the workload. For example, from the originating Codex thread on a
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

Pending Wake-ups survive monitor and Codex restarts. Walkaway reopens the
original thread if needed and waits for it to go idle. A rejected turn start
is retried with the same Wake-up ID. If the reply is lost, Walkaway looks for
the Wake-up in the original thread's history. Until it finds a match, status
shows `uncertain` and the monitor leaves the send on hold.

Codex checks thread status and accepts the turn start in separate requests.
If another turn starts in the original thread between those requests, Codex
can add the Wake-up to that active turn. Walkaway then records it as delivered
in the original thread, where it appears as part of the turn already underway.
[Codex App Server protocol](https://github.com/openai/codex/blob/main/codex-rs/app-server-protocol/schema/json/v2/TurnStartParams.json)

Run checks with `uv run --no-editable pytest` and `uv run --no-editable ty check`.
After editing source, rebuild with `uv sync --no-editable --reinstall-package walkaway`.
