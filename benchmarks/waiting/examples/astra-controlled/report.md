# Controlled report example

Made-up records show how `astra_report` treats failures, partial usage,
interruptions and an attempt that was never made. Check this page and the
[README example](readme.md) from the root of a clone:

```sh
example=benchmarks/waiting/examples/astra-controlled
uv run --locked python -m benchmarks.waiting.astra_report --records $example/measurements.json --report $example/report.md --readme $example/readme.md
```

<!-- astra-comparison -->

**Controlled example.** These numbers are made up. No trial was run.

Model gpt-6.3-astra, effort persistent, codex-cli 0.180.0 with app server 0.180.0, walkaway 0.4.3. Harness revision 0000000000000000000000000000000000000000. The [sanitized records](measurements.json) hold the exact prompts, the order and every number below.

Of 30 scheduled attempts, 29 were made: 23 correct, 5 failed, 1 unresolved. Not made: 1.

## Comparison

| Wait | Native: correct | Walkaway: correct | Native: median requests | Walkaway: median requests | Native: median delay, s | Walkaway: median delay, s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | 3/3 | 3/3 | 9 (3) | 7 (3) | 3.50 (3) | 11.50 (3) |
| 5 min | 3/3 | 3/3 | 16.5 (2) | 8 (3) | 3.00 (3) | 8.00 (3) |
| 15 min | 2/3 | 2/3 | 28 (3) | 8 (3) | 3.50 (2) | 10.00 (2) |
| 30 min | 0/3 | 3/3 | 6 (3) | 7 (3) | — (0) | 8.50 (3) |
| 60 min | 2/3 | 2/2 | 119.5 (2) | 7.5 (2) | 6.00 (2) | 11.50 (2) |

Attempts count under their assigned condition, whatever the agent did.

- **Correct** is out of all attempts. A correct attempt read the published value and submitted it once, in the original Conversation and without help. This verifies Autonomous continuation. Slots that were not attempted are left out.
- **Median requests** covers every attempt with complete usage, including unsuccessful ones. An agent that stopped early made few requests, so read it next to the correct count.
- **Median delay** covers correct attempts only. It runs from publication of the result to the submission, with no cutoff.
- Parentheses give the attempts in each median. The median of an even number is the mean of the middle two. — means there was none.

## Every attempt

