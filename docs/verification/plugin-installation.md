# Plugin and installed-package verification

Platform: macOS 26.6.2 arm64. Codex CLI 0.178.0, uv 0.13.10.

## Automated wheel check

Run `uv run --no-editable pytest tests/test_package.py -q`.
The test builds a wheel, installs it in an isolated environment, removes
PYTHONPATH, and invokes the installed `walkaway` from a temporary directory.
It checks setup failure diagnostics, successful repeated setup with an isolated
launchd boundary (one bootstrap), empty status, local run acceptance,
confirmed success, exit code, saved output, and the caller's working directory.
Codex daemon preflight uses the existing CLI boundary fixture; it does not
send real Wake-ups. The macOS launchd success path is checked below.

## Real macOS and Codex smoke procedure

1. Install the GitHub marketplace and plugin using the README commands.
2. Run the installed plugin's `scripts/setup.sh` from outside the checkout.
   Apply its PATH export. Run `walkaway setup` again; inspect the returned
   label with `launchctl print` and confirm its ProgramArguments point at
   the persistent uv tool interpreter. There should be one monitor for the
   chosen WALKAWAY_HOME.
3. In an ordinary project directory in the originating Codex conversation,
   run `walkaway run -- /bin/sh -c 'pwd; printf "plugin-smoke\n"'`.
   Save the returned job ID and end the turn.
4. On Wake-up, use `walkaway status` to confirm succeeded/exit 0 and read the
   saved output. Check the working directory matches the project. Confirm
   the delivered turn ID and one Wake-up ID in the originating thread.

## Observed results — December 17, 2026

Installed marketplace `plezar/walkaway --ref v0.1.0` and plugin
`walkaway@walkaway` with Codex CLI 0.178.0. Ran the cached plugin's setup
script from `/tmp`. uv 0.13.10 installed Walkaway 0.1.0 from GitHub release
commit `b72d402d65eb7fa754599e06ade399592d391d70` using Python 3.12.2.
`command -v walkaway` returned `~/.local/bin/walkaway`.

Repeated `walkaway setup` returned the same label,
`io.walkaway.monitor.6c34aabb199f`. `launchctl print` showed one running
monitor (runs: 1), with ProgramArguments using
`~/.local/share/uv/tools/walkaway/bin/python -m walkaway monitor`.
No checkout executable or source-path injection was used.

Launched local job `5f67f906276247cb87eb6816de082616` from
`/tmp/walkaway-plugin-smoke-36` in originating conversation
`01a285ea-47d6-7a51-bae7-6cbd90384784`, then ended the turn.
The real launchd monitor delivered Wake-up
`f803a8efb92b452a8d042f543c09a836` and resumed that conversation in turn
`01a285ef-542d-79e0-b665-92516cc2ffea`.

After resuming, the installed `walkaway status` showed `succeeded`, exit 0,
and `wake_up.state: delivered`. Saved stdout contained:

```text
/private/tmp/walkaway-plugin-smoke-36
plugin-smoke
```

The resolved working directory matches the caller (`/tmp` is a macOS
symlink to `/private/tmp`). Reading the originating thread through the real
Codex daemon found exactly one user message beginning with this Wake-up ID,
in the same turn ID recorded by Walkaway. No SSH or scheduler configuration
was needed. The full suite passed: 69 tests; ty and Ruff checks passed.

## Compatibility fallback smoke procedure

Use a Codex CLI release newer than the tested version listed in the installed
Walkaway skill, with the shared daemon and originating conversation available.
Run `walkaway run -- /bin/sh -c 'printf compatibility-smoke'` and confirm that
preflight accepts it when the daemon and thread checks work. Being newer or
untested must not trigger a CLI upgrade.

To exercise fallback, use a controlled environment where the daemon is
unavailable or the originating thread cannot be read. Confirm the agent reports
the diagnostic, starts the command through ordinary execution, and continues
polling under the project's scheduler and resource rules without restarting
the Codex session. Confirm that no Walkaway job or scheduler submission was
created by the refused handoff. These manual observations are separate from
the deterministic CLI tests. If delivery is broken, an idle conversation
cannot receive an immediate warning; inspect status when the conversation is
next active.
