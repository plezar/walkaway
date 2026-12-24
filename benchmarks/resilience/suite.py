"""Run and export the disruption scenarios, separately from the waiting trials."""

import argparse
import json
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from benchmarks.waiting.comparison import public_configuration
from benchmarks.waiting.environment import installed_versions, prepared
from benchmarks.waiting.native_trial import APPROVAL, EFFORT, MODEL, SANDBOX
from benchmarks.waiting.stage import source_revision
from benchmarks.waiting.storage import exclusive, read_json, write_json

from .score import summarize, token_usage
from .simulation import simulated
from .trial import DISRUPTIONS, SCENARIOS, LaunchdMonitor, Trial, prompt

EVENTS = {
    "prompt_sent",
    "turn_ended",
    "turn_still_open",
    "turn_held",
    "completed",
    "workload_exited",
    "observation_ended",
    "client_closed",
    "wake_up_recorded",
    "no_wake_up_recorded",
    "client_reopened",
    "monitor_stopped",
    "monitor_started",
    "hold_released",
}
FACTS = ("policy_rejections", "release_spread_seconds", "delivered_while_busy")


def configuration():
    return {
        "model": MODEL,
        "effort": EFFORT,
        "approval": APPROVAL,
        "sandbox": SANDBOX,
        "subscription": True,
        "revision": source_revision(suite="benchmarks/resilience"),
        **installed_versions(),
    }


def trial_directory(directory, name):
    return directory / f"{list(SCENARIOS).index(name)}-{name}"


def run_simulated(directory, name, agent=None):
    with simulated(directory, agent) as (socket_path, monitor):
        Trial(directory, name, socket_path, monitor, poll=0.05, quiet=0.8).run()


def run_codex(directory, name, frozen):
    with prepared(directory, "walkaway", frozen) as environment:
        daemon = json.loads(
            subprocess.check_output(
                ["codex", "app-server", "daemon", "version"],
                env=environment,
                timeout=30,
            )
        )
        monitor = LaunchdMonitor(directory / "walkaway-state")
        Trial(directory, name, daemon["socketPath"], monitor).run()


def run(directory, names, frozen=None):
    """Attempt each scenario once, side by side in isolated directories."""
    directory = directory.resolve()
    if directory.stat().st_mode & 0o077:
        raise ValueError("Use a private directory")

    def attempt(name):
        trial = trial_directory(directory, name)
        trial.mkdir(mode=0o700)  # Refuse to repeat or overwrite an attempt.
        try:
            if frozen is None:
                run_simulated(trial, name)
            else:
                run_codex(trial, name, frozen)
        except Exception as error:  # noqa: BLE001 - Keep every other scenario running.
            (trial / "failure.txt").write_text(f"{type(error).__name__}: {error}\n")

    with (
        exclusive(directory / "suite.lock", "The suite is already running here"),
        ThreadPoolExecutor(len(names)) as pool,
    ):
        list(pool.map(attempt, names))


def public_record(directory, name):
    trial = trial_directory(directory, name)
    if not trial.exists():
        return {"scenario": name, "status": "not_attempted", "as_expected": False}
    summary = summarize(trial, name)
    return {
        "title": SCENARIOS[name].title,
        "expected": SCENARIOS[name].expected,
        **summary,
        "facts": {
            key: summary["facts"][key] for key in FACTS if key in summary["facts"]
        },
        "trace": [row for row in summary["trace"] if row["event"] in EVENTS],
        "harness_error": (trial / "failure.txt").exists(),
        "total_tokens": token_usage(trial),
    }


def export(directory, output):
    """Publish outcomes and event traces. All raw content stays private."""
    plan = read_json(directory / "plan.json")
    if plan is None:
        raise ValueError("The directory holds no plan")
    real = plan["agent"] == "codex"
    names = [name for name in SCENARIOS if name in plan["scenarios"]]
    public = {
        "agent": "codex" if real else "simulated",
        "autonomous_continuation": "observed" if real else "untested",
        "configuration": public_configuration(plan["configuration"]) if real else None,
        "prompts": {name: prompt(name) for name in names},
        "scenarios": [public_record(directory, name) for name in names],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(public, indent=2) + "\n")
    return public


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    controlled = commands.add_parser(
        "simulate", help="Replay every scenario with a scripted agent, without a model"
    )
    controlled.add_argument("output", type=Path)
    real = commands.add_parser(
        "codex", help="Attempt disruptions once each with subscription Codex"
    )
    real.add_argument("directory", type=Path)
    real.add_argument(
        "--scenarios",
        nargs="+",
        choices=DISRUPTIONS,
        default=DISRUPTIONS,
        help="Disruptions to attempt (default: all)",
    )
    publish = commands.add_parser("export", help="Export a finished codex run")
    publish.add_argument("directory", type=Path)
    publish.add_argument("output", type=Path)
    args = parser.parse_args(argv)

    if args.command == "simulate":
        # Unix socket paths are too long below the default temporary directory.
        with tempfile.TemporaryDirectory(prefix="w69.", dir="/tmp") as temporary:
            directory = Path(temporary)
            names = list(SCENARIOS)
            write_json(
                directory / "plan.json", {"agent": "simulated", "scenarios": names}
            )
            run(directory, names)
            rows = export(directory, args.output)["scenarios"]
            errors = sorted(directory.glob("*/failure.txt"))
            for path in errors:
                print(path.parent.name, path.read_text())
    elif args.command == "codex":
        settings = configuration()
        if missing := [key for key, value in settings.items() if value is None]:
            raise SystemExit(f"Missing or modified: {', '.join(missing)}")
        plan = args.directory / "plan.json"
        if plan.exists():
            raise SystemExit("Use a new directory. Attempts are never repeated")
        names = [name for name in DISRUPTIONS if name in args.scenarios]
        write_json(
            plan, {"agent": "codex", "scenarios": names, "configuration": settings}
        )
        run(args.directory, names, settings)
        rows = [public_record(args.directory.resolve(), name) for name in names]
    else:
        rows = export(args.directory, args.output)["scenarios"]
    for row in rows:
        verdict = "as expected" if row["as_expected"] else "NOT as expected"
        print(f"{row['scenario']}: {row['status']}, {verdict}")
    if args.command == "simulate" and not all(row["as_expected"] for row in rows):
        raise SystemExit("The controlled replay differs from the expected behavior")


if __name__ == "__main__":
    main()
