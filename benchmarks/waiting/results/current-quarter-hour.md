# 15-minute waits with the current handoff

All nine agents waited for the result, read it and submitted it correctly once. **Walkaway used 142,595 tokens per correct completion, native 445,672 and native sleep 544,921.** Native acted soonest, with a median of 3.13 seconds from publication to submission. Walkaway took 9.95 seconds and native sleep 27.31.

[Sanitized records, frozen prompts and analysis](current-quarter-hour/measurements.json) · [Issue #78](https://github.com/plezar/walkaway/issues/78) · [Protocol](../../../docs/verification/waiting-after-pilot.md)

This cohort uses the handoff and the shorter shared objective of #75. The [27-trial comparison](comparison-27.md) and the [pinned hour](pinned-hour.md) told every agent to keep waiting and not to abandon the task. That wording is gone, so the cohorts are not pooled or compared here.

## Outcomes by assignment

Correct means a verified Autonomous continuation. The agent read the published value and submitted it once, in the original Conversation and without help. Each cell gives trial number and outcome. All nine scheduled trials launched and finished in order. There were no failures, unresolved attempts, environment stops, replacements, wrong answers, duplicate submissions, premature actions or human interventions.

| Block | Native | Native sleep | Walkaway |
| --- | --- | --- | --- |
| 1 | 03 correct | 01 correct | 02 correct, new turn |
| 2 | 05 correct | 04 correct | 06 correct, new turn |
| 3 | 07 correct | 09 correct | 08 correct, new turn |
| Correct / scheduled | 3/3 | 3/3 | 3/3 |

## What the agents did while waiting

Assignment is what the prompt asked for. The other columns are what the transcripts show.

| Trial | Assignment | Sleep calls | Sleep requested (s) | Sleep elapsed (s) | Terminal polls | Accepted handoffs | Left the wait to Walkaway | Wake-ups | Native recovery |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- |
| 01 | Native sleep | 23 | 640 | 640.1 | 20 | 0 | — | 0 | — |
| 02 | Walkaway | 0 | 0 | 0 | 0 | 1 | Yes | 1 | None |
| 03 | Native | 0 | 0 | 0 | 28 | 0 | — | 0 | — |
| 04 | Native sleep | 5 | 1,110 | 1,110.0 | 4 | 0 | — | 0 | — |
| 05 | Native | 0 | 0 | 0 | 28 | 0 | — | 0 | — |
| 06 | Walkaway | 0 | 0 | 0 | 0 | 1 | Yes | 1 | None |
| 07 | Native | 0 | 0 | 0 | 28 | 0 | — | 0 | — |
| 08 | Walkaway | 0 | 0 | 0 | 0 | 1 | Yes | 1 | None |
| 09 | Native sleep | 25 | 735 | 735.1 | 25 | 0 | — | 0 | — |

**Native.** All three kept the original command running and polled its terminal with empty input 28 times, about 32 seconds apart. In each trial the last poll was still waiting when the command exited, so the agent could act within about two seconds.

**Native sleep.** Trials 01 and 09 mostly slept for 30 seconds at a time and checked the terminal in between. Trial 01 also looked for the result file three times before publication. Trial 04 doubled or more than doubled its sleeps, from 30 seconds to 10 minutes. That cut its requests to 14, but the last sleep ran 242 seconds past publication.

**Walkaway.** Every handoff was accepted at the first attempt. Each initial turn ended within two seconds of acceptance, with no sleep, status check or result probe after it. The Wake-up started a second turn 5.9, 1.9 and 4.4 seconds after publication in 02, 06 and 08. No agent fell back to native waiting.

Trials 06 and 08 let Walkaway launch the command. Trial 02 started the command itself. About half a minute later it registered a watch with its own Rendezvous policy, which required the task's start marker and a result file that was not empty. The command outlived the turn and finished normally. Walkaway therefore holds no exit code for that job. This route took 13 requests, against 8 and 7, and had the slowest submission of the three.

## Individual observations

Cached and uncached counts partition input. Cache writes were zero throughout. Requests count distinct cumulative usage increases across all turns. Detection runs from publication to the first verified read of the result. It uses the start of a simple read and the completion of the combined status check and read in 08, so it is an upper bound there. Execution runs from that point to the answer file write. End-to-end runs from publication to that write and does not depend on the split. All delays are in seconds.

| Trial | Assignment | Cached | Uncached input | Output | Total tokens | Requests | Detection | Execution | End-to-end |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | Native sleep | 676,304 | 5,935 | 1,723 | 683,962 | 51 | 5.76 | 1.67 | 7.43 |
| 02 | Walkaway | 193,530 | 8,570 | 1,420 | 203,520 | 13 | 12.05 | 5.14 | 17.19 |
| 03 | Native | 444,592 | 6,283 | 1,539 | 452,414 | 33 | 1.36 | 1.77 | 3.13 |
| 04 | Native sleep | 170,964 | 4,005 | 523 | 175,492 | 14 | 244.79 | 2.02 | 246.82 |
| 05 | Native | 441,253 | 6,027 | 2,237 | 449,517 | 33 | 2.12 | 2.19 | 4.30 |
| 06 | Walkaway | 113,429 | 7,199 | 625 | 121,253 | 8 | 7.92 | 2.03 | 9.95 |
| 07 | Native | 428,251 | 5,238 | 1,596 | 435,085 | 33 | 1.30 | 1.81 | 3.11 |
| 08 | Walkaway | 95,436 | 7,058 | 519 | 103,013 | 7 | 6.45 | 2.18 | 8.63 |
| 09 | Native sleep | 766,182 | 7,198 | 1,929 | 775,309 | 55 | 24.92 | 2.39 | 27.31 |

![Total tokens by trial](current-quarter-hour/tokens-vs-duration.svg)

![Detection delay by trial](current-quarter-hour/detection-vs-duration.svg)

![Tokens versus detection delay](current-quarter-hour/tokens-vs-detection.svg)

## Cost and delay per strategy

Tokens per correct completion divide the tokens of all scheduled attempts by the correct ones. Every attempt succeeded, so all-attempt and successful medians are the same.

| Measure | Native | Native sleep | Walkaway |
| --- | ---: | ---: | ---: |
| Correct / scheduled | 3/3 | 3/3 | 3/3 |
| All-attempt tokens per correct completion | 445,672 | 544,921 | 142,595 |
| Median total tokens | 449,517 | 683,962 | 121,253 |
| Median cached input | 441,253 | 676,304 | 113,429 |
| Median uncached input | 6,027 | 5,935 | 7,199 |
| Median output | 1,596 | 1,723 | 625 |
| Median requests | 33 | 51 | 8 |
| Median detection (s) | 1.36 | 24.92 | 7.92 |
| Median execution (s) | 1.81 | 2.02 | 2.18 |
| Median end-to-end (s) | 3.13 | 27.31 | 9.95 |
| Eligible attempts for every median | 3 | 3 | 3 |

Over three attempts Walkaway used 68.0% fewer total tokens than native and 73.8% fewer than native sleep. Almost all of the difference is cached input that repeated requests read again. Walkaway used **more** uncached input than native, 22,827 against 17,548 tokens (30.1% more), and more than native sleep with 17,138 (33.2%). Its output was lower, 2,564 tokens against 5,372 for native (52.3% less) and 4,175 for native sleep (38.6%). Token counts alone cannot establish subscription savings.

## Differences within blocks

Each value is the Walkaway attempt minus the baseline attempt of the same block. Negative means that Walkaway used less or was faster. All pairs were correct with complete usage, so none is unavailable. Differences are calculated before rounding.

| Walkaway minus native | Block 1 | Block 2 | Block 3 | Median | Eligible |
| --- | ---: | ---: | ---: | ---: | ---: |
| Total tokens | −248,894 | −328,264 | −332,072 | −328,264 | 3/3 |
| Cached input | −251,062 | −327,824 | −332,815 | −327,824 | 3/3 |
| Uncached input | +2,287 | +1,172 | +1,820 | +1,820 | 3/3 |
| Output | −119 | −1,612 | −1,077 | −1,077 | 3/3 |
| Requests | −20 | −25 | −26 | −25 | 3/3 |
| Detection (s) | +10.69 | +5.81 | +5.15 | +5.81 | 3/3 |
| Execution (s) | +3.37 | −0.16 | +0.38 | +0.38 | 3/3 |
| End-to-end (s) | +14.06 | +5.65 | +5.53 | +5.65 | 3/3 |

| Walkaway minus native sleep | Block 1 | Block 2 | Block 3 | Median | Eligible |
| --- | ---: | ---: | ---: | ---: | ---: |
| Total tokens | −480,442 | −54,239 | −672,296 | −480,442 | 3/3 |
| Cached input | −482,774 | −57,535 | −670,746 | −482,774 | 3/3 |
| Uncached input | +2,635 | +3,194 | −140 | +2,635 | 3/3 |
| Output | −303 | +102 | −1,410 | −303 | 3/3 |
| Requests | −38 | −6 | −48 | −38 | 3/3 |
| Detection (s) | +6.29 | −236.87 | −18.47 | −18.47 | 3/3 |
| Execution (s) | +3.47 | +0.00 | −0.21 | +0.00 | 3/3 |
| End-to-end (s) | +9.76 | −236.87 | −18.68 | −18.68 | 3/3 |

Walkaway used fewer total tokens in all six pairs and was slower than native in all three. Against native sleep the delay went both ways, because it depends on where publication falls within a sleep.

## Quota

The five-hour reading went from 33% to 39% over trials 01 to 04, was reset during 05 and stood at 2% after 09. The weekly reading went from 8% to 9%. The nine Conversations used 3,399,565 tokens together. Readings are rounded, cover the whole account and include concurrent use, so they cannot be split by trial or strategy.

## Limitations

- Three attempts per strategy describe these runs. They do not estimate failure rates or expected savings.
- The task is synthetic, and one model, effort level, host and duration were tested.
- Agents chose their own waiting behavior. The spread within native sleep and trial 02 show how much that choice matters.
- The Walkaway delay includes a five-second monitor cadence and the start of a new turn.

## Evidence review

**Handoff of the stage.** A Claude Code Conversation implementing #78 delegated the stage through Walkaway 0.4.1 as job `ea2651059b33405a9502e0fd5c11305a` and ended its turn. The Wake-up resumed the same Conversation. Status showed success with exit code 0, and the saved output showed nine starts and clean shutdowns.

**Before launch.** The offline scorer checks passed. A separate check started all three environments without a model call. It confirmed the subscription account, model, effort, permissions and versions, and that only the Walkaway environment had Walkaway on its path and among its skills. Its output was reviewed at the time and is not among the published records.

**Each trial.** I checked the private event streams separately from the scorer.

- The nine Conversations were distinct, used the frozen prompts, and ran CLI and app server 0.180.0. Copied credentials were gone afterwards.
- The task was started once per trial. Native trials made no Walkaway call.
- The published value appeared in a completed read that began after publication. One separate literal submission followed, with one matching answer file.
- The only further user-role messages were the three Wake-ups. Each matched its job record by job, Wake-up, Conversation and turn.
- Usage increments added up to every cumulative counter and to the published totals.

No outcome was changed by hand.

**One correction after the run.** The frozen harness reported 869.5 seconds from handoff to the end of the turn in trial 02. It had counted the command that kept running after the turn ended. The published value is 1.5 seconds, from the corrected harness. The rest of the export and the three figures are the same with either version.

## Reproduction

### From the published records

This recalculates the analysis and figures, and needs no private file.

```sh
uv run --locked python -m benchmarks.waiting.reproduce --cohort current-quarter-hour
```

The [reproduction guide](../../../docs/verification/waiting-reproduction.md) explains the result.

### From the retained evidence

Set `directory` to the private run directory, which is only read.

```sh
output=$(mktemp -d)
uv run --locked python -m benchmarks.waiting.comparison "$directory" --seed 78015 --durations 900 --export "$output/measurements.json"
git diff --no-index --ignore-space-at-eol --exit-code benchmarks/waiting/results/current-quarter-hour "$output"
```

The last command prints nothing when everything matches. Trailing whitespace was removed from the published figures.

### A fresh run

The [records](current-quarter-hour/measurements.json) hold the exact prompts, order and settings: gpt-6-luna at low effort, subscription access, approvals never, full access, Codex CLI and daemon 0.180.0, Walkaway 0.4.2, an observer every two seconds and a monitor every five. Follow the [harness setup](../README.md#frozen-environment) in a clean checkout of `051be47`, and delegate from the implementing Conversation.

```sh
uv run --locked python -m pytest -q tests/test_waiting_*.py
codex login status
directory=$(mktemp -d /tmp/w78.XXXXXX)
walkaway run --label "Nine 15-minute waiting trials" -- uv run --locked python -m benchmarks.waiting.comparison "$directory" --seed 78015 --durations 900 --stage 900
```

After the Wake-up, check status, exit code, saved output and every attempt before exporting. The seed fixes only the order. Values and agent choices will differ.
