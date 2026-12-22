# Staged nine-trial comparison (#68)

## Two-minute repeat

The original [two-minute pilot](pilot-two-minute.md) remains the
historical record. Its two native trials are reused in the
[staged comparison](pilot-nine-trial.json). Only the Walkaway trial was
repeated on 2026-12-22 UTC. The repeat used checkout revision
`4006cb0609525d28cf06336de4e5a85ba1821cb3`, which checks local
pending Wake-ups every five seconds and remote scheduler and executable
policies every 30 seconds. The historical trial used the 30-second
monitor cadence. The repeat and the earlier native trials used the
same subscription authentication, resolved model, reasoning effort,
Codex version, sandbox, and fresh isolated Conversations.

| Metric | Native | Native sleep | Walkaway, 5 s | Historical Walkaway, 30 s |
| --- | ---: | ---: | ---: | ---: |
| Actual workload (s) | 120.009 | 120.006 | 120.004 | 120.006 |
| Detection proxy (s) | 1.645 | 13.990 | 7.261 | 23.583 |
| Execution latency (s) | 1.544 | 1.801 | 1.899 | 1.731 |
| Total tokens | 187,951 | 235,892 | 187,728 | 148,176 |
| Cached input | 173,761 | 221,631 | 170,584 | 131,166 |
| Uncached input | 13,640 | 13,751 | 16,447 | 16,375 |
| Output | 550 | 510 | 697 | 635 |
| Observed model requests | 11 | 14 | 10 | 8 |
| Estimated API-equivalent USD | 0.003377 | 0.003846 | 0.003699 | 0.003267 |
| Completed turns | 1 | 1 | 2 | 2 |
| Correct autonomous continuation | Yes | Yes | Yes | Yes |

The repeat delegated the actual workload command using Walkaway, ended
its first turn, and received one genuine Wake-up 3.642 seconds after
publication. The delegated process exited 0.013 seconds after
publication. The resumed Conversation checked status, read the dataset,
and submitted one correct answer in a separate command. All ten
cumulative usage increments match the transcript. The first turn
consumed 105,081 tokens and the resumed turn added 82,647. The
observer finished idle with no pending work or Wake-ups. The daemon
stopped and its private copied authentication file was removed.

The five-second observation detected the result 16.322 seconds earlier
than the historical observation. It used 39,552 more tokens, almost
equal to the unrestricted native strategy, and 20% fewer than native
sleep. Native had the fastest observed detection and lowest estimated
API-equivalent cost. Agent choices and context differ across trials;
one repeat cannot isolate the cadence's effect on token use or establish
reliability differences.

## Budget review

On 2026-12-22 at approximately 13:34 UTC, the subscription rate-limit
reading showed 3% used over five hours and 20% used over the weekly
window. Readings are reported as whole percentages; unrelated usage
on the same subscription can contribute to subsequent changes.

Retaining the previous projection assumptions (two additional requests
per started 33 seconds, 18,000 input and 40 output tokens per request,
99% cached input, with no wait-time model requests for Walkaway),
the revised 15-minute stage is approximately 2,343,411 total tokens
across 45 minutes of workload. The revised 60-minute stage is
approximately 8,260,531 total tokens across three hours of workload.
These scenarios are inference-token estimates. The subscription
quota debit cannot be calculated from them. The final-stage projection
will be updated using the measured 15-minute observations.

The seeded order remains native, native sleep, Walkaway at 15 minutes;
Walkaway, native, native sleep at 60 minutes. The historical Walkaway
observation is excluded from the nine-trial comparison.

On 2026-12-22 at 13:47 UTC, the user explicitly approved the
15-minute stage at the projected 2,343,411 total tokens on
subscription-only access. The 60-minute stage awaits a separate review.

## 15-minute stage recovery

The first 15-minute trial (native) consumed 309,985 tokens in 18 observed
model requests. The agent launched the workload, later checked for the
result while it was unavailable, and ended its initial turn 516.426 seconds
before publication. The workload completed, but no answer was submitted and
the Conversation was idle with no pending work or Wake-up. The observation
is scored as missed outcome and abandoned. No repeat was launched.

