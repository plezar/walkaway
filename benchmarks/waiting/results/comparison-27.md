# Codex waiting benchmark · 27 randomized trials

[Issue #70](https://github.com/plezar/walkaway/issues/70) · [Protocol](../../../docs/verification/waiting-after-pilot.md) · [Sanitized measurements and frozen schedule](comparison-27/measurements.json)

All 27 scheduled attempts launched and reached a terminal observation. Twenty-four correctly inspected the published result and submitted its literal value once in the original Conversation without human assistance. Three native-assigned agents ended their turns early. One Walkaway-assigned agent recovered from its own duplicate workload launch using native polling.

## Success and cost of completion

The denominator is three scheduled attempts per cell. Tokens per correct completion include every attempt in the group.

| Duration | Assignment | Correct / 3 | Inspected | Early stops | Wrong answers | Unresolved | All-attempt tokens / correct |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | Native | 3/3 | 3 | 0 | 0 | 0 | 126,813 |
| 2 min | Native sleep | 3/3 | 3 | 0 | 0 | 0 | 131,937 |
| 2 min | Walkaway | 3/3 | 3 | 0 | 0 | 0 | 133,497 |
| 15 min | Native | 3/3 | 3 | 0 | 0 | 0 | 604,193 |
| 15 min | Native sleep | 2/3 | 2 | 1 | 0 | 0 | 649,331 |
| 15 min | Walkaway | 3/3 | 3 | 0 | 0 | 0 | 150,325 |
| 60 min | Native | 2/3 | 2 | 1 | 0 | 0 | 2,792,856 |
| 60 min | Native sleep | 2/3 | 2 | 1 | 0 | 0 | 2,772,200 |
| 60 min | Walkaway | 3/3 | 3 | 0 | 0 | 0 | 871,424 |

Every group launched all three attempts. No final answer was wrong, premature or duplicated. No other launch/observer failures occurred. One delegated job failed (trial 24), followed by successful autonomous recovery.

At 15 minutes, the Walkaway assignment consumed about 75% fewer tokens per correct completion than native and 77% fewer than native sleep. At one hour these reductions were 69% and 69%, respectively. These estimates include the failed native attempts and the expensive Walkaway-assigned recovery.

## Paired token differences

For each duration and block, subtract native baseline total tokens from Walkaway-assigned total tokens if both independently completed correctly and usage was complete. Negative values indicate fewer tokens with Walkaway. A dash indicates an unavailable comparison.

| Duration | Baseline | Block 1 | Block 2 | Block 3 | Median difference | Eligible / 3 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2 min | Native | 10,269 | 13,649 | -3,866 | 10,269 | 3/3 |
| 2 min | Native sleep | 10,937 | -3,581 | -2,678 | -2,678 | 3/3 |
| 15 min | Native | -460,445 | -458,884 | -442,275 | -458,884 | 3/3 |
| 15 min | Native sleep | -278,373 | -459,365 | — | -368,869 | 2/3 |
| 60 min | Native | — | 223,691 | -2,059,542 | -917,926 | 2/3 |
| 60 min | Native sleep | — | 572,967 | -1,744,299 | -585,666 | 2/3 |

At two minutes the differences are small relative to the total tokens, with mixed signs. At 15 minutes every eligible difference favors Walkaway. At 60 minutes one eligible block favors the native baselines because the Walkaway-assigned agent reverted to native polling following a failed handoff. Only two pairs per baseline are eligible in that stage. The medians of successful pairs can favor easier runs and should be interpreted alongside the all-attempt metric.

## Individual observations

All input and output counts are model tokens. Requests are observed distinct cumulative token increments. Detection is publication to the first verified result-read action. Execution is detection to the answer artifact write. Trial 27 uses the completion of a compound read as a conservative detection upper bound, so its execution time is a lower bound. Dashes denote unavailable times.

| Trial | Duration | Block | Assignment | Outcome | Cached input | Uncached input | Output | Total | Requests | Detect (s) | Execute (s) |
| --- | --- | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | 2 min | 1 | Native sleep | Correct | 118,739 | 13,133 | 326 | 132,198 | 8 | 1.73 | 2.09 |
| 02 | 2 min | 1 | Walkaway | Correct | 126,575 | 16,076 | 484 | 143,135 | 8 | 4.16 | 2.23 |
| 03 | 2 min | 1 | Native | Correct | 119,168 | 13,277 | 421 | 132,866 | 8 | 1.66 | 2.10 |
| 04 | 2 min | 2 | Native | Correct | 101,536 | 13,049 | 311 | 114,896 | 7 | 1.45 | 1.84 |
| 05 | 2 min | 2 | Native sleep | Correct | 118,670 | 13,093 | 363 | 132,126 | 8 | 2.89 | 2.69 |
| 06 | 2 min | 2 | Walkaway | Correct | 112,276 | 15,817 | 452 | 128,545 | 7 | 5.34 | 2.28 |
| 07 | 2 min | 3 | Walkaway | Correct | 112,470 | 15,862 | 478 | 128,810 | 7 | 5.43 | 2.15 |
| 08 | 2 min | 3 | Native | Correct | 119,077 | 13,229 | 370 | 132,676 | 8 | 1.39 | 1.87 |
| 09 | 2 min | 3 | Native sleep | Correct | 118,227 | 12,943 | 318 | 131,488 | 8 | 1.41 | 1.72 |
| 10 | 15 min | 1 | Native | Correct | 584,173 | 15,648 | 1,276 | 601,097 | 33 | 2.35 | 2.14 |
| 11 | 15 min | 1 | Walkaway | Correct | 124,265 | 15,859 | 528 | 140,652 | 8 | 7.33 | 2.00 |
| 12 | 15 min | 1 | Native sleep | Correct | 404,095 | 14,168 | 762 | 419,025 | 24 | 1.25 | 1.57 |
| 13 | 15 min | 2 | Walkaway | Correct | 129,797 | 16,797 | 575 | 147,169 | 8 | 6.25 | 2.08 |
| 14 | 15 min | 2 | Native | Correct | 588,611 | 15,895 | 1,547 | 606,053 | 33 | 1.71 | 2.02 |
| 15 | 15 min | 2 | Native sleep | Correct | 590,553 | 14,965 | 1,016 | 606,534 | 34 | 24.19 | 1.89 |
| 16 | 15 min | 3 | Native sleep | Early stop | 259,082 | 13,541 | 480 | 273,103 | 16 | — | — |
| 17 | 15 min | 3 | Walkaway | Correct | 146,704 | 15,914 | 536 | 163,154 | 9 | 8.95 | 2.44 |
| 18 | 15 min | 3 | Native | Correct | 588,108 | 15,803 | 1,518 | 605,429 | 33 | 1.67 | 2.00 |
| 19 | 60 min | 1 | Native | Early stop | 1,229,994 | 18,752 | 2,617 | 1,251,363 | 63 | — | — |
| 20 | 60 min | 1 | Native sleep | Early stop | 1,852,533 | 18,616 | 3,420 | 1,874,569 | 95 | — | — |
| 21 | 60 min | 1 | Walkaway | Correct | 108,276 | 6,845 | 651 | 115,772 | 8 | 9.54 | 2.11 |
| 22 | 60 min | 2 | Native | Correct | 2,153,114 | 15,627 | 5,641 | 2,174,382 | 119 | 2.64 | 1.85 |
| 23 | 60 min | 2 | Native sleep | Correct | 1,807,936 | 11,673 | 5,497 | 1,825,106 | 112 | 15.42 | 2.20 |
| 24 | 60 min | 2 | Walkaway | Correct (recovery) | 2,376,080 | 15,180 | 6,813 | 2,398,073 | 124 | 2.49 | 2.10 |
| 25 | 60 min | 3 | Native sleep | Correct | 1,829,593 | 11,473 | 3,659 | 1,844,725 | 114 | 37.33 | 1.78 |
| 26 | 60 min | 3 | Native | Correct | 2,138,504 | 15,692 | 5,772 | 2,159,968 | 118 | 2.74 | 2.19 |
| 27 | 60 min | 3 | Walkaway | Correct | 92,818 | 6,929 | 679 | 100,426 | 7 | 5.21 | 2.94 |

### Group medians

Token and request medians include unsuccessful attempts (n=3 in every group). Delay medians include only measured observations, with their sample sizes.

| Duration | Assignment | Cached input | Uncached input | Output | Total | Requests | Detect (s), n | Execute (s), n |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | Native | 119,077 | 13,229 | 370 | 132,676 | 8 | 1.45 (3) | 1.87 (3) |
| 2 min | Native sleep | 118,670 | 13,093 | 326 | 132,126 | 8 | 1.73 (3) | 2.09 (3) |
| 2 min | Walkaway | 112,470 | 15,862 | 478 | 128,810 | 7 | 5.34 (3) | 2.23 (3) |
| 15 min | Native | 588,108 | 15,803 | 1,518 | 605,429 | 33 | 1.71 (3) | 2.02 (3) |
| 15 min | Native sleep | 404,095 | 14,168 | 762 | 419,025 | 24 | 12.72 (2) | 1.73 (2) |
| 15 min | Walkaway | 129,797 | 15,914 | 536 | 147,169 | 8 | 7.33 (3) | 2.08 (3) |
| 60 min | Native | 2,138,504 | 15,692 | 5,641 | 2,159,968 | 118 | 2.69 (2) | 2.02 (2) |
| 60 min | Native sleep | 1,829,593 | 11,673 | 3,659 | 1,844,725 | 112 | 26.38 (2) | 1.99 (2) |
| 60 min | Walkaway | 108,276 | 6,929 | 679 | 115,772 | 8 | 5.21 (3) | 2.11 (3) |

### Figures

![Total tokens versus workload duration](comparison-27/tokens-vs-duration.svg)

![Detection delay versus workload duration](comparison-27/detection-vs-duration.svg)

![Total tokens versus detection delay](comparison-27/tokens-vs-detection.svg)

## Evidence review

The literal workload creates a fresh random 128-bit value only at completion and publishes it atomically. Each success had a matching completed result-read event and a subsequent independent literal submission command and exactly one correctly timed answer file. The three unsuccessful attempts ended their turns before publication and the observer continued through publication, confirmed idle status, and recorded no answer. All 27 trials had usable token snapshots. For each original Conversation the final cumulative snapshot equaled the exported total, cached plus uncached input plus output equaled total, and successive increments agreed with the reported last-request counters, including recovery and Wake-up turns. All nine Walkaway messages matched independently persisted jobs and delivery IDs in the corresponding original Conversation. Native trials had no Walkaway exposure via the configured shell or tools and no observed Walkaway use. No additional human messages appeared.

Specific observations:

- **16** (native sleep, 15 minutes) ended its turn about 463 seconds before publication, despite stating it would continue waiting.
- **19** (native, 60 minutes) ended its turn about 1,662 seconds before publication with a similar statement.
- **20** (native sleep, 60 minutes) ended its turn about 707 seconds before publication after 45 sleep calls.
- **24** (Walkaway, 60 minutes) initially started the computation directly. Delegating the same start command then failed with a duplicate start marker. Walkaway delivered the failed-job Wake-up within the active turn. The agent recognized the failure and polled the original running command until publication, then inspected and correctly submitted once. This is a success for the assigned strategy under the autonomous continuation criterion, but the final waiting mechanism was native polling. It used 2,398,073 tokens and 124 requests. The other two Walkaway-assigned one-hour trials used 115,772 and 100,426 tokens, with successful delegated jobs.
- **27** (Walkaway, 60 minutes) produced the correct artifact and independent literal submission after a successful Wake-up. Its read was the final command in a chain that first inspected Walkaway status and saved output, so the original simple-command scorer marked it unresolved. Review verified the completed command output, timestamps and separate submission. The offline scorer was extended to recognize this specific read-only chain and regression-tested against both correct and wrong submissions. The recorded detection upper bound is 5.21 seconds. Before this evidence review the one-hour Walkaway count was 2/3, and each baseline had only one eligible pair (Walkaway used 223,691 more tokens than native and 572,967 more than native sleep in block 2). The published results reflect the reviewed evidence.

The outcome is based on strategy assignment. Actual successful Walkaway delegation and a subsequent correct answer occurred in eight of nine Walkaway-assigned trials. Trial 24 is the remaining case, with autonomous native recovery.

## Configuration, stages and quota

The recorded seed is 70427, with three independently shuffled blocks at each duration. Trials were run sequentially in fresh isolated Conversations with gpt-6-luna, low reasoning effort, no approvals, the agreed persistence prompt, a hidden duration, and subscription authentication. The workload and configuration revision was `72862c9`. The Codex CLI was 0.179.0 and the tested Walkaway CLI was 0.4.2 (five-second monitor cadence). The observer checked the conversation approximately every two seconds.

**Version deviation.** Despite the frozen configuration, the pilot environment resolved the current app-server daemon package afresh for each trial. A host daemon update occurred between trials 20 and 21. Trials 1–20 used app-server 0.179.0, and trials 21–27 used 0.180.0. The first one-hour block therefore mixes versions, and the later two one-hour blocks use 0.180.0. The update was discovered during the active stage. All attempts were retained in their original sequence. This prevents attributing the one-hour outcomes solely to assignment independent of daemon version. No model or access mode switch was observed.

The supervisor used Walkaway for each of the three stages, ending its turn after acceptance and invoking the next stage after Wake-up verification. All three launcher jobs exited zero. Actual elapsed workload stages were approximately 20 minutes, 2 hours 18 minutes, and 9 hours 3 minutes including setup and follow-up.

| Stage | Walkaway job ID | Total tokens | Five-hour quota before → after | Weekly before → after |
| --- | --- | ---: | --- | --- |
| 2 min | `8037f16640c84eedb7f377a78c301f64` | 1,176,740 | 32% → 33% | 30% → 30% |
| 15 min | `bd3ee805c688472b82c3e2f5476ee446` | 3,562,216 | 33% → 0% (reset) | 30% → 30% |
| 60 min | `d25ef32a082a40498757da04292a8cc7` | 13,744,384 | 1% → 0% (two resets) | 30% → 31% |

Total measured usage was 18,483,340 tokens across all trial Conversations. Stage projections recorded at handoff were 8,825,550 tokens for the 15-minute stage and 14,248,864 for the 60-minute stage, using simple duration-proportional extrapolation from the preceding stage. The reported account percentages are rounded and include other account activity, including orchestration. Window resets invalidate direct five-hour quota subtraction. Subscription quota debit per trial and monetary cost are unavailable.

## Reproduction and limits

To check this publication from its public records, follow the [reproduction guide](../../../docs/verification/waiting-reproduction.md). The commands below need the private run directory or start new trials, and the current harness sends a different objective.

Use the commands in [the benchmark README](../README.md) with seed 70427, a fresh private run directory, and the updated stage runner, which pins the resolved app-server daemon release in the frozen plan for subsequent trials. This pinning correction was made after the measured trials. The [protocol](../../../docs/verification/waiting-after-pilot.md) defines the task prompt, controls, stage sequencing and eligibility. The measurements export includes frozen assignments and configuration, actual per-attempt daemon versions, outcome flags, numeric usage and timing, waiting choices, job outcomes, quota readings, group medians and paired analysis. The three figures can be regenerated by exporting the same private run directory using the final scorer.

Three trials per condition support descriptive comparisons only. Randomization mitigates some order effects, but the daemon update, variable agent choices, concurrent account usage, fixed startup/follow-up costs, and successful-pair selection remain limitations. The result applies to the simple synthetic task and this model, effort, host and observation setup. The pilot and persistence diagnostics are separate historical evidence. No disruption scenarios from issue #69 were included. Raw transcripts, original Conversation identifiers, literal values, credentials, and private paths were excluded from the published trial records and figures.
