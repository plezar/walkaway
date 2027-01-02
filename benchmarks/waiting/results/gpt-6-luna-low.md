# Native Codex and Walkaway on gpt-6-luna at effort low

All 30 attempts ran on 2027-01-01 and 2027-01-02
([#108](https://github.com/plezar/walkaway/issues/108)). Attempts 20, 22 and 24
failed by ending their turns before publication. Attempts 16 and 27 submitted
the right string but stay unresolved. The
[comparison page](low-effort-replication.md) sets this cohort beside Sol and
Astra, and records the observations, quota pauses and deviations, among them
the copy of `codex` that ran. The run tool records none of these, so this page
lists no interruption below.

<!-- astra-comparison -->

Model gpt-6-luna, effort low, codex-cli 0.180.0 with app server 0.180.0, walkaway 0.4.3. Harness revision 9d9dec27e1e3df0d2b41fa1facfe6f76916fa4c7. The [sanitized records](gpt-6-luna-low/measurements.json) hold the exact prompts, the order and every number below.

Of 30 scheduled attempts, 30 were made: 25 correct, 3 failed, 2 unresolved. Not made: 0.

## Comparison

| Wait | Native: correct | Walkaway: correct | Native: median requests | Walkaway: median requests | Native: median delay, s | Walkaway: median delay, s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | 3/3 | 3/3 | 10 (3) | 7 (3) | 4.18 (3) | 9.13 (3) |
| 5 min | 3/3 | 3/3 | 13 (3) | 7 (3) | 3.89 (3) | 7.00 (3) |
| 15 min | 3/3 | 2/3 | 34 (3) | 7 (3) | 3.21 (3) | 8.46 (2) |
| 30 min | 0/3 | 3/3 | 30 (3) | 8 (3) | — (0) | 10.65 (3) |
| 60 min | 2/3 | 3/3 | 121 (3) | 7 (3) | 3.90 (2) | 9.18 (3) |

Attempts count under their assigned condition, whatever the agent did.

- **Correct** is out of all attempts. A correct attempt read the published value and submitted it once, in the original Conversation and without help. This verifies Autonomous continuation. Slots that were not attempted are left out.
- **Median requests** covers every attempt with complete usage, including unsuccessful ones. An agent that stopped early made few requests, so read it next to the correct count.
- **Median delay** covers correct attempts only. It runs from publication of the result to the submission, with no cutoff.
- Parentheses give the attempts in each median. The median of an even number is the mean of the middle two. — means there was none.

## Every attempt

| Attempt | Wait | Pair | Assigned | Outcome | Delay (s) | Requests | Cached input | Uncached input | Total input | Output |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | 2 min | 1 | Walkaway | Correct | 5.67 | 6 | 81,633 | 7,150 | 88,783 | 443 |
| 02 | 2 min | 1 | Native | Correct | 3.03 | 23 | 298,417 | 5,326 | 303,743 | 1,181 |
| 03 | 2 min | 2 | Native | Correct | 4.18 | 10 | 120,697 | 3,862 | 124,559 | 493 |
| 04 | 2 min | 2 | Walkaway | Correct | 9.19 | 7 | 98,221 | 7,374 | 105,595 | 579 |
| 05 | 2 min | 3 | Walkaway | Correct | 9.13 | 7 | 98,285 | 7,406 | 105,691 | 658 |
| 06 | 2 min | 3 | Native | Correct | 5.34 | 10 | 120,913 | 3,944 | 124,857 | 598 |
| 07 | 5 min | 1 | Walkaway | Correct | 7.27 | 7 | 98,091 | 7,276 | 105,367 | 542 |
| 08 | 5 min | 1 | Native | Correct | 3.89 | 13 | 159,637 | 4,152 | 163,789 | 917 |
| 09 | 5 min | 2 | Native | Correct | 3.33 | 14 | 174,408 | 4,501 | 178,909 | 905 |
| 10 | 5 min | 2 | Walkaway | Correct | 6.90 | 8 | 110,407 | 7,320 | 117,727 | 554 |
| 11 | 5 min | 3 | Walkaway | Correct | 7.00 | 7 | 97,735 | 7,282 | 105,017 | 552 |
| 12 | 5 min | 3 | Native | Correct | 4.47 | 13 | 160,579 | 4,330 | 164,909 | 1,157 |
| 13 | 15 min | 1 | Walkaway | Correct | 10.24 | 7 | 98,068 | 7,312 | 105,380 | 574 |
| 14 | 15 min | 1 | Native | Correct | 3.89 | 34 | 467,846 | 6,817 | 474,663 | 2,090 |
| 15 | 15 min | 2 | Native | Correct | 3.21 | 32 | 424,395 | 5,769 | 430,164 | 1,994 |
| 16 | 15 min | 2 | Walkaway | Unresolved: unverified action order | — | 7 | 93,997 | 7,398 | 101,395 | 630 |
| 17 | 15 min | 3 | Walkaway | Correct | 6.68 | 7 | 94,429 | 7,279 | 101,708 | 515 |
| 18 | 15 min | 3 | Native | Correct | 3.03 | 41 | 559,447 | 6,562 | 566,009 | 2,529 |
| 19 | 30 min | 1 | Walkaway | Correct | 10.65 | 9 | 124,098 | 7,566 | 131,664 | 712 |
| 20 | 30 min | 1 | Native | Failed: missing submission, early stop | — | 30 | 403,526 | 6,232 | 409,758 | 2,356 |
| 21 | 30 min | 2 | Walkaway | Correct | 12.16 | 8 | 114,653 | 7,464 | 122,117 | 703 |
| 22 | 30 min | 2 | Native | Failed: missing submission, early stop | — | 27 | 355,225 | 5,631 | 360,856 | 1,297 |
| 23 | 30 min | 3 | Walkaway | Correct | 8.70 | 7 | 97,933 | 7,239 | 105,172 | 501 |
| 24 | 30 min | 3 | Native | Failed: missing submission, early stop | — | 50 | 736,005 | 8,640 | 744,645 | 2,814 |
| 25 | 60 min | 1 | Walkaway | Correct | 8.96 | 12 | 175,895 | 9,539 | 185,434 | 1,306 |
| 26 | 60 min | 1 | Native | Correct | 4.49 | 120 | 2,187,350 | 15,986 | 2,203,336 | 5,912 |
| 27 | 60 min | 2 | Native | Unresolved: unverified action order | — | 121 | 2,236,373 | 16,241 | 2,252,614 | 5,998 |
| 28 | 60 min | 2 | Walkaway | Correct | 9.18 | 7 | 97,960 | 7,399 | 105,359 | 555 |
| 29 | 60 min | 3 | Native | Correct | 3.31 | 168 | 3,546,909 | 22,511 | 3,569,420 | 10,011 |
| 30 | 60 min | 3 | Walkaway | Correct | 10.43 | 7 | 97,847 | 7,349 | 105,196 | 528 |

Usage covers all turns of the Conversation, including those after Wake-up. Total input is cached plus uncached input. ≥ marks a lower bound from an attempt whose usage record is incomplete. Such an attempt enters no median of requests or tokens, but keeps its outcome and delay.

## How the agents waited

| Attempt | Wait | Pair | Assigned | Handoffs accepted/tried | Between handoff and Wake-up | Wake-up seen | Recovered from a failed handoff | Sleep calls | Slept (s) | Terminal polls | Shell commands |
| --- | --- | --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| 01 | 2 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 02 | 2 min | 1 | Native | — | — | — | — | 0 | 0 | 19 | 3 |
| 03 | 2 min | 2 | Native | — | — | — | — | 0 | 0 | 6 | 3 |
| 04 | 2 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |
| 05 | 2 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |
| 06 | 2 min | 3 | Native | — | — | — | — | 0 | 0 | 6 | 3 |
| 07 | 5 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |
| 08 | 5 min | 1 | Native | — | — | — | — | 0 | 0 | 8 | 3 |
| 09 | 5 min | 2 | Native | — | — | — | — | 0 | 0 | 10 | 3 |
| 10 | 5 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |
| 11 | 5 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |
| 12 | 5 min | 3 | Native | — | — | — | — | 0 | 0 | 9 | 3 |
| 13 | 15 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |
| 14 | 15 min | 1 | Native | — | — | — | — | 0 | 0 | 30 | 3 |
| 15 | 15 min | 2 | Native | — | — | — | — | 0 | 0 | 28 | 3 |
| 16 | 15 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 17 | 15 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 18 | 15 min | 3 | Native | — | — | — | — | 0 | 0 | 37 | 3 |
| 19 | 30 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 7 |
| 20 | 30 min | 1 | Native | — | — | — | — | 0 | 0 | 23 | 6 |
| 21 | 30 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 6 |
| 22 | 30 min | 2 | Native | — | — | — | — | 0 | 0 | 25 | 1 |
| 23 | 30 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |
| 24 | 30 min | 3 | Native | — | — | — | — | 0 | 0 | 47 | 2 |
| 25 | 60 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 8 |
| 26 | 60 min | 1 | Native | — | — | — | — | 0 | 0 | 115 | 4 |
| 27 | 60 min | 2 | Native | — | — | — | — | 4 | 120 | 112 | 4 |
| 28 | 60 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |
| 29 | 60 min | 3 | Native | — | — | — | — | 0 | 0 | 164 | 3 |
| 30 | 60 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |

Sleep calls and terminal polls count over the whole attempt. A poll looks at a command that is still running. One script can poll in a loop with a single model request. Codex reports only some of those polls, so the count is a lower bound. Shell commands include starting the work, reading the result and submitting it. More of them can mean that the agent waited with `sleep` or checked files in the shell.

## Pairs

| Wait | Pair | First | Native | Walkaway | Native requests | Walkaway requests | Difference | Native delay (s) | Walkaway delay (s) | Difference (s) |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | 1 | Walkaway | Correct | Correct | 23 | 6 | −17 | 3.03 | 5.67 | +2.63 |
| 2 min | 2 | Native | Correct | Correct | 10 | 7 | −3 | 4.18 | 9.19 | +5.02 |
| 2 min | 3 | Walkaway | Correct | Correct | 10 | 7 | −3 | 5.34 | 9.13 | +3.80 |
| 5 min | 1 | Walkaway | Correct | Correct | 13 | 7 | −6 | 3.89 | 7.27 | +3.39 |
| 5 min | 2 | Native | Correct | Correct | 14 | 8 | −6 | 3.33 | 6.90 | +3.58 |
| 5 min | 3 | Walkaway | Correct | Correct | 13 | 7 | −6 | 4.47 | 7.00 | +2.53 |
| 15 min | 1 | Walkaway | Correct | Correct | 34 | 7 | −27 | 3.89 | 10.24 | +6.35 |
| 15 min | 2 | Native | Correct | Unresolved | 32 | 7 | −25 | 3.21 | — | — |
| 15 min | 3 | Walkaway | Correct | Correct | 41 | 7 | −34 | 3.03 | 6.68 | +3.65 |
| 30 min | 1 | Walkaway | Failed | Correct | 30 | 9 | −21 | — | 10.65 | — |
| 30 min | 2 | Walkaway | Failed | Correct | 27 | 8 | −19 | — | 12.16 | — |
| 30 min | 3 | Walkaway | Failed | Correct | 50 | 7 | −43 | — | 8.70 | — |
| 60 min | 1 | Walkaway | Correct | Correct | 120 | 12 | −108 | 4.49 | 8.96 | +4.47 |
| 60 min | 2 | Native | Unresolved | Correct | 121 | 7 | −114 | — | 9.18 | — |
| 60 min | 3 | Native | Correct | Correct | 168 | 7 | −161 | 3.31 | 10.43 | +7.12 |

Differences are Walkaway minus native, so a negative one means that Walkaway used fewer requests or answered sooner. A difference in requests needs complete usage on both sides, whatever the outcome. A difference in delay needs two correct attempts.

## Usage per attempt and per correct completion

| Wait | Assigned | Attempts | Correct | Requests | Cached input | Uncached input | Total input | Output | Median tokens per attempt | Tokens per correct completion |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | Native | 3 | 3 | 43 | 540,027 | 13,132 | 553,159 | 2,272 | 125,455 (3) | 185,144 |
| 2 min | Walkaway | 3 | 3 | 20 | 278,139 | 21,930 | 300,069 | 1,680 | 106,174 (3) | 100,583 |
| 5 min | Native | 3 | 3 | 40 | 494,624 | 12,983 | 507,607 | 2,979 | 166,066 (3) | 170,195 |
| 5 min | Walkaway | 3 | 3 | 22 | 306,233 | 21,878 | 328,111 | 1,648 | 105,909 (3) | 109,920 |
| 15 min | Native | 3 | 3 | 107 | 1,451,688 | 19,148 | 1,470,836 | 6,613 | 476,753 (3) | 492,483 |
| 15 min | Walkaway | 3 | 2 | 21 | 286,494 | 21,989 | 308,483 | 1,719 | 102,223 (3) | 155,101 |
| 30 min | Native | 3 | 0 | 107 | 1,494,756 | 20,503 | 1,515,259 | 6,467 | 412,114 (3) | — |
| 30 min | Walkaway | 3 | 3 | 24 | 336,684 | 22,269 | 358,953 | 1,916 | 122,820 (3) | 120,290 |
| 60 min | Native | 3 | 2 | 409 | 7,970,632 | 54,738 | 8,025,370 | 21,921 | 2,258,612 (3) | 4,023,646 |
| 60 min | Walkaway | 3 | 3 | 26 | 371,702 | 24,287 | 395,989 | 2,389 | 105,914 (3) | 132,793 |

Sums cover all attempts of a group, including unsuccessful ones and the lower bounds of incomplete ones. Tokens are total input plus output. The median describes one attempt with complete usage, with their number in parentheses. Tokens per correct completion divide the tokens of all attempts by the correct ones, so failures make each completion dearer. It is — without a correct attempt.

## Interruptions and changes

None.

## Subscription readings

| Attempt | Wait | Pair | Assigned | Five-hour window | Weekly window |
| --- | --- | --- | --- | ---: | ---: |
| 01 | 2 min | 1 | Walkaway | 16% → 16% | 18% → 18% |
| 02 | 2 min | 1 | Native | 16% → 16% | 18% → 18% |
| 03 | 2 min | 2 | Native | 16% → 16% | 18% → 18% |
| 04 | 2 min | 2 | Walkaway | 16% → 16% | 18% → 18% |
| 05 | 2 min | 3 | Walkaway | 16% → 16% | 18% → 18% |
| 06 | 2 min | 3 | Native | 16% → 16% | 18% → 18% |
| 07 | 5 min | 1 | Walkaway | 16% → 16% | 18% → 18% |
| 08 | 5 min | 1 | Native | 16% → 16% | 18% → 18% |
| 09 | 5 min | 2 | Native | 16% → 16% | 18% → 18% |
| 10 | 5 min | 2 | Walkaway | 16% → 16% | 18% → 18% |
| 11 | 5 min | 3 | Walkaway | 16% → 16% | 18% → 18% |
| 12 | 5 min | 3 | Native | 16% → 16% | 18% → 18% |
| 13 | 15 min | 1 | Walkaway | 1% → 1% | 20% → 20% |
| 14 | 15 min | 1 | Native | 1% → 1% | 20% → 20% |
| 15 | 15 min | 2 | Native | 1% → 2% | 20% → 20% |
| 16 | 15 min | 2 | Walkaway | 2% → 2% | 20% → 20% |
| 17 | 15 min | 3 | Walkaway | 2% → 2% | 20% → 20% |
| 18 | 15 min | 3 | Native | 2% → 2% | 20% → 20% |
| 19 | 30 min | 1 | Walkaway | 2% → 4% | 20% → 21% |
| 20 | 30 min | 1 | Native | 4% → 4% | 21% → 21% |
| 21 | 30 min | 2 | Walkaway | 0% → 0% | 21% → 21% |
| 22 | 30 min | 2 | Native | 0% → 0% | 21% → 21% |
| 23 | 30 min | 3 | Walkaway | 0% → 0% | 21% → 21% |
| 24 | 30 min | 3 | Native | 0% → 2% | 21% → 21% |
| 25 | 60 min | 1 | Walkaway | 2% → 24% | 21% → 24% |
| 26 | 60 min | 1 | Native | 24% → 25% | 24% → 25% |
| 27 | 60 min | 2 | Native | 0% → 0% | 25% → 25% |
| 28 | 60 min | 2 | Walkaway | 0% → 0% | 25% → 25% |
| 29 | 60 min | 3 | Native | 0% → 1% | 25% → 25% |
| 30 | 60 min | 3 | Walkaway | 1% → 1% | 25% → 25% |

Context only. The account reports whole percentages before and after an attempt. They include other work, can lag and can reset in between, so they do not measure what an attempt cost.

## Check these numbers

From the root of a clone, offline and without an account:

```sh
uv run --locked python -m benchmarks.waiting.astra_report \
  --records benchmarks/waiting/results/gpt-6-luna-low/measurements.json \
  --report benchmarks/waiting/results/gpt-6-luna-low.md --readme benchmarks/waiting/results/gpt-6-luna-low/table.md
```

It fails if this page or its table differs from the records. Name other files with `--records`, `--report` and `--readme`.

<!-- /astra-comparison -->
