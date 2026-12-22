# Two-minute pilot and budget review (#67)

## Protocol and preflight

The three trials ran sequentially on 2026-12-22 UTC (December 21 local
time) with seed 27. The realized order was native, native sleep, Walkaway.
Each was a fresh Conversation and workspace with a 120-second externally
controlled workload. The recorded native active and idle probes and genuine
Wake-up validations in [the reproduction guide](../README.md) were checked
against the installed Codex CLI and running daemon version 0.179.0.
The earlier sleep probe established that terminal exit did not interrupt
an active 55-second sleep. The idle probe observed no second turn after
native exit. The earlier Walkaway validations established active and idle
delivery, including usage across turns.

ChatGPT login was confirmed before launch. Each trial passed the harness's
account/read and effective configuration checks before prompting, with
gpt-6-luna, low reasoning effort, OpenAI provider, approvals never,
danger-full-access, no inherited instruction sources, native sleep and
unified execution enabled, login shells and hooks disabled, and a fresh
private Codex home. API credential environment variables were removed,
and the forced login method was ChatGPT. Walkaway 0.4.2 and its skill were
available only in the third trial. The documented model choice uses the
lowest-cost suitable subscription-accessible model established at preflight.
All three isolated daemons stopped and their copied auth files were removed.

## Results

The [sanitized summaries](pilot-two-minute.json) and generated
[measurements and outcome matrix](pilot-two-minute/measurements.json)
retain all three attempts. Figures are available for
[tokens vs duration](pilot-two-minute/tokens-vs-duration.svg),
[detection vs duration](pilot-two-minute/detection-vs-duration.svg), and
[tokens vs detection](pilot-two-minute/tokens-vs-detection.svg).

| Metric | Native | Native sleep | Walkaway |
| --- | ---: | ---: | ---: |
| Actual workload (s) | 120.009 | 120.006 | 120.006 |
| Observed detection latency (s) | 1.645 | 13.990 | 23.583 |
| Execution latency (s) | 1.544 | 1.801 | 1.731 |
| Total tokens | 187,951 | 235,892 | 148,176 |
| Cached input tokens | 173,761 | 221,631 | 131,166 |
| Uncached input tokens | 13,640 | 13,751 | 16,375 |
| Output tokens | 550 | 510 | 635 |
| Model requests (observed increments) | 11 | 14 | 8 |
| Context growth (input tokens) | 6,410 | 6,474 | 9,102 |
| Estimated API-equivalent USD | 0.003377 | 0.003846 | 0.003267 |
| Completed turns | 1 | 1 | 2 |
| Correct autonomous continuation | Yes | Yes | Yes |

No premature or duplicate submissions, incorrect results, missed outcomes,
abandonments, pending outcomes, or human interventions were observed.

Native chose 30-second terminal waits (one launch and three terminal polls)
with two extra filesystem checks. Native sleep used four 30-second
standalone sleeps, three checks for the result file, and a terminal poll
after the fourth sleep returned. It adhered to the sleep preference.
Walkaway started the workload in a background terminal, then delegated a
separate silent file-existence watcher polling every 0.1 seconds; the
agent did not keep polling the model. The first turn ended before completion.
A normal Wake-up initiated the second turn in the same Conversation, after
which the agent inspected the result and submitted a correct answer.

All 11, 14 and 8 distinct cumulative usage increments, respectively, match
their saved transcripts for input, cached input, output and total.
All observed cache-write increments were zero. The Walkaway first-turn
total was 86,382 tokens and the final total was 148,176, so the Wake-up and
continuation added 61,794. All trial observers ended with idle Conversations,
no pending work and no pending Wake-ups. No extra prompt or steering was sent.

### Manual reconciliation