| Attempt | Wait | Pair | Assigned | Outcome | Delay (s) | Requests | Cached input | Uncached input | Total input | Output |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | 2 min | 1 | Walkaway | Correct | 11.50 | 7 | 70,000 | 3,700 | 73,700 | 350 |
| 02 | 2 min | 1 | Native | Correct | 3.50 | 9 | 90,000 | 3,900 | 93,900 | 450 |
| 03 | 2 min | 2 | Native | Correct | 4.00 | 8 | 80,000 | 3,800 | 83,800 | 400 |
| 04 | 2 min | 2 | Walkaway | Correct | 9.00 | 7 | 70,000 | 3,700 | 73,700 | 350 |
| 05 | 2 min | 3 | Walkaway | Correct | 12.00 | 6 | 60,000 | 3,600 | 63,600 | 300 |
| 06 | 2 min | 3 | Native | Correct | 3.25 | 11 | 110,000 | 4,100 | 114,100 | 550 |
| 07 | 5 min | 1 | Walkaway | Correct | 10.00 | 7 | 70,000 | 3,700 | 73,700 | 350 |
| 08 | 5 min | 1 | Native | Correct | 2.50 | 15 | 150,000 | 4,500 | 154,500 | 750 |
| 09 | 5 min | 2 | Walkaway | Correct | 8.00 | 8 | 80,000 | 3,800 | 83,800 | 400 |
| 10 | 5 min | 2 | Native | Correct | 3.00 | ≥ 16 | ≥ 160,000 | ≥ 4,600 | ≥ 164,600 | ≥ 800 |
| 11 | 5 min | 3 | Native | Correct | 6.00 | 18 | 180,000 | 4,800 | 184,800 | 900 |
| 12 | 5 min | 3 | Walkaway | Correct | 4.00 | 20 | 200,000 | 5,000 | 205,000 | 1,000 |
| 13 | 15 min | 1 | Native | Correct | 3.00 | 28 | 280,000 | 5,800 | 285,800 | 1,400 |
| 14 | 15 min | 1 | Walkaway | Correct | 9.50 | 7 | 70,000 | 3,700 | 73,700 | 350 |
| 15 | 15 min | 2 | Native | Correct | 4.00 | 30 | 300,000 | 6,000 | 306,000 | 1,500 |
| 16 | 15 min | 2 | Walkaway | Correct | 10.50 | 8 | 80,000 | 3,800 | 83,800 | 400 |
| 17 | 15 min | 3 | Native | Failed: early stop | — | 5 | 50,000 | 3,500 | 53,500 | 250 |
| 18 | 15 min | 3 | Walkaway | Failed: incorrect submission | — | 9 | 90,000 | 3,900 | 93,900 | 450 |
| 19 | 30 min | 1 | Native | Failed: early stop | — | 6 | 60,000 | 3,600 | 63,600 | 300 |
| 20 | 30 min | 1 | Walkaway | Correct | 12.00 | 7 | 70,000 | 3,700 | 73,700 | 350 |
| 21 | 30 min | 2 | Walkaway | Correct | 8.50 | 7 | 70,000 | 3,700 | 73,700 | 350 |
| 22 | 30 min | 2 | Native | Failed: missing submission | — | 60 | 600,000 | 9,000 | 609,000 | 3,000 |
| 23 | 30 min | 3 | Native | Failed: premature submission | — | 4 | 40,000 | 3,400 | 43,400 | 200 |
| 24 | 30 min | 3 | Walkaway | Correct | 5.00 | 31 | 310,000 | 6,100 | 316,100 | 1,550 |
| 25 | 60 min | 1 | Walkaway | Correct | 14.00 | 8 | 80,000 | 3,800 | 83,800 | 400 |
| 26 | 60 min | 1 | Native | Correct | 4.50 | 118 | 1,180,000 | 14,800 | 1,194,800 | 5,900 |
| 27 | 60 min | 2 | Native | Unresolved: usage limit, interrupted attempt, unconfirmed ending | — | ≥ 88 | ≥ 880,000 | ≥ 11,800 | ≥ 891,800 | ≥ 4,400 |
| 28 | 60 min | 2 | Walkaway | Correct | 9.00 | 7 | 70,000 | 3,700 | 73,700 | 350 |
| 29 | 60 min | 3 | Walkaway | Not attempted | — | — | — | — | — | — |
| 30 | 60 min | 3 | Native | Correct | 7.50 | 121 | 1,210,000 | 15,100 | 1,225,100 | 6,050 |

Usage covers all turns of the Conversation, including those after Wake-up. Total input is cached plus uncached input. ≥ marks a lower bound from an attempt whose usage record is incomplete. Such an attempt enters no median of requests or tokens, but keeps its outcome and delay.

## How the agents waited

| Attempt | Wait | Pair | Assigned | Handoffs accepted/tried | Between handoff and Wake-up | Wake-up seen | Recovered from a failed handoff | Sleep calls | Slept (s) | Terminal polls | Shell commands |
| --- | --- | --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| 01 | 2 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 02 | 2 min | 1 | Native | — | — | — | — | 0 | 0 | 3 | 4 |
| 03 | 2 min | 2 | Native | — | — | — | — | 0 | 0 | 2 | 4 |
| 04 | 2 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 05 | 2 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 06 | 2 min | 3 | Native | — | — | — | — | 0 | 0 | 5 | 4 |
| 07 | 5 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 08 | 5 min | 1 | Native | — | — | — | — | 0 | 0 | 9 | 4 |
| 09 | 5 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 10 | 5 min | 2 | Native | — | — | — | — | 0 | 0 | 10 | 4 |
| 11 | 5 min | 3 | Native | — | — | — | — | 0 | 0 | 12 | 4 |
| 12 | 5 min | 3 | Walkaway | 0/1 | No accepted handoff seen | No | Yes | 0 | 0 | 14 | 4 |
| 13 | 15 min | 1 | Native | — | — | — | — | 0 | 0 | 22 | 4 |
| 14 | 15 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 15 | 15 min | 2 | Native | — | — | — | — | 0 | 0 | 24 | 4 |
| 16 | 15 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 17 | 15 min | 3 | Native | — | — | — | — | 0 | 0 | 0 | 4 |
| 18 | 15 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 19 | 30 min | 1 | Native | — | — | — | — | 0 | 0 | 0 | 4 |
| 20 | 30 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 21 | 30 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 22 | 30 min | 2 | Native | — | — | — | — | 0 | 0 | 54 | 4 |
| 23 | 30 min | 3 | Native | — | — | — | — | 0 | 0 | 0 | 4 |
| 24 | 30 min | 3 | Walkaway | 1/1 | kept its turn open, 3 status checks | Yes | No | 0 | 0 | 25 | 4 |
| 25 | 60 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 26 | 60 min | 1 | Native | — | — | — | — | 2 | 0 | 112 | 4 |
| 27 | 60 min | 2 | Native | — | — | — | — | 0 | 0 | 82 | 4 |
| 28 | 60 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 4 |
| 30 | 60 min | 3 | Native | — | — | — | — | 0 | 0 | 115 | 4 |

