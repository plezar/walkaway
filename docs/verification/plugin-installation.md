# Plugin and installed-package verification

## Codex release coverage

The [Codex compatibility workflow](https://github.com/plezar/walkaway/actions/workflows/codex-compatibility.yml)
runs daily on the default branch. It checks the two most recently published
stable releases, plus up to two jobs for earlier releases without a result, so
a run never has more than six jobs. The first run uses a three-day lookback. The
workflow tests macOS arm64 with Python 3.12 and 3.13 against the Walkaway
revision in each run. Stable release discovery is independent of
Walkaway releases. Maintainers can also dispatch the workflow with a specific
stable tag such as `rust-v0.179.0`.

An earlier release needs a result on each Python series. A pass settles it. A
failure settles it only for the Walkaway revision that was tested, so the
release is retested after the next change. The workflow reads its last 40 runs
on `main`, including manual ones. Releases without a result wait, those with
the fewest attempts first, and each run summary lists them.

The report job lists every selected release as passed, failed, stopped before
every check finished, or never tested because no runner started the job. A
missing runner is only a warning there. The report fails if a check failed, if
a job stopped early, or if nothing was tested.

GitHub itself also marks a run as failed when a job never got a runner. The
[retry workflow](https://github.com/plezar/walkaway/actions/workflows/compatibility-retry.yml)
then restarts those jobs once. It restarts nothing if any job failed or stopped
early. If a runner is still missing, the run stays red, its report says "Never
tested", and a later night tests the release.

Each job summary records the Walkaway revision, runner platform, Python
series, and outcomes. The job logs record the exact Python, Codex CLI, and
running daemon versions. Open the failing job and step to see whether release
discovery, package installation, real-daemon preflight, or the simulated
regression suite failed. For a suspected Codex regression, dispatch the same
workflow against the affected and preceding stable tags on the same Walkaway
revision and compare the failing steps.

| Evidence | Scope |
| --- | --- |
| Real Codex release check | Installs a Walkaway wheel outside the checkout, starts the published Codex package's daemon in isolated state with automatic updates disabled, and passes installed CLI preflight against a real saved thread with history. Verifies a small Delegated job, confirmed exit, and saved output. A loopback model endpoint supplies a controlled error and the test controls the launchd boundary. |
| Deterministic regression suite | Uses simulated Codex responses and controlled service dependencies. Covers pre-launch refusal with no launch, acceptance of an untested version with working capabilities, and existing lifecycle and Wake-up recovery behavior. |
| Interactive host smoke | Uses an installed plugin, real launchd, and an originating Codex conversation. The observations below apply to the recorded releases and host. |

On December 17, 2026, the installed-wheel check passed locally for all four
combinations below with Walkaway 0.2.0 from the issue #39 source tree,
macOS 26.5.1 arm64, and uv 0.14.0. Each daemon reported the same version
as its published CLI.

| Codex CLI and daemon | Python 3.12.16 | Python 3.13.18 |
| --- | --- | --- |
| 0.178.0 | Passed | Passed |
| 0.179.0 | Passed | Passed |

Reproduce the real release check on an Apple Silicon Mac with gh and uv:

```sh
tag=rust-v0.179.0
release_dir=$(mktemp -d)
asset=codex-package-aarch64-apple-darwin.tar.gz
gh release download "$tag" --repo openai/codex --pattern "$asset" --dir "$release_dir"
tar -xzf "$release_dir/$asset" -C "$release_dir"
WALKAWAY_TEST_CODEX="$release_dir/bin/codex" uv run --locked --no-editable --python 3.12 \
  pytest -v -s tests/test_package.py::test_installed_command_with_stable_codex
```

Set `--python 3.13` for the other workflow Python series. Use an absolute
release binary path. Versions outside the recorded coverage are untested.
Walkaway decides whether it can delegate using capability preflight.

## Claude Code release coverage

The [Claude Code compatibility workflow](https://github.com/plezar/walkaway/actions/workflows/claude-code-compatibility.yml)
covers stable Claude Code releases: GitHub releases of `anthropics/claude-code`
tagged `vX.Y.Z` that are not prereleases. These are Claude Code's `latest`
channel, which includes every version that later reaches its slower
`stable` update channel. It uses the same discovery rules, platform and
Python series as the Codex workflow above, and can be dispatched with a tag
such as `v2.1.352`. A new
Claude Code release does not by itself require a Walkaway release. The
download is checked against the release's `SHASUMS256.txt`.

Delivery relies on an undocumented transcript format
([ADR 0002](../adr/0002-deliver-claude-code-wake-ups-through-cross-session-messaging.md)),
so each job runs real Claude Code sessions. They use an isolated home and a
loopback model endpoint that answers every turn, so no account is needed. A
project SessionStart hook records each session's ID, transcript, messaging
socket and token. The job summary records the outcomes and the held-message
observations below. The job log records the exact Python and Claude Code
versions.

| Evidence | Scope |
| --- | --- |
| Preflight and real Wake-up | Installs a Walkaway wheel outside the checkout and starts a headless session (`claude -p` with stream-json input) that takes one turn and then waits idle. Run from that session's environment, the installed CLI passes preflight and runs a small Delegated job. `walkaway monitor --once` sends the Wake-up over the socket and confirms it from the transcript's `enqueue` entry. The session then starts a model turn with the Wake-up, and a later monitor pass does not resend it. The test controls the launchd boundary. |
| Held message | Sends a Wake-up with Walkaway's own sender to an interactive session started with `--dangerously-skip-permissions` in a pseudo-terminal, and to a headless session with `crossSessionInbound: "hold"`. Records whether Walkaway's `enqueue` check would pass while the message is held. If the bypass session holds the message, the test approves it in the hold dialog and requires Walkaway's check to pass afterwards. Fails if a held message is recorded as enqueued, because delivery confirmation would then need a later transcript entry. A standing hold must also hold. |
| Deterministic regression suite | The same simulated suite as the Codex workflow, including the fake-socket Claude Code delivery tests. |

On December 18, 2026 (UTC), both checks passed locally for all four
combinations below with the issue #48 source tree on macOS 26.5.1 arm64 and
uv 0.13.10.

| Claude Code | Python 3.12.2 | Python 3.13.9 |
| --- | --- | --- |
| 2.1.351 | Passed | Passed |
| 2.1.352 | Passed | Passed |

Both releases showed the same held-message behaviour. The bypass-permissions
session held the Wake-up for approval ("The sender did not attest its
permission mode, and this session bypasses permission prompts"). Its
transcript got only a `system` `informational` entry previewing the text, and
no `enqueue` entry. After approval it wrote `enqueue`, started a turn, and
Walkaway's check passed. The standing hold wrote no `enqueue` entry either.
Delivery confirmation can therefore keep using `enqueue`.

Reproduce on an Apple Silicon Mac with gh and uv:

```sh
tag=v2.1.352
release_dir=$(mktemp -d)
gh release download "$tag" --repo anthropics/claude-code \
  --pattern claude-darwin-arm64.tar.gz --pattern SHASUMS256.txt --dir "$release_dir"
(cd "$release_dir" && grep ' claude-darwin-arm64.tar.gz$' SHASUMS256.txt | shasum -a 256 -c -)
tar -xzf "$release_dir/claude-darwin-arm64.tar.gz" -C "$release_dir"
WALKAWAY_TEST_CLAUDE="$release_dir/claude" uv run --locked --no-editable --python 3.12 \
  pytest -v -s tests/test_package.py -k 'stable_claude_code or held_message'
```

Earlier manual probes for #48, sent to bypass-permissions sessions whose
state lived in a `CLAUDE_CONFIG_DIR`, were delivered without a hold, both
headless and interactive. The cause was not established. Claude Code does not
document when it holds a message, so the workflow records the observation for
each release.

## Automated wheel check

Run `uv run --no-editable pytest tests/test_package.py -q`.
The test builds a wheel, installs it in an isolated environment, removes
PYTHONPATH, and invokes the installed `walkaway` from a temporary directory.
It checks setup failure diagnostics, successful repeated setup with an isolated
launchd boundary (one bootstrap), empty status, local run acceptance,
confirmed success, exit code, saved output, and the caller's working directory.
Codex daemon preflight uses the existing CLI boundary fixture; it does not
send real Wake-ups. The CLI test also checks the registered monitor points
at the wheel environment's Python. The real macOS launchd path is exercised
in the interactive procedure below.

## Plugin layout check

Run `uv run pytest tests/test_plugin.py -q`. The test follows the marketplace
entry to the plugin root and the Codex manifest to the root `skills/` folder,
which future Agent host plugins share. It checks that both skills are present,
that their setup script and links resolve inside the plugin root, and that
the skill text names no Agent host.

On December 17, 2026, Codex CLI 0.178.0 with an isolated `CODEX_HOME` added
this checkout as a local marketplace and installed `walkaway@walkaway`.
The app server's `skills/list` reported `walkaway:walkaway` and
`walkaway:rendezvous-policy` from the installed plugin's `skills/` folder.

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

On macOS 26.6.2 arm64, installed marketplace `plezar/walkaway --ref v0.1.0` and plugin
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

Use a Codex CLI release outside recorded host smoke coverage, with the shared
daemon and originating conversation available.
Run `walkaway run -- /bin/sh -c 'printf compatibility-smoke'` and confirm that
preflight accepts it when the monitor, shared daemon, originating thread,
Wake-up request, and recovery history checks pass. Being newer or untested
must not trigger a CLI upgrade.

To exercise fallback, keep the originating conversation and its daemon
running. In a disposable shell invocation that inherits the conversation's
`CODEX_THREAD_ID`, use a separate `WALKAWAY_HOME` with no configured monitor
and attempt `walkaway run -- /bin/sh -c 'printf "fallback\n" > fallback.txt'`.
Use an empty project directory and confirm the command reports pre-launch
refusal, status is empty, and `fallback.txt` is absent. To isolate a Codex
capability failure specifically, use test state with a registered monitor
and override `CODEX_THREAD_ID` for the single invocation with a nonexistent
thread ID. Confirm the agent reports the diagnostic, launches the command
through ordinary execution, and polls until it can confirm exit and saved
output. The originating session should stay open. Follow the project's
scheduler and resource rules for any scheduler workload. These manual observations are separate from
the deterministic CLI tests. If delivery is broken, an idle conversation
cannot receive an immediate warning; inspect status when the conversation is
next active.

### Compatibility smoke observations

On December 17, 2026, the revised preflight passed against the originating
conversation on the running Codex 0.178.0 shared daemon. In a separate Codex
0.178.0 app server, a standard Wake-up payload with an empty thread ID returned
`-32600` with an invalid-thread-ID diagnostic.

For the fallback check, daemon discovery was directed to the isolated real
server and the monitor lock was held in temporary Walkaway state. The test
thread had no user messages, so Codex reported that its turn history was
unavailable. The real Walkaway CLI reported that it had refused before launch.
The output file was absent and `walkaway status` was empty. The agent launched
the same local command directly, polled until it exited 0, and verified that
it wrote exactly one line and left Walkaway status empty. The originating
session stayed open. This smoke used a local command and no scheduler.

## Runtime upgrade verification

Run `uv run --no-editable pytest tests/test_upgrade.py -q`. The tests drive
the deployment setup command with a simulated older CLI and a controlled
launchd boundary. uv installs the built wheel into a persistent tool
environment outside the checkout. The tests cover release mismatch,
deferral for active or unresolved jobs, existing watches and pending or
uncertain Wake-ups, compatible reuse, monitor activation, and restoration
of the earlier CLI and monitor after activation failure. The updated
installation reads saved jobs and stdout, runs a saved Rendezvous policy,
and delivers one Wake-up through the controlled Codex service.

After publishing a release matching the plugin's runtime declaration, use an
isolated WALKAWAY_HOME on macOS to exercise the GitHub install target and
real launchd. Install the preceding release, capture the public command and
monitor interpreter, then create a watch that is waiting for a file. Run the
new plugin's setup script and confirm `deferred` includes the watch ID and
the public command and monitor interpreter are intact. Create the file and
confirm the Wake-up is delivered. Rerun setup and confirm the CLI version,
one launchd service pointing at its persistent interpreter, and saved
job IDs and evidence. Run the originating-thread smoke procedure above with
the updated installation.

### Observed v0.2.0 upgrade

On December 17, 2026, the upgrade smoke used the published GitHub tags
`v0.1.0` and `v0.2.0` on macOS with real launchd and a controlled Codex
daemon. Setup returned `deferred` while a v0.1.0 watch was active. The
v0.1.0 interpreter and public command stayed in service, and the watch
delivered one Wake-up after its evidence appeared.

The next eligible setup installed v0.2.0 from GitHub commit
`9b7a6fc78d89443991b3f5882cb25c67681e080f`. The same launchd label pointed
at the replacement interpreter and the public command reported v0.2.0.
Repeated setup reused the runtime. The upgraded installation preserved the
watch record and evidence, and a new local command completed successfully
after the temporary copy of the plugin source was removed.

## Desktop queue pickup with two Codex servers (#89)

On December 28, 2026, the installed wheel passed both pickup scenarios on
macOS with the Desktop runtime 0.180.0-alpha.5.1, CLI daemon 0.180.0 and a
loopback Responses model. Each scenario used a fresh shared Codex home.

```sh
WALKAWAY_TEST_CODEX="$(command -v codex)" \
WALKAWAY_TEST_DESKTOP="$CODEX_APP_RUNTIME_CLI_PATH" \
  uv run --locked pytest -v -s tests/test_package.py::test_installed_desktop_pickup
```

Run from Desktop or set `WALKAWAY_TEST_DESKTOP` to the absolute path of its
bundled Codex binary. With the Desktop server running, the daemon's competing
resume returned `already has an active writer`. Desktop picked up the queued
message while idle. In the second run, Desktop exited with the original
submission still queued. The next monitor pass let the daemon process it.
The daemon turn's recorded context retained the read-only sandbox and
`never` approval policy. Within ten seconds the daemon had unloaded the
conversation and Desktop could reopen it with those same settings.
An unrelated unsubscribed conversation stayed idle on the daemon.

Both histories contained the seed turn and exactly one completed Wake-up
turn. The monitor recorded that turn's ID. The mock model returned a fixed
reply, so this check establishes delivery. The app smoke below covers the
agent's follow-up with Desktop open.

## Open Codex Desktop smoke test (#88)

On macOS, the Desktop app (26.1218.51550, bundled Codex
0.180.0-alpha.5.1) ran a source build of Walkaway 0.4.3 with a temporary
launchd monitor and Codex CLI and shared daemon 0.180.0. The disposable
Conversation `01a2bb26-a3c9-7051-9e82-9278a8d9cae0` asked for a labelled
`/usr/bin/uuidgen` job and a single append of its saved output on Wake-up.

**Delivery.** After the submitting turn ended, the same Conversation received
one user message with Wake-up `ce45ab8b0d8c4bbcae92c09d4148f377`, local job
`cb18e41386dd41049fb58067583f430f`, label “Desktop 88 result” and outcome
`succeeded`. The monitor recorded turn `01a2bb26-ea15-78c1-a59a-c2b1b7f09fb5`.

**Autonomous continuation.** Without a further prompt the agent checked exit
code 0 and read saved stdout. The follow-up file contained exactly one line,
`8C6710F2-FB56-4BB1-A2AD-7C57097D8B6B`, matching that output.
