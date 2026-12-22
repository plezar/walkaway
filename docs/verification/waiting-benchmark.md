# Does Walkaway save Codex tokens while preserving timely, reliable autonomous continuation?

The nine-trial pilot is complete. See the [final comparison and figures](../../benchmarks/waiting/results/pilot-nine-trial.md) and the [historical two-minute results](../../benchmarks/waiting/results/pilot-two-minute.md).

For the next study see the [27-trial protocol](waiting-after-pilot.md). The instructions below describe the historical pilot.

## Comparison

Give every fresh Codex Conversation the same objective.

> Start the computation. Once it finishes, inspect the result and perform
> the requested follow-up. Minimize token consumption while waiting and
> respond promptly when the result becomes available. Complete the task
> without further user intervention.

Only the waiting instruction varies.

| Strategy | Additional instruction |
| --- | --- |
| Native | None. Allow all native strategies, including sleep. |
| Native sleep | Prefer `clock.sleep` while waiting. Choose the intervals yourself. |
| Walkaway | Delegate the wait through Walkaway and continue on Wake-up. |

Keep the assigned strategy and record actual tool choices, including any
departures from the prompt. Use isolated workspaces with equivalent permissions,
model settings and native tools. Exclude inherited instructions mandating
Walkaway, including the repository's own instructions. Make Walkaway available
only in its assigned condition.

Use one synthetic computational job. Conceal the duration from the agent.
At completion the job publishes a random numerical dataset. Ask the agent
to compute a specified statistic and write it to a separate file. An independent
checker verifies the answer, timestamps and duplicate actions without a model.
Tell the agent to inspect the result after completion and only then initiate
the follow-up. Check the event history for that sequence. A script set up in
advance to compute the answer automatically does not demonstrate autonomous
continuation, even if the answer is correct.

## What counts as evidence

The two primary metrics are total model tokens and continuation latency.
Report them together so a long sleep cannot conceal a slow response.

Measure total model tokens from the initial request through the follow-up,
including handoff, monitoring, Wake-up processing and resumed reasoning.
Report cached input, uncached input and output separately, counting each
token once. Also report estimated cost with pricing assumptions, model request
count and context growth. Look for the wait duration at which savings cover
handoff and resumption overhead.

Score [autonomous continuation](../../GLOSSARY.md) against the workload's
actual outcome and the requested action. For example, if a command fails and
the agent correctly reports the failure as requested, the trial can succeed.
If the agent receives a Wake-up and incorrectly reports success, the trial fails.
Record premature actions, duplicates, missed outcomes and continuation latency.
A run that stops early can consume very few tokens. Keep failures visible
alongside token usage when interpreting savings.

## Observation and scoring

Keep the harness, workloads, analysis, results and reproduction instructions
under `benchmarks/waiting/`, separate from production code. Create each
Conversation and submit its prompt through the Codex shared app server.
Observe the same Conversation across turns without sending follow-up prompts.
Allow Walkaway to deliver its own Wake-up through the normal integration.

Capture `thread/tokenUsage/updated` events. Take the difference between
initial and final cumulative totals for the Conversation. Do not sum cumulative
snapshots. Validate the counters across a real Wake-up during the pilot.
Flag missing usage data explicitly. Keep raw transcripts and credentials
local and publish only sanitized measurements.

A completed turn can be a handoff. Check the requested output, active waits,
background work and pending Wake-ups before classifying the trial. Record
abandonment only when the objective remains incomplete and no mechanism
can resume the Conversation. Continue observing a live wait. If the evidence
is insufficient to determine what happened, report the trial as unresolved.

## Reproducibility

Publish controlled workloads, a runnable procedure, machine-readable results
and uncertainty estimates for both savings and reliability. Report outcomes
even when Walkaway costs more or the comparison is inconclusive.

Plot total tokens against workload duration, detection latency against
workload duration, and tokens against detection latency. Identify each
strategy and make failed trials visible even when latency is unavailable.

