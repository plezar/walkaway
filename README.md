# Walkaway

**Let your agent pick up where it left off, when the time is right.**

Walkaway lets Codex and Claude Code delegate long-running work, wait for arbitrary
conditions, and automatically resume the original conversation when those
conditions are met.

Your agent can launch a job, monitor something already running, or wait for an
external event. Once the handoff is accepted, the agent can end its turn.
Walkaway handles the waiting independently.

No active agent turn. No repeated LLM polling. No manual prompt for the agent to
check whether the work is done.

## Why Walkaway?

Imagine your agent submits a computational job that takes hours. When it finishes,
the agent needs to inspect the results, decide what to do next, and possibly
submit another job.

Walkaway separates starting work, waiting for it, and responding to the result.

**Delegate → Wait → Resume**

A persistent local monitor evaluates the condition you set. When the condition
is met, Walkaway sends a **Wake-up** to the originating conversation, where the
agent can continue with its existing context and instructions.

Here's an illustrative terminal walkthrough of a simple handoff:

```text
You: Run the full test suite with Walkaway, then fix any failures.

Agent: walkaway run --label "Run tests" -- python -m pytest -q
       The job has been delegated. I'll resume when it finishes.

       [Agent turn ends]

       ... the tests run independently ...

Walkaway Wake-up: Run tests finished. Exit code: 1.

Agent: I'll inspect the saved output and fix the failing tests.
```

## What can you do with it?

### Launch a command and continue when it finishes

> Run the full test suite with Walkaway. When it finishes, inspect the failures,
> fix them, and rerun the tests.

Run tests, builds, benchmarks, or ML training. Walkaway captures the command's
output and exit status and, by default, wakes the agent on success or failure.

### Delegate work to remote infrastructure

> Submit the training job to our HPC cluster. Resume when the workload finishes,
> inspect the metrics, and decide whether another experiment is needed.

Walkaway can submit jobs through SSH and scheduler commands. You can define a
completion condition based on scheduler accounting or a validated result artifact.
A successful submission means the scheduler accepted the job. The condition
determines when the workload warrants a Wake-up.

### Monitor work that's already running

> The simulation is already running. Watch for its results and resume when they're
> available.

Walkaway can register a watch without launching a command. It can monitor an
existing scheduler job, deployment, or another system's operation.

### Watch CI and respond to the outcome

> Watch the required GitHub Actions checks for my pull request. Pin the watch to
> the current head commit. Wake up if all required checks pass, a check fails or
> is cancelled, the head changes, or 30 minutes pass. If a check fails, inspect
> the logs and fix the problem. If all pass, review the diff for regressions.

### Wait for a custom condition

> Wake up when the validation report appears and contains the expected results.

Your agent can turn a plain-language condition into an executable check. Any
externally observable condition that the check can evaluate is a candidate for
a Walkaway watch.

## Rendezvous policies

A **Rendezvous policy** determines when Walkaway should wake your agent.
The default policy for a local command wakes on confirmed process exit. You can
also supply an executable policy using this contract:

- Exit `0` — the condition is met. Wake the originating conversation once.
- Exit `1` — keep watching.
- Any other exit code — record the check error and retry on a later monitor pass.

For example, save the following script as `check-report` to wait for a nonempty
report:

```sh
#!/bin/sh
test -s results/report.csv
```

From the originating agent conversation, make it executable and register a
policy-only watch.

```sh
chmod +x check-report
walkaway run --label "Wait for report" --policy ./check-report
```

The agent can end its turn while Walkaway watches. The report can be generated
by any process, including work that was already running before the handoff.

You can also combine a launcher with a policy.

```sh
walkaway run --label "Remote analysis" \
  --policy ./check-result \
  -- ./launch-work
```

The policy can read the launcher's output to identify the remote job and check
its actual outcome. This makes the same workflow suitable for different
schedulers, services, and execution environments.

See the [Rendezvous policy skill](skills/rendezvous-policy/SKILL.md) and
[scheduler examples](docs/usage.md#launch-an-sge-job).

## How does it compare to native background tools?

Claude Code already supports background commands, event-driven Monitor watches,
and scheduled loops. Monitor can handle events without repeatedly invoking the
model. Its watches have deadlines and can ask Claude to re-arm them.
See the [Claude Code changelog](https://code.claude.com/docs/en/changelog).

Walkaway focuses on durable handoffs and conversation continuity.

- **Persistence.** Job records, watches, and pending Wake-ups are saved independently
  of an active agent turn or the originating CLI process.
- **Programmability.** Executable policies can evaluate arbitrary local or remote
  evidence, including scheduler state, files, and API responses.
- **Existing work.** Policy-only watches can observe an operation already launched
  elsewhere.
- **Conversation continuity.** Wake-ups target the original conversation across
  CLI lifecycles, subject to the host's delivery capabilities.
- **Multiple agent hosts.** The same workflow works with Codex CLI and Claude Code CLI.
- **Job visibility.** Inspect jobs from both hosts with `walkaway top` or retrieve
  structured status with `walkaway status`.

For a short background command or a live event stream within Claude Code, native
tools may be simpler. Walkaway is particularly useful when a wait spans CLI
lifecycles, the work runs on external infrastructure, or a custom condition
determines when to resume.

## Get started

You'll need macOS with a logged-in graphical session, Python 3.12 or later, uv,
and an authenticated Codex or Claude Code CLI with compatible messaging support.

These installation commands require the v0.4.1 release. Install Python if needed.

```sh
uv python install 3.12
```

**Codex CLI**

```sh
codex plugin marketplace add plezar/walkaway --ref v0.4.1
codex plugin add walkaway@walkaway
```

**Claude Code CLI**

```sh
claude plugin marketplace add plezar/walkaway
claude plugin install walkaway@walkaway
```

Open your agent in your project and ask it:

> Use the Walkaway skill to set up Walkaway on this Mac.

The agent installs the runtime, configures the local monitor, and verifies the
host's Wake-up capabilities.

**Claude Code note.** Cross-session messaging was introduced in v2.1.224.
Use `/bg` to let Claude act on Wake-ups while you're away. If you close the
conversation instead, Walkaway retains pending Wake-ups, posts a macOS
notification, and delivers them when you resume the conversation. Approval
requirements depend on your Claude Code permission settings.

## Try it

Ask your agent:

> Use Walkaway to run a 30-second command that prints `walkaway-demo`. End your
> turn after delegating it, then show me the output when you resume.

To see your delegated jobs, open a terminal and run:

```sh
walkaway top
```

For structured status information:

```sh
walkaway status
```

## How it works

1. **Handoff.** The agent registers a command or a policy-only watch.
2. **Monitoring.** A persistent local monitor checks the execution outcome or
   runs the executable policy independently of the agent.
3. **Wake-up.** When the condition is satisfied, Walkaway delivers a message to
   the originating Codex or Claude Code conversation.
4. **Continuation.** The agent inspects the saved evidence and proceeds according
   to the original task and instructions.

If delivery is temporarily unavailable, Walkaway retains the pending Wake-up for
later delivery or recovery. Codex can reopen its original conversation through
the shared daemon. Claude Code requires a running or resumed conversation.

The monitor runs on your Mac and pauses while it is powered off. Saved watches
and pending Wake-ups can recover after restart. See the usage reference for
recovery behavior when a local command is interrupted.

## Documentation

[Usage and reference](docs/usage.md) covers supported environments, CLI commands,
Rendezvous policies, scheduler examples, troubleshooting, and recovery behavior.
