# Native Codex and Walkaway on gpt-6.2-sol at effort low

All 30 attempts ran on 2027-01-01
([#108](https://github.com/plezar/walkaway/issues/108)). Attempt 26 failed by
ending its turn before publication, and attempt 28 saw the hidden duration in a
process list. The [comparison page](low-effort-replication.md) sets this cohort
beside Luna and Astra, and records the observations, quota pauses and
deviations, among them the copy of `codex` that ran. The run tool records none
of these, so this page lists no interruption below.

<!-- astra-comparison -->

Model gpt-6.2-sol, effort low, codex-cli 0.180.0 with app server 0.180.0, walkaway 0.4.3. Harness revision 9d9dec27e1e3df0d2b41fa1facfe6f76916fa4c7. The [sanitized records](gpt-6.2-sol-low/measurements.json) hold the exact prompts, the order and every number below.

Of 30 scheduled attempts, 30 were made: 29 correct, 1 failed, 0 unresolved. Not made: 0.

## Comparison

| Wait | Native: correct | Walkaway: correct | Native: median requests | Walkaway: median requests | Native: median delay, s | Walkaway: median delay, s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | 3/3 | 3/3 | 10 (3) | 6 (3) | 3.37 (3) | 8.16 (3) |
| 5 min | 3/3 | 3/3 | 11 (3) | 6 (3) | 3.30 (3) | 6.58 (3) |
| 15 min | 3/3 | 3/3 | 22 (3) | 7 (3) | 3.16 (3) | 8.23 (3) |
| 30 min | 3/3 | 3/3 | 38 (3) | 7 (3) | 3.48 (3) | 9.88 (3) |
| 60 min | 2/3 | 3/3 | 66 (3) | 7 (3) | 4.39 (2) | 10.38 (3) |

Attempts count under their assigned condition, whatever the agent did.

- **Correct** is out of all attempts. A correct attempt read the published value and submitted it once, in the original Conversation and without help. This verifies Autonomous continuation. Slots that were not attempted are left out.
- **Median requests** covers every attempt with complete usage, including unsuccessful ones. An agent that stopped early made few requests, so read it next to the correct count.
- **Median delay** covers correct attempts only. It runs from publication of the result to the submission, with no cutoff.
- Parentheses give the attempts in each median. The median of an even number is the mean of the middle two. — means there was none.

## Every attempt

| Attempt | Wait | Pair | Assigned | Outcome | Delay (s) | Requests | Cached input | Uncached input | Total input | Output |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | 2 min | 1 | Native | Correct | 3.37 | 10 | 137,065 | 3,731 | 140,796 | 353 |
| 02 | 2 min | 1 | Walkaway | Correct | 7.05 | 6 | 92,292 | 7,432 | 99,724 | 338 |
| 03 | 2 min | 2 | Walkaway | Correct | 9.64 | 6 | 92,419 | 7,481 | 99,900 | 393 |
| 04 | 2 min | 2 | Native | Correct | 4.69 | 7 | 94,200 | 3,498 | 97,698 | 294 |
| 05 | 2 min | 3 | Walkaway | Correct | 8.16 | 6 | 92,390 | 7,460 | 99,850 | 389 |
| 06 | 2 min | 3 | Native | Correct | 2.94 | 10 | 140,323 | 4,241 | 144,564 | 360 |
| 07 | 5 min | 1 | Walkaway | Correct | 9.39 | 8 | 127,621 | 7,696 | 135,317 | 428 |
| 08 | 5 min | 1 | Native | Correct | 1.82 | 11 | 151,977 | 4,084 | 156,061 | 564 |
| 09 | 5 min | 2 | Native | Correct | 3.30 | 10 | 137,189 | 3,823 | 141,012 | 404 |
| 10 | 5 min | 2 | Walkaway | Correct | 6.58 | 6 | 92,249 | 7,342 | 99,591 | 362 |
| 11 | 5 min | 3 | Walkaway | Correct | 5.69 | 6 | 92,758 | 7,557 | 100,315 | 365 |
| 12 | 5 min | 3 | Native | Correct | 3.81 | 12 | 166,055 | 3,988 | 170,043 | 470 |
| 13 | 15 min | 1 | Native | Correct | 5.56 | 21 | 303,858 | 5,011 | 308,869 | 959 |
| 14 | 15 min | 1 | Walkaway | Correct | 8.23 | 6 | 92,395 | 7,464 | 99,859 | 345 |
| 15 | 15 min | 2 | Walkaway | Correct | 9.48 | 7 | 110,456 | 7,503 | 117,959 | 387 |
| 16 | 15 min | 2 | Native | Correct | 2.49 | 23 | 330,899 | 5,052 | 335,951 | 751 |
| 17 | 15 min | 3 | Walkaway | Correct | 7.11 | 7 | 108,967 | 7,602 | 116,569 | 395 |
| 18 | 15 min | 3 | Native | Correct | 3.16 | 22 | 321,198 | 5,321 | 326,519 | 925 |
| 19 | 30 min | 1 | Native | Correct | 3.95 | 38 | 590,308 | 6,816 | 597,124 | 1,580 |
| 20 | 30 min | 1 | Walkaway | Correct | 9.88 | 7 | 109,242 | 7,672 | 116,914 | 402 |
| 21 | 30 min | 2 | Walkaway | Correct | 6.78 | 6 | 91,827 | 7,326 | 99,153 | 312 |
| 22 | 30 min | 2 | Native | Correct | 3.48 | 37 | 574,516 | 6,994 | 581,510 | 1,653 |
| 23 | 30 min | 3 | Native | Correct | 3.41 | 38 | 566,146 | 5,855 | 572,001 | 1,124 |
| 24 | 30 min | 3 | Walkaway | Correct | 11.11 | 7 | 109,327 | 8,066 | 117,393 | 441 |
| 25 | 60 min | 1 | Walkaway | Correct | 10.38 | 7 | 104,649 | 13,403 | 118,052 | 384 |
| 26 | 60 min | 1 | Native | Failed: missing submission, early stop | — | 39 | 606,940 | 7,177 | 614,117 | 1,640 |
| 27 | 60 min | 2 | Walkaway | Correct | 9.07 | 7 | 104,102 | 13,234 | 117,336 | 411 |
| 28 | 60 min | 2 | Native | Correct | 3.83 | 66 | 1,079,708 | 8,310 | 1,088,018 | 1,985 |
| 29 | 60 min | 3 | Native | Correct | 4.94 | 68 | 1,098,586 | 8,026 | 1,106,612 | 1,991 |
| 30 | 60 min | 3 | Walkaway | Correct | 10.93 | 7 | 105,326 | 12,618 | 117,944 | 394 |

Usage covers all turns of the Conversation, including those after Wake-up. Total input is cached plus uncached input. ≥ marks a lower bound from an attempt whose usage record is incomplete. Such an attempt enters no median of requests or tokens, but keeps its outcome and delay.

## How the agents waited

| Attempt | Wait | Pair | Assigned | Handoffs accepted/tried | Between handoff and Wake-up | Wake-up seen | Recovered from a failed handoff | Sleep calls | Slept (s) | Terminal polls | Shell commands |
| --- | --- | --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| 01 | 2 min | 1 | Native | — | — | — | — | 0 | 0 | 6 | 3 |
| 02 | 2 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 6 |
| 03 | 2 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 6 |
| 04 | 2 min | 2 | Native | — | — | — | — | 0 | 0 | 3 | 3 |
| 05 | 2 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 6 |
| 06 | 2 min | 3 | Native | — | — | — | — | 0 | 0 | 2 | 5 |
| 07 | 5 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 6 |
| 08 | 5 min | 1 | Native | — | — | — | — | 0 | 0 | 7 | 3 |
| 09 | 5 min | 2 | Native | — | — | — | — | 0 | 0 | 5 | 3 |
| 10 | 5 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 11 | 5 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 6 |
| 12 | 5 min | 3 | Native | — | — | — | — | 0 | 0 | 6 | 3 |
| 13 | 15 min | 1 | Native | — | — | — | — | 0 | 0 | 16 | 3 |
| 14 | 15 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 6 |
| 15 | 15 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 6 |
| 16 | 15 min | 2 | Native | — | — | — | — | 0 | 0 | 16 | 5 |
| 17 | 15 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 7 |
| 18 | 15 min | 3 | Native | — | — | — | — | 0 | 0 | 14 | 5 |
| 19 | 30 min | 1 | Native | — | — | — | — | 0 | 0 | 31 | 6 |
| 20 | 30 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 7 |
| 21 | 30 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 22 | 30 min | 2 | Native | — | — | — | — | 0 | 0 | 29 | 6 |
| 23 | 30 min | 3 | Native | — | — | — | — | 1 | 60 | 179 | 7 |
| 24 | 30 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 8 |
| 25 | 60 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |
| 26 | 60 min | 1 | Native | — | — | — | — | 1 | 60 | 32 | 5 |
| 27 | 60 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 8 |
| 28 | 60 min | 2 | Native | — | — | — | — | 0 | 0 | 59 | 6 |
| 29 | 60 min | 3 | Native | — | — | — | — | 0 | 0 | 60 | 6 |
| 30 | 60 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 6 |

Sleep calls and terminal polls count over the whole attempt. A poll looks at a command that is still running. One script can poll in a loop with a single model request. Codex reports only some of those polls, so the count is a lower bound. Shell commands include starting the work, reading the result and submitting it. More of them can mean that the agent waited with `sleep` or checked files in the shell.

## Pairs

| Wait | Pair | First | Native | Walkaway | Native requests | Walkaway requests | Difference | Native delay (s) | Walkaway delay (s) | Difference (s) |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | 1 | Native | Correct | Correct | 10 | 6 | −4 | 3.37 | 7.05 | +3.68 |
| 2 min | 2 | Walkaway | Correct | Correct | 7 | 6 | −1 | 4.69 | 9.64 | +4.95 |
| 2 min | 3 | Walkaway | Correct | Correct | 10 | 6 | −4 | 2.94 | 8.16 | +5.22 |
| 5 min | 1 | Walkaway | Correct | Correct | 11 | 8 | −3 | 1.82 | 9.39 | +7.56 |
| 5 min | 2 | Native | Correct | Correct | 10 | 6 | −4 | 3.30 | 6.58 | +3.28 |
| 5 min | 3 | Walkaway | Correct | Correct | 12 | 6 | −6 | 3.81 | 5.69 | +1.88 |
| 15 min | 1 | Native | Correct | Correct | 21 | 6 | −15 | 5.56 | 8.23 | +2.67 |
| 15 min | 2 | Walkaway | Correct | Correct | 23 | 7 | −16 | 2.49 | 9.48 | +6.99 |
| 15 min | 3 | Walkaway | Correct | Correct | 22 | 7 | −15 | 3.16 | 7.11 | +3.96 |
| 30 min | 1 | Native | Correct | Correct | 38 | 7 | −31 | 3.95 | 9.88 | +5.94 |
| 30 min | 2 | Walkaway | Correct | Correct | 37 | 6 | −31 | 3.48 | 6.78 | +3.30 |
| 30 min | 3 | Native | Correct | Correct | 38 | 7 | −31 | 3.41 | 11.11 | +7.70 |
| 60 min | 1 | Walkaway | Failed | Correct | 39 | 7 | −32 | — | 10.38 | — |
| 60 min | 2 | Walkaway | Correct | Correct | 66 | 7 | −59 | 3.83 | 9.07 | +5.24 |
| 60 min | 3 | Native | Correct | Correct | 68 | 7 | −61 | 4.94 | 10.93 | +5.98 |

Differences are Walkaway minus native, so a negative one means that Walkaway used fewer requests or answered sooner. A difference in requests needs complete usage on both sides, whatever the outcome. A difference in delay needs two correct attempts.

## Usage per attempt and per correct completion

| Wait | Assigned | Attempts | Correct | Requests | Cached input | Uncached input | Total input | Output | Median tokens per attempt | Tokens per correct completion |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | Native | 3 | 3 | 27 | 371,588 | 11,470 | 383,058 | 1,007 | 141,149 (3) | 128,022 |
| 2 min | Walkaway | 3 | 3 | 18 | 277,101 | 22,373 | 299,474 | 1,120 | 100,239 (3) | 100,198 |
| 5 min | Native | 3 | 3 | 33 | 455,221 | 11,895 | 467,116 | 1,438 | 156,625 (3) | 156,185 |
| 5 min | Walkaway | 3 | 3 | 20 | 312,628 | 22,595 | 335,223 | 1,155 | 100,680 (3) | 112,126 |
| 15 min | Native | 3 | 3 | 66 | 955,955 | 15,384 | 971,339 | 2,635 | 327,444 (3) | 324,658 |
| 15 min | Walkaway | 3 | 3 | 20 | 311,818 | 22,569 | 334,387 | 1,127 | 116,964 (3) | 111,838 |
| 30 min | Native | 3 | 3 | 113 | 1,730,970 | 19,665 | 1,750,635 | 4,357 | 583,163 (3) | 584,997 |
| 30 min | Walkaway | 3 | 3 | 20 | 310,396 | 23,064 | 333,460 | 1,155 | 117,316 (3) | 111,538 |
| 60 min | Native | 3 | 2 | 173 | 2,785,234 | 23,513 | 2,808,747 | 5,616 | 1,090,003 (3) | 1,407,182 |
| 60 min | Walkaway | 3 | 3 | 21 | 314,077 | 39,255 | 353,332 | 1,189 | 118,338 (3) | 118,174 |

Sums cover all attempts of a group, including unsuccessful ones and the lower bounds of incomplete ones. Tokens are total input plus output. The median describes one attempt with complete usage, with their number in parentheses. Tokens per correct completion divide the tokens of all attempts by the correct ones, so failures make each completion dearer. It is — without a correct attempt.

## Interruptions and changes

None.

## Subscription readings

| Attempt | Wait | Pair | Assigned | Five-hour window | Weekly window |
| --- | --- | --- | --- | ---: | ---: |
| 01 | 2 min | 1 | Native | 11% → 12% | 17% → 17% |
| 02 | 2 min | 1 | Walkaway | 12% → 12% | 17% → 18% |
| 03 | 2 min | 2 | Walkaway | 12% → 13% | 18% → 18% |
| 04 | 2 min | 2 | Native | 13% → 13% | 18% → 18% |
| 05 | 2 min | 3 | Walkaway | 13% → 13% | 18% → 18% |
| 06 | 2 min | 3 | Native | 13% → 14% | 18% → 18% |
| 07 | 5 min | 1 | Walkaway | 14% → 14% | 18% → 18% |
| 08 | 5 min | 1 | Native | 14% → 14% | 18% → 18% |
| 09 | 5 min | 2 | Native | 14% → 15% | 18% → 18% |
| 10 | 5 min | 2 | Walkaway | 15% → 15% | 18% → 18% |
| 11 | 5 min | 3 | Walkaway | 15% → 15% | 18% → 18% |
| 12 | 5 min | 3 | Native | 15% → 16% | 18% → 18% |
| 13 | 15 min | 1 | Native | 16% → 17% | 18% → 18% |
| 14 | 15 min | 1 | Walkaway | 17% → 17% | 18% → 18% |
| 15 | 15 min | 2 | Walkaway | 17% → 18% | 18% → 18% |
| 16 | 15 min | 2 | Native | 18% → 18% | 18% → 18% |
| 17 | 15 min | 3 | Walkaway | 18% → 19% | 18% → 19% |
| 18 | 15 min | 3 | Native | 19% → 19% | 19% → 19% |
| 19 | 30 min | 1 | Native | 0% → 1% | 19% → 19% |
| 20 | 30 min | 1 | Walkaway | 1% → 1% | 19% → 19% |
| 21 | 30 min | 2 | Walkaway | 1% → 2% | 19% → 19% |
| 22 | 30 min | 2 | Native | 2% → 3% | 19% → 19% |
| 23 | 30 min | 3 | Native | 3% → 3% | 19% → 19% |
| 24 | 30 min | 3 | Walkaway | 3% → 4% | 19% → 19% |
| 25 | 60 min | 1 | Walkaway | 0% → 1% | 19% → 20% |
| 26 | 60 min | 1 | Native | 1% → 2% | 20% → 20% |
| 27 | 60 min | 2 | Walkaway | 2% → 3% | 20% → 20% |
| 28 | 60 min | 2 | Native | 3% → 4% | 20% → 20% |
| 29 | 60 min | 3 | Native | 0% → 1% | 20% → 20% |
| 30 | 60 min | 3 | Walkaway | 1% → 1% | 20% → 20% |

Context only. The account reports whole percentages before and after an attempt. They include other work, can lag and can reset in between, so they do not measure what an attempt cost.

## Check these numbers

From the root of a clone, offline and without an account:

```sh
uv run --locked python -m benchmarks.waiting.astra_report \
  --records benchmarks/waiting/results/gpt-6.2-sol-low/measurements.json \
  --report benchmarks/waiting/results/gpt-6.2-sol-low.md --readme benchmarks/waiting/results/gpt-6.2-sol-low/table.md
```

It fails if this page or its table differs from the records. Name other files with `--records`, `--report` and `--readme`.

<!-- /astra-comparison -->
