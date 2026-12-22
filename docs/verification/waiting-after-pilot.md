# Proposed benchmark changes after #68

Keep [#69](https://github.com/plezar/walkaway/issues/69) focused on
Walkaway resilience. Prioritize a separate follow-up to
[#60](https://github.com/plezar/walkaway/issues/60) for token comparisons.
The [original protocol](waiting-benchmark.md) and pilot remain historical.

## What we can compare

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

## Next comparison under #60

1. **Measure ordinary use.** Keep all three assignments and the single initial
   prompt. Have the workload publish a fresh unpredictable value on completion.
   Require the original Conversation to read it and submit it once in a separate
   action. Verify value, order, actor and absence of prearranged submission.
   This isolates waiting from arithmetic. Start a new series for this task.
2. **Measure controlled waiting separately.** Specify a native wait loop with
   a fixed sleep interval and result check, and a Walkaway handoff with an
   immediate end to the initial turn. Probe supported sleep behavior first.
   Record actual intervals, interruptions and deviations. Keep the same
   follow-up and report detection latency alongside usage. A prescribed loop
   answers what that policy costs. It cannot stand in for unrestricted Codex.
   Never rescue a stopped trial or assume the loop ran to completion.
3. **Stage the work.** Validate offline with early-stop, wrong-answer,
   successful, pending and missing-usage fixtures. With subscription budget
   approval, start with three randomized blocks per design at a concealed
   15 minutes, where the pilot first lost both native comparisons. Each block
   runs each assigned strategy once, sequentially in fresh Conversations.
   Match duration, model, effort, versions, permissions and task within a
   block. Record cadence and seed. Review coverage and quota before expanding.
   If no pairs complete, report that and investigate the traces before spending
   on longer trials. No paid fallback or retries to fill successful cells.

### Reporting rules

- For every assignment show counts attempted, launched, inspected and correct.
  Separate preflight errors, stops before inspection, wrong or duplicate actions,
  intervention and unresolved evidence. Preserve overlapping flags. Keep the
  existing evidence-based terminal rules and no continuation timeout.
- Show every attempt's cached input, uncached input, output, requests and
  total across turns, including recovery. Mark missing usage unknown.
  Separate launch, waiting and follow-up using workload start and publication
  timestamps. Use request start for attribution and flag ambiguous boundaries.
  Show actual wait coverage. Never extend early-stop costs to the full duration.
- For each baseline show both correct, only baseline correct, only Walkaway
  correct, neither correct and unresolved counts. Compare total tokens only
  within blocks where both were correct and usage is complete. Show individual
  paired differences (Walkaway minus baseline), eligible count over planned
  blocks and detection and execution delays. Zero eligible pairs means
  unavailable. Successful pairs select for easier runs and cannot establish
  typical savings. Report deviations separately for the controlled comparison.

## Proposed acceptance criteria for #69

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