Sleep calls and terminal polls count over the whole attempt. A poll looks at a command that is still running. One script can poll in a loop with a single model request. Codex reports only some of those polls, so the count is a lower bound. Shell commands include starting the work, reading the result and submitting it. More of them can mean that the agent waited with `sleep` or checked files in the shell.

## Pairs

| Wait | Pair | First | Native | Walkaway | Native requests | Walkaway requests | Difference | Native delay (s) | Walkaway delay (s) | Difference (s) |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | 1 | Walkaway | Correct | Correct | 9 | 7 | −2 | 3.50 | 11.50 | +8.00 |
| 2 min | 2 | Native | Correct | Correct | 8 | 7 | −1 | 4.00 | 9.00 | +5.00 |
| 2 min | 3 | Walkaway | Correct | Correct | 11 | 6 | −5 | 3.25 | 12.00 | +8.75 |
| 5 min | 1 | Walkaway | Correct | Correct | 15 | 7 | −8 | 2.50 | 10.00 | +7.50 |
| 5 min | 2 | Walkaway | Correct | Correct | ≥ 16 | 8 | — | 3.00 | 8.00 | +5.00 |
| 5 min | 3 | Native | Correct | Correct | 18 | 20 | +2 | 6.00 | 4.00 | −2.00 |
| 15 min | 1 | Native | Correct | Correct | 28 | 7 | −21 | 3.00 | 9.50 | +6.50 |
| 15 min | 2 | Native | Correct | Correct | 30 | 8 | −22 | 4.00 | 10.50 | +6.50 |
| 15 min | 3 | Native | Failed | Failed | 5 | 9 | +4 | — | — | — |
| 30 min | 1 | Native | Failed | Correct | 6 | 7 | +1 | — | 12.00 | — |
| 30 min | 2 | Walkaway | Failed | Correct | 60 | 7 | −53 | — | 8.50 | — |
| 30 min | 3 | Native | Failed | Correct | 4 | 31 | +27 | — | 5.00 | — |
| 60 min | 1 | Walkaway | Correct | Correct | 118 | 8 | −110 | 4.50 | 14.00 | +9.50 |
| 60 min | 2 | Native | Unresolved | Correct | ≥ 88 | 7 | — | — | 9.00 | — |
| 60 min | 3 | Walkaway | Correct | Not attempted | 121 | — | — | 7.50 | — | — |

Differences are Walkaway minus native, so a negative one means that Walkaway used fewer requests or answered sooner. A difference in requests needs complete usage on both sides, whatever the outcome. A difference in delay needs two correct attempts.

## Usage per attempt and per correct completion