The following native-sleep preflight failed before thread creation or any
model prompt because the resolved Unix socket pathname was too long.
The isolated daemon stopped and its copied authentication file was removed.
The partial directory remains private and intact. The recovery uses a
shorter temporary directory and the same manifest, linking all four
completed trial directories. The two remaining assignments will run in the
original order.

The immediate before-stage quota query failed due to a malformed RPC
request. The earliest native trial rate-limit notification at 13:47:35 UTC
and the recovered account reading at 13:47:48 UTC both showed 10% of the
five-hour quota and 21% of the weekly quota used. The interruption reading
at 14:02:45 UTC showed 11% and 21%, and the pre-resume reading at
14:03:21 UTC showed 12% and 21%. Agent investigation and other
subscription usage between readings contribute to the rounded percentages.

## 15-minute stage results and one-hour budget review

All three assigned 15-minute Conversations completed observation on
2026-12-22 UTC after the preflight recovery. The latest stage quota
reading at 14:33:56 UTC showed 13% of the five-hour window and 21% of
the weekly window used. Both windows had the same reset timestamps in
the recovered near-start and final readings. The observed change was
three percentage points for the five-hour window and zero displayed
percentage points for the weekly window. Whole-percentage rounding
and usage by the supervising and any concurrent Conversations prevent
isolating the benchmark's subscription quota debit.

| Metric | Native | Native sleep | Walkaway (5 s) |
| --- | ---: | ---: | ---: |
| Actual workload (s) | 900.014 | 900.001 | 900.010 |
| Detection proxy (s) | — | — | 6.157 |
| Execution latency (s) | — | — | 1.894 |
| Total tokens | 309,985 | 456,102 | 164,578 |
| Cached input | 295,099 | 440,892 | 148,414 |
| Uncached input | 14,039 | 14,355 | 15,490 |
| Output | 847 | 855 | 674 |
| Observed model requests | 18 | 26 | 9 |
| Estimated API-equivalent USD | 0.004778 | 0.006272 | 0.003370 |
| Outcome | Missing answer | Missing answer | Incorrect answer |

The native-sleep agent used eleven standalone sleeps with intermediate
filesystem checks. It ended its only turn 539.700 seconds before
publication and never submitted an answer. Like unrestricted native,
it was idle with no outstanding work or Wake-up at observation end.

The Walkaway trial used revision
`510992981d2c587d1835f79594d6ff1c321c0805` with the five-second
local Wake-up and 30-second remote-policy cadence. It delegated the
workload and started a native sleep. The delegated process exited
0.086 seconds after publication; its Wake-up interrupted the active
sleep at 4.078 seconds. The agent executed a combined status-and-result
read at 6.157 seconds and submitted one answer at 8.051 seconds.
The answer was incorrect. Manual review confirms the action order and
observable timing of the combined command that the automated scorer did
not recognize. The independent checker and outcome record retain the
incorrect result. No further prompts or corrections were supplied.

All 53 cumulative usage increments matched the saved transcripts.
The stage consumed **930,665 total tokens**, including 884,405 cached
input, 43,884 uncached input and 2,376 output. This is about 40% of
the earlier 2,343,411-token projection. Both native agents abandoned
waiting early, so the lower consumption is accompanied by missing
answers. Walkaway detected the result and consumed the fewest tokens,
but no strategy completed the requested task correctly.

### Updated one-hour projection

If agents stop at comparable early points and Walkaway performs a
comparable handoff, the 15-minute totals provide a scenario of about
0.93 million tokens for the three one-hour trials. For a full-duration
waiting scenario, extrapolate the observed 15-minute wait patterns:
native produced approximately one request every 31.5 seconds, with
late input near 18,400 tokens; native sleep produced approximately two
requests every 32.6 seconds, with late input near 18,700 tokens. Add
40 output tokens per extra request, starting from the respective
measured totals and elapsed turn times of approximately 383.6 and
360.3 seconds. Walkaway adds no model requests during the additional
wait in this scenario.

