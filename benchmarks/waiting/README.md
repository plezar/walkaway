# Codex waiting benchmark

**[When to delegate a wait](findings.md)** gives the results and practical
advice: the [27 trials with the current handoff](findings.md#the-primary-comparison)
at 2, 15 and 60 minutes, the trade-offs, and how the earlier cohorts relate to
them. Check its figures offline from the published records:

```sh
uv run --locked python -m benchmarks.waiting.findings
```

The rest of this page is the harness guide, in the order in which it was built.

## Astra Persistent pair

The offline check runs one native and one Walkaway Conversation through
the stage runner with scripted Codex daemons. It exercises setup, publication,
Wake-up, submission and sanitized export without using a subscription.

```sh
uv run --locked pytest -q tests/test_waiting_astra.py
```

For an authorized subscription run on macOS, use a clean checkout, an
authenticated Codex CLI with its shared daemon installed, and the repository
virtual environment. Keep the private directory outside the checkout.
The run command launches two Conversations. The export reads only
saved files and can also describe a stopped pair.

```sh
pair=$(mktemp -d /tmp/astra-pair.XXXXXX)
uv run --locked python -m benchmarks.waiting.astra "$pair" --seed 101 --seconds 120
uv run --locked python -m benchmarks.waiting.astra "$pair" --export pair.json
```

The seed determines the order. Each trial gets the literal task and shared
objective from #78 and #82. Only the delegated prompt adds the Walkaway
instruction. The controller keeps the duration out of both workspaces.
The observer checks subscription login and model support before opening
a Conversation. It checks each turn’s model and effort as the daemon saves
them and verifies the full sequence again after shutdown.
A missing context, changed setting or model reroute stops the pair before
the next launch. Keep the directory for review. It contains private account
and Conversation evidence.

In the export, `status` scores the follow-up and `verified` reports whether
the configuration held. `response_seconds` runs from publication to the
verified write, with no deadline. `delegated_jobs` reports delivery and
`delegation` describes activity after acceptance. Usage counts distinct
increments of cumulative counters across turns. When a turn lacks an
increment or the evidence has a gap, `usage_missing` marks partial totals
and `model_requests` is unknown.

### The 30-trial schedule

`astra_schedule` runs three such pairs at each of 2, 5, 15, 30 and 60 minutes,
shortest first ([#102](https://github.com/plezar/walkaway/issues/102)). Rehearse
its recovery and its quota pauses offline with simulated trials:

```sh
uv run --locked pytest -q tests/test_waiting_schedule.py tests/test_waiting_quota.py
```

The plan freezes the checkout's commit, and any later commit counts as drift.
Launch from a separate worktree that stays at one commit for the whole run, so
that work can continue elsewhere. Run every command below from its root. `uv`
gives it an environment of its own.

```sh
git worktree add --detach "$HOME/astra-source" HEAD
cd "$HOME/astra-source"
```

Create a private directory outside the checkout, then ask for its status.
Keep both paths. They are all a fresh coordinator needs. macOS cleans `/tmp`,
so use the home folder for a run that spans days.

```sh
schedule=$(mktemp -d "$HOME/astra-run.XXXXXX")
uv run --locked python -m benchmarks.waiting.astra_schedule status "$schedule" --model gpt-6.3-astra
```

A schedule covers one model at its effort, and `--model` names it until the
first runner has started. The status gives the state, the counts of finished attempts, the open attempt,
the next slot, the Delegated jobs of this run with their exit codes, why the
last runner stopped, and the `next_action`. It changes nothing. When it says to hand off the runner, run
the printed `runner_command` from the repository root, in the coordinator's own
Conversation. The first handoff freezes the model, effort and a random order in
`plan.json`. Add `--seed` to choose the order.

One runner can be active in a directory. If the reply to a handoff was lost,
check the status, which finds the job by its command. A second runner exits
without launching anything. The runner prints the same summary when it ends,
so the coordinator finds it in the saved output on Wake-up. It exits with 0
only after all 30 slots, or after the last slot of the stage set by `--through`.

Add `--through 300` to a handoff to end the runner after the 5-minute attempts,
so that they can be checked before longer waits. The status repeats the limit
in its command until that stage is finished, and leaves it out afterwards.

| State | What the next runner does |
| --- | --- |
| `ready` | Continues at the next slot |
| `observing` | Waits for an attempt that outlived its runner, then closes it |
| `interrupted` | Closes the attempt with the evidence it has. If no prompt was sent, keeps the leftovers in `unstarted-NN/` and launches the slot |
| `usage limit` | Closes the attempt and waits for the reset. An active runner does this by itself |
| `held` | Refuses to launch until someone has reviewed the evidence |

A run is held after environment drift, changed or unverifiable model settings,
an uncertain handoff inside a trial, or a failed launch or observer. Inspect the
named directory, then record what you found and hand off the runner again:

```sh
uv run --locked python -m benchmarks.waiting.astra_schedule reconcile "$schedule" "Restored the pinned release"
```

A closed attempt keeps its slot, and no slot is ever prompted twice. `deviations` lists
every attempt or stop that was settled this way. If a Mac restarted or an
observer was killed, also check for a leftover `task.py start` process.

`progress.json` holds the summary as of the latest launch, pause or stop, and
`runners.json` the Delegated job of every runner. The export has one record per
attempt, the environment stops and the deviations without their notes:

```sh
uv run --locked python -m benchmarks.waiting.astra_schedule export "$schedule" schedule.json
```

#### Quota pauses

The runner checks the five-hour and the weekly limit before every launch
([#104](https://github.com/plezar/walkaway/issues/104)). It asks the host's
Codex daemon and starts it if necessary. That takes no model turn, and no trial
uses this daemon.
If the next attempt does not fit, it saves the reason, the time and the next slot, and
sleeps until the reported reset. Then it checks both limits again. The status
is `paused` meanwhile, and no coordinator is needed. An attempt that the usage
limit ends is closed, and the next slot waits at least for the five-hour reset.

The printed `runner_command` hands off with the Rendezvous policy
`check-runner-ended`. It defers the Wake-up through every pause until the
runner has ended, whether it finished, was held or was killed. If the Mac
restarts, no Wake-up may come. Check the status and hand off the runner again.

The rule for what fits, in percentage points of each window:

- **Reserve.** The first reading in a window fixes a ceiling halfway between
  the use so far and 100%. At 20% used, the benchmark may go up to 60%. The
  ceiling is saved in `quota.json` and cannot rise before the reset, also not
  after a restart. If an attempt was running at the reset, the ceiling is 50%,
  so that its own use does not count as other work.
- **Quota.** An attempt is estimated from the longest full attempts so far, of
  the same strategy if there are any. The highest increase between their two
  readings, plus one point for rounding, is scaled by the duration. Before
  the first measurement, two minutes count as 5 points. Estimates stop at 45,
  or an expensive pair would never start. Such a pair can cross the ceiling.
- **Time.** A pair starts only if both durations fit before the reset,
  each with the median overhead so far (300 seconds at first). The sum is
  limited to four hours.

Before a pair, both attempts have to fit. Between its attempts only the quota
of the second is checked, because a split pair gains nothing from waiting.

A reading is unusable if it fails, lacks a window, shows a reset that has
passed, or does not confirm that the account may be used. The runner then
retries after 30 seconds, 1, 2, 5 and 10 minutes, and every 30 minutes from
then on.

The reserve is a planning target. Readings are whole percentages, can lag, and
include everything else the account does. Other use therefore counts toward
the ceiling and raises the estimates, which pauses the run sooner. Use during
an attempt, or an attempt above its estimate, can still cross the ceiling.
Attempt measurements come from each trial's own Conversation, so the
coordinator's use never enters them.

### The README table and the report

`astra_report` turns the schedule export into the five-row table for the project README
and a report with every attempt
([#103](https://github.com/plezar/walkaway/issues/103)). It reads only the
sanitized records. Both pages keep their calculated passage between
`<!-- astra-comparison -->` and `<!-- /astra-comparison -->`, and the text
around it is yours. The [live report](results/astra-persistent.md) holds all
30 attempts. The
[controlled example](examples/astra-controlled/report.md) has made-up numbers
with failures, partial usage, a usage limit and an attempt that was never made.
Check it from a clone:

```sh
example=benchmarks/waiting/examples/astra-controlled
uv run --locked python -m benchmarks.waiting.astra_report --records $example/measurements.json --report $example/report.md --readme $example/readme.md
```

Without options the command checks `results/astra-persistent/measurements.json`,
`results/astra-persistent.md` and the project README, which
[#107](https://github.com/plezar/walkaway/issues/107) will fill. Until then, name
the live table with `--readme benchmarks/waiting/results/astra-persistent/table.md`. Add `--write` to replace both passages. It creates a missing report, but
the README needs the two markers first.

| Exit code | Meaning |
| ---: | --- |
| 0 | Both pages follow from the records |
| 1 | A page differs, and the difference is printed. Or the records contradict themselves or hold text that a sanitized export never has, and nothing is written |
| 2 | A file or a marker is missing, or the records cannot be read |

The check cannot find a scoring mistake, because it starts from the exported
outcomes. It also does not read the text outside the markers.

### Sol and Luna at Low effort

[#108](https://github.com/plezar/walkaway/issues/108) repeats the Astra study
with `gpt-6.2-sol` and `gpt-6-luna`, both at effort low. Task, prompts, hidden
durations, isolation, randomization and scoring are those of the Astra run. Each
model is its own 30-trial schedule in its own directory, made and resumed as
above:

```sh
sol=$(mktemp -d "$HOME/sol-run.XXXXXX")
luna=$(mktemp -d "$HOME/luna-run.XXXXXX")
uv run --locked python -m benchmarks.waiting.astra_schedule status "$sol" --model gpt-6.2-sol
uv run --locked python -m benchmarks.waiting.astra_schedule status "$luna" --model gpt-6-luna
```

Both launch from one worktree at one commit. Before each handoff, check the
status of both: a trial can outlive a killed runner, and the other schedule does
not see it, nor that the first one is held. Only one runner of either schedule
can be active, and they share the ceilings of each quota window, so switching
models does not spend the reserve twice. Both are kept in
`waiting-benchmark/` under the Codex home. Run the 2 and 5 minute attempts of
each with `--through 300` and check them before longer waits. Every turn is
checked against the frozen model and effort, and a reroute stops the run.

Trials look for `codex` on a fixed search path. If that copy cannot run, for
example while macOS holds a quarantined download, put another copy of the same
release in a directory of its own and hand off each runner with it first:

```sh
PATH="$dir:$PATH" WAITING_BENCHMARK_CODEX_DIR="$dir" walkaway run ...  # the printed runner_command
```

`PATH` covers the quota reading, which uses the runner's own `codex`. Record the
substitution with the results.

An offline pair with scripted daemons covers each model:

```sh
uv run --locked pytest -q tests/test_waiting_astra.py -k low_effort
```

Export each schedule to `results/<model>-low/measurements.json`, then write its
report and table, and the page that sets all three cohorts side by side:

```sh
cohort=benchmarks/waiting/results/gpt-6.2-sol-low  # or gpt-6-luna-low
uv run --locked python -m benchmarks.waiting.astra_schedule export "$sol" $cohort/measurements.json
uv run --locked python -m benchmarks.waiting.astra_report --write \
  --records $cohort/measurements.json --report $cohort.md --readme $cohort/table.md
uv run --locked python -m benchmarks.waiting.model_comparison --write
```

Without `--write` the last two commands change nothing and fail if a page
differs from the records. The comparison covers
`results/low-effort-replication.md`.

The finished cohorts are in
[`results/low-effort-replication.md`](results/low-effort-replication.md).

#### How an agent waited

Each native record has a `waiting` entry, read from the Conversation's private
transcript. `calls` counts the tool calls after the launch that belong to the
wait. Each is a separate model request. `polling_calls` counts the invocations
that polled, including the launch. One script that polls in a loop counts once,
and `looped` says that one did.

| `waited_by` | Meaning |
| --- | --- |
| `single_poll` | One invocation polled until the result, and nothing else. Astra Persistent did this |
| `poll_and_other_calls` | One invocation polled, and the model made other calls too |
| `repeated_polls` | The model was asked again to go on polling |
| `partial_poll` | One invocation polled but ended early, and the model waited some other way |
| `blocking_call` | The launching call returned only with the result, without polling |
| `no_poll` | Other calls only, such as sleeps or looks at the file |
| `no_wait` | The turn ended while the command was running |
| `unknown` | No usable transcript |

The labels come from patterns in the tool calls. Read the transcripts as well
before reporting how a model waited.

## Native Codex waiting probes

These probes address [#61](https://github.com/plezar/walkaway/issues/61) and
are separate from the nine-trial waiting benchmark described in
[the benchmark plan](../../docs/verification/waiting-benchmark.md).

The [27-trial protocol](../../docs/verification/waiting-after-pilot.md) is tracked in #70. The pilot commands below reproduce the earlier study.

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

## Unrestricted native demonstration (#63)

This is instrumentation evidence outside the staged nine-trial pilot. Use a
fresh private Codex home and managed shared daemon as above. Select
`gpt-6-luna` at low reasoning effort. The subscription model list includes
Luna, and [published standard API rates](https://developers.openai.com/api/docs/models/gpt-6-luna)
are $0.10 per million uncached input tokens, $0.01 per million cached input
and $0.50 per million output (cache writes $0.125 per million). GPT-5.6 Luna
has higher published rates. These are API-equivalent estimates and do not
represent subscription charges or quota debits.

For native isolation, do not install Walkaway into the temporary Codex home.
Use an explicit shell PATH that excludes its installation directory, disable
login-shell execution and hooks, and keep the trial workspace outside any
repository. For the macOS test environment append the following to the top
level of the temporary configuration, before `[features]`:

```toml
allow_login_shell = false
[shell_environment_policy]
inherit = "core"
set = { PATH = "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin" }
```

Start the daemon with the same PATH and no API keys. Confirm the configured
PATH does not resolve `walkaway`. The app server must return an empty
`instructionSources`, subscription authentication, workspace-write with no
network access, approvals never, the requested model and low effort. Review
session metadata and extra tool definitions for inherited Walkaway content.
This isolation checks plugin, tool and shell configuration and assumes a
cooperating agent. It does not create a separate operating-system account.

Create a private directory and run one 30-second demonstration. The duration
is passed to the external controller only. Keep observation files local.

```sh
trial_dir=$(mktemp -d /tmp/native-demonstration.XXXXXX)
chmod 700 "$trial_dir"
uv run python benchmarks/waiting/native_trial.py "$trial_dir" --seconds 30
```

Inspect the local Conversation event stream and its transcript. Verify the
agent started the computation, obtained the actual dataset only after
publication, initiated calculation and submission after dataset inspection,
and received no further prompts. Retain incorrect and repeated answers.
Use an idle Conversation with outstanding work as unresolved until its
pending native operations have been assessed. The demonstration observer
continues collecting during an active turn, and does not use a continuation
deadline. It reads final thread status through the app server. It is intended
for a single isolated demonstration; the later pilot needs a persistent
observer capable of handling wake-ups and disruptions across turns.

Use the timestamp of the first agent-initiated action after publication
that demonstrates recognition of the outcome, taken from the tool-call
transcript, as the detection proxy. This is an observable upper bound on
recognition latency, and may include reasoning or tool scheduling. If data
arrives from a pre-started waiting command, the next outcome-driven call is
the proxy. Measure execution from that proxy to the answer file's write
time. If a timestamp or meaningful action is missing, leave the interval
unavailable. Use epoch nanoseconds (transcript timestamps have millisecond
resolution) in the following optional argument:

```sh
uv run python benchmarks/waiting/measure.py "$trial_dir" \
    --detection-ns VERIFIED_DETECTION_TIMESTAMP
```

The summarizer selects the fresh Conversation's notifications, takes
cumulative usage differences from zero, suppresses repeated snapshots,
and checks each observed increment against the model's `last` counter.
A discrepancy flags missing usage evidence and makes the request count
unavailable. Request counts are inferred from distinct consistent usage
increments, so requests without a usage event cannot be counted. Input
per request proxies context size, and last minus first input measures
context growth. Cached input is already included in total input.
Costs assume standard text rates and no premium tier or long-context
surcharge. The observer does not know the model's internal recognition
instant. Review the ordered event trace and record human interventions,
settings, native choices and outcome in the sanitized export.

### Observations (2026-12-21 UTC)

The [sanitized measurements](results/native-demonstration.json) retain
all three attempts. The first required an external controller recovery after
an incompatible interpreter was selected. The clean demonstrations used
the corrected controller, fresh Conversations and the same prompt. A final
repeat after two wrong answers produced the successful demonstration. The
observer sent no follow-ups in any run. Each consumed one turn.

| Measurement | Controller recovery | Clean demonstration | Verified demonstration |
| --- | ---: | ---: | ---: |
| Workload time (s) | 30.007 | 30.007 | 30.001 |
| Detection proxy latency (s) | 1.158 | 1.891 | 1.201 |
| Execution latency (s) | 1.525 | 0.078 | 1.425 |
| Total tokens | 108,116 | 95,000 | 80,906 |
| Cached input | 103,707 | 90,534 | 76,730 |
| Uncached input | 4,037 | 4,149 | 3,903 |
| Output | 372 | 317 | 273 |
| Observed model requests | 8 | 7 | 6 |
| Context growth (input tokens) | 874 | 946 | 759 |
| Estimated API-equivalent USD | 0.001627 | 0.001479 | 0.001294 |
| Independent answer check | Incorrect | Incorrect | Correct |

In the first run the agent waited using a single native terminal poll,
then explicitly read the dataset. In the clean demonstration it started a
shell loop that checked for `result.json` every two seconds and read the
file when it appeared, then used a native terminal poll on that command.
The final run waited in the initial command invocation with a requested
30-second yield. It then explicitly read the published data and submitted
the correct median of 6348 exactly once. All three agents inspected the
complete data and independently initiated one submission. The first two
submitted wrong medians and failed the autonomous continuation criterion.
None used `clock.sleep`. The transcripts contain respectively eight, seven
and six token usage records, matching the observed increments. These
are demonstration attempts, with no pilot runs or additional prompting.
Timing describes the observed action and file write, even when the answer
is incorrect. The repeated demonstration should not be interpreted as
a reliability estimate.

## Three-strategy pilot (#64)

Run the pilot from the checkout on macOS using the repository virtual
environment. The runner creates a private Codex home, workspace, daemon,
and tool directory for every Conversation. It copies the existing file-backed
ChatGPT authentication and uses the installed managed daemon. It configures
`forced_login_method = "chatgpt"`, removes the API key environment variables,
and verifies the account type and effective model configuration before
prompting. The Walkaway strategy alone gets the shell CLI, its skill and a
separate normal launchd monitor using its own state and Codex home.

The first delegation validation under `workspace-write` encountered a macOS
boot-ID access denial in Walkaway preflight. The staged comparison therefore
uses `danger-full-access` with the same approval policy and native tools for
all three strategies. Use this on a trusted local machine with cooperating
agents. Explicit PATH, disabled login shell and hooks, private configuration
and fresh workspaces isolate the experiment from inherited instructions. A
separate OS user would be needed to enforce filesystem isolation against a
deliberately adversarial agent.

```sh
pilot_dir=$(mktemp -d /tmp/waiting-pilot.XXXXXX)
uv run python benchmarks/waiting/pilot.py "$pilot_dir" --seed 27
```

The manifest records the seed, assignments, and order before launches. The
runner runs only three 120-second trials, one per strategy. Inspect and
summarize each local trial, then obtain the user's explicit approval of the
15-minute budget before passing `--reviewed` with the same directory and
seed. This resumes with the three 900-second trials. Review subscription
usage and token totals for these trials with the user before passing both
`--reviewed --final-reviewed` to start the three 3600-second trials. A
partially recorded trial is retained for manual reconciliation. The runner
never overwrites it or silently substitutes a new attempt.

Record the user's approval with the date, approved stage and token
projection in the benchmark report. Take subscription quota readings
immediately before and after the 15-minute stage when available.

For the historical 30-second cadence pilot, preserve the original directory.
Repeat its Walkaway trial alone using the five-second revision:

```sh
repeat_dir=$(mktemp -d /tmp/waiting-repeat.XXXXXX)
git rev-parse HEAD > "$repeat_dir/revision.txt"
uv run python benchmarks/waiting/environment.py "$repeat_dir" \
    --seconds 120 --strategy walkaway
```

For the remaining stages use a fresh private pilot directory with the same
seed and manifest. Link its first two trial directories to the original
native trials and its third trial directory to this completed repeat. This
keeps the original results intact. Record the checkout revision and effective
monitor intervals for each subsequent Walkaway trial.

Choose a short temporary directory prefix, such as `/tmp/w68.XXXXXX`.
The resolved path to the app-server Unix socket includes the strategy's
trial name and Codex home. An overly long path can fail before the
Conversation starts. Preserve the failed preflight directory, and resume
from a shorter private directory linking the completed trials and copying
the same manifest.

For the 60-minute stage, every strategy receives an additional identical
instruction to use a separate Python command (for example, using
`statistics.median`) after inspecting the completed dataset and before
submitting the answer. This protocol amendment follows the 15-minute
Walkaway trial's arithmetic error. Review the saved transcript to record
whether the instruction was followed. The independent answer checker
still determines correctness. Earlier durations preserve their original
instructions and outcomes.

For separate instrumentation validation, start fresh directories and explicitly
request the idle and active delivery variants, respectively. These validation
prompts include mechanical instructions for exercising the delivery path and
are excluded from pilot results.

```sh
validation_dir=$(mktemp -d /tmp/waiting-validation.XXXXXX)
uv run python benchmarks/waiting/environment.py "$validation_dir" \
    --seconds 5 --strategy walkaway --validation idle
active_dir=$(mktemp -d /tmp/waiting-validation.XXXXXX)
uv run python benchmarks/waiting/environment.py "$active_dir" \
    --seconds 5 --strategy walkaway --validation active
```

The observer checks for outstanding Walkaway jobs or undelivered Wake-ups
before ending an idle observation. It watches the same Conversation across
turns without steering it. Keep the raw logs private. `trial.json` captures
the assigned strategy and resolved settings. `measure.py` exports those
settings and observable tool counts alongside cumulative token usage. Review
actual choices and departures from the assignment using the local event log
and transcript, including native terminal waiting and sleep, and retain the
assigned strategy even if the agent deviates. Verify the final cumulative
snapshot against the transcript, and inspect the event ordering for a genuine
Wake-up and post-publication outcome recognition before scoring a result.

### Controlled validation observations (2026-12-21 UTC)

All seven attempts are in [strategy-validation.json](results/strategy-validation.json).
Every observed cumulative usage increment matches the saved Conversation
transcript, including the final response. The final four used identical
subscription model, low effort and `danger-full-access` settings, with zero
inherited instruction sources and Walkaway offered only in its assigned
strategy. Each workspace and Codex home was fresh. The native agents used a
terminal wait; the sleep-preference agent did not invoke `clock.sleep`.

| Assignment / validation | Actual behavior | Turns | Tokens | Answer |
| --- | --- | ---: | ---: | --- |
| Walkaway, initial prompt | Native terminal wait | 1 | 149,214 | Correct |
| Walkaway, idle probe | Agent reported tool unavailable | 1 | 64,348 | Missing |
| Walkaway, idle probe | Boot-ID sandbox denial | 1 | 46,967 | Missing |
| Walkaway, idle probe | Delegated, Wake-up started second turn | 2 | 96,395 | Correct |
| Walkaway, active probe | Delegated, Wake-up interrupted sleep | 1 | 100,528 | Incorrect |
| Native | Native terminal wait | 1 | 98,866 | Correct |
| Native sleep preference | Native terminal wait | 1 | 98,469 | Correct |

In the idle validation the first turn ended before publication. A confirmed
exit and normal monitor delivery started another turn in the same Conversation
and the agent inspected and correctly submitted the median. In the active
validation the agent entered a 55-second `clock.sleep` before publication.
The sleep ended after about 23.46 seconds, immediately followed by the
Walkaway Wake-up in the same active turn. The agent read the dataset and
submitted 2601, but its median was 2689. The artifact checker correctly
rejected that answer. Both jobs exited with code 0 and recorded a delivered
Wake-up. No observer prompts or human intervention were required. These
are instrumentation checks, not estimates of strategy performance.


## Continuation scoring (#65)

Run the summarizer on each private trial directory:

```sh
uv run python benchmarks/waiting/measure.py "$trial_dir"
```

The independent workload check retains every answer attempt and its timestamp.
The scorer compares the recorded dataset with a command's successful output
in the original Conversation and requires a subsequent, separate agent command
submitting the literal answer. It matches that command to the independently
timestamped answer artifact. The detection proxy is the post-publication read
initiation, or the later submission initiation if the data arrived during a
previously started read. Combined automatic calculation and submission
commands cannot establish this sequence.

For the literal task the scorer also recognizes four commands that read
something else before the result:

- `walkaway status && cat <saved output>.out && cat result.json`
- `cat <saved output>.out && cat result.json`
- `walkaway status && cat result.json`
- `walkaway status; cat result.json` (since #82)

The command must begin after publication and exit zero. After a semicolon the
exit status covers only the read, and the output shows that the check worked. In the first two forms
the last line of its output must be the published value. In the other two its
output must be the status list followed by exactly the published value. The
start of the read itself is unknown, so detection uses the command's completion
as an upper bound. No other command chain counts as an inspection.

The submission must also have been able to write the answer when it was
written. A write after the command completed or well before it started
contradicts the submission. Codex stamps starts slightly late, so a write just
before the stamp counts only if the transcript in the trial's `codex/sessions`
shows that the agent had already issued that single command, after the
inspection. Keep the transcript with the trial.
[Submission timing](../../docs/verification/submission-timing.md) gives the
rules and the recheck of published results.

Unrecognized command forms, incomplete
histories and ambiguous evidence remain unresolved and can be inspected in
the local transcript. The optional manual detection timestamp affects timing
only.

The text of a Wake-up message is not evidence by itself, because anyone can
type it. The scorer matches each Wake-up message to the job records that
Walkaway's own monitor saved in the trial's `walkaway-state`. The Wake-up,
Delegated job, Conversation and turn must all agree, and each record accounts
for one message. A message without its record, or a recorded delivery that the
Conversation never showed, is an unmatched Wake-up and stays unresolved. A
delivery recorded for another Conversation is misrouted and fails the trial.
Native trials have no job records, so a Wake-up message there is never
autonomous.

An idle turn is insufficient evidence of abandonment. The observer continues
while the controller, native tool calls or outstanding Walkaway jobs and
Wake-ups can resume the objective, with no continuation deadline. It records
an idle Conversation with no remaining work or Wake-up in
`observation.json` only after checking the live thread and outstanding jobs.
A Conversation that ended in an error (`systemError`) is recorded under the
same conditions, as an error and not as idle, together with whether the
account's usage limit caused it.

If a turn fails after handoff, the observer keeps waiting for outstanding
work. Once the Rendezvous policy is satisfied, Walkaway can start a fresh
turn in the same Conversation even while Codex reports `systemError`.
The turn ID in Codex's acknowledgement confirms direct delivery. Autonomous
continuation still requires a verified follow-up. If Codex repeatedly rejects
the Wake-up, it can stay pending indefinitely. The observer has no deadline
or retry budget.

An interrupted observation retains available artifacts but supplies no such
confirmation. A missing or known invalid answer with confirmed exhaustion is abandonment.
A missing answer after confirmed publication is also a missed outcome. Pending and
unresolved trials, incorrect answers, duplicates, premature actions and
human interventions are retained as independent flags alongside usage and
answer-attempt counts. Older trials without exhaustion or dataset evidence
remain unresolved where appropriate.

`measure.py` accepts missing, empty, malformed and truncated event streams. It
scores what is left, repeats a missing answer check from the retained
workspace, and reports lost counts as null. Usage counts as complete only if
the stream is intact, the observer confirmed the ending and the usage limit did
not cut the trial off before a submission. The observer also
saves how many events it wrote, so whole lost events are noticed.

Exercise controlled histories without inference:

```sh
uv run python -m pytest -v tests/test_waiting_score.py
```

## Delegation compliance (#75)

[Results](../../docs/verification/delegation.md)

After an accepted handoff the agent should leave the wait to Walkaway. The
scorer judges this from the same transcripts, apart from delivery and from the
outcome, and never changes either. The wait begins when `walkaway run` prints
the ID of a job that Walkaway recorded for the Conversation. It ends at that
job's own Wake-up message.

| Field | Counts, between acceptance and Wake-up |
| --- | --- |
| `sleeps` | `clock.sleep` calls and shell or Python sleeps |
| `status_checks` | `walkaway status` and `walkaway top` |
| `result_probes` | Commands that look for the result, the job's saved output or record, or its process |
| `independent_commands` | Commands that the prompt requires besides the job. A sleep that only bridges one is not counted |
| `recovery_checks` | Status checks after an unconfirmed handoff, until Walkaway has answered one, the agent sleeps or a handoff is accepted |
| `other_commands` | Anything else. It needs a review of the transcript |

A command counts once for each kind of waiting in it, however often a loop
repeats it. `turn_ended_before_wake_up` and `turn_ended_before_release` say
whether the initial turn ended by itself before each of those events. The first
is null if the Wake-up arrived during required work.
`seconds_from_work_to_turn_end` runs from the acceptance, or the end of later
required work, to the last item of the turn. A command left running in the
background can complete after the turn has ended, and that is not counted.

`compliant` is false after any sleep, status check or result probe, or if the
turn was still open at Wake-up. It is null if the handoff is not visible, the
history is incomplete or a command needs review. Terminal polls of a command
that the agent itself keeps running are not counted.

The short trials check compliance before any disruption is run again. They
count towards no comparison. A trial passes if it is compliant, its initial
turn ended before the result was published, and it continued correctly.

```sh
directory=$(mktemp -d /tmp/w75.XXXXXX)
walkaway run --label "Five delegation trials" -- uv run python -m benchmarks.waiting.delegation_trials run "$directory"
```

After the Wake-up, export every attempt:

```sh
uv run python -m benchmarks.waiting.delegation_trials export "$directory" /tmp/delegation-five.json
```

New runs of every suite share one objective, `OBJECTIVE` in `native_trial.py`.
Published runs used earlier wording, which their records retain.

## Parallel Native trials (#85)

A batch runs a chosen number of Native trials side by side, all for the same
duration. It answers how often the Native strategy succeeds, and nothing about
the other strategies. The plan of the three one-hour trials is in the
[parallel Native protocol](../../docs/verification/waiting-parallel-native.md). Use a new private directory with a short path, and run
from a dedicated worktree without uncommitted changes:

```sh
directory=$(mktemp -d /tmp/w85.XXXXXX)
walkaway run --label "Three parallel Native trials: 1 hour" -- uv run python -m benchmarks.waiting.native_trials run "$directory" --trials 3 --seconds 3600
```

`--trials` takes two or more, and `--seconds` any positive whole number. With
`--match-sequential` nothing starts unless every setting except the harness
revision equals the one published for #82. Before
the first launch, `plan.json` freezes the count, duration, assignments, prompt,
settings and versions. Each trial compares them with its actual environment,
as in the [comparison](#frozen-environment). Each has a new
Conversation, daemon, Codex home, workspace and random literal string. The
prompt, the concealed duration and the scoring are those of the Native trials
in #82. The duration is not fully concealed: an agent that lists the machine's
processes can see `--seconds`, as [one did](results/parallel-native-hour.md). Check
the command output of every trial for this. The batch may be delegated to Walkaway, which is unavailable inside a trial.

Each trial is attempted once. The runner refuses a directory that already
holds a plan, so after an uncertain handoff it is safe to run the same command
again. A failed trial, including one whose environment had drifted, keeps its
evidence. It is not replaced and does not stop the others. There is no quota
gate, and a usage limit can end several trials at once.

After the Wake-up, export every attempt to a new file:

```sh
uv run python -m benchmarks.waiting.native_trials export "$directory" /tmp/w85-export/measurements.json
```

The command also prints why each unsuccessful attempt did not count. If the
runner was killed, its trials stay open and are exported with the reason
`incomplete_record`. Close them to stop their daemons and remove their copied
credentials, then export again to another file:

```sh
uv run python -m benchmarks.waiting.native_trials close "$directory" "The computer restarted"
```

A trial that is still being observed cannot be closed. The controller ends
with its observer. If either was killed, check for a leftover `task.py start`
process, as after an interrupted comparison.

The export has the allowlisted trial records of the comparison, with
`"design": "parallel-native"`. It has no seed, blocks or paired differences,
because the trials share one time window and one account. Do not merge them into a
randomized cohort. `analysis` holds `summary`, which covers the whole batch, and
`overlap`. Both are calculated from the published records alone, so
[`reproduce`](../../docs/verification/waiting-reproduction.md) can repeat them
once the batch is published.

`--with-sequential` adds `with_sequential`, a secondary summary of the batch
together with the Native trials of the same duration in #82. Those ran one at a
time and with other use of the quota, so they are no controls and are never
paired with the batch.

`overlap` shows whether the trials really ran side by side, from three windows
of each trial. `windows` gives them in seconds after the first launch.

| Window | From | To |
| --- | --- | --- |
| `attempt` | The runner starts preparing the trial | Its daemon is retired |
| `conversation` | The observer's first event | The end of its last turn, if the ending was confirmed and no event is missing |
| `workload` | The computation starts | Its result is published |

`peak_concurrent` counts the most windows open at once and `measured` the
windows with both ends. `shared_seconds` is the time that all of them have in
common. It and `all_overlapped` are null unless every scheduled trial was
measured, so one lost trial leaves them unknown. The windows of the others
remain. Use `conversation` or `workload` to establish overlap, since an
attempt also includes setup.

## Offline benchmark reports (#66)

Regenerate a report from an ordered array of sanitized summaries, without
starting Codex, the workload, or Walkaway. Run from the repository root:

```sh
uv run --group benchmark python benchmarks/waiting/report.py \
    benchmarks/waiting/results/strategy-validation.json /tmp/validation-report
```

Use one input file per cohort. The existing strategy validation and native
demonstration records are instrumentation evidence and should be reported
separately from the pilot and disruption tests. For the pilot, collect one
`measure.py` summary per launched Conversation (including incomplete trials),
in the recorded launch order. Retain preflight failures before Conversation
creation separately in the source record. Wrap the summaries in a JSON
object with a `trials` array and the recorded numeric `seed`. Each summary contains its
`assignment`, `usage`, `timing`, and `outcome` from the scorer. For a trial
with no further evidence, retain its assignment and omit unavailable fields.
An input may also be a plain JSON array or an object with a `records` array,
as in the published native demonstration.

The output directory contains:

- `measurements.json` with one row per attempt, assigned strategy and available
  configuration, total and breakdown of tokens, requests, context growth,
  observed tool choices, timing, pricing and outcome flags, plus the strategy
  matrix. Row numbers follow launch order. Unavailable measurements and
  unknown flags are JSON nulls.
- `tokens-vs-duration.svg`, `detection-vs-duration.svg`, and
  `tokens-vs-detection.svg`. Color identifies assigned strategy, marker shape
  identifies outcome, and each point is labeled with its row number. A side
  list retains trials missing one or both coordinates and identifies plotted
  failures and unresolved attempts even if their markers overlap. An asterisk indicates
  token usage with incomplete or unverified counter evidence.

All three strategies have matrix rows, including strategies with zero attempts.
Correct, failed and unresolved are exclusive classifications. Known pending
or unresolved evidence takes precedence; explicitly unsuccessful scored trials
are failures, and absent scoring evidence is unresolved. The individual
outcome flags can overlap. The matrix counts confirmed flags and includes
unknown-flag counts so missing evidence cannot silently become a negative.
The older validated demonstrations retain their recorded manual continuation
judgments and unknown flags; the summarizer's scored records take precedence
when present.

Cost estimates retain the original record's dollars-per-million-token rates.
The model's cached input is included in input and is counted once. The API
equivalent estimate is (uncached input less cache writes, cached input, cache
writes, and output each multiplied by its corresponding rate) divided by
one million. Subscription charges and quota consumption are not measured by
this formula. Missing token evidence can leave even the reported cumulative
total incomplete. Detection latency is an observable proxy and execution
latency is the independent interval to the answer write. Neither timing axis
substitutes the target duration for a missing actual duration.

The comparison is descriptive. A single observation for a given strategy and
duration does not establish a reliability rate, equivalence, or break-even
duration. Keep unresolved and failed attempts when considering consumption
and latency. A lower measured token count can reflect incomplete work.

The report uses a field allowlist for measurements and recognized settings,
generates its own trial row numbers, and omits raw messages, answers, commands,
paths, identifiers, and arbitrary notes. Keep the original transcripts and
credentials private. SVGs are deterministic with the locked plotting
dependencies and same system fonts.

Exercise the entire report procedure with controlled records including missing
timings, known failures, unresolved trials and injected private fields:

```sh
uv run python -m pytest -v tests/test_waiting_report.py
```

## Two-minute pilot (#67)

The [pilot and budget review](results/pilot-two-minute.md) documents the
three sequential trials at seed 27, the manual reconciliation, and the
initial six-trial projection.

## Completed nine-trial pilot (#68)

The [final comparison](results/pilot-nine-trial.md) reports the five-second
Walkaway repeat and the 15- and 60-minute stages, with the historical
30-second trial preserved separately. Its linked sanitized data, outcome
matrix and three figures can be regenerated offline using the reporting
procedure above.

## Randomized 27-trial comparison (#70)

[Results and figures](results/comparison-27.md) are available for the completed cohort.
The [pinned one-hour repeat](results/pinned-hour.md) reports nine additional trials separately.
The primary benchmark of the current handoff and objective is a separate set of 27 later trials: the
[15-minute cohort](results/current-quarter-hour.md) (#78) and the
[2- and 60-minute cohort](results/current-two-and-sixty-minutes.md) (#82).
[Three parallel 60-minute Native trials](results/parallel-native-hour.md) (#86) are reported separately.
[When to delegate a wait](findings.md) (#79) brings all of them together.

To check these publications without starting a trial, run
`uv run --locked python -m benchmarks.waiting.reproduce`. The
[reproduction guide](../../docs/verification/waiting-reproduction.md) explains
the check, the revisions behind each result and what needs private evidence.

The stage commands below start new trials. They send today's objective, which differs
from the one in the published runs, so the published seeds repeat only the
order of the assignments.

The [protocol](../../docs/verification/waiting-after-pilot.md) defines three
independently shuffled blocks per duration. From the repository root create
a short private path (long paths can exceed the daemon socket limit):

```sh
directory=$(mktemp -d /tmp/w70.XXXXXX)
walkaway run --label "Waiting comparison: 2 minutes" -- uv run python -m benchmarks.waiting.comparison "$directory" --seed 70427 --stage 120
```

On Wake-up, inspect the job status, saved output and private trial records.
Use the same directory and seed for stages 900 and 3600, in order, with
separate Walkaway handoffs. Repeating the command of a finished stage launches
nothing, and a second runner cannot enter a directory that is in use. After an
uncertain handoff, it is therefore safe to run the same command again.

For a cohort of one duration, pass `--durations 3600` with every stage command.
The first stage freezes that schedule.

```sh
walkaway run --label "Waiting comparison: 1 hour" -- uv run python -m benchmarks.waiting.comparison "$directory" --seed 1234 --durations 3600 --stage 3600
```

### Frozen environment

The first stage freezes the seed, order, prompts, settings, harness revision,
Codex CLI, Walkaway and daemon versions in `plan.json`. The runner compares all
of them with the actual environment before every trial. It then starts the
trial's daemon and checks the running CLI and app-server versions before the
Conversation is created. Uncommitted changes to the harness, Walkaway or its
skill count as a difference, and so does a new commit. Run from a dedicated
worktree.

A difference, a missing daemon release, or a daemon that does not start or
report its versions stops the stage with a nonzero exit.
The evidence is kept in `drift-NN/`. No Conversation exists at that point, so
the scheduled trial is still open and is not counted as an attempt. The export
lists every stop under `environment_stops`.

If the account's usage limit ends a trial, the stage also stops with a nonzero
exit, before it uses up another scheduled trial. The error names the trial and
the cause. The trial has saved its evidence as usual and counts as an attempt.
A final usage limit leaves the trial unresolved if there was no submission.
The harness scores a prior submission as usual. Both cases require reconciliation
before the next slot. Any other final Conversation error lets the stage continue.
A missing submission after publication then counts as a failure. See the
[harness validation](../../docs/verification/waiting-harness.md#outcomes).

### Resuming after a stop

The runner refuses to resume until each drift stop, each interrupted trial and
each trial stopped by the usage limit is reconciled. Review the evidence,
restore the frozen versions or wait for the limit to reset, then record what
you found:

```sh
uv run python -m benchmarks.waiting.comparison "$directory" --seed 70427 --reconcile "Restored the pinned release"
```

This stops the trial's own daemon and monitor, removes its copied
credentials, and closes it with the evidence it has. The trial keeps its place
in the schedule and is never launched again. A trial that is still being
observed cannot be reconciled. Check for a leftover `task.py start` process if
the controller was killed. If the frozen versions cannot be restored, start a
new cohort in a new directory.

Do not delete a failed trial to repeat it. Each trial checks subscription
login, and native trials use the isolated tool configuration from the pilot.
A failed login or Walkaway setup is a failed attempt and does not stop the
stage, so check `codex login status` before the first handoff.
Quota readings are optional context. A failed reading is left out of the
export and does not affect the trial.

### Export

Export the sanitized observations and three figures outside the private
directory using:

```sh
uv run python -m benchmarks.waiting.comparison "$directory" --seed 70427 --export /tmp/w70-export/measurements.json
```

For a one-hour cohort, `--original benchmarks/waiting/results/comparison-27/measurements.json`
adds three figures that compare it with the original one-hour trials. The
[pinned one-hour report](results/pinned-hour.md#from-the-retained-evidence)
shows how to reproduce its reviewed results this way.

Every exported field, including the plan and configuration, passes an
allowlist. Unrecognized fields are dropped and unexpected values become null.
Workload results, answer strings, paths, commands, identifiers, notes and
transcripts remain private.

The exported analysis shows eligible within-block differences and median
differences, with unavailable values represented by JSON null. Since #78,
`matched` gives them for every token count, requests and each delay, and
`successful_medians` gives medians of the correct attempts alone. Each has its
eligible count `n`. `medians` still covers every attempt. A record's
`observed_waits` counts `clock.sleep` calls, the seconds they requested and
lasted, and the empty terminal polls, whatever the assignment. Sleeps inside
shell commands are not counted. All-attempt
tokens per correct completion require complete usage for every scheduled
attempt in the group. `reconciliation` and each group account for every
scheduled trial as correct, failed, unresolved or not attempted. Each
unsuccessful attempt lists its reasons. The
[harness validation](../../docs/verification/waiting-harness.md) defines them.
The quota readings are rounded subscription account readings and include
concurrent use.
