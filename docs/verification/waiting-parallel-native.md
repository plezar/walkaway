# Three parallel 60-minute Native trials · protocol

[Issue #86](https://github.com/plezar/walkaway/issues/86) measures how often a
Native Conversation reaches Autonomous continuation after an hour, for
[#84](https://github.com/plezar/walkaway/issues/84). In
[#82](../../benchmarks/waiting/results/current-two-and-sixty-minutes.md) one of
three did. Trial 13 was correct, trial 18 stopped early and trial 11 was
unresolved after a usage limit. Those outcomes stay as published.

This plan was written on 2026-12-27, before any trial. The batch then ran once,
on the user's separate instruction, at revision `b22d792`. See the
[results](../../benchmarks/waiting/results/parallel-native-hour.md).

**One deviation.** The duration was not concealed from trial 01. The agent
listed the machine's processes and saw `--seconds 3600` on the command line of
the harness. The listing also showed the Walkaway processes that ran the batch
from outside. The agent did not use them. The rest of this plan is as frozen before the launch.

## Frozen settings

One batch of three Native trials, 3600 seconds each, all launched together.

| Setting | #82 | This batch |
| --- | --- | --- |
| Model and effort | gpt-6-luna, low | Same |
| Codex CLI and daemon | 0.180.0, release `0.180.0-aarch64-apple-darwin` | Same |
| Access | ChatGPT subscription only | Same |
| Approvals and sandbox | never, danger-full-access | Same |
| Observer interval | 2 seconds | Same |
| Prompt | Native prompt in the [records](../../benchmarks/waiting/results/current-two-and-sixty-minutes/measurements.json) | Same text, compared by a test |
| Task | Fresh random literal string, duration concealed | Same |
| Walkaway inside a trial | Unavailable | Same |
| Harness revision | `051be47` | The commit in the `plan.json` of the batch |
| Order | One at a time, in shuffled blocks | Side by side, no blocks |

`plan.json` freezes the exact values before the first launch, and every trial
compares them with its own running daemon. `--match-sequential` first compares
them with the published settings of #82, except the harness revision. If
Codex has been updated in the meantime, nothing starts. The plan also records
Walkaway 0.4.2 and its five-second monitor. Neither is used in a Native trial.

## Harness changes since `051be47`

The first two were already in the harness that published #82.

| Change | Effect on a Native trial |
| --- | --- |
| A turn is not extended by a command that outlives it (#78) | None. It concerns delegation timing |
| The scorer accepts `walkaway status; cat result.json` (#82) | None |
| A Conversation that ends in an error ends its trial (#83) | Trial 11 would have ended by itself. It would still be unresolved |
| `usage_limit` and `conversation_error` reasons (#83) | Names the cause. A usage limit before any submission is unresolved, any other error without an answer is a failure |
| Usage after a usage limit always counts as incomplete (#83) | Its tokens are lower bounds and its request count is unavailable, so the batch has no tokens per correct completion |
| Parallel runner and export (#85) | Trials share one time window, one account and one machine. A usage limit can end several at once |
| The workload controller ends if its observer is killed (#85) | None while the observer runs. The workload keeps its duration |
| `analysis` is recomputed from published records (#86) | None on a trial. Only the export changed |

The prompt, the task, the isolated environment and the rules for
Autonomous continuation are unchanged.

## Checks before launch

Verified on 2026-12-27 without a model call.

- The offline tests of [scoring, isolation and error handling](waiting-harness.md#offline-coverage)
  pass, and so does the [reproduction](waiting-reproduction.md) of all four
  published cohorts.
- Three Native environments were started at the same time from the real
  installation. Each had its own daemon and Conversation, the subscription
  account, the settings above, CLI and app server 0.180.0, and no Walkaway on
  its path. No prompt was sent. No copied credentials or processes were left.
- The harness revision was the only setting that differed from #82.

## Rules

- Each trial is attempted once. There are no replacements, nudges or
  deadlines, and no quota gate or quota alert.
- The implementing Conversation delegates the batch through Walkaway, records
  the job ID and ends its turn. Walkaway stays out of the three trial
  environments.
- Every attempt is published, including failed, interrupted and unresolved
  ones. An interruption is reconciled with `close`, never repeated.
- After the Wake-up, the state, exit code and saved output of the job are
  checked. The runner exits with zero even if a trial failed, so the exit code
  alone says nothing about the outcomes.
- Overlap is established from the `conversation` and `workload` windows, not
  from the launch times alone.
- For each attempt, the raw events are audited separately from the scorer: a
  read of the published value after publication, then one separate, correct
  literal submission in the same Conversation, and no other user message.

## Planned report

The primary result is verified Autonomous continuations out of three, reported alone.
With it come observed waits, requests, cached and uncached input, output,
all-attempt tokens per correct completion, and detection, execution and
end-to-end delays. Each median has its eligible count, and a missing value is
marked unavailable. Tokens per correct completion are unavailable if any
attempt has incomplete usage or none is correct.

A secondary summary covers six Native trials, these three and trials 11, 13
and 18 of #82. It must say that the first three ran one at a time and the
others side by side. All three new trials share one quota, and #82 shared it
with other work. Whether other work also used it during the batch is reported
as far as the evidence shows.
Trial 11 has incomplete usage, so the six have no tokens per correct
completion. No new trial is paired with a Walkaway or Native sleep trial of
#82, and the 27-trial comparison of #78 and #82 is not changed.

## Launch

Only after the user's instruction. Run from a dedicated worktree of the frozen
commit without uncommitted changes, so that work in the main checkout cannot
cause drift.

```sh
codex login status
directory=$(mktemp -d /tmp/w86.XXXXXX)
walkaway run --label "Three parallel Native trials: 1 hour" -- uv run --locked python -m benchmarks.waiting.native_trials run "$directory" --trials 3 --seconds 3600 --match-sequential
```

After the Wake-up, export the batch with the secondary summary:

```sh
output=$(mktemp -d)
uv run --locked python -m benchmarks.waiting.native_trials export "$directory" "$output/measurements.json" --with-sequential
```

To publish, put the records in `benchmarks/waiting/results/parallel-native-hour/`
and the report next to it as `parallel-native-hour.md`. Then add the publishing
revision to `PUBLICATIONS` in `reproduce.py`, and link the report from the
benchmark overview and #79.

The [benchmark guide](../../benchmarks/waiting/README.md#parallel-native-trials-85)
explains the export and what to do if the runner was killed.
