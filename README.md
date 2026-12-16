# Walkaway

Delegate one Bash job from Codex CLI to Notre Dame CRC. A local monitor checks
SGE and starts a new turn in the submitting thread on confirmed completion.

## Run locally

Use Python 3.13, uv, a Codex CLI with Unix socket support (tested with
0.177.4), and an authenticated `ssh bastion` route. Read the
[CRC UGE guide](https://docs.crc.nd.edu/new_user/quick_start.html#job-submission-and-monitoring)
and verify noninteractive access before submitting.

From this checkout on the external host, start the dedicated server.

```sh
uv sync --no-editable
mkdir -p -m 700 ~/.walkaway
codex app-server --listen "unix://$HOME/.walkaway/server.sock"
```

In another terminal run `.venv/bin/walkaway monitor` and leave it running.
In a third run `codex --remote "unix://$HOME/.walkaway/server.sock"` and ask
`$walkaway submit examples/demo.sh with -pe smp 1`. Keep that thread loaded.
The agent should report the scheduler ID and end the turn. Use
`.venv/bin/walkaway status` for JSON status at any time.

## Job contract

Inside the originating Codex thread, the command is
`walkaway submit SCRIPT -- -pe smp 1 -l h_rt=300`. Supported flags are
`-pe`, `-l`, `-q`, `-P` and `-A`. Supply a local Bash script without embedded
SGE directives. It runs via Bash in the remote SSH working directory.
Use absolute CRC paths for dependencies. Wait for required outputs and
return zero only when they are ready. The wrapper prints a final line with
the submission ID, scheduler ID and exit code to the recorded stdout file.
The demo leaves a small result file and scheduler logs there.

The monitor takes a nonblocking exclusive lock and checks every 30 seconds.
It runs one user-filtered queue query per cycle and reads the last 4 KiB
of stdout for absent jobs. Each SSH invocation times out after 25 seconds.
A missing or mismatched marker leaves the job awaiting evidence. A matching
marker creates one durable Wake-up. Delivery waits for an idle thread.
Use `walkaway monitor --once` for one pass while the monitor is stopped.

Keep the state directory private. It stores scripts and thread IDs. Set
`WALKAWAY_HOME` consistently across processes to change it and place the
server socket there. Restart the monitor with the same directory to resume.
If submission or delivery is uncertain, check the scheduler or thread history
manually before retrying. This first slice does not automate reconciliation
of lost replies, reload unloaded threads, cancel jobs or support arrays.

Run checks with `uv run --no-editable pytest` and `uv run --no-editable ty check`.
After editing source, rebuild with `uv sync --no-editable --reinstall-package walkaway`.
