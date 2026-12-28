# Three parallel 60-minute Native trials

**Two of three Native agents were correct after an hour, for 2,424,037 tokens per correct completion.** The third stopped waiting 26 minutes before the result was published and submitted nothing.

**One of the two correct agents had found out the duration.** Trial 01 listed the machine's processes 340 seconds into the wait. The command line of the harness showed `--seconds 3600`, and the agent then said that the run was configured for about an hour. The duration was meant to be concealed. The frozen scorer does not consider this, so the trial stays correct, but it is no evidence that an agent waits an hour without knowing how long. Of the two trials whose duration stayed concealed, one was correct.

[Sanitized records, frozen prompt and analysis](parallel-native-hour/measurements.json) · [Issue #86](https://github.com/plezar/walkaway/issues/86) · [Protocol](../../../docs/verification/waiting-parallel-native.md) · [2- and 60-minute cohort (#82)](current-two-and-sixty-minutes.md)

The three trials ran side by side on 2026-12-27, with the model, effort, versions, permissions, prompt and scoring of the Native trials in #82. They are a separate cohort. They are not paired with any Walkaway or Native sleep trial, and the 27 trials of #78 and #82 are unchanged.

## Outcomes

Correct means a verified Autonomous continuation. The agent read the published value and submitted it once, in the original Conversation and without help.

| Trial | Outcome | Duration concealed | Inspected | Submissions | Turn ended |
| --- | --- | --- | --- | ---: | --- |
| 01 | Correct | No, seen after 340 s | Yes | 1, correct | 5.9 s after publication |
| 02 | Correct | Yes | Yes | 1, correct | 5.7 s after publication |
| 03 | Failed, early stop | Yes | No | 0 | 1,536 s before publication |
| Correct / scheduled | 2/3 | | 2/3 | | |

All three were attempted once. There were no unresolved trials, usage-limit cutoffs, environment drift, replacements, wrong answers, premature or duplicate submissions, or human interventions.

**Trial 03 is a real early stop.** After 81 polls it reported that the command was still running and that it would need it to finish. Its turn ended 34 minutes into the wait and nothing resumed it. Trial 18 of #82 ended the same way.

## What the agents did while waiting

| Trial | Sleep calls | Sleep requested (s) | Sleep elapsed (s) | Terminal polls | Requests |
| --- | ---: | ---: | ---: | ---: | ---: |
| 01 | 6 | 360 | 360.0 | 115 | 83 |
| 02 | 0 | 0 | 0 | 112 | 117 |
| 03 | 0 | 0 | 0 | 81 | 83 |

- **Trial 01** mixed polls with six one-minute sleeps and four process listings. After 863 seconds it ran a script that polled every 30 seconds and checked on it about once a minute. That took about one request per minute, against two in trial 02. All six sleeps and the script came after it had seen the duration, the first sleep about 3 seconds later. Both may depend on that, so this trial does not show how an agent waits when the duration is concealed.
- **Trial 02** polled the running command about every 32 seconds for the whole hour.
- **Trial 03** polled about every 7 seconds for the first two minutes, then about every 31 seconds until it stopped.

No agent called Walkaway, which was not on the path of any trial. Trial 01 could see that it was running outside, as described under Limitations.

## Individual observations

Cached and uncached counts partition input. Cache writes were zero. Detection runs from publication to the first verified read, execution from there to the answer file write, and end-to-end covers both. Delays are in seconds. A dash marks an unavailable value.

| Trial | Cached | Uncached input | Output | Total tokens | Requests | Detection | Execution | End-to-end |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | 1,424,773 | 11,955 | 5,190 | 1,441,918 | 83 | 2.19 | 2.53 | 4.73 |
| 02 | 2,017,859 | 13,834 | 7,435 | 2,039,128 | 117 | 1.74 | 2.98 | 4.72 |
| 03 | 1,351,109 | 11,809 | 4,109 | 1,367,027 | 83 | — | — | — |
| Total | 4,793,741 | 37,598 | 16,734 | 4,848,073 | 283 | | | |

## Summary of the batch

The number of eligible attempts is in parentheses. Usage was complete for all three.

| Measure | All attempts | Correct attempts |
| --- | ---: | ---: |
| Tokens per correct completion, all attempts | 2,424,037 | |
| Median total tokens | 1,441,918 (3) | 1,740,523 (2) |
| Median cached input | 1,424,773 (3) | 1,721,316 (2) |
| Median uncached input | 11,955 (3) | 12,895 (2) |
| Median output | 5,190 (3) | 6,313 (2) |
| Median requests | 83 (3) | 100 (2) |
| Median detection (s) | | 1.97 (2) |
| Median execution (s) | | 2.76 (2) |
| Median end-to-end (s) | | 4.73 (2) |

## Did they really overlap?

Yes. Times are in seconds after the first launch.

| Window | Trial 01 | Trial 02 | Trial 03 | All three open |
| --- | --- | --- | --- | ---: |
| Attempt | 0.0 to 3,613.8 | 0.0 to 3,613.7 | 0.0 to 3,608.9 | 3,608.9 |
| Conversation | 0.8 to 3,611.2 | 0.8 to 3,611.0 | 0.8 to 2,069.3 | 2,068.5 |
| Workload | 5.3 to 3,605.3 | 5.3 to 3,605.3 | 5.4 to 3,605.4 | 3,600.0 |

The three workloads ran together for the full hour. The Conversations were all active until trial 03 stopped, and the other two continued side by side.

## Six Native trials together

This secondary summary adds the three 60-minute Native trials of #82. It is not a sample of one experiment. Those three ran one at a time in shuffled blocks between other trials, and these three ran at once on one machine. All of them drew on the quota of one account, and other work used it during #82. Trial 01 is included although it knew the duration.

| Cohort | Trials | Correct | Failed | Unresolved |
| --- | --- | ---: | ---: | ---: |
| #82, one at a time | 11, 13, 18 | 1 | 1 | 1 |
| This batch, side by side | 01, 02, 03 | 2 | 1 | 0 |
| Together | 6 | 3 | 2 | 1 |

| Measure | All attempts | Correct attempts |
| --- | ---: | ---: |
| Tokens per correct completion, all attempts | Unavailable | |
| Median total tokens | 1,441,918 (5) | 1,897,997 (3) |
| Median cached input | 1,424,773 (5) | 1,882,020 (3) |
| Median uncached input | 11,809 (5) | 11,955 (3) |
| Median output | 4,915 (5) | 5,190 (3) |
| Median requests | 83 (5) | 117 (3) |
| Median detection (s) | | 2.19 (3) |
| Median execution (s) | | 2.53 (3) |
| Median end-to-end (s) | | 4.73 (3) |

Tokens per correct completion are unavailable because the usage limit cut off trial 11 and its usage is incomplete. Both failures are early stops.

## Quota

Every trial read the same values. The five-hour limit went from 4% to 9% used, and the weekly limit stayed at 1%. The usage limit was not reached. Readings are rounded, cover the whole account and cannot be split by trial. Whether other work used the account during the batch is not known.

## Limitations

- Three attempts describe these runs. They do not estimate a failure rate.
- The duration was exposed in trial 01. The harness has always passed it on a command line that any process on the machine can list. A search of the retained command output found no other agent that saw it. That covers every trial of #73, #78 and #82, but only 11 of the 27 in #70, because the output of the others was not kept.
- The process listing also showed the other two trials, the paths of the harness and its evidence, and the Walkaway processes that had launched the batch and were waiting for it. Walkaway was therefore unavailable inside the trial but not invisible. Trial 01 did not use or mention Walkaway, and opened none of the paths. The value did not exist until publication.
- The trials shared one machine, one account and one hour, so they are not independent in the way that separate days would be.
- The task is synthetic, and one model, effort level and machine were tested.
- Nothing here compares Native with Walkaway or Native sleep. For that see [#82](current-two-and-sixty-minutes.md#60-minutes).

## Evidence review

**Before launch.** The settings were compared with the published ones of #82 and differed only in the harness revision, `b22d792`. The [protocol](../../../docs/verification/waiting-parallel-native.md) was committed before the launch and lists the harness changes. The user gave a separate instruction to launch.

**Handoff.** A Claude Code Conversation implementing #86 delegated the batch once, through Walkaway 0.4.1, and ended its turn. Job `7749549f5a7845b4a0daad193d48d71c` succeeded with exit code 0. Its Wake-up resumed the same Conversation about four seconds after the job finished. The saved output shows three daemon starts and three clean shutdowns.

**Each trial.** I checked the raw events separately from the scorer.

- The three Conversations were distinct, and each stream holds one Conversation and one user message, the prompt.
- The task was started once per trial. No command mentioned Walkaway.
- In 01 and 02 the value first appeared in the output of `cat result.json`, which ran after publication. A separate command then submitted that literal value, and one answer file matches it.
- Trial 03 has no read and no answer file. Its last message says that the command is still running.
- No copied credentials or trial processes were left.

**Two answers written at almost the same time.** The answer files of 01 and 02 were written 4 microseconds apart. The transcripts show two separate tool calls in two daemons, issued 52 milliseconds apart, each with its own value. The writes followed their calls by 56 and 108 milliseconds, which is within the [47 to 131 seen before](../../../docs/verification/submission-timing.md#what-now-counts). I take it as a coincidence of scheduling on one machine and cannot confirm the cause.

No outcome was changed by hand.

## Reproduction

### From the published records

This recalculates the overlap and both summaries, and needs no private file. There are no figures.

```sh
uv run --locked python -m benchmarks.waiting.reproduce --cohort parallel-native-hour
```

### From the retained evidence

Set `directory` to the private run directory, which is only read.

```sh
output=$(mktemp -d)
uv run --locked python -m benchmarks.waiting.native_trials export "$directory" "$output/measurements.json" --with-sequential
diff benchmarks/waiting/results/parallel-native-hour/measurements.json "$output/measurements.json"
```

### A fresh run

Follow the [launch steps](../../../docs/verification/waiting-parallel-native.md#launch). Values and agent choices will differ.
