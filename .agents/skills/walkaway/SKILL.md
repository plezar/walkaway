---
name: walkaway
description: Delegate a command or monitor existing work and resume the originating Codex CLI thread when a Rendezvous condition is met.
---

Use the originating Codex CLI thread. After one-time `.venv/bin/walkaway setup`,
plain `codex` uses the shared local daemon. Walkaway checks the monitor and
originating thread before starting a job. If Walkaway reports a private session,
relay the resume command it prints.

For a local command, use `.venv/bin/walkaway run -- COMMAND [ARG ...]` in the
intended working directory. Report the Walkaway job ID and end the turn.
On Wake-up, use `walkaway status` to find the exit code and saved output path.

For SGE, follow the site's access rules and read its scheduler guide.
Use `walkaway run --policy ./check-result -- COMMAND [ARG ...]` with the
scheduler submission command or an SSH launcher. For Notre Dame CRC, see
the [SGE demo and upgrade instructions](../../../README.md#launch-an-sge-job).
Use the [policy-writing skill](../rendezvous-policy/SKILL.md) to check workload
evidence and encode the requested success or failure condition in the policy.
Use the inherited CODEX_THREAD_ID. Never substitute a thread ID.
Report the Walkaway ID and explain where status shows launcher stdout and
stderr. If acceptance is unclear, reconcile with the scheduler before any
retry. When a Wake-up arrives, use its ID to verify status and follow the
user's instructions.
