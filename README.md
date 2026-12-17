# Walkaway

Delegate a local command or a Notre Dame CRC SGE job from Codex CLI.
Walkaway starts a new turn in the submitting thread on confirmed completion.

## Run locally

On macOS, use Python 3.13, uv, a Codex CLI with a shared local app-server
daemon. For SGE jobs, use an authenticated `ssh bastion` route, read the
[CRC UGE guide](https://docs.crc.nd.edu/new_user/quick_start.html#job-submission-and-monitoring)
and verify noninteractive access before submitting.

Run this once from the checkout in a logged-in Mac session:

```sh
uv sync --no-editable
.venv/bin/walkaway setup
```

Setup starts or reuses Codex's local daemon and registers the Walkaway
monitor with macOS launchd. You can rerun setup after moving the checkout or
changing the monitor's environment. Keep the checkout and virtual environment
at their configured paths between runs.
Start Codex with plain `codex` and ask
`$walkaway submit examples/demo.sh with -pe smp 1`.
The agent reports the scheduler ID and ends the turn. Use
`.venv/bin/walkaway status` for JSON job status. Setup prints the service
label and diagnostic log path, which defaults to `~/.walkaway/monitor.log`. To inspect the service, substitute the printed label:

```sh
launchctl print "gui/$(id -u)/<monitor-label>"
```

Before starting a Delegated job, Walkaway checks that the monitor is running and
the shared daemon hosts the originating thread. If your session uses a
private server, exit and run the `codex resume <session-id>` command printed
by Walkaway. A Wake-up can start in the same conversation after you close
its terminal.

Existing jobs submitted through the dedicated Walkaway server still
deliver via `server.sock` in the Walkaway state directory. Keep that server available if any
of those jobs still have Wake-ups pending. Stop any manually started
monitor with Ctrl-C in its terminal before running setup. Use the same
`WALKAWAY_HOME` so the background monitor continues watching existing jobs.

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

## SGE jobs

Inside the originating Codex thread, the command is
`walkaway submit SCRIPT -- -pe smp 1 -l h_rt=300`. Supported flags are
`-pe`, `-l`, `-q`, `-P`, `-A` and `-t`. Supply a local Bash script without embedded
SGE directives. It runs via Bash in the remote SSH working directory.
Use absolute CRC paths for dependencies. Wait for required outputs and
return zero only when they are ready. The wrapper prints a final line with
the submission ID, scheduler ID and exit code to the recorded stdout file.
The demo leaves a small result file and scheduler logs there.

For an array, pass a task range such as `walkaway submit SCRIPT -- -t 2-10:2`.
Use `SGE_TASK_ID` in the script to select task inputs and keep outputs distinct.
Status reports each task by ID in `tasks`. Each task writes a separate stdout
log and its completion marker includes the task ID. The Rendezvous policy is
evaluated after every expected task has a confirmed outcome. A failure takes
precedence over cancellation, and cancellation takes precedence over success.

By default, confirmed success and failure both trigger a Wake-up. To select
one outcome, set the Rendezvous policy before the script path, for example
`walkaway submit --wake-on failure-only SCRIPT -- -pe smp 1`.
Use `--wake-on success-only` for success. Status records the policy and the
confirmed result even when the outcome is excluded from Wake-ups.

Use `walkaway cancel WALKAWAY_ID` to request deletion of a tracked single job
or a whole tracked array.
Use the job's `id` from `walkaway status`. Status records the request and
scheduler reply separately from the job outcome. A running job can remain
`awaiting evidence` after CRC registers it for deletion and it leaves the
queue. Array tasks retain confirmed outcomes and need matching task evidence
before the array can resolve. To receive a Wake-up for confirmed cancellation, add
`--wake-on-cancel` before the script when submitting.

The monitor takes a nonblocking exclusive lock and checks every 30 seconds.
It runs one user-filtered queue query per cycle and reads the last 4 KiB
of stdout for absent jobs and array tasks. Each SSH invocation times out after 25 seconds.
When SSH fails, status reports `crc_reachable: false` and keeps the last
confirmed observation. Retries back off from one minute to five minutes.
After a job leaves the queue, Walkaway allows two minutes for its completion
marker to appear. Missing, mismatched, or conflicting evidence then produces
an `unresolved` status with a reason. The monitor rechecks unresolved evidence
every five minutes. A confirmed outcome selected by the Rendezvous policy
creates one durable Wake-up. Delivery waits for an idle thread.
Use `walkaway monitor --once` to check immediately while the monitor is stopped.

Keep the state directory private. It stores scripts and thread IDs. Set
`WALKAWAY_HOME` consistently during setup and use to change it. Restart the monitor with the same directory to resume.
After a lost scheduler reply, status shows uncertain acceptance. The monitor
and a repeated submit from the same thread with the same script contents
and scheduler options look for the recorded job name in the user's SGE
queue or a matching completion marker in the recorded stdout log. A retry
returns the original job once identified and keeps its original Rendezvous
policy. To intentionally submit another identical job after recovery, use
`walkaway submit --new SCRIPT ...`. If neither source identifies the job,
acceptance stays uncertain and resubmission is blocked.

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

## Live acceptance run for #11

On December 16, 2026 (UTC), a dedicated Codex CLI thread submitted
`examples/demo.sh -- -pe smp 1` via the Walkaway skill. The submitting turn
ended at 04:32:08 with scheduler ID `1991538`. At 04:32:43 the external
monitor's status showed `running` with scheduler state `r`. After queue
disappearance it recorded the stdout line below.

```text
WALKAWAY 4826c0777b3d4ebc892e6d36fb9c21d2 1991538 0
```

The original thread history contained exactly one corresponding input,
`Walkaway Wake-up 62d01f69ab5d41b1a7c1c24739c895d7. CRC job 1991538 succeeded.`
The second turn checked status and completed at 04:33:19. Its turn ID
matched the App Server acknowledgement stored by Walkaway.
