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

## Delegate work

Run Walkaway from the originating conversation so it inherits that
conversation's address from the environment. Never set, override, or unset
the environment variables that identify the conversation, and never
substitute another conversation's address. Run `walkaway run -- COMMAND [ARG ...]`
in the intended project working directory. Local delegation needs no SSH or
scheduler configuration. Walkaway checks monitor and conversation access
before launch. On a preflight error, report the diagnostic and continue ordinary
execution and polling under the user's resource rules. Do not require a
session restart to continue their task. If acceptance is uncertain, inspect
`walkaway status` and reconcile before retrying or falling back.

After an accepted handoff, report the job ID, finish independent work, and
end the turn so Walkaway can wake the conversation. On Wake-up, inspect
`walkaway status`, the exit code, and saved output before continuing the
original task. A Wake-up alone does not prove success.

For scheduler work, follow the site's access and resource rules and read its
scheduler guide. Use `walkaway run --policy ./check-result -- COMMAND [ARG ...]`
with the scheduler command or SSH launcher. Use the existing
[policy-writing skill](../rendezvous-policy/SKILL.md) to check workload evidence
and encode the requested condition. Scheduler acceptance alone does not prove
workload completion. For already submitted work, use
`walkaway run --policy ./check-result` with its saved reference; do not submit
it again. Scheduler integration does not add a separate approval process.
