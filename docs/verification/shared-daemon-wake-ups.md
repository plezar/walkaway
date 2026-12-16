# Shared-daemon Wake-up verification

Ran [issue #21](https://github.com/plezar/walkaway/issues/21) on December 16,
2026 (UTC) on macOS 26.6.2 (arm64).

| Component | Version |
| --- | --- |
| Codex CLI | 0.178.0 |
| Managed Codex daemon package | 0.178.0 |
| Running App Server | 0.178.0 |
| Walkaway | 0.1.0 from the local checkout with the shared-daemon changes for #22 and #23 |

Used temporary Codex and Walkaway state directories. Ran `walkaway setup`
once to start the shared daemon and install the launchd monitor. Read the
CLI version with `codex --version` and the daemon versions with
`codex app-server daemon version`. Started the TUI with plain `codex`
and verified that the daemon reported the originating thread as `idle`
after its first turn.

A local SSH stub supplied scheduler IDs, an empty SGE queue, and matching
`WALKAWAY` completion markers. A loopback model provider returned a fixed
response and held one turn open to test deferral. The TUI, daemon, Walkaway
CLI, and launchd monitor ran normally against these fixtures.

## Results

| Scenario | Observation |
| --- | --- |
| TUI open and idle | Simulated job `413` succeeded. The monitor delivered one Wake-up in the original thread and the open TUI displayed it. |
| TUI turn active | Simulated job `414` failed. Its Wake-up stayed `pending` with no turn ID while the daemon reported `active`. After the held turn completed, the monitor delivered one Wake-up in the original thread and the TUI displayed it. |
| TUI closed | Simulated job `415` was submitted before exit. The daemon still reported the thread as `idle` after exit. The monitor then read the success marker and delivered one Wake-up in that thread. |
| Private server | A disposable `codex --no-daemon` thread appeared as `notLoaded` on the shared daemon. Walkaway rejected submission before invoking SSH and printed `codex resume <thread-id>`. After exiting the private TUI, that command loaded the same thread on the shared daemon. |

For each delivered Wake-up, the turn ID in Walkaway's state matched the
single input with that Wake-up ID in the original thread's history.
