---
name: walkaway
description: Set up Walkaway on macOS, delegate a local command or watch existing work, and resume the originating agent conversation when a Rendezvous condition is met.
---

## Agent-led setup

Requirements: macOS, Python 3.12+, uv, and an authenticated Agent host that
Walkaway supports, with the local services it needs. Setup reports any missing
Agent host prerequisite.
When asked to set up Walkaway, run `sh ../../scripts/setup.sh`, resolving
that path relative to this SKILL.md, not the user's project directory.
The script reads the plugin's [runtime declaration](../../.codex-plugin/runtime.json)
for compatible CLI releases and a pinned GitHub installation target. Apply the
printed PATH export in the current agent shell and verify `command -v walkaway`,
`walkaway --version`, and `walkaway status`.

Use the same setup script after updating the plugin or to repair monitor
registration and refresh its environment. Upgrade only for a plugin/CLI mismatch,
or run the script with `--repair` if a compatibility diagnosis calls for the
pinned CLI release. A newer Agent host version or an available CLI release
alone does not trigger an upgrade. Leave Agent host upgrades to the user.

If setup returns `deferred`, report the listed outstanding job IDs and follow
the returned guidance. Reuse the returned `installed_command` for this WALKAWAY_HOME when normal
preflight passes.
Otherwise run new work directly and poll it under the project's resource
rules. Reconcile any uncertain handoff before starting that work. Retry
setup once existing jobs, watches, and pending or uncertain Wake-ups clear.
For migration from v0.1.0, coordinate with other agents using the same
WALKAWAY_HOME so they pause new handoffs during setup.

If setup fails, report the diagnostic. Check the pinned release, uv, launchd,
and the state directory's `monitor.log` as indicated. Keep the state directory,
old tool environment, and saved results available for recovery.

### Claude Code setup

In Claude Code, check the current permission mode and ask the user whether
they normally run with bypass permissions if that is unclear. Only users
who run in bypass-permissions mode need to consider changing
`crossSessionInbound`: Walkaway's messages can otherwise be held for
approval and expire. Other users do not need to change this setting.

Inspect effective settings before proposing a change, including managed
(organization), project and project-local settings. If a project or
organization sets `crossSessionInbound: "hold"`, warn the user that
Wake-ups require approval and leave settings alone. If already accepted,
leave the setting alone. Otherwise, for bypass-permissions users only,
explain that setting `crossSessionInbound: "accept"` allows any program
running as their user to start turns in such sessions. Ask explicitly
whether they want to enable this. On affirmative consent alone, update
the user-level settings file (`~/.claude/settings.json`, or
`$CLAUDE_CONFIG_DIR/settings.json` when configured), preserving other
settings. If they decline, leave settings unchanged and explain that
Wake-ups may require approval.

## Delegate work

In Claude Code, native background Bash, Monitor and /loop may be enough
for work that only needs the current process. Walkaway adds value for
scheduler jobs requiring submission reconciliation, custom Rendezvous
policies, and work that needs to survive crashes, reboots or a closed
conversation. The user's instructions determine which tool to use.
On the first successful handoff in a Claude Code session, mention once
that `/bg` lets the conversation act on the Wake-up while the user is
away. Do not repeat that reminder on later handoffs in the same session.

Run Walkaway from the originating conversation so it inherits that
conversation's address from the environment. Never set, override, or unset
the environment variables that identify the conversation, and never
substitute another conversation's address.

Before starting a workload, decide how to hand it off. If it has yet to start,
let Walkaway launch it. If it is already running (including a command started
by a background tool or a previous turn), register a policy-only watch using
its existing run reference and outcome evidence. Never pass its start command
to Walkaway again.

In Codex Desktop, a busy conversation finishes the current turn first.
If Desktop closes, the shared daemon can resume the original conversation
with its saved permissions. After an accepted handoff, `wake_up.state` can
show `uncertain` while the monitor checks for a lost reply, or `queued`
once Codex accepts the message. Leave the job in place in both cases.
If Walkaway requests intervention, ask the user to reopen that conversation
in Desktop. The monitor records `delivered` when the matching user message
appears there. Check the saved outcome before acting.
If preflight refuses the handoff, report the failed check and follow the
project’s resource rules for ordinary execution. Use an open Desktop
conversation or the shared-daemon Codex CLI for future handoffs.