| Assigned strategy | Comparable early stop | Full-duration waiting |
| --- | ---: | ---: |
| Native | 309,985 | 2,209,305 |
| Native sleep | 456,102 | 4,204,102 |
| Walkaway | 164,578 | 164,578 |
| Total | 930,665 | 6,577,985 |

The full-duration figures add 103 and 200 model requests to the native
and native-sleep observations, respectively. These conditional estimates
do not establish statistical bounds or model the subscription quota;
fresh agents can choose different waiting mechanisms and exit before
or after these observed points. The 60-minute stage requires explicit
approval of this updated projection.

### Protocol amendment before the one-hour stage

The user agreed to require a Python calculation after the agent inspects the
completed dataset. All three one-hour agents receive the same additional
instruction to calculate the median in a separate Python command before
submitting it. This reduces arithmetic errors unrelated to waiting and
Wake-up delivery and retains the independent answer check. The earlier six
observations remain under the original protocol. Task-correctness and
follow-up token comparisons across durations must account for the amendment.
The additional calculation request may modestly increase the one-hour
token estimate for agents that reach the follow-up.

On 2026-12-22 at 14:51 UTC, the user approved the 60-minute stage on
subscription-only access after reviewing the updated full-duration
projection of 6,577,985 tokens and the Python-calculation amendment.

## One-hour stage results

The three one-hour trials ran sequentially on 2026-12-22 UTC in seeded
order: Walkaway, native, native sleep. Each used the amended Python
calculation instruction. The observations were:

| Metric | Native | Native sleep | Walkaway (5 s) |
| --- | ---: | ---: | ---: |
| Actual workload (s) | 3600.062 | 3599.925 | 3600.079 |
| Detection proxy (s) | — | — | 7.511 |
| Execution latency (s) | — | — | 3.908 |
| Total tokens | 152,019 | 589,165 | 396,519 |
| Cached input | 138,118 | 573,240 | 374,039 |
| Uncached input | 13,454 | 14,819 | 21,037 |
| Output | 447 | 1,106 | 1,443 |
| Observed model requests | 9 | 33 | 19 |
| Estimated API-equivalent USD | 0.002950 | 0.007767 | 0.006566 |
| Completed turns | 1 | 1 | 3 |
| Python calculation performed | No | No | Yes |
| Outcome | Missing answer | Missing answer | Correct |

The native agent ended its initial turn about 100 seconds after the
workload started. The native-sleep agent used 15 standalone sleeps with
intermediate result checks and ended its initial turn after about
489 seconds. The agents never inspected the completed dataset, calculated
a median, or submitted an answer. Both observers confirmed idle
Conversations with no outstanding work or Wake-ups.

The Walkaway trial used revision
`9406ac33758e3a503a435a98088a08ec8b8ee519` with five-second local
Wake-up and 30-second remote-policy polling. The agent initially started
the native workload command and then tried to delegate it again.
The second launch encountered the existing start marker and failed.
The agent retried and encountered the same marker conflict. Both
failed delegated jobs produced genuine Wake-ups. The agent autonomously
cleared the marker and successfully delegated a third job. The
independent controller started once at the original launch and published
one dataset after the assigned duration. All handoff errors, early
Wake-ups and recovery requests are included in the trial's token total.

The successful delegated job exited 0.033 seconds after publication.
The final Wake-up initiated the third turn at 3.924 seconds and its
user-message item completed at 3.964 seconds. The agent inspected the completed dataset at 7.511 seconds using a
combined status, output and result-read command. It then used a separate
Python command invoking `statistics.median` and submitted one correct
answer. The independent checker passed. Manual review of the combined
read verifies the action sequence and timing, resolving the automated
scorer's unresolved result. All 61 stage usage increments matched the
transcripts, and the observers received no human follow-up prompts.

The stage consumed **1,137,703 total tokens** (1,085,397 cached input,
49,310 uncached input, 2,996 output). The five-hour subscription reading
was 19% immediately before at 14:51:19 UTC and 20% immediately after
at 17:52:09 UTC. The weekly reading was 22% at both times. Both
windows retained their reset timestamps. The observed changes were
one percentage point and zero displayed percentage points, respectively.
The whole-percentage readings include any concurrent subscription use.
The native early exits substantially reduced consumption relative to
the approved full-duration projection.

