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
   run `walkaway run -- /bin/sh -c 'pwd; printf "plugin-smoke\\n"'`.
   Save the returned job ID and end the turn.
4. On Wake-up, use `walkaway status` to confirm succeeded/exit 0 and read the
   saved output. Check the working directory matches the project. Confirm
   the delivered turn ID and one Wake-up ID in the originating thread.

Live results will be recorded after the actual Wake-up; the automated
fixture is not evidence of end-to-end delivery.
