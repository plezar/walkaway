# Native Codex and Walkaway on Astra Persistent

**In progress.** The 2- and 5-minute attempts ran on 2026-12-30 and are verified
([#105](https://github.com/plezar/walkaway/issues/105)). The 15-, 30- and
60-minute attempts follow in
[#106](https://github.com/plezar/walkaway/issues/106), and
[#107](https://github.com/plezar/walkaway/issues/107) publishes the comparison.
Until then the README table is [here](astra-persistent/table.md). Check both
pages offline:

```sh
uv run --locked python -m benchmarks.waiting.astra_report --readme benchmarks/waiting/results/astra-persistent/table.md
```

## Observations so far

All 12 attempts were correct, with complete usage and no human help. At these two
durations native Codex answered sooner and used fewer tokens in every pair.

- **Native** agents waited in one script that polls the running command in a
  loop. Their usage was the same at 2 and 5 minutes, about 66,000 tokens.
- **Walkaway** agents used about 113,000 tokens when they let Walkaway launch
  the task (01, 07) and 168,000 to 223,000 when they started it themselves and
  registered a watch (03, 06, 09, 11). A watch needs a policy script and more
  reading.
- **Delay after a watch** includes up to 30 seconds until Walkaway's next check
  of the policy. That explains most of the 35 and 33 seconds of 03 and 06. The
  watches of 09 and 11 happened to be checked soon after publication.
- **06** did not end its turn after the handoff. It slept natively, and the
  Wake-up interrupted the sleep after 108 of 600 seconds. It counts under
  Walkaway, as assigned.

## Verification

- Every turn ran on gpt-6.3-astra with effort persistent, also after a Wake-up.
- Native trials had no Walkaway command, skill or job. No transcript shows the
  duration, the plan or the harness command line, although some agents listed
  processes.
- The runner was a Delegated job outside the trials. It paused once before the
  first attempt, from 21:27 to 22:03 EST, until the five-hour limit reset, and
  ended with exit code 0. No slot was interrupted, held or repeated.
- During the run the coordinator checked the status and ran a 7-second test on
  the same Mac. An effect on a delay cannot be excluded.

The attempts ran at revision `469fbf4` and were scored later from the saved
evidence, with two fixes to the scorer. The original one left every attempt
unresolved, because it did not recognize how Astra writes its submission call
([details](../../../docs/verification/submission-timing.md)). It also missed polls made
inside a script. Neither fix changes the saved evidence or a token count.

## Quota and estimates for longer pairs

Over the 12 attempts the five-hour reading rose from 0% to 12% and the weekly one
from 57% to 59%. The runner may go up to 50% and 78.5% in the current windows.
Its rule scales the largest increase of a 5-minute attempt, plus one point for
rounding, by the duration:

| Pair | Five-hour window | Weekly window | Waiting time |
| --- | ---: | ---: | ---: |
| 15 min | 21 points | 9 points | 30 min |
| 30 min | 42 points | 18 points | 1 h |
| 60 min | 84 points, capped at 45 | 36 points | 2 h |

These are probably far too high. Native usage did not grow from 2 to 5 minutes,
and rounding alone adds up to 12 points per 60-minute attempt. The rule uses the
longest attempts so far, so the 15-minute pairs will correct the later
estimates. Readings are whole percentages, can lag, and include all other use of
the account, so an increase of 0 to 3 points says little about one attempt. If
the estimates stay this high, the runner pauses until a reset. The weekly window
resets on 2027-01-05. Each attempt took 16 to 52 seconds beyond its wait. The
remaining 18 need 10 h 30 min of waiting, plus pauses.

## Continue the schedule

The private run is in `~/astra-run.c3ppSv` on the maintainer's Mac, and its source in
the worktree `~/astra-source`. Keep that worktree at `469fbf4` until all
30 attempts are done. Any other commit or Codex version holds the run.

```sh
cd ~/astra-source
uv run --locked python -m benchmarks.waiting.astra_schedule status ~/astra-run.c3ppSv
```

Hand off the printed `runner_command` from there. It continues at slot 13 in the
saved order. This status counts correct attempts as `unresolved`, because the
worktree has the original scorer. That does not affect the launches. Export and
score from `main`:

```sh
uv run --locked python -m benchmarks.waiting.astra_schedule export ~/astra-run.c3ppSv benchmarks/waiting/results/astra-persistent/measurements.json
uv run --locked python -m benchmarks.waiting.astra_report --readme benchmarks/waiting/results/astra-persistent/table.md --write
```

<!-- astra-comparison -->

Model gpt-6.3-astra, effort persistent, codex-cli 0.180.0 with app server 0.180.0, walkaway 0.4.3. Harness revision 469fbf47a019f5cdeff581e3a5d56e27ff219112. The [sanitized records](astra-persistent/measurements.json) hold the exact prompts, the order and every number below.

Of 30 scheduled attempts, 12 were made: 12 correct, 0 failed, 0 unresolved. Not made: 18.

## Comparison

| Wait | Native: correct | Walkaway: correct | Native: median requests | Walkaway: median requests | Native: median delay, s | Walkaway: median delay, s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | 3/3 | 3/3 | 5 (3) | 10 (3) | 4.46 (3) | 33.28 (3) |
| 5 min | 3/3 | 3/3 | 5 (3) | 10 (3) | 4.56 (3) | 8.21 (3) |
| 15 min | 0/0 | 0/0 | — (0) | — (0) | — (0) | — (0) |
| 30 min | 0/0 | 0/0 | — (0) | — (0) | — (0) | — (0) |
| 60 min | 0/0 | 0/0 | — (0) | — (0) | — (0) | — (0) |

Attempts count under their assigned condition, whatever the agent did.

- **Correct** is out of all attempts. A correct attempt read the published value and submitted it once, in the original Conversation and without help. This verifies Autonomous continuation. Slots that were not attempted are left out.
- **Median requests** covers every attempt with complete usage, including unsuccessful ones. An agent that stopped early made few requests, so read it next to the correct count.
- **Median delay** covers correct attempts only. It runs from publication of the result to the submission, with no cutoff.
- Parentheses give the attempts in each median. The median of an even number is the mean of the middle two. — means there was none.

## Every attempt

| Attempt | Wait | Pair | Assigned | Outcome | Delay (s) | Requests | Cached input | Uncached input | Total input | Output |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | 2 min | 1 | Walkaway | Correct | 12.23 | 7 | 104,933 | 9,203 | 114,136 | 427 |
| 02 | 2 min | 1 | Native | Correct | 3.91 | 5 | 61,035 | 4,735 | 65,770 | 248 |
| 03 | 2 min | 2 | Walkaway | Correct | 35.16 | 10 | 156,032 | 10,809 | 166,841 | 1,026 |
| 04 | 2 min | 2 | Native | Correct | 5.41 | 5 | 61,098 | 4,752 | 65,850 | 294 |
| 05 | 2 min | 3 | Native | Correct | 4.46 | 6 | 74,351 | 4,856 | 79,207 | 307 |
| 06 | 2 min | 3 | Walkaway | Correct | 33.28 | 13 | 211,534 | 10,241 | 221,775 | 1,372 |
| 07 | 5 min | 1 | Walkaway | Correct | 8.25 | 7 | 104,118 | 8,994 | 113,112 | 428 |
| 08 | 5 min | 1 | Native | Correct | 5.80 | 5 | 61,084 | 4,763 | 65,847 | 276 |
| 09 | 5 min | 2 | Walkaway | Correct | 8.21 | 10 | 156,560 | 11,011 | 167,571 | 1,285 |
| 10 | 5 min | 2 | Native | Correct | 4.41 | 5 | 61,042 | 4,745 | 65,787 | 254 |
| 11 | 5 min | 3 | Walkaway | Correct | 7.86 | 10 | 157,159 | 11,028 | 168,187 | 948 |
| 12 | 5 min | 3 | Native | Correct | 4.56 | 5 | 61,131 | 4,785 | 65,916 | 292 |
| 13 | 15 min | 1 | Native | Not attempted | — | — | — | — | — | — |
| 14 | 15 min | 1 | Walkaway | Not attempted | — | — | — | — | — | — |
| 15 | 15 min | 2 | Walkaway | Not attempted | — | — | — | — | — | — |
| 16 | 15 min | 2 | Native | Not attempted | — | — | — | — | — | — |
| 17 | 15 min | 3 | Walkaway | Not attempted | — | — | — | — | — | — |
| 18 | 15 min | 3 | Native | Not attempted | — | — | — | — | — | — |
| 19 | 30 min | 1 | Native | Not attempted | — | — | — | — | — | — |
| 20 | 30 min | 1 | Walkaway | Not attempted | — | — | — | — | — | — |
| 21 | 30 min | 2 | Walkaway | Not attempted | — | — | — | — | — | — |
| 22 | 30 min | 2 | Native | Not attempted | — | — | — | — | — | — |
| 23 | 30 min | 3 | Walkaway | Not attempted | — | — | — | — | — | — |
| 24 | 30 min | 3 | Native | Not attempted | — | — | — | — | — | — |
| 25 | 60 min | 1 | Walkaway | Not attempted | — | — | — | — | — | — |
| 26 | 60 min | 1 | Native | Not attempted | — | — | — | — | — | — |
| 27 | 60 min | 2 | Walkaway | Not attempted | — | — | — | — | — | — |
| 28 | 60 min | 2 | Native | Not attempted | — | — | — | — | — | — |
| 29 | 60 min | 3 | Walkaway | Not attempted | — | — | — | — | — | — |
| 30 | 60 min | 3 | Native | Not attempted | — | — | — | — | — | — |

Usage covers all turns of the Conversation, including those after Wake-up. Total input is cached plus uncached input. ≥ marks a lower bound from an attempt whose usage record is incomplete. Such an attempt enters no median of requests or tokens, but keeps its outcome and delay.

## How the agents waited

| Attempt | Wait | Pair | Assigned | Handoffs accepted/tried | Between handoff and Wake-up | Wake-up seen | Recovered from a failed handoff | Sleep calls | Slept (s) | Terminal polls | Shell commands |
| --- | --- | --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| 01 | 2 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |
| 02 | 2 min | 1 | Native | — | — | — | — | 0 | 0 | 1 | 3 |
| 03 | 2 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 1 | 9 |
| 04 | 2 min | 2 | Native | — | — | — | — | 0 | 0 | 1 | 3 |
| 05 | 2 min | 3 | Native | — | — | — | — | 0 | 0 | 1 | 3 |
| 06 | 2 min | 3 | Walkaway | 1/1 | kept its turn open, 1 sleeps | Yes | No | 1 | 108 | 1 | 11 |
| 07 | 5 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |
| 08 | 5 min | 1 | Native | — | — | — | — | 0 | 0 | 1 | 3 |
| 09 | 5 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 1 | 9 |
| 10 | 5 min | 2 | Native | — | — | — | — | 0 | 0 | 1 | 3 |
| 11 | 5 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 1 | 9 |
| 12 | 5 min | 3 | Native | — | — | — | — | 0 | 0 | 1 | 3 |

Sleep calls and terminal polls count over the whole attempt. A poll looks at a command that is still running. A script that polls in a loop counts once. Shell commands include starting the work, reading the result and submitting it. More of them can mean that the agent waited with `sleep` or checked files in the shell.

## Pairs

| Wait | Pair | First | Native | Walkaway | Native requests | Walkaway requests | Difference | Native delay (s) | Walkaway delay (s) | Difference (s) |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | 1 | Walkaway | Correct | Correct | 5 | 7 | +2 | 3.91 | 12.23 | +8.32 |
| 2 min | 2 | Walkaway | Correct | Correct | 5 | 10 | +5 | 5.41 | 35.16 | +29.75 |
| 2 min | 3 | Native | Correct | Correct | 6 | 13 | +7 | 4.46 | 33.28 | +28.82 |
| 5 min | 1 | Walkaway | Correct | Correct | 5 | 7 | +2 | 5.80 | 8.25 | +2.44 |
| 5 min | 2 | Walkaway | Correct | Correct | 5 | 10 | +5 | 4.41 | 8.21 | +3.80 |
| 5 min | 3 | Walkaway | Correct | Correct | 5 | 10 | +5 | 4.56 | 7.86 | +3.29 |
| 15 min | 1 | Native | Not attempted | Not attempted | — | — | — | — | — | — |
| 15 min | 2 | Walkaway | Not attempted | Not attempted | — | — | — | — | — | — |
| 15 min | 3 | Walkaway | Not attempted | Not attempted | — | — | — | — | — | — |
| 30 min | 1 | Native | Not attempted | Not attempted | — | — | — | — | — | — |
| 30 min | 2 | Walkaway | Not attempted | Not attempted | — | — | — | — | — | — |
| 30 min | 3 | Walkaway | Not attempted | Not attempted | — | — | — | — | — | — |
| 60 min | 1 | Walkaway | Not attempted | Not attempted | — | — | — | — | — | — |
| 60 min | 2 | Walkaway | Not attempted | Not attempted | — | — | — | — | — | — |
| 60 min | 3 | Walkaway | Not attempted | Not attempted | — | — | — | — | — | — |

Differences are Walkaway minus native, so a negative one means that Walkaway used fewer requests or answered sooner. A difference in requests needs complete usage on both sides, whatever the outcome. A difference in delay needs two correct attempts.

## Usage per attempt and per correct completion

| Wait | Assigned | Attempts | Correct | Requests | Cached input | Uncached input | Total input | Output | Median tokens per attempt | Tokens per correct completion |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | Native | 3 | 3 | 16 | 196,484 | 14,343 | 210,827 | 849 | 66,144 (3) | 70,559 |
| 2 min | Walkaway | 3 | 3 | 30 | 472,499 | 30,253 | 502,752 | 2,825 | 167,867 (3) | 168,526 |
| 5 min | Native | 3 | 3 | 15 | 183,257 | 14,293 | 197,550 | 822 | 66,123 (3) | 66,124 |
| 5 min | Walkaway | 3 | 3 | 27 | 417,837 | 31,033 | 448,870 | 2,661 | 168,856 (3) | 150,510 |
| 15 min | Native | 0 | 0 | — | — | — | — | — | — (0) | — |
| 15 min | Walkaway | 0 | 0 | — | — | — | — | — | — (0) | — |
| 30 min | Native | 0 | 0 | — | — | — | — | — | — (0) | — |
| 30 min | Walkaway | 0 | 0 | — | — | — | — | — | — (0) | — |
| 60 min | Native | 0 | 0 | — | — | — | — | — | — (0) | — |
| 60 min | Walkaway | 0 | 0 | — | — | — | — | — | — (0) | — |

Sums cover all attempts of a group, including unsuccessful ones and the lower bounds of incomplete ones. Tokens are total input plus output. The median describes one attempt with complete usage, with their number in parentheses. Tokens per correct completion divide the tokens of all attempts by the correct ones, so failures make each completion dearer. It is — without a correct attempt.

## Interruptions and changes

None.

## Subscription readings

| Attempt | Wait | Pair | Assigned | Five-hour window | Weekly window |
| --- | --- | --- | --- | ---: | ---: |
| 01 | 2 min | 1 | Walkaway | 0% → 1% | 57% → 57% |
| 02 | 2 min | 1 | Native | 1% → 1% | 57% → 57% |
| 03 | 2 min | 2 | Walkaway | 1% → 2% | 57% → 57% |
| 04 | 2 min | 2 | Native | 2% → 3% | 57% → 57% |
| 05 | 2 min | 3 | Native | 3% → 3% | 57% → 58% |
| 06 | 2 min | 3 | Walkaway | 3% → 4% | 58% → 58% |
| 07 | 5 min | 1 | Walkaway | 4% → 5% | 58% → 58% |
| 08 | 5 min | 1 | Native | 5% → 7% | 58% → 58% |
| 09 | 5 min | 2 | Walkaway | 7% → 8% | 58% → 58% |
| 10 | 5 min | 2 | Native | 8% → 9% | 58% → 59% |
| 11 | 5 min | 3 | Walkaway | 9% → 12% | 59% → 59% |
| 12 | 5 min | 3 | Native | 12% → 12% | 59% → 59% |

Context only. The account reports whole percentages before and after an attempt. They include other work, can lag and can reset in between, so they do not measure what an attempt cost.

## Check these numbers

From the root of a clone, offline and without an account:

```sh
uv run --locked python -m benchmarks.waiting.astra_report
```

It fails if this page or the README differs from the records. Name other files with `--records`, `--report` and `--readme`.

<!-- /astra-comparison -->
