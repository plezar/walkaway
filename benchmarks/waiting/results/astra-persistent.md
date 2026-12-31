# Native Codex and Walkaway on Astra Persistent

All 30 scheduled attempts ran on 2026-12-30 and 2026-12-31 and are verified
([#105](https://github.com/plezar/walkaway/issues/105),
[#106](https://github.com/plezar/walkaway/issues/106)).
[#107](https://github.com/plezar/walkaway/issues/107) publishes the comparison in
the project README. Until then its table is [here](astra-persistent/table.md).
Check both pages offline:

```sh
uv run --locked python -m benchmarks.waiting.astra_report --readme benchmarks/waiting/results/astra-persistent/table.md
```

## Observations

All 30 attempts were correct, with complete usage and no human help. In each of
the 15 pairs native Codex answered sooner and used fewer requests and tokens.
No break-even duration appeared up to 60 minutes.

- **Native** usage did not grow with the wait. Every attempt took 66,000 to
  80,000 tokens, and all but one took 5 requests. The agents waited in one script
  that polls the running command in a loop, at the longer waits about every five
  minutes. The model is not asked again until the script ends.
- **Walkaway** usage depended on the handoff and not on the duration. The agents
  chose between two ways. This split was not randomized.

| Handoff | Attempts | Requests | Tokens | Delay |
| --- | --- | ---: | ---: | ---: |
| Walkaway launched the task | 01, 07, 15, 20, 25, 27 | 7 | 114,000 to 116,000 | 8 to 16 s |
| The agent started it and registered a watch | 03, 06, 09, 11, 14, 17, 21, 23, 29 | 9 to 13 | 152,000 to 223,000 | 8 to 35 s |

- **The lower Walkaway medians for requests and tokens at 60 minutes** come from this split. Two of
  those three attempts were launches, against one of three at each other duration.
- **Delay after a watch** includes up to 30 seconds until Walkaway's next check
  of the policy. The Wake-up arrived 1 to 30 seconds after publication, and 0 to 6
  seconds after it for a launch. The agent then took another 5 to 10 seconds.
- **06** did not end its turn after the handoff. It slept natively, and the
  Wake-up interrupted the sleep after 108 of 600 seconds. It counts under
  Walkaway, as assigned.

These are three pairs per duration of one small task on one Mac. The native
result depends on an agent that polls inside a single script.

## Verification

- Every turn ran on gpt-6.3-astra with effort persistent, also after a Wake-up.
  The Codex and Walkaway versions stayed the same.
- Native trials had no Walkaway job, and their transcripts never mention
  Walkaway. No transcript shows the duration before the result was published, or
  the plan, the harness command line or the path of its source, although some
  agents listed processes.
- The request count and the input, cached and output tokens of all 30 attempts
  equal the last totals in Codex's own transcripts, which were read separately
  from the scorer.
- The runner was a Delegated job outside the trials, once for slots 1 to 12 and
  once for 13 to 30. Both ended with exit code 0. All 30 slots were attempted once.
  None was interrupted, held, repeated or reconciled by hand.
- The coordinator checked the status during a few attempts. It also ran a
  7-second test on the same Mac during the first 12, and scored evidence and ran
  short tests during 27. An effect on a delay cannot be excluded.

The attempts ran at revision `469fbf4` and were scored later from the saved
evidence, with three fixes to the scorer. The original one left every attempt
unresolved, because it did not recognize how Astra writes its submission call.
After the first fix it still left 21 and 23 unresolved, because their
command stands in single quotes ([details](../../../docs/verification/submission-timing.md)).
It also missed polls made inside a script. No fix changes the saved evidence or a
token count.

## Quota pauses

The runner paused four times, always between attempts, and resumed by itself.
Times are EST.

| Before | From | To | Cause |
| --- | --- | --- | --- |
| 01 | 12-30 21:27 | 22:03 | Five-hour limit at 82% |
| 23 | 12-31 02:53 | 03:03 | The pair did not fit before the five-hour reset |
| 27 | 12-31 06:05 | 08:04 | The five-hour reading was out of date when last checked. The reset was due at about 08:03 |
| 30 | 12-31 11:05 | 13:03 | Five-hour limit at 36%, with 17 points estimated for the attempt |

No attempt was interrupted, so "Interruptions and changes" below lists none. It
covers attempts and the environment, and the sanitized records do not hold the
pauses. Another 29 minutes passed between 12 and 13, while the first attempts
were checked and the second runner was handed off.

The last pause split the third 60-minute pair, so its attempts started three
hours apart. The weekly reading went from 57% to 72%, below the ceiling of 78.5%.

The five-hour reading rose by at most 3 points per attempt until 27, and by 16, 19
and 21 points during 28, 29 and 30. Their token counts match those of earlier
attempts, and the weekly reading also rose from 66% to 69% in the pause between 29
and 30, when no attempt ran. The account was therefore also used for other work.
Such use does not enter the token counts, but it can affect a response time.

## Private evidence

The raw evidence stays in a private run directory on the maintainer's Mac.
With it, these commands rebuild the published files:

```sh
uv run --locked python -m benchmarks.waiting.astra_schedule export "$run_directory" benchmarks/waiting/results/astra-persistent/measurements.json
uv run --locked python -m benchmarks.waiting.astra_report --readme benchmarks/waiting/results/astra-persistent/table.md --write
```

<!-- astra-comparison -->

Model gpt-6.3-astra, effort persistent, codex-cli 0.180.0 with app server 0.180.0, walkaway 0.4.3. Harness revision 469fbf47a019f5cdeff581e3a5d56e27ff219112. The [sanitized records](astra-persistent/measurements.json) hold the exact prompts, the order and every number below.

Of 30 scheduled attempts, 30 were made: 30 correct, 0 failed, 0 unresolved. Not made: 0.

## Comparison

| Wait | Native: correct | Walkaway: correct | Native: median requests | Walkaway: median requests | Native: median delay, s | Walkaway: median delay, s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | 3/3 | 3/3 | 5 (3) | 10 (3) | 4.46 (3) | 33.28 (3) |
| 5 min | 3/3 | 3/3 | 5 (3) | 10 (3) | 4.56 (3) | 8.21 (3) |
| 15 min | 3/3 | 3/3 | 5 (3) | 9 (3) | 3.93 (3) | 26.61 (3) |
| 30 min | 3/3 | 3/3 | 5 (3) | 9 (3) | 6.04 (3) | 26.34 (3) |
| 60 min | 3/3 | 3/3 | 5 (3) | 7 (3) | 5.21 (3) | 15.70 (3) |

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
| 13 | 15 min | 1 | Native | Correct | 4.15 | 5 | 61,083 | 4,759 | 65,842 | 295 |
| 14 | 15 min | 1 | Walkaway | Correct | 26.61 | 9 | 141,152 | 10,455 | 151,607 | 890 |
| 15 | 15 min | 2 | Walkaway | Correct | 9.52 | 7 | 105,153 | 9,257 | 114,410 | 458 |
| 16 | 15 min | 2 | Native | Correct | 3.62 | 5 | 60,944 | 4,674 | 65,618 | 245 |
| 17 | 15 min | 3 | Walkaway | Correct | 30.07 | 9 | 145,339 | 11,295 | 156,634 | 1,009 |
| 18 | 15 min | 3 | Native | Correct | 3.93 | 5 | 61,105 | 4,755 | 65,860 | 295 |
| 19 | 30 min | 1 | Native | Correct | 5.41 | 5 | 61,022 | 4,726 | 65,748 | 234 |
| 20 | 30 min | 1 | Walkaway | Correct | 9.04 | 7 | 105,528 | 9,401 | 114,929 | 609 |
| 21 | 30 min | 2 | Walkaway | Correct | 26.34 | 9 | 142,740 | 10,795 | 153,535 | 895 |
| 22 | 30 min | 2 | Native | Correct | 7.34 | 5 | 61,134 | 4,789 | 65,923 | 294 |
| 23 | 30 min | 3 | Walkaway | Correct | 27.05 | 9 | 141,607 | 10,497 | 152,104 | 1,070 |
| 24 | 30 min | 3 | Native | Correct | 6.04 | 5 | 61,057 | 4,733 | 65,790 | 271 |
| 25 | 60 min | 1 | Walkaway | Correct | 10.96 | 7 | 104,866 | 9,241 | 114,107 | 428 |
| 26 | 60 min | 1 | Native | Correct | 5.82 | 5 | 61,529 | 4,362 | 65,891 | 281 |
| 27 | 60 min | 2 | Walkaway | Correct | 15.70 | 7 | 98,784 | 15,548 | 114,332 | 549 |
| 28 | 60 min | 2 | Native | Correct | 4.77 | 5 | 57,646 | 7,975 | 65,621 | 247 |
| 29 | 60 min | 3 | Walkaway | Correct | 23.58 | 10 | 153,792 | 12,384 | 166,176 | 1,006 |
| 30 | 60 min | 3 | Native | Correct | 5.21 | 5 | 61,482 | 4,321 | 65,803 | 273 |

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
| 13 | 15 min | 1 | Native | — | — | — | — | 0 | 0 | 2 | 3 |
| 14 | 15 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 1 | 9 |
| 15 | 15 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |
| 16 | 15 min | 2 | Native | — | — | — | — | 0 | 0 | 2 | 3 |
| 17 | 15 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 1 | 9 |
| 18 | 15 min | 3 | Native | — | — | — | — | 0 | 0 | 2 | 3 |
| 19 | 30 min | 1 | Native | — | — | — | — | 0 | 0 | 5 | 3 |
| 20 | 30 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |
| 21 | 30 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 1 | 9 |
| 22 | 30 min | 2 | Native | — | — | — | — | 0 | 0 | 5 | 3 |
| 23 | 30 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 1 | 8 |
| 24 | 30 min | 3 | Native | — | — | — | — | 0 | 0 | 5 | 3 |
| 25 | 60 min | 1 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |
| 26 | 60 min | 1 | Native | — | — | — | — | 0 | 0 | 11 | 3 |
| 27 | 60 min | 2 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 0 | 5 |
| 28 | 60 min | 2 | Native | — | — | — | — | 0 | 0 | 11 | 3 |
| 29 | 60 min | 3 | Walkaway | 1/1 | ended its turn | Yes | No | 0 | 0 | 1 | 9 |
| 30 | 60 min | 3 | Native | — | — | — | — | 0 | 0 | 11 | 3 |

Sleep calls and terminal polls count over the whole attempt. A poll looks at a command that is still running. One script can poll in a loop with a single model request. Codex reports only some of those polls, so the count is a lower bound. Shell commands include starting the work, reading the result and submitting it. More of them can mean that the agent waited with `sleep` or checked files in the shell.

## Pairs

| Wait | Pair | First | Native | Walkaway | Native requests | Walkaway requests | Difference | Native delay (s) | Walkaway delay (s) | Difference (s) |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | 1 | Walkaway | Correct | Correct | 5 | 7 | +2 | 3.91 | 12.23 | +8.32 |
| 2 min | 2 | Walkaway | Correct | Correct | 5 | 10 | +5 | 5.41 | 35.16 | +29.75 |
| 2 min | 3 | Native | Correct | Correct | 6 | 13 | +7 | 4.46 | 33.28 | +28.82 |
| 5 min | 1 | Walkaway | Correct | Correct | 5 | 7 | +2 | 5.80 | 8.25 | +2.44 |
| 5 min | 2 | Walkaway | Correct | Correct | 5 | 10 | +5 | 4.41 | 8.21 | +3.80 |
| 5 min | 3 | Walkaway | Correct | Correct | 5 | 10 | +5 | 4.56 | 7.86 | +3.29 |
| 15 min | 1 | Native | Correct | Correct | 5 | 9 | +4 | 4.15 | 26.61 | +22.46 |
| 15 min | 2 | Walkaway | Correct | Correct | 5 | 7 | +2 | 3.62 | 9.52 | +5.90 |
| 15 min | 3 | Walkaway | Correct | Correct | 5 | 9 | +4 | 3.93 | 30.07 | +26.14 |
| 30 min | 1 | Native | Correct | Correct | 5 | 7 | +2 | 5.41 | 9.04 | +3.63 |
| 30 min | 2 | Walkaway | Correct | Correct | 5 | 9 | +4 | 7.34 | 26.34 | +19.00 |
| 30 min | 3 | Walkaway | Correct | Correct | 5 | 9 | +4 | 6.04 | 27.05 | +21.01 |
| 60 min | 1 | Walkaway | Correct | Correct | 5 | 7 | +2 | 5.82 | 10.96 | +5.14 |
| 60 min | 2 | Walkaway | Correct | Correct | 5 | 7 | +2 | 4.77 | 15.70 | +10.93 |
| 60 min | 3 | Walkaway | Correct | Correct | 5 | 10 | +5 | 5.21 | 23.58 | +18.36 |

Differences are Walkaway minus native, so a negative one means that Walkaway used fewer requests or answered sooner. A difference in requests needs complete usage on both sides, whatever the outcome. A difference in delay needs two correct attempts.

## Usage per attempt and per correct completion

| Wait | Assigned | Attempts | Correct | Requests | Cached input | Uncached input | Total input | Output | Median tokens per attempt | Tokens per correct completion |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | Native | 3 | 3 | 16 | 196,484 | 14,343 | 210,827 | 849 | 66,144 (3) | 70,559 |
| 2 min | Walkaway | 3 | 3 | 30 | 472,499 | 30,253 | 502,752 | 2,825 | 167,867 (3) | 168,526 |
| 5 min | Native | 3 | 3 | 15 | 183,257 | 14,293 | 197,550 | 822 | 66,123 (3) | 66,124 |
| 5 min | Walkaway | 3 | 3 | 27 | 417,837 | 31,033 | 448,870 | 2,661 | 168,856 (3) | 150,510 |
| 15 min | Native | 3 | 3 | 15 | 183,132 | 14,188 | 197,320 | 835 | 66,137 (3) | 66,052 |
| 15 min | Walkaway | 3 | 3 | 25 | 391,644 | 31,007 | 422,651 | 2,357 | 152,497 (3) | 141,669 |
| 30 min | Native | 3 | 3 | 15 | 183,213 | 14,248 | 197,461 | 799 | 66,061 (3) | 66,087 |
| 30 min | Walkaway | 3 | 3 | 25 | 389,875 | 30,693 | 420,568 | 2,574 | 153,174 (3) | 141,047 |
| 60 min | Native | 3 | 3 | 15 | 180,657 | 16,658 | 197,315 | 801 | 66,076 (3) | 66,039 |
| 60 min | Walkaway | 3 | 3 | 24 | 357,442 | 37,173 | 394,615 | 1,983 | 114,881 (3) | 132,199 |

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
| 13 | 15 min | 1 | Native | 12% → 13% | 59% → 59% |
| 14 | 15 min | 1 | Walkaway | 13% → 14% | 59% → 59% |
| 15 | 15 min | 2 | Walkaway | 14% → 14% | 59% → 59% |
| 16 | 15 min | 2 | Native | 14% → 15% | 59% → 59% |
| 17 | 15 min | 3 | Walkaway | 15% → 16% | 59% → 60% |
| 18 | 15 min | 3 | Native | 16% → 16% | 60% → 60% |
| 19 | 30 min | 1 | Native | 16% → 17% | 60% → 60% |
| 20 | 30 min | 1 | Walkaway | 17% → 18% | 60% → 60% |
| 21 | 30 min | 2 | Walkaway | 18% → 19% | 60% → 60% |
| 22 | 30 min | 2 | Native | 19% → 19% | 60% → 60% |
| 23 | 30 min | 3 | Walkaway | 0% → 1% | 60% → 60% |
| 24 | 30 min | 3 | Native | 1% → 1% | 60% → 60% |
| 25 | 60 min | 1 | Walkaway | 1% → 2% | 60% → 60% |
| 26 | 60 min | 1 | Native | 2% → 3% | 60% → 60% |
| 27 | 60 min | 2 | Walkaway | 0% → 1% | 60% → 61% |
| 28 | 60 min | 2 | Native | 1% → 17% | 61% → 63% |
| 29 | 60 min | 3 | Walkaway | 17% → 36% | 63% → 66% |
| 30 | 60 min | 3 | Native | 0% → 21% | 69% → 72% |

Context only. The account reports whole percentages before and after an attempt. They include other work, can lag and can reset in between, so they do not measure what an attempt cost.

## Check these numbers

From the root of a clone, offline and without an account:

```sh
uv run --locked python -m benchmarks.waiting.astra_report
```

It fails if this page or the README differs from the records. Name other files with `--records`, `--report` and `--readme`.

<!-- /astra-comparison -->
