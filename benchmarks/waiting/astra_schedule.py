"""Run the 30 paired waiting trials in order, and resume them from saved state.

A schedule covers one model at its effort, named when it starts. The finished
Astra Persistent run and the Sol and Luna replications (#108) are such schedules.

Everything a coordinator needs is in the run directory. `status` reads it and
changes nothing. `run` recovers an open trial if its evidence allows, and then
continues at the next slot of the frozen order. It pauses by itself while the
account's quota is short.
"""

import argparse
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from . import astra
from .environment import (
    being_observed,
    codex_installation,
    retire,
    wait_for_observer,
)
from .evidence import delegated_jobs, read_events
from .measure import original_conversation
from .native_trial import SCHEDULE_EFFORT
from .outcomes import ACCEPTED_STATES, STATUSES
from .quota import Quota, current_pause, local_time
from .score import conversation_error, exhausted, invocations
from .stage import (
    UsageLimitReached,
    close_open_trials,
    drift_stops,
    reconcile_run,
    run_stage,
    trial_directory,
)
from .storage import exclusive, is_held, read_json, require_private, write_json
from .transcript import observed_modes

DURATIONS = (120, 300, 900, 1800, 3600)
PAIRS = 3
MODULE = "benchmarks.waiting.astra_schedule"
# Wakes the coordinator when the runner has ended, and not for a quota pause.
POLICY = Path(__file__).resolve().with_name("check-runner-ended")
# The causes of a deviation. The last two also name a state of the run.
DRIFT = "environment drift"
REVIEWED = "reviewed"
UNSTARTED = "no prompt was sent"
INTERRUPTED = "interrupted"
USAGE_LIMIT = "usage limit"


class Held(RuntimeError):
    """Saved evidence cannot settle what happened, so nothing more is launched."""


def schedule(seed):
    return astra.schedule(seed, *DURATIONS, pairs=PAIRS)


def saved_plan(directory):
    """Return the frozen plan, or None before the first launch."""
    if not (directory / "plan.json").exists():
        return None
    plan = json.loads((directory / "plan.json").read_text())
    if astra.frozen_schedule(plan) != schedule(plan["seed"]):
        raise ValueError("The directory holds no intact 30-trial schedule")
    return plan


def slots(directory, plan):
    return [
        trial_directory(directory, index, row["strategy"])
        for index, row in enumerate(plan["assignments"], 1)
    ]


def rest_of_pair(rows, at):
    """Return the attempt at this position, and its partner if that is next."""
    return rows[at : at + 2 - at % 2]


def is_finished(trial):
    return (trial / "finished.json").exists()


def open_trial(trials):
    """The attempt that was started and never closed, if there is one."""
    return next((t for t in trials if t.exists() and not is_finished(t)), None)


def was_prompted(trial):
    """Whether the agent may have been asked anything. The record comes first."""
    return (trial / "trial.json").exists()


def unreviewed_drift(directory):
    return next(
        (s for s in drift_stops(directory) if not (s / "reconciled.json").exists()),
        None,
    )


def reached_usage_limit(trial):
    observation = read_json(trial / "observation.json") or {}
    return conversation_error(observation) == "usage_limit"


def _settings_changed(trial, events):
    """Whether the evidence that was saved contradicts the intended settings."""
    modes = observed_modes(trial, original_conversation(events))
    return bool(modes - {astra.expected_mode(trial)}) or any(
        event["message"].get("method") == "model/rerouted" for event in events
    )


