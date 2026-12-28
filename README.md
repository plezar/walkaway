# Walkaway

**Let your agent pick up where it left off, when the time is right.**

Walkaway is a general-purpose handoff and Wake-up mechanism for AI agents.
It lets your agent delegate work, wait for something to happen, and resume the
original conversation when the right conditions are met.

An agent often needs to wait before it can take its next step. A report might
still be generating, a service might be processing a request, or a task might
take hours to complete. Keeping the agent active just to check for updates
consumes time and resources. If the agent ends its turn, you may have to
remember when to ask it to continue.

Walkaway handles the waiting independently, whether your agent starts the work
itself or monitors something happening elsewhere. Once the handoff is accepted,
your agent can end its turn and return when there is something to act on.

## How it works

**Delegate → Rendezvous → Resume**

1. **Delegate.** The agent starts a task or registers something to monitor,
   along with a condition for when it should resume.
2. **Rendezvous.** Walkaway independently watches for that condition. A task
   completing, a file appearing, or a change in an external service can all
   be Rendezvous conditions.
3. **Resume.** When the condition is met, Walkaway sends a **Wake-up** to the
   original conversation. The agent can use its existing context and instructions
   to review the results and take the next step.

The condition must be observable and Walkaway must have a way to evaluate it,
for example through a file, an accessible service, or a process's status.
The underlying work can run on your computer or in an external system.

## What can you do with it?

### Run something and return when it's done

> Run the full test suite with Walkaway. When it completes, fix any failures.

> Run the analysis. When the results are ready, interpret them and summarize
> the findings.

Walkaway can launch commands and scripts, capture their output, and wake the
agent when they complete successfully or fail. Long-running research analyses,
file conversions, and software builds all fit this workflow.

### Wait for something already running

> The deployment is already in progress. Resume when it completes and verify
> that the service is working.

The agent can register a watch for an existing process, a remote operation,
or work submitted to a scheduler. Walkaway can monitor the outcome regardless
of who started the work.

### Wait for an event or condition

> Wait until the monthly report is available, then check it for missing data
> and summarize the key findings.

Your agent can specify a condition based on a file appearing, a document
becoming available, a status changing in an external service, or other
accessible evidence. You can express that condition in plain language and
have your agent create the check Walkaway needs.

### Monitor and respond

> Watch the required checks for my pull request. If one fails, investigate
> the logs. If they all pass, review the changes.

> Watch the data import until it finishes or reports an error. If nothing
> happens within 30 minutes, investigate the delay.

Walkaway can watch for multiple possible outcomes, including success, failure,
or a deadline. The agent can then decide how to respond based on the evidence
and your original instructions.

## Get started

Walkaway supports Codex Desktop, Codex CLI and Claude Code CLI on macOS. You'll
need a logged-in graphical session, Python 3.12 or later, uv, and an
authenticated agent host with compatible messaging support.

For Desktop, use the [source setup instructions](docs/usage.md#codex-desktop-and-cli)
until a release includes #88. The CLI commands below install v0.4.3.

```sh
uv python install 3.12
```

**Codex CLI**

```sh
codex plugin marketplace add plezar/walkaway --ref v0.4.3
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
host's Wake-up capabilities. For full prerequisites and setup details, see the
[usage reference](docs/usage.md#setup).

Codex Desktop picks up a queued Wake-up after the current turn finishes.
If Desktop closes first, the shared daemon can resume the same conversation
with its saved permissions. If Walkaway posts a macOS notification, reopen
the conversation it names. The original job and its result are saved.

The shared Codex CLI daemon can reopen CLI conversations. In Claude Code,
use `/bg` to allow the conversation to act on Wake-ups
while you're away. If you close Claude Code, Walkaway keeps pending Wake-ups
for delivery when you resume the conversation and posts a macOS notification.
See the [Claude Code setup and Wake-up details](docs/usage.md#claude-code-permissions-and-compatibility).

## Try it

Ask your agent:

> Use Walkaway to run a 30-second command that prints `walkaway-demo`. End your
> turn after delegating it, then show me the output when you resume.

You can also ask your agent to wait for a file or an operation that is already
in progress. Each handoff includes a **Rendezvous policy** that determines when
to send a Wake-up. By default, a local command wakes the agent on confirmed
completion. The [usage reference](docs/usage.md#executable-rendezvous-policies)
explains how to define custom conditions.

## Inspect your handoffs

To see which tasks and watches have been delegated, open a terminal and run:

```sh
walkaway top
```

The dashboard shows what Walkaway is monitoring, recent results, and the status
of Wake-ups. For structured status information, run:

```sh
walkaway status
```

## How does it compare to native background tools?

Claude Code supports background commands, event-driven Monitor watches, and
scheduled loops. Monitor can handle events without repeatedly invoking the
model. Its watches have deadlines and can ask Claude to re-arm them. See the
[Claude Code changelog](https://code.claude.com/docs/en/changelog).

Walkaway focuses on durable handoffs and conversation continuity across both
supported agent hosts.

- **Persistence.** Task records, watches, and pending Wake-ups are saved
  independently of an active agent turn or the originating process.
- **Custom conditions.** Policies can evaluate accessible evidence from local
  files, remote services, schedulers, and other systems.
- **Existing work.** Walkaway can watch an operation started elsewhere.
- **Conversation continuity.** Wake-ups target the original conversation even
  across restarts, subject to the host's delivery capabilities.
- **Task visibility.** A single dashboard shows activity from both agent hosts.

For a short background command or a live event stream within Claude Code,
native tools may be simpler. Walkaway is particularly useful when a wait spans
conversation restarts, depends on an external system, or requires a custom
Rendezvous condition.

In Codex, waiting natively is as cheap for a wait of about two minutes and
responds sooner. Over 15 and 60 minutes Walkaway used far fewer tokens in a
small benchmark. See [when to delegate a wait](benchmarks/waiting/findings.md)
for the results, trade-offs and limits.

## Documentation

- [Usage and reference](docs/usage.md) — installation, local commands, recovery,
  host-specific behavior, and the dashboard.
- [Rendezvous policies](docs/usage.md#executable-rendezvous-policies) — the
  executable policy contract and monitoring work already in progress.
- [Scheduler integration](docs/usage.md#launch-an-sge-job) — launching and
  monitoring remote scheduled workloads over SSH.
- [Rendezvous policy skill](skills/rendezvous-policy/SKILL.md) — guidance for
  agents creating and validating custom conditions.
- [Local data and stopping the monitor](docs/usage.md#local-data-and-stopping-the-monitor) —
  what Walkaway stores and how to stop it.

Walkaway is released under the [MIT License](LICENSE).
