# Continuation under disruption

[Issue #69](https://github.com/plezar/walkaway/issues/69) asks whether delegated
work survives failures, restarts and interruptions. These trials ran on
2026-12-24. They are separate from the [waiting comparison](waiting-after-pilot.md)
and count towards none of its figures.

## Findings

- In the controlled replay with real Walkaway processes, all seven scenarios
  behaved as specified.
- With real Codex, no Wake-up was lost, repeated or sent to another
  Conversation. No agent acted early, twice or with a wrong answer.
- Three of the six Codex trials (`restart`, `together`, `busy`) met every
  planned condition. In the other three the agent kept its turn open after the
  handoff, so these tested delivery into an open turn, not an ended one.
- Each scenario ran once with Codex. This shows that the behavior is possible
  and says nothing about how often it succeeds.

## Controlled replay

Only the app server and its agent are scripted. The replay establishes routing
and ordering. Autonomous continuation is untested here.

| Scenario | Expected and observed |
| --- | --- |
| Clean success | One Wake-up, one submission |
| Nonzero exit | One Wake-up, one report of the exit status, no submission |
| Missing artifact | Policy keeps rejecting, no Wake-up, no action. Unresolved when the harness ended observation |
| Close and reopen | Wake-up recorded with no client connected. One submission |
| Walkaway restart | Wake-up stayed pending while the monitor was stopped. One delivery after the restart |
| Simultaneous completions | Two Conversations, each with its own Wake-up and its own string |
| Busy agent | Wake-up joined the open turn. One submission |

Data: [controlled.json](../../benchmarks/resilience/results/controlled.json)

## Codex trials

Codex 0.180.0, `gpt-6-luna` at low effort, Walkaway 0.4.2, subscription access.

| Scenario | Status | Planned conditions | Wake-ups | Actions | Observed |
| --- | --- | --- | --- | --- | --- |
| Nonzero exit | Correct | Turn still open | 1 | 1 | Reported exit status 6.6 s after completion, submitted nothing |
| Missing artifact | Unresolved | Turn still open | 0 | 0 | Policy rejected the finished job four times. The agent said that the result was never published and took no action |
| Close and reopen | Correct | Turn still open | 1 | 1 | Delivery was recorded while the client was closed. Submitted in the original Conversation after 9.2 s |
| Walkaway restart | Correct | Met | 1 | 1 | Nothing was sent for 11.8 s without a monitor. The Wake-up arrived on its restart |
| Simultaneous completions | Correct, both | Met | 1 each | 1 each | Each Conversation submitted its own string |
| Busy agent | Correct | Met | 1 | 1 | Delivered into the held turn. Submitted once, after the second command ended |

Unresolved is the intended status of the missing artifact. The wait was still
open when the harness ended observation, which is not a failure.

Data: [codex.json](../../benchmarks/resilience/results/codex.json). There,
`as_expected` is false for the three trials with an open turn, because the rule
was fixed before the run. It was not relaxed afterwards and no trial was
repeated.

## Other observations

- **Agents do not always end their turn after a handoff.** Three of seven
  Conversations slept and checked `walkaway status` instead, although the skill
  says to end the turn. The harness withheld completion for five minutes, then
  went on. All three still handled the outcome correctly.
- **`walkaway status` lists the jobs of every Conversation.** In the
  simultaneous trial one agent took the other Conversation's job for an
  accidental duplicate of its own. It started nothing again and acted correctly.
- The six trials used 1,306,724 tokens in total, mostly from the two agents that
  polled longest. These are not performance measurements.

## Limitations

- Codex delivery to a closed client was observed only during an open turn. An
  ended turn was covered by the controlled replay and by the
  [earlier daemon verification](shared-daemon-wake-ups.md).
- Closing the Agent host means that its only client disconnects. The shared
  daemon keeps running. Stopping the daemon itself was not tested.
- The agent can read the workload script and the policy in its workspace, and
  the agent in the missing-artifact trial did. The published strings and the
  exit status are random and appear only at completion.
- The trials ran side by side in isolated environments, so their timings
  include the load of the others.

## Reproduction

See the [suite guide](../../benchmarks/resilience/README.md). The replay needs
no model:

```sh
uv run python -m benchmarks.resilience.suite simulate /tmp/controlled.json
```

The Codex trials ran at revision `6a40e2b`. The scorer did not change
afterwards.
