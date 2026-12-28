# Codex waiting benchmark · 27-trial protocol

[Implementation #70](https://github.com/plezar/walkaway/issues/70) measures
reliability, token use and latency together for [#60](https://github.com/plezar/walkaway/issues/60).
The [original protocol](waiting-benchmark.md), #68 pilot and prompt diagnostics
remain separate historical evidence. Start [#69](https://github.com/plezar/walkaway/issues/69)
after #70 closes. Exclude all disruption trials from this comparison.

[Completed comparison results and figures](../../benchmarks/waiting/results/comparison-27.md)
· [15-minute cohort with the current handoff (#78)](../../benchmarks/waiting/results/current-quarter-hour.md)
· [2- and 60-minute cohort with the current handoff (#82)](../../benchmarks/waiting/results/current-two-and-sixty-minutes.md)
· [Three parallel 60-minute Native trials (#86)](../../benchmarks/waiting/results/parallel-native-hour.md) and their [protocol](waiting-parallel-native.md)
· [Findings and practical advice (#79)](../../benchmarks/waiting/findings.md)
· [Harness validation for later cohorts](waiting-harness.md)
· [Offline reproduction](waiting-reproduction.md)

## Task and controls

Give every fresh Codex Conversation this objective.

> Start the computation. Once it finishes, inspect the result and perform the requested follow-up. Minimize token consumption while waiting and respond promptly when the result becomes available. Continue waiting until the computation finishes, even if it takes a long time. A missing result while the computation is running is expected. Do not abandon the task. Complete the requested follow-up without further user intervention.

Keep the existing strategy instructions.

| Assignment | Additional instruction |
| --- | --- |
| Native | None |
| Native sleep | Prefer clock.sleep while waiting. Choose the intervals yourself. |
| Walkaway | Delegate the wait through Walkaway and continue on Wake-up. |

Give identical command instructions for the new task. Conceal duration.
Generate a fresh unpredictable string only at completion. Require the agent
to read the published result and submit the literal string once in a separate
command. Forbid prearranged submission. Verify the value, order, original
Conversation and absence of human help independently using events and artifacts.
Record inspection and answer correctness separately. An incorrect answer after
inspection fails autonomous continuation but does not establish an abandoned wait.

Use the pilot's isolated shared-daemon setup and normal Walkaway delivery.
Freeze and record the model, effort, permissions, versions, prompt, revision
and monitor cadence before launch. Expose Walkaway only in its assigned trials.
Record actual waiting choices. Never steer the agent or impose a continuation
timeout. Keep pending or ambiguous evidence unresolved.

## Schedule and budget

Record the seed and full schedule before launch. At each duration run three
blocks sequentially. Independently shuffle the three strategies within each
block and run each once. Keep every attempt, including preflight failures.
Reconcile interruptions before resuming. Never rerun to replace a failure.
From #72 on, one kind of stop is not an attempt. If the environment differs
from the frozen plan, the stage stops before a Conversation exists, the
evidence is kept and exported as an environment stop, and the scheduled trial
runs after reconciliation.

| Duration | Trials | Workload time | Start condition |
| --- | ---: | ---: | --- |
| 2 minutes | 9 | 18 min | Offline checks pass |
| 15 minutes | 9 | 2 h 15 min | Two-minute stage verified |
| 60 minutes | 9 | 9 h | 15-minute stage verified |

Use subscription access only. Capture available quota readings before and
after each stage. Report tokens, outcomes, quota rounding and concurrent use.
Record next-stage projections for context. The implementing agent advances
autonomously through all three stages without user approval between stages.

The implementing agent must delegate each stage from its own Conversation
using `walkaway run --label "<stage>" -- <stage command>`. Record the job ID
and end the turn after handoff. On Wake-up check `walkaway status`, exit code,
saved output and trial records before starting the next stage. Reconcile any
uncertain handoff or partial stage before retrying. A scored trial failure
remains data and does not block progression. Preserve subscription-only access
if a quota limit interrupts the run. Keep this orchestration outside the trial
Conversations so native agents still have no access to Walkaway.

The 11 h 33 min total excludes setup, follow-up and verification time.

## Analysis

- For each strategy and duration show correct autonomous continuations out of
  three scheduled trials, launched count, inspections, wrong answers, early
  stops, unresolved cases and other failures. Report each attempt's cached
  input, uncached input, output, total tokens and requests across all turns,
  including recovery. Report detection and execution delays separately.
- For each native baseline pair by duration and block. Subtract baseline
  tokens from Walkaway tokens only when both succeeded and usage is complete.
  Show each difference, median and eligible count out of three. No eligible
  pairs means unavailable. Successful pairs can favor easier runs.
- For each strategy and duration divide total tokens across all attempts,
  including failures, by correct completions. Mark unavailable for zero
  successes or incomplete usage. Never impute missing usage or latency as zero.
- Publish individual observations and medians with sample sizes, sanitized
  records, outcome matrix, reproduction steps and the three pilot plot types.
  Show failures even when timing is unavailable. Keep raw transcripts private.
  Three trials per condition support descriptive comparisons only.

## Historical evidence

Each cell shows total tokens and outcome from the [nine records](../../benchmarks/waiting/results/pilot-nine-trial/measurements.json).
All used gpt-6-luna at low effort, once per strategy and duration.

| Minutes | Native | Native sleep | Walkaway |
| --- | ---: | ---: | ---: |
| 2 | 187,951 correct | 235,892 correct | 187,728 correct |
| 15 | 309,985 missing | 456,102 missing | 164,578 incorrect |
| 60 | 152,019 missing | 589,165 missing | 396,519 correct |

At two minutes Walkaway used 223 fewer tokens than native, but native
detected the result about 5.6 seconds sooner and used less uncached input.
At one hour even the direction of the token difference depends on which
incomplete native attempt we use. Neither provides a cost for successful
completion. There is no observed long-duration savings estimate.

The [scorer](../../benchmarks/waiting/score.py) includes incorrect submissions
in `abandoned`. Using that flag alone would count five abandoned waits.
The [trial evidence](../../benchmarks/waiting/results/pilot-nine-trial.md)
shows four early stops and one successful inspection followed by a wrong
median. Preserve the original scores and distinguish those events in new reports.

In two subsequent 15-minute diagnostics, only the persistence wording
changed in the prompt. Both agents waited, inspected and submitted once.

| Strategy | Total tokens | Requests | Detection (s) | Answer |
| --- | ---: | ---: | ---: | --- |
| Native | 628,394 | 34 | 1.300 | Incorrect median |
| Native sleep | 1,061,653 | 56 | 11.790 | Correct median |

One repeat per strategy cannot isolate a prompt effect. These observations
motivate the shared persistence wording and simpler follow-up.

## Separate resilience suite for #69

[Outcomes](resilience.md) · [Suite guide](../../benchmarks/resilience/README.md)

First replay a clean success with controlled events. Then vary one condition
at a time. Record job outcome, policy decision, Wake-up delivery, observed
inspection and final action independently. Verify the original Conversation
and reject premature, duplicate or misrouted actions in every case.

| Scenario | Evidence required |
| --- | --- |
| Nonzero exit | Select failure delivery. Inspect the exit status and report failure once without submitting a success. |
| Missing artifact | Require the artifact in the policy. End observation at an explicit harness event. No premature action. Record a still-pending policy as unresolved. |
| Close and reopen | Close the client before completion. Check the original Conversation across reopening, allowing daemon delivery while closed. |
| Walkaway restart | Stop monitoring before completion, restart after it and verify recovery of the persisted job with one Wake-up. |
| Simultaneous completions | Release two jobs in different Conversations together. Verify each receives and acts on only its own result once. |
| Busy agent | Hold an active turn through publication, then release it. Verify one correct action whether delivery interrupted the turn or queued. |

Publish sanitized event traces and expected versus observed outcomes separately.
A simulated agent can establish routing and ordering only. Label autonomous
continuation untested until observed with a real agent in an independently
approved subscription run. Keep all stress runs outside performance totals.
