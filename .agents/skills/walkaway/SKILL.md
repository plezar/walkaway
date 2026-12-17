---
name: walkaway
description: Set up Walkaway on macOS, delegate a local command or watch existing work, and resume the originating Codex CLI conversation when a Rendezvous condition is met.
---

## Agent-led setup

Supported host: macOS, Python 3.12+, uv, and authenticated Codex CLI with
shared local app-server daemon support (tested with Codex 0.178.0).
When asked to set up Walkaway, run `sh ../../../scripts/setup.sh`, resolving
that path relative to this SKILL.md, not the user's project directory.
The script installs the pinned GitHub release v0.1.0 in a persistent uv
tool environment, adds the tool bin directory to shell startup configuration,
and registers the background monitor. Apply the printed PATH export in the
current agent shell; verify `command -v walkaway` and `walkaway status`.
Report missing prerequisites with the script's installation instructions.
Rerun `walkaway setup` to repair the monitor registration or its environment.
Do not replace an installed runtime while jobs or Wake-ups remain outstanding;
inspect `walkaway status` first. Do not upgrade Codex automatically.

## Delegate work

Use the inherited CODEX_THREAD_ID in the originating Codex CLI conversation.
Never substitute another thread ID. Run `walkaway run -- COMMAND [ARG ...]`
in the intended project working directory. Local delegation needs no SSH or
scheduler configuration. Walkaway checks monitor and thread access before
launch. On a preflight error, report the diagnostic and continue ordinary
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