The automated scorer marked Walkaway unresolved because it only recognizes
standalone result reads. The actual command combined a Walkaway status check
and the result read in one shell invocation. The event history confirms a
successful terminal command after the result became available; its output
contained the completed job status followed by the exact independent dataset.
A subsequent separate literal submission matched the independently checked
answer, and the answer file was written after the read and before submission
completion. There was exactly one answer, and no other user message beyond
the initial prompt and the genuine Wake-up. The published record incorporates
this manual verification and computes detection from the server start
timestamp of the combined command, using the same observable proxy as the
automated scorer. The unmodified automated summary had missing detection
and execution latencies and unresolved continuation.

The Wake-up arrived 21.77 seconds after result availability. The delegated
watcher exited about 0.039 seconds after publication, and the second turn
began about 21.76 seconds after publication. The status-and-result read
began 23.58 seconds after publication. This is an observed monitor delivery
delay, not a measurement of the fixed polling interval. The agent submitted
about 25.31 seconds after publication. Native's terminal poll responded
most promptly, and the fourth native sleep continued for another 10.30
seconds after workload exit before returning.

## Remaining six trials: estimated token budget

The three observed trials consumed 572,019 total tokens, including 526,558
cached input, 43,766 uncached input, and 1,695 output. Estimates below
are for additional consumption, exclusive of the already completed trials.

Use each strategy's measured two-minute total as its base. The observed
native and native-sleep loops consumed about two model requests per
33 seconds of elapsed waiting (terminal/sleep and filesystem check).
For extra duration beyond 120 seconds, the central scenario adds
two requests for each started 33-second interval, with 18,000 input tokens
and 40 output tokens per request, approximately the late native requests.
The added input is assumed to be 99% cached, consistent with the observed
late increments. The Walkaway scenario adds no wait-time model requests,
assuming a comparable successful idle handoff and Wake-up. The estimates
retain observed setup, completion and handoff consumption in each base.

| Assigned strategy | 15 min total | 60 min total | Requests (15 / 60 min) |
| --- | ---: | ---: | ---: |
| Native | 1,053,871 | 4,012,431 | 59 / 223 |
| Native sleep | 1,101,812 | 4,060,372 | 62 / 226 |
| Walkaway | 148,176 | 148,176 | 8 / 8 |
| All strategies | 2,303,859 | 8,220,979 | 129 / 457 |

Central estimate across remaining six trials is 10,524,838 total tokens,
including 10,319,516 cached input, 181,132 uncached input and 24,190 output.
The cached-input assumption is a scenario for repeated context, and
subscription quota consumption cannot be inferred directly from these
token counts or API-equivalent rates.

Two alternative scenarios illustrate uncertainty. If native agents use
two model requests every five minutes beyond the initial two minutes,
with fixed 18,000-token input and 40 output, the total is about 2.23 million.
If they maintain the observed request frequency and input grows by 80
tokens per added request, the total is about 14.33 million. These are
conditional examples, not confidence bounds. Longer sleep intervals, longer
terminal polls, changed context size, cache misses, context compaction,
model errors, and different choices by fresh agents can change actual usage.
Walkaway may also incur extra requests if the model chooses a different
handoff pattern or observes delivery trouble.

One trial per strategy demonstrates feasibility but cannot establish
reliability or break-even duration. Walkaway used 21% fewer total tokens
than native and 37% fewer than native sleep, while its observed detection
was slower than either. It also used the most uncached input. The estimated
API-equivalent cost differences were much smaller than the total-token
differences. This comparison is descriptive and cannot establish how the
subscription's quota system weighs cached and uncached tokens.

## Review status

The three two-minute trials are complete. No 15- or 60-minute trials have
been launched. The remaining six await the user's budget review decision.

The report can be regenerated offline using:

```sh
uv run --group benchmark python benchmarks/waiting/report.py \
    benchmarks/waiting/results/pilot-two-minute.json \
    benchmarks/waiting/results/pilot-two-minute
```

The raw logs, local job IDs, datasets and copied credentials are excluded
from the published records. The full suite passed with 205 tests and five
skips. Type checking and benchmark lint passed.
