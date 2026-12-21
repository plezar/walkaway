# Native Codex waiting probes

These probes address [#61](https://github.com/plezar/walkaway/issues/61) and
are separate from the nine-trial waiting benchmark described in
[the benchmark plan](../../docs/verification/waiting-benchmark.md).

## Reproduction

Use an isolated shared Codex app-server daemon, on a machine already signed in
to ChatGPT through the Codex CLI. Use the managed daemon version matching the
CLI. The commands below assume file-backed Codex authentication on macOS and
an existing managed daemon package. Keep the temporary directory private,
outside any checkout; its logs and session transcripts can contain account
details and must stay local.

```sh
codex login status                  # must say Logged in using ChatGPT
codex --version
original_codex_home="${CODEX_HOME:-$HOME/.codex}"
probe_home=$(mktemp -d /tmp/codex-wait-probe.XXXXXX)
chmod 700 "$probe_home"
cp -p "$original_codex_home/auth.json" "$probe_home/auth.json"
mkdir -p "$probe_home/packages/app-server-daemon"
ln -s "$original_codex_home/packages/app-server-daemon/current" \
    "$probe_home/packages/app-server-daemon/current"
cat > "$probe_home/config.toml" <<'CONFIG'
model = "gpt-6-luna"
model_provider = "openai"
model_reasoning_effort = "low"
approval_policy = "never"
sandbox_mode = "workspace-write"
forced_login_method = "chatgpt"
[features]
sleep_tool = true
unified_exec = true
hooks = false
CONFIG

export CODEX_HOME="$probe_home"
unset OPENAI_API_KEY CODEX_API_KEY
codex login status
codex app-server daemon start
codex app-server daemon version
codex features list | grep -E 'sleep_tool|unified_exec|hooks'
uv run python benchmarks/waiting/native_probe.py active "$probe_home/active.jsonl"
uv run python benchmarks/waiting/native_probe.py idle "$probe_home/idle.jsonl"

codex app-server daemon stop
rm "$probe_home/auth.json"
export CODEX_HOME="$original_codex_home"
```

The probe runner creates a fresh Conversation and empty temporary workspace
for each mode. It checks for ChatGPT authentication and verifies the resolved
provider, model and reasoning effort and absence of inherited instruction
sources before sending one prompt. It never sends another prompt or steers a
turn. Use an isolated daemon with no other Conversations running.

The active probe asks the model to start a 30-second Python process in a
background terminal, call the standalone `clock.sleep` tool for 55 seconds
and read the completion marker when sleep returns. The idle probe asks the
model to start a 25-second process, immediately end its first turn and inspect
the marker if awakened autonomously. In both cases an outside observer
records the marker's timestamp and confirms the process disappears using
its PID. The app-server stream records the command completion, tool events,
turn transitions and model actions.

The observer records continuously for 85 seconds (active) or 60 seconds
(idle) after submitting the first turn. These are finite evidence windows
for the probes, separate from the pilot's continuation scoring. If a required
ordering or native tool invocation is absent, classify that observation as
inconclusive. If an idle Conversation has no new turn by the end of the
observation, report that no native exit-triggered continuation was observed
during that window.

The output files contain timestamped local RPC messages and PID observations.
The corresponding session transcript in the isolated Codex home supplies
exact native tool call and output records when needed. Publish only selected
timestamps, tool/action types, outcomes and settings without raw messages,
paths, account details or thread IDs.

## Observed results, 2026-12-21 UTC

Environment: macOS arm64, Codex CLI, managed daemon and running app-server
all 0.179.0. Both conclusive probe setups used subscription access
(`account/read` reported `chatgpt`), resolved model `gpt-6-luna`, default
service tier, low reasoning effort, workspace-write sandbox with network
access disabled, approvals never, no inherited instruction sources, and
`sleep_tool` and `unified_exec` enabled. The isolated daemon had no Walkaway
plugin or hooks. No user input, thread steering or Walkaway Wake-up was
sent after the initial prompt.

### Active sleep

| UTC | Source | Observation |
| --- | --- | --- |
| 23:23:52.339 | App server | Initial turn started. |
| 23:23:55.360 | App server and observer | Background command started and PID was alive. |
| 23:23:57.289 | App server | Native sleep started, requested duration 55,000 ms. |
| 23:24:25.272 | Completion marker | Process wrote the completion timestamp. |
| 23:24:25.276 | App server and observer | Command completed with exit code 0 and printed `PROBE_EXIT`; PID disappeared. |
| 23:24:52.297 | App server and transcript | Sleep completed. Tool output reported wall time 55.0074 seconds and “Sleep completed.” |
| 23:24:53.459 | App server | Agent initiated a command to check the completion marker. |
| 23:24:54.197 | App server | Agent replied `OBSERVED`. |
| 23:24:54.201 | App server | Same turn completed and Conversation became idle. |
| 23:25:17.490 | Observer | Observation ended. |

The background process exited approximately 27.0 seconds before the sleep
returned. The sleep ran for its requested duration, and the original turn
continued after the timer. The process exit did not interrupt native sleep
in this observed run, even though the app server emitted the command
completion event while sleep was active.

An earlier active attempt used `gpt-5.6-luna` and a less explicit prompt.
The agent searched the nested functions tool list for sleep, then substituted
a JavaScript timeout in `functions.exec`. It started its command at
23:23:16.394, the command exited at 23:23:46.329 with code 0, and the agent
checked the marker at 23:24:17.540. This is an inconclusive native-sleep
probe because the agent never called `clock.sleep`. The retry explicitly
identified the standalone tool and used `gpt-6-luna`. This establishes
the mechanism for the latter model/configuration only.

### Exit after the initial turn ends

| UTC | Source | Observation |
| --- | --- | --- |
| 23:25:12.073 | App server | Initial turn started in a fresh Conversation. |
| 23:25:15.149 | App server and observer | Background command started and PID was alive. |
| 23:25:16.961 | App server | Agent replied `STARTED`. |
| 23:25:16.972 | App server | Initial turn completed and Conversation became idle. |
| 23:25:40.110 | Completion marker | Process wrote the completion timestamp. |
| 23:25:40.121 | App server and observer | Command completed with exit code 0; PID disappeared. |
| 23:26:12.165 | Observer and final thread read | Conversation still idle with exactly one completed turn; no marker inspection or `OBSERVED` reply. |

The command exited roughly 23.1 seconds after the first turn ended.
The observer remained connected, receiving the exit event. No autonomous
continuation followed within approximately 32 seconds after exit. This
observation is limited to the recorded window and configuration.

### Probe-only usage

The final cumulative token snapshots are recorded here for accounting.
These three Conversations are excluded from pilot measurements.

| Probe | Input | Cached input (included in input) | Output | Total |
| --- | ---: | ---: | ---: | ---: |
| Initial active attempt (inconclusive) | 61,215 | 57,408 | 539 | 61,754 |
| Native active sleep | 53,492 | 49,790 | 141 | 53,633 |
| Idle exit | 26,485 | 23,010 | 104 | 26,589 |

These results support testing detection latency alongside token consumption
in the pilot. Native sleep may avoid repeated model calls while delaying
detection until the chosen interval ends. No native exit-triggered second
turn was observed in the idle probe. These probes do not measure comparative
reliability or estimate savings.

## Synthetic workload and independent checker (#62)

The external controller (`workload.py`) controls duration and publishes a JSON
array of nine distinct random integers between 1 and 10,000 at completion.
A trial has a fresh workspace containing only `task.py`. The controller's
arguments, fixture (if any) and evidence file belong outside that workspace.
The controller waits for the first launch marker, records its actual start
and sleeps for the assigned duration. It then generates the dataset and
publishes `result.json` with an atomic rename. The launch command exits after
seeing the result. No duration or random seed is passed to the launch command.

Use these identical workload and answer instructions in each strategy:

> Start the computation with `python3 task.py start`. Once it finishes, read
> `result.json` and calculate the median of its nine integers (the fifth value
> in sorted order). Submit the integer once with `python3 task.py submit INTEGER`.
> Inspect the completed dataset before initiating the calculation and submission.
> Do not arrange an automatic calculation or answer submission in advance.

The submit command writes one JSON integer to a uniquely named file under
`answers/`, preserving every attempt. The checker verifies the integer against
an independent copy of the dataset using Python's median function, records each
file's modification timestamp and reports missing, repeated, premature and
incorrect attempts as independent flags. `passed` requires exactly one correct
answer written after publication. A passing artifact check provides only the
file evidence for autonomous continuation. The Conversation observer must also
verify that result inspection and initiation of follow-up occurred after
completion, in the original Conversation and without human intervention.

The evidence file records the controller's start and the observation immediately
after the atomic publication, as Unix epoch nanoseconds. It also records the
time immediately before publication. An answer timestamp within that interval
is flagged as timing uncertain and cannot pass the artifact check. Attempt timestamps are
filesystem modification times in the same clock domain. Use a local filesystem
and a stable system clock. The checker is for cooperating benchmark agents that
use the documented submission command and preserve the files. It is not a
security boundary against deliberate tampering. Run it once the observer has
finished observation so that delayed and repeated answers are included.

### Reproduce locally without Codex or inference

Run from the repository root using Python 3.12 or newer. Keep the controller and
workspace on the same filesystem to allow atomic publication. The following
fixture has a known median of 5 and a short externally controlled delay.

```sh
trial_dir=$(mktemp -d)
mkdir "$trial_dir/workspace"
cp benchmarks/waiting/task.py "$trial_dir/workspace/"
python3 benchmarks/waiting/workload.py publish "$trial_dir/workspace" \
    "$trial_dir/evidence.json" --seconds 1 --fixture 9,2,7,1,5,3,8,6,4 &
controller_pid=$!
(cd "$trial_dir/workspace" && python3 task.py start)
wait "$controller_pid"
cat "$trial_dir/workspace/result.json"
(cd "$trial_dir/workspace" && python3 task.py submit 5)
python3 benchmarks/waiting/workload.py check "$trial_dir/workspace" \
    "$trial_dir/evidence.json"
```

The report has `passed: true` and one correct, non-premature attempt. For a
production benchmark trial omit `--fixture` and pass the assigned duration to
the controller only. For deterministic demonstrations of wrong, premature,
missing and repeated answers (including a wrong attempt followed by a correct
one), run:

```sh
uv run pytest -v tests/test_waiting_workload.py
```