### Launch new local work

Run `walkaway run --label "Describe the job" -- COMMAND [ARG ...]`
in the intended project working directory. Always pass a short `--label`
describing the job’s purpose (one line, at most 80 characters). Local delegation needs no SSH or
scheduler configuration. Walkaway checks monitor and conversation access
before launch. On a preflight error, report the diagnostic. If acceptance is
uncertain, inspect `walkaway status` and reconcile before retrying or falling
back. Once you confirm the workload has never started, you can launch it
directly and poll it under the user's resource rules. For work that has
already started, follow the watch and recovery instructions below. Do not
require a session restart to continue the task.

An accepted handoff prints the job record with a `next_step`. Continue with
[After an accepted handoff](#after-an-accepted-handoff).

### Watch existing local work

Suppose a local computation is already running in a dedicated run directory
and its producer publishes an `outcome` file containing either `succeeded`
or `failed` by atomically renaming a temporary file at completion. From that
directory, save the example [check-local-outcome](./check-local-outcome) as
an executable at `./check-local-outcome` and run:

```sh
chmod +x ./check-local-outcome
walkaway run --label "Wait for local computation" --policy ./check-local-outcome
```

Use the [policy-writing skill](../rendezvous-policy/SKILL.md) to adapt the
check to the original workload's actual evidence. Confirm the evidence is
specific to the current run, published only when the condition is met, and
accessible to the monitor. A PID disappearing or a partial output file
appearing cannot establish a successful outcome. A producer that can fail
without publishing an outcome needs a separate trustworthy failure signal.
A policy-only watch has no launch stdout or launch exit code. The example
wakes for either recorded outcome. Once the watch is accepted, continue with
[After an accepted handoff](#after-an-accepted-handoff). On Wake-up, also read
the outcome file and check the original workload's saved logs or results to
determine what happened.

If a launch was accidentally duplicated or a handoff failed, report the
diagnostic and inspect `walkaway status` to determine which job or watch was
accepted. Reconcile uncertain acceptance before registering another watch.
Check the original workload independently. A failed duplicate command's
exit code describes that attempt. If the original workload remains active,
reuse any accepted watch covering it, or register a policy-only watch for
that workload. If registration is unavailable, continue monitoring the
original work by its existing reference under the user's resource rules.
Do not restart the workload as part of recovery.

### Scheduler work

For scheduler work, follow the site's access and resource rules and read its
scheduler guide. Use `walkaway run --label "Describe the job" --policy ./check-result -- COMMAND [ARG ...]`
with the scheduler command or SSH launcher. Use the existing
[policy-writing skill](../rendezvous-policy/SKILL.md) to check workload evidence
and encode the requested condition. Scheduler acceptance alone does not prove
workload completion. For already submitted work, use
`walkaway run --label "Describe the job" --policy ./check-result` with its saved reference; do not submit
it again. Scheduler integration does not add a separate approval process.

### After an accepted handoff

This applies to launches, watches and scheduler work. Walkaway now owns the
wait and resumes this conversation with a Wake-up.

1. Report the job ID.
2. Finish any independent work that does not need the job's outcome.
3. End the turn. The Wake-up starts a new one.

Unless the user explicitly asks you to monitor the job, do not sleep, run
`walkaway status`, or probe for results, output files or processes while
waiting. This also holds when the user asks you to wait for the outcome, to
respond promptly, or to finish without further intervention: the Wake-up does
that. The printed job record already confirms acceptance, so it needs no
status check.

Reconciling a refused or uncertain handoff is recovery, not waiting. Use
`walkaway status` for that as described above, then stop checking once
acceptance is confirmed.

On Wake-up, inspect `walkaway status`, the exit code, and saved output before
continuing the original task. A Wake-up alone does not prove success.