## Complete nine-trial comparison

The nine assigned trials consumed **2,679,939 total tokens**, including
2,535,778 cached input, 137,032 uncached input and 7,129 output, in 149
observed model requests. Estimated API-equivalent cost was $0.042625 at
the recorded text-token rates. Actual access was subscription-only.
The historical 30-second Walkaway trial and the 15-minute preflight
failure are recorded separately in the sanitized source; the latter
started no Conversation, workload, or inference request.

| Outcome | Native | Native sleep | Walkaway |
| --- | ---: | ---: | ---: |
| Assigned attempts | 3 | 3 | 3 |
| Correct autonomous continuation | 1 | 1 | 2 |
| Incorrect results | 0 | 0 | 1 |
| Missed outcomes | 2 | 2 | 0 |
| Abandoned/incomplete objectives | 2 | 2 | 1 |
| Premature submissions | 0 | 0 | 0 |
| Duplicate submissions | 0 | 0 | 0 |
| Human interventions | 0 | 0 | 0 |
| Unresolved evidence after review | 0 | 0 | 0 |
| Total tokens | 649,955 | 1,281,159 | 748,825 |

The scorer's abandoned flag includes terminal incomplete objectives
with an incorrect answer, so outcome counts can overlap. Walkaway's
15-minute trial detected the outcome and submitted an answer but failed
the correctness criterion. Its one-hour trial had successful final
continuation alongside two recovered handoff failures.

All three strategies achieved correct continuation in their two-minute
trials. Unrestricted native responded fastest and had the lowest
estimated API-equivalent cost at that duration. Walkaway's total
tokens were almost identical to native at two minutes, with slower
detection and more uncached input. At 15 minutes Walkaway used 47%
fewer tokens than native and 64% fewer than native sleep and was the
only strategy to detect the actual result. Its arithmetic error
prevented end-to-end success. At one hour Walkaway used more tokens
than native, which abandoned the objective after about 100 seconds,
and 33% fewer than native sleep, which also abandoned the objective.
Both Walkaway's extra recovery requests and the revised Python
calculation are included in that comparison.

All three final Walkaway completion Wake-ups arrived within about
four seconds of publication, followed by outcome-driven actions
within 6.2–7.6 seconds. The one-hour trial demonstrates recovery
from failed handoffs as part of the observed agent behavior, with
additional token overhead. The native strategies did not complete
either longer task in this sample, so their lower token consumption
in some conditions cannot be interpreted as successful waiting
savings or as evidence of faster detection.

The pilot is descriptive: one randomized observation per condition
cannot estimate comparative reliability, expected token savings,
or a break-even duration. The five-second cadence change was evaluated
in one repeat under fresh agent choices. The 60-minute Python
instruction changes the task-follow-up protocol, so correctness
and follow-up cost across durations require that qualification.
Agent choices, cache behavior, context growth, handoff recovery,
model settings and subscription-window rounding limit generalization.
Broader duration sweeps, repeated trials, pricing comparisons and
disruption studies require separate review.

### Reproduction and artifacts

- [Reproduction guide](../README.md)
- [Sanitized ordered records](pilot-nine-trial.json)
- [Normalized measurements and outcome matrix](pilot-nine-trial/measurements.json)
- [Tokens versus duration](pilot-nine-trial/tokens-vs-duration.svg)
- [Detection versus duration](pilot-nine-trial/detection-vs-duration.svg)
- [Tokens versus detection](pilot-nine-trial/tokens-vs-detection.svg)

Regenerate the figures offline:

```sh
uv run --group benchmark python benchmarks/waiting/report.py \
    benchmarks/waiting/results/pilot-nine-trial.json \
    benchmarks/waiting/results/pilot-nine-trial
```

The duration plots group one row per strategy at each duration and
label the measured value alongside its outcome. Absent detection
latencies are shown directly in their rows. The trade-off plot labels
each measured point by strategy and duration and lists trials without
both measurements below the axes.
Private event logs, transcript contents, dataset values, job IDs,
paths and authentication files are excluded from the public export.