def _uncertain_handoff(trial, events, complete):
    """Whether the agent may have handed off work that nothing accounts for.

    Walkaway saves a job before it starts the work and prints the job's ID. A
    command that returned without an ID therefore left no job behind.
    """
    jobs = delegated_jobs(trial)
    if any(job.get("state") not in ACCEPTED_STATES for job in jobs):
        return True
    outputs = {}
    for event in events:
        item = event["message"].get("params", {}).get("item", {})
        if item.get("type") == "commandExecution" and any(
            Path(words[0]).name == "walkaway" and words[1:2] == ["run"]
            for words in invocations(item)
        ):
            returned = event["message"].get("method") == "item/completed"
            output = item.get("aggregatedOutput") or ""
            outputs[item.get("id")] = output if returned else None
    recorded = {job.get("id") for job in jobs}
    printed = {
        job_id
        for output in outputs.values()
        for job_id in re.findall(r'"id": *"([0-9a-f]{32})"', output or "")
    }
    unanswered = sum(output is None for output in outputs.values())
    # A damaged stream can have lost the handoff itself.
    lost = (
        trial.name.endswith("-walkaway")
        and was_prompted(trial)
        and not complete
        and not jobs
    )
    return lost or not printed <= recorded or unanswered > len(recorded - printed)


def hold_reason(trial):
    """Say why an open trial needs a review, or None if its evidence suffices."""
    events, complete = read_events(trial / "events.jsonl")
    if _settings_changed(trial, events):
        return "its model settings changed"
    if _uncertain_handoff(trial, events, complete):
        return "a Walkaway handoff is uncertain"
    observation = read_json(trial / "observation.json")
    if exhausted(observation or {}):
        verified, _, _ = astra.turn_evidence(trial)
        if not verified:
            return "its model settings cannot be verified"
    elif observation is not None:
        # A killed observer saves nothing. This one gave up by itself.
        return "its observer failed"
    if (trial / "failure.txt").exists() and not reached_usage_limit(trial):
        return "its launch or observer failed"
    return None


def review_needed(directory, trial):
    """Name what someone has to review before the next launch, and why."""
    if drift := unreviewed_drift(directory):
        return f"the environment differed, see {drift.name}"
    if trial and (reason := hold_reason(trial)):
        return f"{trial.name}: {reason}"
    return None


def _set_aside(directory, trial, record):
    """Keep what a launch left before any prompt, and open its slot again."""
    count = len(list(directory.glob("unstarted-[0-9][0-9]")))
    kept = directory / f"unstarted-{count + 1:02d}"
    kept.mkdir(mode=0o700)
    write_json(kept / "reconciled.json", {**record, "trial": trial.name})
    trial.rename(kept / trial.name)


def recover(directory, trials, retire):
    """Settle what an earlier runner left open, without launching it again."""
    trial = open_trial(trials)
    if trial:
        # The observer of a killed runner carries on, and its evidence counts.
        wait_for_observer(trial)
        # Stop the rest of the trial, so that its evidence no longer changes.
        retire(trial)
    if reason := review_needed(directory, trial):
        raise Held(f"Review and reconcile first. {reason}")
    if trial is None:
        return
    record = {
        "note": "Settled by the runner from the saved evidence",
        "reconciled_at_ns": time.time_ns(),
    }
    if not was_prompted(trial):
        _set_aside(directory, trial, {**record, "cause": UNSTARTED})
        return
    record["cause"] = USAGE_LIMIT if reached_usage_limit(trial) else INTERRUPTED
    # Already retired above.
    close_open_trials([trial], record, lambda trial: None)


