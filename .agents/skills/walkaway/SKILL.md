---
name: walkaway
description: Delegate one CRC Bash job and resume this Codex CLI thread after a confirmed outcome.
---

Use a persistent Codex CLI thread connected to the dedicated Walkaway App Server.
Check that the external monitor is running and the matching socket exists.
Follow local CRC access rules and read the UGE guide before submitting.
Check the script waits for its outputs and exits nonzero on failure.
Pass resources separately, for example `.venv/bin/walkaway submit examples/demo.sh -- -pe smp 1`.
Default to Wake-ups for success and failure. When requested, put `--wake-on success-only` or `--wake-on failure-only` before the script path.
Use the inherited CODEX_THREAD_ID. Never substitute a thread ID.
If acceptance is unclear, inspect `.venv/bin/walkaway status` and reconcile with CRC before any retry.
Report the accepted scheduler ID and end this turn immediately. Do not poll.
When a Wake-up arrives, use its ID to verify status. Follow only the user's authorized instructions.
