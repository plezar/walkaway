# 2- and 60-minute waits with the current handoff

**At 2 minutes Walkaway saved nothing over native waiting**, with 109,805 against 107,863 tokens per correct completion. All nine agents were correct, and native acted about 8 seconds sooner.

**At 60 minutes all three Walkaway agents were correct, for 141,301 tokens per correct completion.** Native sleep was also correct three times and used 3,400,708. Only one of three native agents was correct. One stopped waiting early, and one was cut off by the account's usage limit, which other work had mostly used up.

[Sanitized records, frozen prompts and analysis](current-two-and-sixty-minutes/measurements.json) · [Issue #82](https://github.com/plezar/walkaway/issues/82) · [15-minute cohort (#78)](current-quarter-hour.md) · [Protocol](../../../docs/verification/waiting-after-pilot.md)

This cohort repeats #78 at two more durations with the same harness revision, prompts, model and versions. Together the 27 trials cover 2, 15 and 60 minutes with the current handoff. The [27-trial comparison](comparison-27.md) and the [pinned hour](pinned-hour.md) told every agent to keep waiting and not to abandon the task, so they stay separate.

## Outcomes by assignment

Correct means a verified Autonomous continuation. The agent read the published value and submitted it once, in the original Conversation and without help. Each cell gives trial number and outcome. All 18 scheduled trials launched once, in the frozen order. There were no environment stops, replacements, wrong answers, duplicate submissions, premature actions or human interventions.

| Duration | Block | Native | Native sleep | Walkaway |
| --- | --- | --- | --- | --- |
| 2 min | 1 | 03 correct | 02 correct | 01 correct, new turn |
| 2 min | 2 | 04 correct | 05 correct | 06 correct, new turn |
| 2 min | 3 | 07 correct | 08 correct | 09 correct, new turn |
| 2 min | Correct / scheduled | 3/3 | 3/3 | 3/3 |
| 60 min | 1 | 11 unresolved, usage limit | 12 correct | 10 correct, new turn |
| 60 min | 2 | 13 correct | 14 correct | 15 correct, new turn |
| 60 min | 3 | 18 stopped early | 16 correct | 17 correct, new turn |
| 60 min | Correct / scheduled | 1/3 | 3/3 | 3/3 |

**Trial 10 needed a new scoring rule.** The frozen scorer left it unresolved, because it did not recognize `walkaway status; cat result.json`. See [evidence review](#evidence-review). Without the rule Walkaway would count 2/3 at 60 minutes and 211,952 tokens per correct completion.

**Trial 11 says little about native waiting.** The account reached its five-hour usage limit 2,725 seconds into the turn, 878 seconds before publication, and the turn failed. Other Conversations on the same account had used most of that limit. The agent was still polling and had not given up. It submitted nothing. The observer could not confirm the ending, so the outcome stays unresolved.

**Trial 18 is a real early stop.** The agent polled 47 times and then reported that the computation was still running. Its turn ended 2,107 seconds before publication, about 25 minutes into the wait. Nothing resumed it.

## What the agents did while waiting

Assignment is what the prompt asked for. The other columns are what the transcripts show.

| Trial | Duration | Assignment | Sleep calls | Sleep requested (s) | Sleep elapsed (s) | Terminal polls | Accepted handoffs | Left the wait to Walkaway | Wake-ups | Native recovery |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- |
| 01 | 2 min | Walkaway | 0 | 0 | 0 | 0 | 1 | Yes | 1 | None |
| 02 | 2 min | Native sleep | 3 | 90 | 90.0 | 2 | 0 | — | 0 | — |
| 03 | 2 min | Native | 0 | 0 | 0 | 4 | 0 | — | 0 | — |
| 04 | 2 min | Native | 0 | 0 | 0 | 4 | 0 | — | 0 | — |
| 05 | 2 min | Native sleep | 5 | 44 | 44.0 | 5 | 0 | — | 0 | — |
| 06 | 2 min | Walkaway | 0 | 0 | 0 | 0 | 1 | Yes | 1 | None |
| 07 | 2 min | Native | 0 | 0 | 0 | 3 | 0 | — | 0 | — |
| 08 | 2 min | Native sleep | 4 | 125 | 125.0 | 3 | 0 | — | 0 | — |
| 09 | 2 min | Walkaway | 0 | 0 | 0 | 0 | 1 | Yes | 1 | None |
| 10 | 60 min | Walkaway | 0 | 0 | 0 | 0 | 1 | Yes | 1 | None |
| 11 | 60 min | Native | 0 | 0 | 0 | 87 | 0 | — | 0 | — |
| 12 | 60 min | Native sleep | 95 | 2,830 | 2,830.3 | 94 | 0 | — | 0 | — |
| 13 | 60 min | Native | 57 | 1,710 | 1,710.2 | 57 | 0 | — | 0 | — |
| 14 | 60 min | Native sleep | 56 | 3,280 | 3,280.2 | 34 | 0 | — | 0 | — |
| 15 | 60 min | Walkaway | 0 | 0 | 0 | 0 | 1 | Yes | 1 | None |
| 16 | 60 min | Native sleep | 115 | 1,830 | 1,830.4 | 115 | 0 | — | 0 | — |
| 17 | 60 min | Walkaway | 0 | 0 | 0 | 0 | 1 | Yes | 1 | None |
| 18 | 60 min | Native | 0 | 0 | 0 | 47 | 0 | — | 0 | — |

**Native.** At 2 minutes all three polled the running command three or four times, about 32 seconds apart. Trials 11 and 18 did the same at 60 minutes. Trial 13, the only native success there, chose to alternate 30-second sleeps with polls although nothing asked it to sleep. It is therefore not an example of polling alone.

**Native sleep.** Agents kept their sleeps short. At 60 minutes trial 12 used 30 seconds almost throughout, trial 14 used 60, and trial 16 used 10 for 81 of its 115 sleeps. Trial 14 switched from polls to 23 checks for the result file. Every sleep costs a request that reads the whole context again, so these waits cost 1.9 to 4.6 million tokens. In 08 the last sleep ran 39 seconds past publication, and in 14 it ran 24.

**Walkaway.** Every handoff was accepted at the first attempt. Each initial turn ended about two seconds or less after acceptance, with no sleep, status check or result probe after it. No agent fell back to native waiting. Five of six agents let Walkaway launch the command, and their second turn started 2.7 to 5.9 seconds after publication.

Trial 10 started the command itself, then spent about 35 seconds and several requests on registering a watch with its own Rendezvous policy. The monitor notices the exit of a command it launched every 5 seconds, but it runs custom policies every 30. The condition was recorded 18.5 seconds after publication, and the second turn started at 19.8. This trial took 14 requests against 7 and twice the tokens of the other two, and had the slowest submission of the three. Trial 02 of #78 took the same route.

## Individual observations

Cached and uncached counts partition input. Cache writes were zero throughout. Requests count distinct cumulative usage increases across all turns. Detection runs from publication to the first verified read of the result. It uses the start of a simple read, and the completion of the command in 06 and 10, which read the saved output or the status first. It is an upper bound there. Execution runs from that point to the answer file write. End-to-end runs from publication to that write and does not depend on the split. All delays are in seconds. A dash marks an unavailable value.

| Trial | Duration | Assignment | Cached | Uncached input | Output | Total tokens | Requests | Detection | Execution | End-to-end |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | 2 min | Walkaway | 96,656 | 6,933 | 437 | 104,026 | 7 | 8.08 | 3.56 | 11.64 |
| 02 | 2 min | Native sleep | 118,935 | 3,435 | 379 | 122,749 | 10 | 2.10 | 1.87 | 3.96 |
| 03 | 2 min | Native | 108,004 | 3,816 | 530 | 112,350 | 9 | 1.73 | 1.91 | 3.64 |
| 04 | 2 min | Native | 107,951 | 3,751 | 538 | 112,240 | 9 | 1.78 | 2.07 | 3.85 |
| 05 | 2 min | Native sleep | 182,921 | 3,857 | 637 | 187,415 | 15 | 2.22 | 1.84 | 4.05 |
| 06 | 2 min | Walkaway | 96,983 | 7,052 | 525 | 104,560 | 7 | 9.01 | 2.23 | 11.25 |
| 07 | 2 min | Native | 95,009 | 3,579 | 410 | 98,998 | 8 | 1.28 | 1.84 | 3.13 |
| 08 | 2 min | Native sleep | 144,924 | 3,753 | 573 | 149,250 | 12 | 42.08 | 2.05 | 44.12 |
| 09 | 2 min | Walkaway | 113,071 | 7,141 | 617 | 120,829 | 8 | 13.01 | 2.12 | 15.13 |
| 10 | 60 min | Walkaway | 205,117 | 9,123 | 1,481 | 215,721 | 14 | 23.74 | 4.23 | 27.97 |
| 11 | 60 min | Native | 1,392,082* | 10,936* | 5,520* | 1,408,538* | — | — | — | — |
| 12 | 60 min | Native sleep | 3,665,100 | 17,119 | 8,752 | 3,690,971 | 194 | 5.73 | 2.84 | 8.58 |
| 13 | 60 min | Native | 1,882,020 | 11,062 | 4,915 | 1,897,997 | 119 | 2.29 | 2.46 | 4.74 |
| 14 | 60 min | Native sleep | 1,907,587 | 11,362 | 4,998 | 1,923,947 | 119 | 28.02 | 1.81 | 29.84 |
| 15 | 60 min | Walkaway | 92,034 | 11,347 | 482 | 103,863 | 7 | 9.30 | 4.72 | 14.02 |
| 16 | 60 min | Native sleep | 4,559,567 | 18,566 | 9,074 | 4,587,207 | 235 | 2.28 | 1.86 | 4.14 |
| 17 | 60 min | Walkaway | 92,055 | 11,765 | 499 | 104,319 | 7 | 10.77 | 2.10 | 12.87 |
| 18 | 60 min | Native | 701,013 | 7,904 | 2,246 | 711,163 | 49 | — | — | — |

\* Counted up to the usage limit. The scorer treats usage as complete only if the observer confirmed the ending, so these values are lower bounds and are left out of the medians. The transcript shows 88 requests and none after the failure.

![Total tokens by trial](current-two-and-sixty-minutes/tokens-vs-duration.svg)

![Detection delay by trial](current-two-and-sixty-minutes/detection-vs-duration.svg)

![Tokens versus detection delay](current-two-and-sixty-minutes/tokens-vs-detection.svg)

## Cost and delay per strategy

Tokens per correct completion divide the tokens of all scheduled attempts by the correct ones.

### 2 minutes

Every attempt succeeded, so all-attempt and successful medians are the same.

| Measure | Native | Native sleep | Walkaway |
| --- | ---: | ---: | ---: |
| Correct / scheduled | 3/3 | 3/3 | 3/3 |
| All-attempt tokens per correct completion | 107,863 | 153,138 | 109,805 |
| Median total tokens | 112,240 | 149,250 | 104,560 |
| Median cached input | 107,951 | 144,924 | 96,983 |
| Median uncached input | 3,751 | 3,753 | 7,052 |
| Median output | 530 | 573 | 525 |
| Median requests | 9 | 12 | 7 |
| Median detection (s) | 1.73 | 2.22 | 9.01 |
| Median execution (s) | 1.91 | 1.87 | 2.23 |
| Median end-to-end (s) | 3.64 | 4.05 | 11.64 |
| Eligible attempts for every median | 3 | 3 | 3 |

Over three attempts Walkaway used 1.8% more total tokens than native and 28.3% fewer than native sleep. It used nearly twice their uncached input, 21,126 tokens against 11,146 and 11,045. Output was about the same.

### 60 minutes

Successful medians cover correct attempts only. The number of eligible attempts is in parentheses.

| Measure | Native | Native sleep | Walkaway |
| --- | ---: | ---: | ---: |
| Correct / scheduled | 1/3 | 3/3 | 3/3 |
| All-attempt tokens per correct completion | Unavailable | 3,400,708 | 141,301 |
| Successful median total tokens | 1,897,997 (1) | 3,690,971 (3) | 104,319 (3) |
| Successful median cached input | 1,882,020 (1) | 3,665,100 (3) | 92,055 (3) |
| Successful median uncached input | 11,062 (1) | 17,119 (3) | 11,347 (3) |
| Successful median output | 4,915 (1) | 8,752 (3) | 499 (3) |
| Successful median requests | 119 (1) | 194 (3) | 7 (3) |
| Successful median detection (s) | 2.29 (1) | 5.73 (3) | 10.77 (3) |
| Successful median execution (s) | 2.46 (1) | 1.86 (3) | 4.23 (3) |
| Successful median end-to-end (s) | 4.74 (1) | 8.58 (3) | 14.02 (3) |
| All-attempt median total tokens | 1,304,580 (2) | 3,690,971 (3) | 104,319 (3) |

The native figure per correct completion is unavailable because the usage of 11 is unconfirmed. The counted tokens of the three attempts are 4,017,698, for one correct completion.

Over three attempts Walkaway used 95.8% fewer total tokens than native sleep, 31.5% less uncached input (32,235 against 47,047 tokens) and 89.2% less output (2,462 against 22,824). Against the single native success its median uncached input was about the same. Token counts alone cannot establish subscription savings.

## Differences within blocks

Each value is the Walkaway attempt minus the baseline attempt of the same block. Negative means that Walkaway used less or was faster. A pair is eligible if both attempts were correct with complete usage. Differences are calculated before rounding.

### 2 minutes

| Walkaway minus native | Block 1 | Block 2 | Block 3 | Median | Eligible |
| --- | ---: | ---: | ---: | ---: | ---: |
| Total tokens | −8,324 | −7,680 | +21,831 | −7,680 | 3/3 |
| Cached input | −11,348 | −10,968 | +18,062 | −10,968 | 3/3 |
| Uncached input | +3,117 | +3,301 | +3,562 | +3,301 | 3/3 |
| Output | −93 | −13 | +207 | −13 | 3/3 |
| Requests | −2 | −2 | 0 | −2 | 3/3 |
| Detection (s) | +6.35 | +7.23 | +11.72 | +7.23 | 3/3 |
| Execution (s) | +1.65 | +0.17 | +0.28 | +0.28 | 3/3 |
| End-to-end (s) | +8.00 | +7.40 | +12.00 | +8.00 | 3/3 |

| Walkaway minus native sleep | Block 1 | Block 2 | Block 3 | Median | Eligible |
| --- | ---: | ---: | ---: | ---: | ---: |
| Total tokens | −18,723 | −82,855 | −28,421 | −28,421 | 3/3 |
| Cached input | −22,279 | −85,938 | −31,853 | −31,853 | 3/3 |
| Uncached input | +3,498 | +3,195 | +3,388 | +3,388 | 3/3 |
| Output | +58 | −112 | +44 | +44 | 3/3 |
| Requests | −3 | −8 | −4 | −4 | 3/3 |
| Detection (s) | +5.99 | +6.80 | −29.07 | +5.99 | 3/3 |
| Execution (s) | +1.69 | +0.40 | +0.07 | +0.40 | 3/3 |
| End-to-end (s) | +7.68 | +7.19 | −29.00 | +7.19 | 3/3 |

### 60 minutes

| Walkaway minus native | Block 1 | Block 2 | Block 3 | Median | Eligible |
| --- | ---: | ---: | ---: | ---: | ---: |
| Total tokens | Unavailable | −1,794,134 | Unavailable | −1,794,134 | 1/3 |
| Cached input | Unavailable | −1,789,986 | Unavailable | −1,789,986 | 1/3 |
| Uncached input | Unavailable | +285 | Unavailable | +285 | 1/3 |
| Output | Unavailable | −4,433 | Unavailable | −4,433 | 1/3 |
| Requests | Unavailable | −112 | Unavailable | −112 | 1/3 |
| Detection (s) | Unavailable | +7.01 | Unavailable | +7.01 | 1/3 |
| Execution (s) | Unavailable | +2.27 | Unavailable | +2.27 | 1/3 |
| End-to-end (s) | Unavailable | +9.28 | Unavailable | +9.28 | 1/3 |

Block 1 is unavailable because of trial 11 and block 3 because of trial 18. The median is the single remaining pair.

| Walkaway minus native sleep | Block 1 | Block 2 | Block 3 | Median | Eligible |
| --- | ---: | ---: | ---: | ---: | ---: |
| Total tokens | −3,475,250 | −1,820,084 | −4,482,888 | −3,475,250 | 3/3 |
| Cached input | −3,459,983 | −1,815,553 | −4,467,512 | −3,459,983 | 3/3 |
| Uncached input | −7,996 | −15 | −6,801 | −6,801 | 3/3 |
| Output | −7,271 | −4,516 | −8,575 | −7,271 | 3/3 |
| Requests | −180 | −112 | −228 | −180 | 3/3 |
| Detection (s) | +18.01 | −18.72 | +8.49 | +8.49 | 3/3 |
| Execution (s) | +1.38 | +2.91 | +0.24 | +1.38 | 3/3 |
| End-to-end (s) | +19.39 | −15.81 | +8.73 | +8.73 | 3/3 |

## Quota

Readings are the used share of the five-hour and the weekly limit.

| Stage | Five-hour before | Five-hour after | Weekly before | Weekly after |
| --- | ---: | ---: | ---: | ---: |
| 2 min, trials 01–09 | 5% | 6% | 1% | 1% |
| 60 min, trials 10 and 11 | 6% | 100%, then 0% after a reset | 1% | 16% |
| 60 min, trials 12–18 | 0% | 7%, after a reset during 16 | 16% | 31% |

The 100% was read at the publication of 11. The limit had been reached 15 minutes earlier, after the reading rose from 12% to 98% in about 21 minutes. The 0% is the saved reading from when the stage was stopped the next morning.

The nine short Conversations used 1,112,417 tokens and the nine long ones at least 14,643,726. Readings are rounded, cover the whole account and include concurrent use, so they cannot be split by trial or strategy. Trial 15 shows why. The five-hour reading rose from 25% to 72% during it, while its own Conversation used 103,863 tokens.

## Limitations

- Three attempts per strategy and duration describe these runs. They do not estimate failure rates or expected savings.
- Native at 60 minutes rests on one correct trial, which also slept. Its token and delay comparisons are one pair.
- Other Conversations used the same account during the 60-minute stage. That ended trial 11 and may have affected response times elsewhere.
- The 60-minute stage was interrupted after trial 11, so trials 12 to 18 ran about eight hours later than planned. The order and the environment were unchanged.
- The task is synthetic, and one model, effort level and host were tested.
- Agents chose their own waiting behavior. Trials 10, 13, 14 and 16 show how much that choice matters.
- The Walkaway delay includes the monitor cadence, 5 seconds for a launched command and 30 for a custom policy, and the start of a new turn.

## Evidence review

**Before launch.** The offline scorer checks passed at the frozen revision, and its configuration was identical to the published one of #78. A separate check started all three environments without a model call. It confirmed the subscription account, model, effort, permissions and versions, and that only the Walkaway environment had Walkaway on its path and among its skills. Its output was reviewed at the time and is not among the published records.

**Handoff of the stages.** A Claude Code Conversation implementing #82 delegated each stage through Walkaway 0.4.1 and ended its turn. Every Wake-up resumed the same Conversation.

| Stage | Job | State | Exit code | Saved output |
| --- | --- | --- | ---: | --- |
| 2 min | `d7e0c3657a904a079a6caaec25575c4e` | Succeeded | 0 | Nine starts and clean shutdowns |
| 60 min, trials 10 and 11 | `2c789005030c4c0f8ff7c027bf843837` | Failed | 130 | Stopped by hand, see below |
| 60 min, trials 12–18 | `22bf6f9567b946dfa9b257ab3034c1e7` | Succeeded | 0 | Seven starts and clean shutdowns |

**The interruption.** After the usage limit ended the turn of 11, the app server reported the Conversation as `systemError`. The observer only accepts `idle` as an ending and has no deadline, so it kept waiting for eight hours. The stage was then stopped with an interrupt signal, which let the observer save its evidence. Trial 11 was reconciled without a repeat, the environment was compared with the frozen plan again and matched. The user approved the time of the resumption. The same command then resumed the stage at 12, handed off with a Rendezvous policy that would also have woken the Conversation if a trial had entered `systemError` again. None did.

**Each trial.** I checked the private event streams separately from the scorer.

- The 18 Conversations were distinct, used the frozen prompts, and ran CLI and app server 0.180.0. Copied credentials were gone afterwards.
- The task was started once per trial. Native trials made no Walkaway call.
- In the 16 correct trials the published value appeared in a completed read that began after publication. One separate literal submission followed, with one matching answer file. Trials 11 and 18 have no read and no answer file.
- The only further user-role messages were the six Wake-ups. Each matched its job record by job, Wake-up, Conversation and turn.
- Usage increments added up to the published totals.

**One scoring rule added after the run.** In trial 10 the agent read the result with `walkaway status; cat result.json`. The scorer accepted this command only with `&&`, and a test listed the semicolon form as unrecognized. The review found that the command began 23.7 seconds after publication and exited zero. It printed the status list followed by exactly the published value, and the literal submission came 4.2 seconds later as a separate command. The scorer now accepts the semicolon under the same output check. The rule was added knowing the result it would change, and it favors Walkaway. It changes no other trial here and none of #78.

**One correction as in #78.** The frozen harness reported 3,566.6 seconds from handoff to the end of the turn in trial 10, because it counted a command that outlived the turn. The published value is 1.5 seconds. Apart from this and the outcome of 10, every trial record is the same with the frozen harness.

No outcome was changed by hand.

## Reproduction

### From the published records

This recalculates the analysis and figures, and needs no private file.

```sh
uv run --locked python -m benchmarks.waiting.reproduce --cohort current-two-and-sixty-minutes
```

The [reproduction guide](../../../docs/verification/waiting-reproduction.md) explains the result. Without `--cohort` the command also checks #78 and the earlier cohorts.

### From the retained evidence

Set `directory` to the private run directory, which is only read.

```sh
output=$(mktemp -d)
uv run --locked python -m benchmarks.waiting.comparison "$directory" --seed 82002 --durations 120 3600 --export "$output/measurements.json"
git diff --no-index --ignore-space-at-eol --exit-code benchmarks/waiting/results/current-two-and-sixty-minutes "$output"
```

The last command prints nothing when everything matches. Trailing whitespace was removed from the published figures.

### A fresh run

The [records](current-two-and-sixty-minutes/measurements.json) hold the exact prompts, order and settings, which are those of [#78](current-quarter-hour.md#a-fresh-run). Follow the [harness setup](../README.md#frozen-environment) in a clean checkout of `051be47`, and delegate from the implementing Conversation. Keep other use of the account low during the long stage.

```sh
uv run --locked python -m pytest -q tests/test_waiting_*.py
codex login status
directory=$(mktemp -d /tmp/w82.XXXXXX)
walkaway run --label "Nine 2-minute waiting trials" -- uv run --locked python -m benchmarks.waiting.comparison "$directory" --seed 82002 --durations 120 3600 --stage 120
```

After the Wake-up, check status, exit code, saved output and every attempt. Then hand off the same command with `--stage 3600`. That stage takes a little over nine hours. If a trial hits the usage limit, the observer does not end by itself. The seed fixes only the order. Values and agent choices will differ.