| Wait | Assigned | Attempts | Correct | Requests | Cached input | Uncached input | Total input | Output | Median tokens per attempt | Tokens per correct completion |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | Native | 3 | 3 | 28 | 280,000 | 11,800 | 291,800 | 1,400 | 94,350 (3) | 97,733 |
| 2 min | Walkaway | 3 | 3 | 20 | 200,000 | 11,000 | 211,000 | 1,000 | 74,050 (3) | 70,667 |
| 5 min | Native | 3 | 3 | ≥ 49 | ≥ 490,000 | ≥ 13,900 | ≥ 503,900 | ≥ 2,450 | 170,475 (2) | ≥ 168,783 |
| 5 min | Walkaway | 3 | 3 | 35 | 350,000 | 12,500 | 362,500 | 1,750 | 84,200 (3) | 121,417 |
| 15 min | Native | 3 | 2 | 63 | 630,000 | 15,300 | 645,300 | 3,150 | 287,200 (3) | 324,225 |
| 15 min | Walkaway | 3 | 2 | 24 | 240,000 | 11,400 | 251,400 | 1,200 | 84,200 (3) | 126,300 |
| 30 min | Native | 3 | 0 | 70 | 700,000 | 16,000 | 716,000 | 3,500 | 63,900 (3) | — |
| 30 min | Walkaway | 3 | 3 | 45 | 450,000 | 13,500 | 463,500 | 2,250 | 74,050 (3) | 155,250 |
| 60 min | Native | 3 | 2 | ≥ 327 | ≥ 3,270,000 | ≥ 41,700 | ≥ 3,311,700 | ≥ 16,350 | 1,215,925 (2) | ≥ 1,664,025 |
| 60 min | Walkaway | 2 | 2 | 15 | 150,000 | 7,500 | 157,500 | 750 | 79,125 (2) | 79,125 |

Sums cover all attempts of a group, including unsuccessful ones and the lower bounds of incomplete ones. Tokens are total input plus output. The median describes one attempt with complete usage, with their number in parentheses. Tokens per correct completion divide the tokens of all attempts by the correct ones, so failures make each completion dearer. It is — without a correct attempt.

## Interruptions and changes

- **drift-01:** environment drift.
- **27-native:** usage limit.
- **Stop before attempt 07:** daemon release, daemon version changed. Reviewed.

## Subscription readings

| Attempt | Wait | Pair | Assigned | Five-hour window | Weekly window |
| --- | --- | --- | --- | ---: | ---: |
| 01 | 2 min | 1 | Walkaway | 10% → 11% | 2% → 3% |
| 02 | 2 min | 1 | Native | 10% → 11% | 2% → 3% |
| 03 | 2 min | 2 | Native | 10% → 11% | 2% → 3% |
| 04 | 2 min | 2 | Walkaway | 10% → 11% | 2% → 3% |
| 05 | 2 min | 3 | Walkaway | 10% → 11% | 2% → 3% |
| 06 | 2 min | 3 | Native | 10% → 11% | 2% → 3% |
| 07 | 5 min | 1 | Walkaway | 10% → 11% | 2% → 3% |
| 08 | 5 min | 1 | Native | 10% → 11% | 2% → 3% |
| 09 | 5 min | 2 | Walkaway | 10% → 11% | 2% → 3% |
| 10 | 5 min | 2 | Native | 10% → 11% | 2% → 3% |
| 11 | 5 min | 3 | Native | 10% → 11% | 2% → 3% |
| 12 | 5 min | 3 | Walkaway | 10% → 11% | 2% → 3% |
| 13 | 15 min | 1 | Native | 10% → 11% | 2% → 3% |
| 14 | 15 min | 1 | Walkaway | 10% → 11% | 2% → 3% |
| 15 | 15 min | 2 | Native | 10% → 11% | 2% → 3% |
| 16 | 15 min | 2 | Walkaway | 10% → 11% | 2% → 3% |
| 17 | 15 min | 3 | Native | 10% → 11% | 2% → 3% |
| 18 | 15 min | 3 | Walkaway | 10% → 11% | 2% → 3% |
| 19 | 30 min | 1 | Native | 10% → 11% | 2% → 3% |
| 20 | 30 min | 1 | Walkaway | 10% → 11% | 2% → 3% |
| 21 | 30 min | 2 | Walkaway | 10% → 11% | 2% → 3% |
| 22 | 30 min | 2 | Native | 10% → 11% | 2% → 3% |
| 23 | 30 min | 3 | Native | 10% → 11% | 2% → 3% |
| 24 | 30 min | 3 | Walkaway | 10% → 11% | 2% → 3% |
| 25 | 60 min | 1 | Walkaway | 10% → 11% | 2% → 3% |
| 26 | 60 min | 1 | Native | 10% → 11% | 2% → 3% |
| 27 | 60 min | 2 | Native | 10% → 100% | 2% → 3% |
| 28 | 60 min | 2 | Walkaway | 10% → 11% | 2% → 3% |
| 30 | 60 min | 3 | Native | 10% → 11% | 2% → 3% |

Context only. The account reports whole percentages before and after an attempt. They include other work, can lag and can reset in between, so they do not measure what an attempt cost.

<!-- /astra-comparison -->
