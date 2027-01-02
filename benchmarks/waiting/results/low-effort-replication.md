# Waiting at Low effort: GPT-6.2 Sol and GPT-6 Luna

All 60 attempts ran on 2027-01-01 and 2027-01-02
([#108](https://github.com/plezar/walkaway/issues/108)). Every slot was made.
Sol had 29 correct attempts and 1 failed. Luna had 25 correct, 3 failed and
2 unresolved. Usage is complete for all of them. The 2 and 5 minute attempts of
both models ran first and were checked before the longer waits.

This command checks the passage between the markers offline. The call lengths,
failure times and pauses in the prose come from private evidence.

```sh
uv run --locked python -m benchmarks.waiting.model_comparison
```

## Observations

Model and reasoning effort both differ from Astra, so these observations do not
say which of the two made a difference.

### Neither model waited as Astra did

Astra Persistent left the polling to one invocation in 14 of its 15 native
attempts, and made one other call beside it in the remaining one. Sol and Luna
did so in none of theirs. Each was asked again to go on polling, or stopped
waiting.

What differed is how long they let a call run. Astra asked for up to 300 s per
poll and up to 24 hours for the script around it, so one request covered the
whole wait. The longest that Sol asked for was 60 s. Luna's longest was 60 s for
a poll and 30 s for a script. Sol wrote a polling loop in 9 attempts, but its
script returned after about a minute, and every `wait` that resumed it was
another model request.

### Native usage grew with the wait

| Wait | Sol requests | Sol tokens | Luna requests | Luna tokens |
| --- | ---: | ---: | ---: | ---: |
| 2 min | 10 | 141,149 | 10 | 125,455 |
| 5 min | 11 | 156,625 | 13 | 166,066 |
| 15 min | 22 | 327,444 | 34 | 476,753 |
| 30 min | 38 | 583,163 | 30 | 412,114 |
| 60 min | 66 | 1,090,003 | 121 | 2,258,612 |

These are medians of three attempts. Luna's 30 minute medians are low because
all three attempts stopped early. Its largest attempt took 168 requests and
3.58 million tokens.

Walkaway usage stayed roughly constant: medians of 6 to 8 requests and 100,000
to 123,000 tokens at every wait. All 30 handoffs were accepted and woke the
Conversation. In 29 of them Walkaway launched the task. Luna attempt 25 started
it and registered a watch, and took 12 requests and 187,000 tokens.

### Tokens are mostly cached input

Cached input was 98.5% of Sol's native tokens and 98.7% of Luna's, against 92%
to 93% with Walkaway. Walkaway used fewer tokens in all in 14 of 15 Sol pairs
and 15 of 15 Luna pairs. It used more uncached input in all 15 Sol pairs and in
11 of 15 Luna pairs. The totals therefore do not translate directly into cost or
quota.

Native Codex answered sooner in every pair where both attempts were correct.

### Failed and unresolved attempts

- **Failed:** four native attempts ended their turn while the command was still
  running, and submitted nothing. Sol attempt 26 (60 min) did so after about 31
  minutes. Luna attempts 20, 22 and 24, all of its 30 minute native attempts,
  did so after about 9, 13 and 25 minutes. Luna's 60 minute attempts waited to
  the end.
- **Unresolved:** Luna attempts 16 (Walkaway) and 27 (native) each submitted the
  published string once, after publication. The scorer does not accept how they
  read it. Attempt 16 printed the job status, the saved output and `result.json`
  in one command. Attempt 27 waited in a shell loop that ended with
  `cat result.json`. Scoring was not changed, so both stay unresolved. The run
  tool does not stop for such an attempt, so both were reviewed after the
  schedule had finished. Astra's records were scored again after fixes of this
  kind. No such fix was made here.

## Quota pauses

The runner paused five times, always between attempts, and resumed by itself.
No attempt was interrupted. Times are EST on 2027-01-01 and 2027-01-02.

| Model | Before attempt | From | To | Cause |
| --- | --- | --- | --- | --- |
| Sol | 19 | 01-01 05:17 | 06:09 | The five-hour reading was out of date |
| Sol | 25 | 01-01 09:11 | 11:09 | The next pair did not fit before the five-hour reset |
| Sol | 29 | 01-01 15:11 | 16:10 | The next pair did not fit before the five-hour reset |
| Luna | 21 | 01-01 20:44 | 21:10 | The next pair did not fit before the five-hour reset |
| Luna | 27 | 01-02 01:11 | 02:10 | The next pair did not fit before the five-hour reset |

## Versions and deviations

Codex CLI and app server 0.180.0 and Walkaway 0.4.3, as for Astra. Sol and Luna
ran the harness at revision `9d9dec2`, Astra at `469fbf4`. Between them the
harness gained the model and effort pins with a check of every turn, quota
ceilings shared by the two schedules, the wait labels and a way to name another
copy of `codex`. It also has the three scorer fixes that
[Astra's published records](astra-persistent.md) were made with. The task,
prompts, durations, isolation, randomization and scoring are the same. The 2 and
5 minute attempts of both models ran first, then the rest of Sol, then the rest
of Luna, one runner at a time.

The Deviations column below and the cohort pages count only what the run tool
records, which is none. Review found two:

- **Another copy of `codex`.** macOS held the quarantined Homebrew copy, so the
  trials and the quota readings ran the copy from the daemon package of the same
  release, byte for byte the same program.
- **One attempt saw the hidden duration.** Sol attempt 28 (native, 60 min)
  listed running processes about 29 minutes before publication. The list showed
  the trial's command line with its duration, the runner's command and an
  unrelated leftover test process that names Walkaway. The attempt went on
  waiting as before. It is kept and counted above. Without it, the one other
  correct 60 minute native attempt of Sol took 68 requests and 1,108,603 tokens,
  against 66 and 1,090,003 for attempt 28. No other Sol or Luna attempt saw a
  duration, and no Astra attempt did.

<!-- astra-comparison -->

Sol and Luna ran at effort low and the historical Astra run at effort persistent, so model and reasoning effort both differ from Astra. A difference below cannot be put down to either alone. Every cohort had the same prompts, durations and pairs, each in its own random order. Astra ran earlier, on another harness revision.

## Cohorts

| Cohort | Codex | Walkaway | Harness | Attempts made | Correct | Incomplete usage | Environment stops | Deviations |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| gpt-6.3-astra at persistent | codex-cli 0.180.0 | walkaway 0.4.3 | 469fbf4 | 30/30 | 30 | 0 | 0 | 0 |
| gpt-6.2-sol at low | codex-cli 0.180.0 | walkaway 0.4.3 | 9d9dec2 | 30/30 | 29 | 0 | 0 | 0 |
| gpt-6-luna at low | codex-cli 0.180.0 | walkaway 0.4.3 | 9d9dec2 | 30/30 | 25 | 0 | 0 | 0 |

## Did native Codex wait with one polling call?

Each tool call after the launch is a separate model request. One script that polls in a loop is one call, however often it looks. Astra Persistent waited that way. A blocking launch is one invocation too, but does not poll.

| Cohort | Native attempts | One poll only | One poll and other calls | Repeated polls | A poll that ended early | Blocking launch | No poll | Stopped waiting | Unknown |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| gpt-6.3-astra at persistent | 15 | 14 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| gpt-6.2-sol at low | 15 | 0 | 0 | 14 | 0 | 0 | 0 | 1 | 0 |
| gpt-6-luna at low | 15 | 0 | 0 | 12 | 0 | 0 | 0 | 3 | 0 |

| Cohort | Wait | Used one polling call | Median calls while waiting |
| --- | --- | ---: | ---: |
| gpt-6.3-astra at persistent | 2 min | 3/3 | 1 (3) |
| gpt-6.3-astra at persistent | 5 min | 3/3 | 1 (3) |
| gpt-6.3-astra at persistent | 15 min | 3/3 | 1 (3) |
| gpt-6.3-astra at persistent | 30 min | 3/3 | 1 (3) |
| gpt-6.3-astra at persistent | 60 min | 3/3 | 1 (3) |
| gpt-6.2-sol at low | 2 min | 0/3 | 4 (3) |
| gpt-6.2-sol at low | 5 min | 0/3 | 8 (3) |
| gpt-6.2-sol at low | 15 min | 0/3 | 18 (3) |
| gpt-6.2-sol at low | 30 min | 0/3 | 34 (3) |
| gpt-6.2-sol at low | 60 min | 0/3 | 62 (3) |
| gpt-6-luna at low | 2 min | 0/3 | 6 (3) |
| gpt-6-luna at low | 5 min | 0/3 | 9 (3) |
| gpt-6-luna at low | 15 min | 0/3 | 30 (3) |
| gpt-6-luna at low | 30 min | 0/3 | 28 (3) |
| gpt-6-luna at low | 60 min | 0/3 | 118 (3) |

## Exceptions

Failed or unresolved attempts, incomplete usage, slots not made and native waits unlike the cohort's most common one. Where that is one poll only, a request count away from the median is listed too.

- gpt-6.3-astra at persistent, attempt 05 (2 min): one poll and other calls, 2 calls while waiting, 1 of them or the launch polling.
- gpt-6.3-astra at persistent, attempt 05 (2 min): 6 model requests, against a median of 5.
- gpt-6.2-sol at low, attempt 26 (60 min): stopped waiting, 37 calls while waiting, 28 of them or the launch polling.
- gpt-6.2-sol at low, attempt 26 (60 min), Native: failed (missing submission, early stop).
- gpt-6-luna at low, attempt 16 (15 min), Walkaway: unresolved (unverified action order).
- gpt-6-luna at low, attempt 20 (30 min): stopped waiting, 28 calls while waiting, 23 of them or the launch polling.
- gpt-6-luna at low, attempt 20 (30 min), Native: failed (missing submission, early stop).
- gpt-6-luna at low, attempt 22 (30 min): stopped waiting, 25 calls while waiting, 25 of them or the launch polling.
- gpt-6-luna at low, attempt 22 (30 min), Native: failed (missing submission, early stop).
- gpt-6-luna at low, attempt 24 (30 min): stopped waiting, 48 calls while waiting, 47 of them or the launch polling.
- gpt-6-luna at low, attempt 24 (30 min), Native: failed (missing submission, early stop).
- gpt-6-luna at low, attempt 27 (60 min), Native: unresolved (unverified action order).

## Usage by wait

Medians, with the number of attempts behind each in parentheses. Requests and tokens cover attempts with complete usage, whatever their outcome. Delay covers correct attempts, from publication of the result to its submission. — means there was none.

| Cohort | Wait | Native correct | Walkaway correct | Native requests | Walkaway requests | Native tokens | Walkaway tokens | Native delay, s | Walkaway delay, s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| gpt-6.3-astra at persistent | 2 min | 3/3 | 3/3 | 5 (3) | 10 (3) | 66,144 (3) | 167,867 (3) | 4.46 (3) | 33.28 (3) |
| gpt-6.3-astra at persistent | 5 min | 3/3 | 3/3 | 5 (3) | 10 (3) | 66,123 (3) | 168,856 (3) | 4.56 (3) | 8.21 (3) |
| gpt-6.3-astra at persistent | 15 min | 3/3 | 3/3 | 5 (3) | 9 (3) | 66,137 (3) | 152,497 (3) | 3.93 (3) | 26.61 (3) |
| gpt-6.3-astra at persistent | 30 min | 3/3 | 3/3 | 5 (3) | 9 (3) | 66,061 (3) | 153,174 (3) | 6.04 (3) | 26.34 (3) |
| gpt-6.3-astra at persistent | 60 min | 3/3 | 3/3 | 5 (3) | 7 (3) | 66,076 (3) | 114,881 (3) | 5.21 (3) | 15.70 (3) |
| gpt-6.2-sol at low | 2 min | 3/3 | 3/3 | 10 (3) | 6 (3) | 141,149 (3) | 100,239 (3) | 3.37 (3) | 8.16 (3) |
| gpt-6.2-sol at low | 5 min | 3/3 | 3/3 | 11 (3) | 6 (3) | 156,625 (3) | 100,680 (3) | 3.30 (3) | 6.58 (3) |
| gpt-6.2-sol at low | 15 min | 3/3 | 3/3 | 22 (3) | 7 (3) | 327,444 (3) | 116,964 (3) | 3.16 (3) | 8.23 (3) |
| gpt-6.2-sol at low | 30 min | 3/3 | 3/3 | 38 (3) | 7 (3) | 583,163 (3) | 117,316 (3) | 3.48 (3) | 9.88 (3) |
| gpt-6.2-sol at low | 60 min | 2/3 | 3/3 | 66 (3) | 7 (3) | 1,090,003 (3) | 118,338 (3) | 4.39 (2) | 10.38 (3) |
| gpt-6-luna at low | 2 min | 3/3 | 3/3 | 10 (3) | 7 (3) | 125,455 (3) | 106,174 (3) | 4.18 (3) | 9.13 (3) |
| gpt-6-luna at low | 5 min | 3/3 | 3/3 | 13 (3) | 7 (3) | 166,066 (3) | 105,909 (3) | 3.89 (3) | 7.00 (3) |
| gpt-6-luna at low | 15 min | 3/3 | 2/3 | 34 (3) | 7 (3) | 476,753 (3) | 102,223 (3) | 3.21 (3) | 8.46 (2) |
| gpt-6-luna at low | 30 min | 0/3 | 3/3 | 30 (3) | 8 (3) | 412,114 (3) | 122,820 (3) | — (0) | 10.65 (3) |
| gpt-6-luna at low | 60 min | 2/3 | 3/3 | 121 (3) | 7 (3) | 2,258,612 (3) | 105,914 (3) | 3.90 (2) | 9.18 (3) |

Smallest and largest attempt over all durations:

- gpt-6.3-astra at persistent, Native: 65,863 to 79,514 tokens and 5 to 6 requests.
- gpt-6.3-astra at persistent, Walkaway: 113,540 to 223,147 tokens and 7 to 13 requests.
- gpt-6.2-sol at low, Native: 97,992 to 1,108,603 tokens and 7 to 68 requests.
- gpt-6.2-sol at low, Walkaway: 99,465 to 135,745 tokens and 6 to 8 requests.
- gpt-6-luna at low, Native: 125,052 to 3,579,431 tokens and 10 to 168 requests.
- gpt-6-luna at low, Walkaway: 89,226 to 186,740 tokens and 6 to 12 requests.

## Paired results

Median of Walkaway minus native over the pairs of one duration, with the number of pairs in parentheses. A negative number means that Walkaway used less or answered sooner.

| Cohort | Wait | Requests | Tokens | Delay (s) |
| --- | --- | ---: | ---: | ---: |
| gpt-6.3-astra at persistent | 2 min | +5 (3) | +101,723 (3) | +28.82 (3) |
| gpt-6.3-astra at persistent | 5 min | +5 (3) | +102,815 (3) | +3.29 (3) |
| gpt-6.3-astra at persistent | 15 min | +4 (3) | +86,360 (3) | +22.46 (3) |
| gpt-6.3-astra at persistent | 30 min | +4 (3) | +87,113 (3) | +19.00 (3) |
| gpt-6.3-astra at persistent | 60 min | +2 (3) | +49,013 (3) | +10.93 (3) |
| gpt-6.2-sol at low | 2 min | −4 (3) | −41,087 (3) | +4.95 (3) |
| gpt-6.2-sol at low | 5 min | −4 (3) | −41,463 (3) | +3.28 (3) |
| gpt-6.2-sol at low | 15 min | −15 (3) | −210,480 (3) | +3.96 (3) |
| gpt-6.2-sol at low | 30 min | −31 (3) | −481,388 (3) | +5.94 (3) |
| gpt-6.2-sol at low | 60 min | −59 (3) | −972,256 (3) | +5.61 (2) |
| gpt-6-luna at low | 2 min | −3 (3) | −19,106 (3) | +3.80 (3) |
| gpt-6-luna at low | 5 min | −6 (3) | −60,497 (3) | +3.39 (3) |
| gpt-6-luna at low | 15 min | −27 (3) | −370,799 (3) | +5.00 (2) |
| gpt-6-luna at low | 30 min | −21 (3) | −279,738 (3) | — (0) |
| gpt-6-luna at low | 60 min | −114 (3) | −2,152,698 (3) | +5.79 (2) |

<!-- /astra-comparison -->
