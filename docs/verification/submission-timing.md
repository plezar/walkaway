# Submission timing and historical continuation scores

[Issue #76](https://github.com/plezar/walkaway/issues/76). A correct answer
file could earn verified action order even when it predated the command that
supposedly wrote it. The scorer accepted any write between the end of the
inspection and the end of the submission. All checks here ran offline on
2026-12-26. No model was called.

## What now counts

`submission_timing` compares the answer's write time with its only submission.

| Value | Meaning |
| --- | --- |
| `consistent` | The submission could have written the answer at that time |
| `contradicted` | The answer was written after the command completed, before the agent issued it, or more than 1 s before its start stamp |
| `ambiguous` | The write only just precedes the recorded start, or has no start stamp, and no transcript settles it. Or the command has no completion stamp |
| null | There is not exactly one answer and one recognized submission |

Only `consistent` can establish verified action order and autonomous
continuation. The other values leave a correct answer unresolved.

The app server stamps a command's start late. In 40 retained submissions the
answer was written 1.2 to 3.3 ms *before* `startedAtMs`, and the marker written
by long native `task.py start` commands usually preceded theirs by 60 to 110 ms.
Comparing with the stamp alone would therefore reject every genuine submission,
while a tolerance alone would prove nothing. Codex's own transcript records the
tool call before running it. In the same 40 submissions the write followed the
call by 47 to 131 ms. The scorer uses that call as the earliest possible start,
under these conditions:

- it belongs to the original Conversation,
- it ran one literal command and nothing else,
- that command is the submission,
- it was the only call open when the command completed,
- it was issued after the inspection ended.

A script may save the command's result in a variable or print it at once with
`text(...)`. The second form was added for #105, because GPT-6.3 Astra Persistent
writes its calls that way and its first six correct attempts were left unresolved. The command may stand in
double quotes or, without escapes, in single quotes. Single quotes were added for
#106, because two of its 30-minute attempts used them.

The 1 s limit is about ten times the usual lag. A longer gap contradicts the
submission whatever the transcript says. Stamps are whole milliseconds rounded
down, so a write within the completion's own millisecond is accepted.

## Recheck of published results

| Cohort | Rechecked | Published correct | Timing no longer supported | Changed comparisons |
| --- | ---: | ---: | ---: | --- |
| [27-trial comparison](../../benchmarks/waiting/results/comparison-27.md) (#70) | 27 of 27 | 24 | 0 | None |
| [Pinned hour](../../benchmarks/waiting/results/pinned-hour.md) (#73) | 9 of 9 | 8 | 0 | None |
| [Delegation compliance](delegation.md) (#75) | 5 of 5 | 4 | 0 | Not a comparison |
| [Nine-trial pilot](../../benchmarks/waiting/results/pilot-nine-trial.md) (#68) | 7 of 9 | 4 | 0 of 2 rechecked | No paired analysis published |

No published result is affected. Success counts, paired token differences and
tokens per correct completion are unchanged. For #70 and #73 the detection and
execution latencies are also identical. The original records and reports
were not modified. [Outcomes before and after, per trial](../../benchmarks/waiting/results/submission-timing-recheck.json).

Two scores need their published review to be read correctly. The scorer does
not recognize the combined read in pilot trial 07 or in compliance trial 02,
so it reports both as unresolved, as it did before this change. Their timing is
consistent and the published manual reviews still stand.

Since #78 the scorer recognizes the read in compliance trial 02 and scores it as
correct. The table and the published file show the recheck before that change.

### Missing evidence

These published successes cannot be rechecked. Their files were kept under
`/tmp` and no longer exist.

- Nine-trial pilot, trials 01 and 02, which are also trials 01 and 02 of the
  [two-minute pilot](../../benchmarks/waiting/results/pilot-two-minute.md).
- The verified native demonstration (#63).
- The passing instrumentation runs of the strategy validation (#64), which
  claimed no autonomous continuation.

### Checked by hand

These have no scored record to compare, so they are not in the published file.

- The correct 15-minute persistence diagnostic (native sleep) keeps its verified
  order. The native one still has a wrong answer.
- The [disruption suite](resilience.md) has its own judge, which orders commands
  but does not compare them with the time of the saved action. All eight saved
  actions of #69 and its #75 reruns are consistent under the rule above. The
  judge itself was not changed.

## Reproduction

The private run directories are needed. The command only reads them.

```sh
results=benchmarks/waiting/results
uv run python -m benchmarks.waiting.recheck /tmp/recheck.json \
    --cohort comparison-27 $results/comparison-27/measurements.json "$run_70" \
    --cohort pinned-hour $results/pinned-hour/measurements.json "$run_73" \
    --cohort delegation-five $results/delegation-five.json "$run_75" \
    --cohort pilot-nine-trial $results/pilot-nine-trial/measurements.json "$run_68"
uv run python -m pytest tests/test_waiting_score.py \
    tests/test_waiting_submission_timing.py tests/test_waiting_recheck.py
```

`changed_trials` lists every status that differs from the published one,
including differences due to manual review. `missing_evidence` also lists a
trial whose timing only a lost transcript could settle. `unsupported_timing` lists the
published successes whose timing is no longer consistent.

New trials need their transcript under `codex/sessions` to be verified, so keep
it with the rest of the private run directory, outside `/tmp`.