def runner_jobs(directory):
    """List the Delegated jobs of this run's runners, or None if Walkaway cannot say.

    They are recognized by their command, so that a handoff whose reply was
    lost is found as well.
    """

    def concerns_this_run(job):
        words = job.get("argv") or []
        if MODULE not in words:
            return False
        command = words[words.index(MODULE) + 1 :]
        return command[:1] == ["run"] and any(
            Path(word).resolve() == directory.resolve() for word in command[1:]
        )

    try:
        listed = json.loads(
            subprocess.check_output(["walkaway", "status"], timeout=30, text=True)
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return [
        {key: job.get(key) for key in ("id", "state", "exit_code")}
        for job in listed
        if concerns_this_run(job)
    ]


def runner_command(directory, model, through=None):
    command = [sys.executable, "-m", MODULE, "run", str(directory.resolve())]
    command += ["--model", model]
    if through is not None:
        command += ["--through", str(through)]
    return shlex.join(
        [
            *("walkaway", "run", "--label", "Paired waiting comparison"),
            *("--policy", str(POLICY), "--", *command),
        ]
    )


def count_statuses(directory, plan):
    counts = dict.fromkeys(STATUSES, 0)
    rows = enumerate(zip(slots(directory, plan), plan["assignments"]), 1)
    for index, (trial, row) in rows:
        if is_finished(trial):
            counts[astra.measurement(trial, index, row)["status"]] += 1
    return counts


def deviations(directory, trials):
    """List every departure from an uninterrupted run that was settled."""
    settled = [
        (stop.name, DRIFT, read_json(stop / "reconciled.json"))
        for stop in drift_stops(directory)
    ]
    for kept in sorted(directory.glob("unstarted-[0-9][0-9]")):
        record = read_json(kept / "reconciled.json") or {}
        if (kept / record.get("trial", "")).exists():
            settled.append((record.get("trial"), UNSTARTED, record))
    for trial in trials:
        record = (read_json(trial / "finished.json") or {}).get("reconciled")
        settled.append((trial.name, REVIEWED, record))
    return [
        {"trial": name, "cause": record.get("cause", cause), "note": record["note"]}
        for name, cause, record in settled
        if record
    ]


def _requested_stage(directory, trials, plan):
    """Return where the last runner was told to end, and the attempts until then."""
    through = (_runners(directory) or [{}])[-1].get("through")
    if through is None or plan is None:
        return through, []
    rows = zip(trials, plan["assignments"])
    return through, [trial for trial, row in rows if row["seconds"] <= through]


def _state(directory, trials, running):
    """Name the state of a run and what a review has to settle, if anything."""
    trial = open_trial(trials)
    if running:
        return ("paused" if current_pause(directory) else "running"), None
    if not trials:
        return "not started", None
    if trial and being_observed(trial):
        return "observing", None
    if reason := review_needed(directory, trial):
        return "held", reason
    if trial:
        return (USAGE_LIMIT if reached_usage_limit(trial) else INTERRUPTED), None
    return ("complete" if all(map(is_finished, trials)) else "ready"), None


def summary(directory, find_jobs=runner_jobs, running=None, model=None):
    """Describe the run and its next safe action from saved state alone.

    `model` names the model of a schedule that no runner has started yet.
    """
    plan = saved_plan(directory)
    if plan:
        model, _ = astra.planned_mode(plan)
    else:
        model = model or (_runners(directory) or [{}])[-1].get("model")
    trials = slots(directory, plan) if plan else []
    jobs = find_jobs(directory)
    if running is None:
        # A job can be running shortly before and after it holds the lock.
        running = is_held(directory / "runner.lock") or any(
            job["state"] == "running" for job in jobs or ()
        )
    state, reason = _state(directory, trials, running)
    trial = open_trial(trials)
    name = trial.name if trial else None
    settles = f"closes {name}"
    upcoming = next((t.name for t in trials if not t.exists()), None)
    if trial and state == INTERRUPTED and not was_prompted(trial):
        settles, upcoming = f"sets the launch of {name} aside", name
    then = f"continues at {upcoming}" if upcoming else "finishes the run"
    reset = ", waits until the usage limit has reset"
    through, stage = _requested_stage(directory, trials, plan)
    checkable = bool(stage) and all(map(is_finished, stage))
    if checkable:
        through = None  # The next runner goes on to the longer waits.
    elif stage and upcoming not in {trial.name for trial in stage}:
        then, reset = "ends, so that the finished attempts can be checked", ""
    pause = current_pause(directory)
    resumes = local_time(pause["until"]) if pause else None
    action = {
        "running": "Wait for the runner's Wake-up. Launch nothing.",
        "paused": "Wait for the runner's Wake-up. Launch nothing. The runner checks "
        f"the account's limits again at {resumes} and {then} by itself.",
        "not started": "Hand off the runner.",
        "observing": f"Hand off the runner. It waits for {name}, {settles} and {then}.",
        "held": f"Review what stopped the run ({reason}). Record the finding with "
        "`reconcile`, then hand off the runner.",
        USAGE_LIMIT: f"Hand off the runner. It {settles}{reset} and {then}.",
        INTERRUPTED: f"Hand off the runner. It {settles} and {then}.",
        "ready": f"Hand off the runner. It {then}.",
        "complete": "Export the records. There is nothing left to launch.",
    }[state]
    last_stop = (_runners(directory) or [{}])[-1].get("stopped")
    if checkable and state == "ready":
        action = "Check the finished attempts before longer waits. " + action
    if last_stop and state in ("not started", "ready"):
        action = "Make sure that the cause in `last_stop` is resolved. " + action
    if model is None:
        action = (
            "Ask for the status with `--model` to get the command that starts "
            "a schedule."
        )
    if jobs is None:
        action = (
            "`walkaway status` failed. Check that no runner job is active. " + action
        )
    return {
        "state": state,
        "next_action": action,
        "last_stop": last_stop,
        "open": {"trial": name, "reason": reason} if trial else None,
        "next_slot": upcoming,
        "pause": pause,
        "finished": count_statuses(directory, plan)
        if plan
        else dict.fromkeys(STATUSES, 0),
        "scheduled": len(trials) or len(DURATIONS) * PAIRS * 2,
        "deviations": deviations(directory, trials),
        "runner_jobs": jobs,
        "runner_command": runner_command(directory, model, through) if model else None,
    }


def _runner_lock(directory):
    return exclusive(
        directory / "runner.lock", "A runner is already active in this directory"
    )


@contextmanager
def _only_runner(shared):
    """Refuse a runner while one of another schedule is active on this account."""
    if shared is None:
        yield
        return
    shared.mkdir(mode=0o700, parents=True, exist_ok=True)
    message = "A runner of another schedule is active"
    with exclusive(shared / "runner.lock", message):
        yield


def _runners(directory):
    return (read_json(directory / "runners.json") or {}).get("runners", [])


def _record_runner(directory, find_jobs, through, model):
    """Append this runner and its Delegated job to the private history."""
    active = [j["id"] for j in find_jobs(directory) or () if j["state"] == "running"]
    runner = {
        "pid": os.getpid(),
        "job": active[-1] if active else None,
        "started_at_ns": time.time_ns(),
        "through": through,
        "model": model,
    }
    write_json(directory / "runners.json", {"runners": [*_runners(directory), runner]})


def _record_stop(directory, error):
    runners = _runners(directory)
    runners[-1]["stopped"] = f"{type(error).__name__}: {error}"
    write_json(directory / "runners.json", {"runners": runners})


def run(
    directory,
    seed=None,
    launch=astra.attempt,
    observe=None,
    retire=retire,
    find_jobs=runner_jobs,
    quota=None,
    through=None,
    model=None,
):
    """Attempt every remaining slot once, in the frozen order.

    The first call freezes the order. A later one needs only the directory.
    Each launch waits until the account's quota allows it. `through` ends the
    runner after the attempts of that duration, so that they can be checked.
    `model` is required to start a schedule, and a later call cannot change it.
    """
    if through is not None and through not in DURATIONS:
        raise ValueError(f"No attempt has a duration of {through} seconds")
    quota = quota or Quota(shared=codex_installation() / "waiting-benchmark")
    directory = directory.resolve()
    require_private(directory)

    def save_progress(running):
        write_json(directory / "progress.json", summary(directory, find_jobs, running))

    def observe_and_save(frozen):
        # This precedes every launch, so a failure here uses up no slot.
        if frozen is not None:
            admit_next()
        save_progress(True)
        return observe(frozen) if observe else astra.settings(frozen, model=model)

    def admit_next():
        plan = saved_plan(directory)
        trials = slots(directory, plan)
        at = next(i for i, trial in enumerate(trials) if not trial.exists())
        previous = trials[at - 1] if at else None
        limited = previous is not None and reached_usage_limit(previous)
        quota.admit(
            directory,
            trials[at].name,
            rest_of_pair(plan["assignments"], at),
            previous.name if limited else None,
            lambda: save_progress(True),
        )

    def launch_and_time(trial, *arguments):
        launch(trial, *arguments)
        quota.finish(directory, trial.name)

    def attempt_stage(seconds):
        while True:
            try:
                return run_stage(
                    directory,
                    seed,
                    seconds,
                    launch_and_time,
                    observe_and_save,
                    DURATIONS,
                    schedule=rows,
                )
            except UsageLimitReached:
                # The attempt keeps its slot. The next one waits for the reset.
                recover(directory, slots(directory, saved_plan(directory)), retire)

    with _runner_lock(directory), _only_runner(quota.shared):
        plan = saved_plan(directory)
        saved = astra.planned_mode(plan)[0] if plan else None
        if plan and model not in (None, saved):
            raise ValueError("The saved schedule has another model")
        model = saved or model
        if model is None:
            raise ValueError("Name the model of a new schedule with --model")
        if plan and seed not in (None, plan["seed"]):
            raise ValueError("The saved schedule has another seed")
        if plan:
            seed = plan["seed"]
        elif seed is None:
            seed = secrets.randbelow(2**32)
        rows = schedule(seed)
        _record_runner(directory, find_jobs, through, model)
        try:
            if plan:
                recover(directory, slots(directory, plan), retire)
            for seconds in DURATIONS:
                if through is None or seconds <= through:
                    attempt_stage(seconds)
        except Exception as error:
            _record_stop(directory, error)
            save_progress(False)
            raise
        save_progress(False)


def reconcile(directory, note, retire=retire):
    """Close what was held, after a review. A closed trial keeps its slot."""
    directory = directory.resolve()
    with _runner_lock(directory):
        plan = saved_plan(directory)
        if plan is None:
            raise ValueError("The run has not started")
        trial = open_trial(slots(directory, plan))
        if trial and being_observed(trial):
            raise RuntimeError(f"{trial.name} is still being observed")
        return reconcile_run(directory, note, retire)


def export(directory, output):
    """Publish every attempt, and every deviation without its private note."""
    plan = saved_plan(directory)
    if plan is None:
        raise ValueError("The run has not started")
    report = astra.export(directory, output)
    report["deviations"] = [
        {key: row[key] for key in ("trial", "cause")}
        for row in deviations(directory, slots(directory, plan))
    ]
    write_json(output, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    runner = commands.add_parser("run", help="Attempt the remaining slots in order")
    runner.add_argument("directory", type=Path)
    runner.add_argument("--model", choices=list(SCHEDULE_EFFORT))
    runner.add_argument("--seed", type=int, help="Freeze this order on the first run")
    runner.add_argument(
        "--through",
        type=int,
        choices=DURATIONS,
        help="End after the attempts of this many seconds, to check them",
    )
    status = commands.add_parser("status", help="Show the state and the next action")
    status.add_argument("directory", type=Path)
    status.add_argument(
        "--model",
        choices=list(SCHEDULE_EFFORT),
        help="The model of a schedule that has not started",
    )
    closing = commands.add_parser("reconcile", help="Close what a review settled")
    closing.add_argument("directory", type=Path)
    closing.add_argument("note", help="What you found. It stays private.")
    publish = commands.add_parser("export", help="Export every attempt")
    publish.add_argument("directory", type=Path)
    publish.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    if args.command == "run":
        try:
            run(args.directory, args.seed, through=args.through, model=args.model)
        except (OSError, RuntimeError, ValueError) as error:
            print(f"Stopped: {error}", file=sys.stderr)
            print(json.dumps(summary(args.directory, running=False), indent=2))
            return 1
        print(json.dumps(summary(args.directory, running=False), indent=2))
    elif args.command == "status":
        print(json.dumps(summary(args.directory, model=args.model), indent=2))
    elif args.command == "reconcile":
        for name in reconcile(args.directory, args.note):
            print(f"Closed {name}")
    else:
        export(args.directory, args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