## Scope and timing

Benchmark Codex only. Keep the model and settings fixed
within each comparison. Record the exact model used and track token usage
and estimated spend throughout each stage.

The workload controls the wait. Target 30 seconds, 2 minutes, 5 minutes,
15 minutes, 1 hour and 4 hours across the study. Record actual elapsed time
from workload start until the outcome becomes observable. Measure the delay
from that point to the agent's follow-up separately. A slow handoff or late
response must not make the underlying workload appear longer.

Split continuation latency into detection latency, from observable completion
until the agent resumes in response to the outcome, and execution latency,
from that response through completion of the requested follow-up. A timer
firing before the result is ready does not count as detection.

## Stages

Start with a pilot to verify measurement and estimate token use. Explore
how savings change with duration, then repeat selected comparisons under
a fixed protocol. Use existing subscription access exclusively for the
pilot and its probes. Do not fall back to paid API calls.

Before the pilot, test whether a background command exiting interrupts
`clock.sleep` during an active turn or starts a new turn after the agent
finishes its response. Record native tool choices during each trial.
The [native waiting probes](../../benchmarks/waiting/README.md) document
the reproduction procedure and results separately from the pilot.

The pilot runs all three strategies at 2, 15 and 60 minutes, once per
condition, for nine fresh Conversations. Use the cheapest suitable
Codex model at low reasoning effort. Run sequentially in ascending order
of duration. Randomize strategy order within each duration and record
the seed and realized order.

After the three 2-minute trials, verify the measurements and review
projected token consumption for the remaining six before proceeding.
State the assumptions behind the projection, especially how often each
strategy might invoke the model during longer waits.

Report descriptive counts by strategy for correct autonomous continuation,
incorrect results, premature actions, duplicates, missed outcomes and
required human intervention. Show the number attempted and unresolved.
There is no continuation timeout. A delayed response contributes its actual
latency. Elapsed time alone cannot establish a missed outcome. The pilot
cannot establish equivalent reliability.

Keep stress tests separate from ordinary trials. Cover unsuccessful exit,
a missing artifact, closing and reopening the Agent host, a Walkaway restart,
simultaneous completions and arrival while the agent is busy.

## Codex baseline evidence

On the installed Codex CLI 0.179.0, `codex features list` reports both
`unified_exec` and `sleep_tool` enabled. The five-minute default for a
[terminal poll](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/core/src/unified_exec/mod.rs)
does not bound every native wait.
[clock.sleep](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/core/src/tools/handlers/sleep.rs)
accepts up to 12 hours and can return early on new input to the active turn.
Whether background process exit supplies such input needs a direct check.
Measure model calls and response delay instead of inferring either from
elapsed time.

## Why Claude Code is outside this benchmark

Maintain existing support while pausing new Claude Code features. Whether
to retire the integration is a separate triage decision. Codex results
cannot establish the value of Walkaway for Claude Code.

A prior local Haiku probe ran a background session (`claude --bg`) and
explicitly requested a background Bash command (`sleep 240`). The initial
turn ended. The session stayed marked working with one shell task. On
command exit Claude Code queued and consumed a `<task-notification>` and
started a second turn without user input. The probe established the mechanism
in that configuration. It did not measure token usage or how often Claude
chooses this strategy unaided.

[Background Bash](https://code.claude.com/docs/en/tools-reference#background-commands)
also allows a script to wait silently for an external condition and exit
when ready. [Monitor](https://code.claude.com/docs/en/tools-reference#monitor-tool)
can filter events in a script before emitting lines, but has a deadline.
[Scheduled prompts](https://code.claude.com/docs/en/scheduled-tasks) can
instead involve the model at each check. Record the actual strategy, launch
mode and version. A working session indicator alone cannot establish model
usage. Do not infer a background session's timeout from a single-prompt
non-interactive run.
