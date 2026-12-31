# Waiting benchmark harness validation

[Issue #72](https://github.com/plezar/walkaway/issues/72) prepares the harness
of the [27-trial comparison](waiting-after-pilot.md) for another one-hour
cohort. All checks here ran offline on 2026-12-23. No model was called and no
new trial was run. The error endings of #83 were checked the same way on
2026-12-27, and so was the parallel Native batch of #85.

## Outcomes

Every scheduled trial is correct, failed, unresolved or not attempted. A trial
is unresolved when the evidence cannot settle it. Launched means that the
Conversation passed its configuration check and was ready for the prompt. A
trial that stopped earlier is a failed attempt. The answer files are
conclusive, so a wrong, early or repeated answer is a failure even if the
event stream is damaged.

Each unsuccessful attempt lists the reasons that apply.

| Reason | Evidence |
| --- | --- |
| `launch_failed` | The attempt ended before the prompt was sent |
| `observer_failed` | The launcher or observer reported an error |
| `incomplete_record` | The runner never closed the trial |
| `interrupted_attempt` | The trial was closed by reconciliation |
| `incomplete_event_stream` | Events are missing, malformed or fewer than the observer saved |
| `unconfirmed_ending` | The observer never confirmed that the Conversation had ended |
| `usage_limit` | The account's usage limit ended the Conversation |
| `conversation_error` | Another error ended the Conversation |
| `pending_work` | A command, Delegated job or Wake-up was open when observing stopped |
| `never_started` | The agent ended without starting the computation |
| `unpublished_result` | The controller recorded no publication |
| `human_intervention` | Another user message appeared |
| `unmatched_wake_up` | A Wake-up and Walkaway's delivery records disagree |
| `misrouted_wake_up` | The delivery belongs to another Conversation |
| `duplicate_submission` | More than one answer was submitted |
| `premature_submission` | An answer preceded publication |
| `incorrect_submission` | An answer was wrong |
| `missing_submission` | No answer followed publication, or the computation was never started and no answer exists |
| `early_stop` | No answer and no inspection followed publication |
| `unverified_action_order` | A correct answer without a verified separate read and submission, including one whose [write time](submission-timing.md) the submission does not explain |

A Conversation can also end in an error, which Codex reports as `systemError`
([#83](https://github.com/plezar/walkaway/issues/83)). The observer accepts it
under the same conditions as an idle one, and `observation.json` then holds
`system_error` and `usage_limit` instead of `idle`. The export adds
`conversation_error`, which is `usage_limit` or `other`, to such a record only.
No error message is exported.

- A trial that the usage limit ended before any submission is unresolved. Its
  token counts are lower bounds, so they are left out of medians and totals.
- Any other error is scored like an idle ending, so a missing answer is a
  failure.
- An answer submitted before the error is scored as usual.

The observer waits for the workload, commands, Delegated jobs and Wake-ups
to settle even if the first turn fails. When the Rendezvous policy is
satisfied, direct delivery can start a fresh turn in the same Conversation
while Codex still reports `systemError`. The observer follows that turn.
A verified follow-up can earn Autonomous continuation. If the turn fails,
the export keeps `wake_up_delivered` alongside the final `conversation_error`
and the submission outcome. Codex's acknowledgement alone earns no credit.

Only the final error governs the stage. A usage limit stops it even after a
verified submission. Reconcile the stopped trial before resuming at the next
scheduled slot. The 30-trial Astra runner does both by itself
([quota pauses](../../benchmarks/waiting/README.md#quota-pauses)). Other final errors let the stage continue.

If Codex persistently rejects delivery, the Wake-up can stay pending and
the observer keeps waiting without a deadline. An operator who interrupts
the trial must reconcile it before resuming.

`handoffs` separates what happened to delegation. `attempted` counts observed
`walkaway run` commands, without help requests or mentions, `accepted` counts jobs that Walkaway recorded as
started, and `uncertain` counts job records without that confirmation.
`failed_jobs` counts accepted jobs that failed. `recovered` marks a correct
continuation after a refused handoff, an uncertain handoff or a failed job.

## Offline coverage

| Behavior | Tests |
| --- | --- |
| Genuine, unmatched, misrouted and human-assisted Wake-ups, including native trials | `test_waiting_score.py`, `test_waiting_observer.py` |
| Damaged evidence next to unaffected trials | `test_waiting_export.py` |
| Counts, reasons, handoffs and the original cohort | `test_waiting_outcomes.py` |
| Quota timeouts, pending work, outstanding Wake-ups and late turns | `test_waiting_observer.py` |
| Recovery after handoff and failed Wake-up turns before or after submission | `test_waiting_observer.py` |
| Conversations that end in an error, with and without the usage limit | `test_waiting_observer.py`, `test_waiting_outcomes.py` |
| Frozen versions, drift, missing releases, usage-limit stops, progression and recovery | `test_waiting_stage.py` |
| The 30-trial Astra schedule: order, one launch per slot, reconnection, quota interruptions, held evidence and recovery from the directory alone | `test_waiting_schedule.py` |
| Quota pauses on a simulated clock: low reserve, both resets, concurrent use, unusable readings, restarts, and the coordinator's Rendezvous policy | `test_waiting_quota.py` |
| Parallel Native trials: overlap, isolation, failing peers, killed runners, repeats and export | `test_waiting_native_trials.py` |
| Answer writes before, during and after their submission | `test_waiting_score.py`, `test_waiting_submission_timing.py` |
| A parallel batch recomputed from its published records | `test_waiting_reproduce.py` |
| Published outcomes against retained evidence | `test_waiting_recheck.py` |
| Complete public allowlist | `test_waiting_privacy.py` |

The observer tests, and one test of a parallel batch, run the real observer,
controller and task against a scripted app server. They do not show that a current Codex release behaves like
the script. The launch tests use stub binaries and native trials only, so the
launchd monitor setup of a Walkaway trial is not covered offline.

```sh
uv run python -m pytest tests/test_waiting_*.py
```

## Original cohort

The published measurements reproduce their published analysis and all three
figures byte for byte. The [reproduction guide](waiting-reproduction.md) has a
command that repeats this check. The retained private run directory was also exported
again, read-only, with the new harness. All 27 outcomes, token counts, timings
and paired differences are unchanged. All nine Walkaway deliveries match their
job records. The published files were not modified.

Differences to know about:

- New exports replace the single `failure_reason` with a `failure_reasons`
  list. Trials 16, 19 and 20 were `early_stop` and are now
  `missing_submission` and `early_stop`.
- New exports add counts, handoffs, evidence flags and environment stops.
- The original plan did not freeze a daemon release, so the published
  configuration has none. The app server changed from 0.179.0 to 0.180.0 after
  trial 20. The current harness pins the release, so a host update no longer
  changes the trials. It stops only if the pinned release is gone or the
  running versions differ.
- The original trials did not save an event count, so a stream cut exactly
  between two events cannot be detected in them. Their evidence review in the
  [published report](../../benchmarks/waiting/results/comparison-27.md)
  reconciled the final token counters.
- `measure.py` gives the same scores as before for the nine-trial pilot. The
  earlier instrumentation trials from #61 and #64 have no saved observation, so
  it now marks their usage as unverified. Where their answer check was
  incomplete, it repeats the check, which recovers some inspection evidence.
  Their published records were not regenerated.
