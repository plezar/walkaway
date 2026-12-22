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
