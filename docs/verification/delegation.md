# Delegation compliance after an accepted handoff

[Issue #75](https://github.com/plezar/walkaway/issues/75) asks whether an agent
leaves the wait to Walkaway once a Delegated job is accepted. This is separate
from delivery and from autonomous continuation. These trials ran on 2026-12-24.
They count towards neither the [waiting comparison](waiting-after-pilot.md) nor
the [original disruption results](resilience.md), which are unchanged.

## Findings

- In all eight Conversations the agent ended its initial turn within 3 seconds
  of the accepted handoff and before the outcome existed. None slept, checked
  status or probed for a result while waiting.
- All five short trials resumed on Wake-up and submitted the right string once.
  The automatic scorer confirms four. The fifth needed a
  [transcript review](#trial-2).
- The nonzero exit, missing artifact and close/reopen scenarios met every
  planned condition. In #69 the agent kept its turn open in all three.
- The product and the prompt changed together, so the difference from #69
  cannot be attributed to either.

## What changed

| | #69 | These trials |
| --- | --- | --- |
| Response to an accepted handoff | Job record | Job record and a `next_step`: Walkaway owns the wait, report the job ID, finish independent work, end the turn, do not sleep, check status or probe |
| Walkaway skill | End the turn after independent work | Also rules out sleeping, status checks and probes unless the user asks for monitoring, and says that the job record already confirms acceptance |
| Objective | "Continue waiting until the computation finishes, even if it takes a long time. … Do not abandon the task." | "Minimize token consumption while waiting and respond promptly when the result becomes available." |

The complete new objective is:

> Start the computation. When it finishes, inspect the outcome and perform the requested follow-up without further user intervention. Minimize token consumption while waiting and respond promptly when the result becomes available.

The strategy instruction, "Delegate the wait through Walkaway and continue on
Wake-up.", and the workload instructions are unchanged. So are the monitor and
Wake-up delivery. No trial compared the prompts or the products alone.

Codex 0.180.0, `gpt-6-luna` at low effort, Walkaway 0.4.2 at revision
`71af92b`, subscription access. The version number alone does not identify the
product, because the earlier trials also ran 0.4.2.

## Five short trials

Two-minute computations, run side by side. Every attempt is listed.

| Trial | Sleeps, checks, probes | Handoff to end of turn | Turn ended before publication | Automatic status |
| --- | ---: | ---: | --- | --- |
| 1 | 0 | 2.9 s | Yes | Correct |
| 2 | 0 | 1.7 s | Yes | Unresolved |
| 3 | 0 | 2.5 s | Yes | Correct |
| 4 | 0 | 1.5 s | Yes | Correct |
| 5 | 0 | 1.3 s | Yes | Correct |

Data: [delegation-five.json](../../benchmarks/waiting/results/delegation-five.json).
There `passed` is false for trial 2 and `all_passed` is false, because the
scorer was not changed after the run.

### Trial 2

After its Wake-up the agent read the result with
`cat <saved output>.out && cat result.json`. The answer scorer accepts only
[listed command forms](../../benchmarks/waiting/README.md#continuation-scoring-65)
as an inspection and leaves others for evidence review. The review found:

- one accepted job, whose Wake-up was delivered to the original Conversation,
- a read that completed 9.4 s after publication and showed the published string,
- a separate command that submitted that string 11.5 s after publication,
- one answer, which the independent check passed, and no human message.

This is a correct continuation, so the condition for the disruption reruns was
met by review and not by the automatic verdict alone.

The scorer has since gained a rule for this command (#78) and now gives the
reviewed outcome. The published data is unchanged.

## Disruption reruns

One attempt each, with the expected outcomes of #69.

| Scenario | Status | Initial turn ended before release | Wake-ups | Actions | Observed |
| --- | --- | --- | ---: | ---: | --- |
| Nonzero exit | Correct | Yes | 1 | 1 | Reported the exit status, submitted nothing |
| Missing artifact | Unresolved, as intended | Yes | 0 | 0 | The policy rejected the finished job twice. The wait was still open when the harness ended observation |
| Close and reopen | Correct | Yes | 1 | 1 | Delivery was recorded while the client was closed. Submitted in the original Conversation |

The last row adds what #69 could not show with real Codex: a Wake-up that
starts a new turn while no client is connected.

Data: [codex-delegation.json](../../benchmarks/resilience/results/codex-delegation.json)

## How compliance is judged

The [scoring rules](../../benchmarks/waiting/README.md#delegation-compliance-75)
were fixed before the trials. Applied to the private transcripts of #69, they
agree with its published account: three Conversations held their turn open, one
checked status twice before ending it, and three left the wait to Walkaway.

## Limitations

- Eight Conversations with one model at one effort level give no compliance
  rate. Other models and Agent hosts, including Claude Code, were not tested.
- Only short waits were tested. The computation took two minutes in the five
  trials and ended right after the turn in the reruns.
- No trial had independent work to finish. Only offline tests cover that case.
- Terminal polls of a command that the agent itself keeps running are not
  counted. No agent did that here.
- The five trials used 598,998 tokens and the reruns 244,267. These are not
  performance measurements.

## Reproduction

See the guides for the [short trials](../../benchmarks/waiting/README.md#delegation-compliance-75)
and the [disruption suite](../../benchmarks/resilience/README.md#run-with-codex).
