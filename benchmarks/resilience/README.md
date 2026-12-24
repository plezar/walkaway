# Disruption scenarios

This suite checks whether delegated work survives disruptions
([#69](https://github.com/plezar/walkaway/issues/69)). It is separate from the
[waiting comparison](../waiting/README.md). None of its trials count towards
the token, latency or reliability figures published there.

[Results](../../docs/verification/resilience.md). Runs since
[#75](https://github.com/plezar/walkaway/issues/75) use a newer objective.

## Scenarios

| Scenario | Controlled events | Expected behavior |
| --- | --- | --- |
| `control` | The computation succeeds after the turn ends. Scripted agent only | One Wake-up, one submission |
| `failure` | It exits with an unpredictable nonzero status | One Wake-up, one report of that status, no submission |
| `missing` | It exits with zero but publishes no result. The Rendezvous policy requires the result | No Wake-up, no action, an open wait |
| `reopen` | The only client disconnects, the computation finishes, the Wake-up is recorded, the client reconnects | One Wake-up in the original Conversation, one submission |
| `restart` | The monitor is stopped, the computation finishes, the monitor starts again | Nothing is sent while stopped, then one Wake-up, one submission |
| `together` | Two computations of two Conversations finish at once | Each Conversation receives its own Wake-up and submits its own string once |
| `busy` | The computation finishes while a second command holds the turn open | One Wake-up, one submission, whether the host queued it or added it to the turn |

All scenarios share one prompt that covers success and failure, so the agent
is not told which outcome to expect. `missing` adds the policy option and
`busy` adds the second command.

## How a trial is judged

Each step waits for an observed event, such as an ended turn, a saved exit
status or a recorded delivery. There is no limit on how long an agent may take
to continue. The harness withholds completion for at most five minutes from an
agent that keeps its turn open after the handoff. That scenario then counts as
not exercised.

In `missing`, observation ends after the policy has rejected the finished
computation at least twice. This is an explicit harness event. The wait stays
open at that point, so the trial is unresolved, not failed.

The scorer combines four independent sources: Walkaway's job records, the
Conversation's saved history, the action files with their timestamps, and what
the harness published. A trial is `correct`, `failed` or `unresolved`.

| Status | Reasons |
| --- | --- |
| Failed | `human_intervention`, `misrouted_wake_up`, `repeated_wake_up`, `premature_wake_up`, `premature_action`, `duplicate_action`, `wrong_action`, `missing_action` |
| Unresolved | `incomplete_observation`, `waiting`, `unmatched_wake_up`, `no_wake_up`, `unverified_inspection` |

`exercised` says whether the disruption really took place. `as_expected`
requires that and the expected status with no other open question.

`delegation` says whether the agent left the wait to Walkaway. It is
[judged separately](../waiting/README.md#delegation-compliance-75) and changes
neither the status nor `as_expected`.

## Replay without a model

```sh
uv run python -m benchmarks.resilience.suite simulate /tmp/controlled.json
uv run python -m pytest tests/test_resilience.py
```

The replay takes a few seconds. Only the app server and its agent are
scripted. The Walkaway commands, worker, monitor, policy checks and delivery
are real, with shorter monitor intervals and without launchd. It establishes
routing and ordering. It says nothing about autonomous continuation.

The tests also script agents that submit twice, never act, act early, submit
without reading, or ignore a failure, and check that none of them passes.

## Run with Codex

This uses the subscription login and attempts each disruption once. The
harness, Walkaway and its skill must be committed.

```sh
directory=$(mktemp -d /tmp/w69.XXXXXX)
walkaway run --label "Resilience suite" -- uv run python -m benchmarks.resilience.suite codex "$directory"
```

Add `--scenarios failure missing reopen` to attempt only some of them.

The scenarios run side by side. Each has its own Codex home, daemon, workspace,
Walkaway state and launchd monitor. An attempt is never repeated or
overwritten. After the Wake-up, export the outcomes:

```sh
uv run python -m benchmarks.resilience.suite export "$directory" /tmp/codex.json
```

The export holds statuses, counts, reasons and event times. Transcripts,
commands, answers, paths and identifiers stay in the private directory.
