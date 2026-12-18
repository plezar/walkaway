---
name: rendezvous-policy
description: Write and test an executable Walkaway Rendezvous policy that wakes the originating agent conversation when launched or existing work meets a condition.
---

Use `walkaway run --label "Describe the job" --policy ./check-condition -- COMMAND [ARG ...]` to launch
work once and watch it. Use `walkaway run --label "Describe the job" --policy ./check-condition` to
watch an operation that already exists. Run either command from the
originating conversation with the Walkaway monitor running. Give
the policy a shebang and executable permissions. Always pass a short
`--label` describing the job’s purpose (one line, at most 80 characters).

The monitor runs the policy without arguments or terminal input in the
directory where you invoked `run`, using the monitor's environment.
Use absolute paths for dependencies or verify they are on the monitor's
PATH. For a launch, Walkaway supplies these variables.

- `WALKAWAY_LAUNCH_STDOUT` is the absolute path to the launcher's stdout
  file. Output may still be arriving while the launcher runs. The
  launcher's stderr is available separately via `walkaway status`.
- `WALKAWAY_LAUNCH_EXIT_CODE` is unset while the launch outcome is pending.
  An empty value means the command could not start. A negative value
  identifies a signal. A scheduler launcher's zero exit means the
  submission command succeeded. Check workload evidence for readiness.

Both variables are unset when watching existing work. Identify that work
with a saved reference or a known artifact path.

Return 0 when the evidence satisfies the condition, 1 while it is false,
or another exit status when the check failed. Write a diagnostic to stderr
on error. Invocation failures and checks exceeding 30 seconds also count
as errors. Walkaway records them as `policy_error` in `walkaway status`
and retries. Use explicit error handling around queries so an unavailable
service does not look like a false result.

The policy owns any history it needs. For a stall detector, for example,
store the last observed progress and the time it changed in a file scoped
to that operation. Keep it at a stable path across monitor restarts and
update it atomically if it can have concurrent readers. Keep checks safe
to retry and avoid launching work from within the policy.

Each watch ends when it records one Wake-up. After resuming, inspect the
evidence and follow the user's instructions. To stop monitoring, leave
the completed watch as it is. To continue, hand off the same operation
with a fresh `run --label "Describe the job" --policy` watch. Reuse the condition if it can detect a
new observation, or choose a new condition. For example, use a new progress
threshold to avoid waking immediately on the previous result. Save any reference from the original launch that the
new watch needs.

## Launch through a scheduler

Use a fresh, shared working directory visible to the monitor and the
scheduler job. In this example, an SGE job script named `job.sh` publishes
`result.tsv` there by renaming a completed temporary file. Follow your
site's submission and resource rules.

Save this executable as `check-sge-result`.

```sh
#!/bin/sh
if [ "${WALKAWAY_LAUNCH_EXIT_CODE+x}" != x ]; then
    exit 1
fi
if [ "$WALKAWAY_LAUNCH_EXIT_CODE" != 0 ]; then
    echo "qsub did not succeed (exit: $WALKAWAY_LAUNCH_EXIT_CODE)" >&2
    exit 2
fi
if [ ! -s "${WALKAWAY_LAUNCH_STDOUT:-}" ]; then
    echo "Missing qsub submission reference" >&2
    exit 2
fi
test -s result.tsv
```

```sh
chmod +x check-sge-result
walkaway run --label "Generate result.tsv" --policy ./check-sge-result -- qsub -terse -cwd ./job.sh
```

Use your normal scheduler access for the launch command. If the monitor
cannot read the artifact directly, adapt the check to query the scheduler
or read the result through your configured noninteractive access.

## Watch existing work

Save this executable as `check-report`. The producer publishes its report
as `results/report.csv` in the handoff directory. Create `results/` before
handing off the watch. A missing directory indicates a setup error in this
example.

```sh
#!/bin/sh
if [ ! -d results ]; then
    echo "Expected a results directory" >&2
    exit 2
fi
test -s results/report.csv
```

```sh
chmod +x check-report
walkaway run --label "Wait for report.csv" --policy ./check-report
```

## Check the conditions locally

Run this in a directory containing both saved executables. The test
uses a temporary working directory and simulated launch data.

```sh
(
    set -eu
    examples="$PWD"
    scratch=$(mktemp -d)
    trap 'rm -rf "$scratch"' EXIT
    cd "$scratch"
    unset WALKAWAY_LAUNCH_EXIT_CODE WALKAWAY_LAUNCH_STDOUT

    expect_exit() {
        expected=$1
        shift
        actual=0
        "$@" || actual=$?
        if [ "$actual" -ne "$expected" ]; then
            echo "Expected exit $expected, got $actual from $*" >&2
            exit 1
        fi
    }

    expect_exit 1 "$examples/check-sge-result"
    printf '%s\n' 12345 > launch.stdout
    export WALKAWAY_LAUNCH_STDOUT="$PWD/launch.stdout"
    export WALKAWAY_LAUNCH_EXIT_CODE=0
    expect_exit 1 "$examples/check-sge-result"
    printf 'value\t42\n' > result.tsv
    expect_exit 0 "$examples/check-sge-result"
    export WALKAWAY_LAUNCH_EXIT_CODE=3
    expect_exit 2 "$examples/check-sge-result"
    unset WALKAWAY_LAUNCH_EXIT_CODE WALKAWAY_LAUNCH_STDOUT

    expect_exit 2 "$examples/check-report"
    mkdir results
    expect_exit 1 "$examples/check-report"
    printf 'value\n42\n' > results/report.csv
    expect_exit 0 "$examples/check-report"
)
```

The two exit-2 checks print diagnostics as part of the test.
