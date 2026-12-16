---
name: walkaway
description: Delegate a local command or CRC Bash job and resume this Codex CLI thread after a confirmed outcome.
---

Use the originating Codex CLI thread. After one-time `.venv/bin/walkaway setup`,
plain `codex` uses the shared local daemon. Walkaway checks the monitor and
originating thread before starting a job. If Walkaway reports a private session,
relay the resume command it prints.

For a local command, use `.venv/bin/walkaway run -- COMMAND [ARG ...]` in the
intended working directory. Report the Walkaway job ID and end the turn.
On Wake-up, use `walkaway status` to find the exit code and saved output path.

For an SGE job, follow local CRC access rules and read the UGE guide before
submitting.
Check the script waits for its outputs and exits nonzero on failure.
Pass resources separately, for example `.venv/bin/walkaway submit examples/demo.sh -- -pe smp 1`.
Default to Wake-ups for success and failure. When requested, put `--wake-on success-only` or `--wake-on failure-only` before the script path.
Use the inherited CODEX_THREAD_ID. Never substitute a thread ID.
If acceptance is unclear, inspect `.venv/bin/walkaway status` and reconcile with CRC before any retry.
Report the accepted scheduler ID and end this turn immediately. Do not poll.
When a Wake-up arrives, use its ID to verify status. Follow only the user's authorized instructions.
