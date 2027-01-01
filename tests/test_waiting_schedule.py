"""Run and recover the 30-trial Astra Persistent schedule offline."""

import fcntl
import json
import shutil
import stat
import subprocess
import threading
import time
from contextlib import contextmanager

import pytest
from test_waiting_stage import host  # noqa: F401
from waiting_cohort import (
    JOB,
    THREAD,
    USAGE_LIMIT,
    command,
    delegated,
    read_events,
    rewrite,
    write,
    write_correct_trial,
    write_events,
)

from benchmarks.waiting import astra, astra_schedule, environment
from benchmarks.waiting.quota import Quota

ASTRA = {"model": "gpt-6.3-astra", "effort": "persistent"}
FROZEN = {
    **ASTRA,
    "codex_version": "codex-cli 0.179.0",
    "daemon_version": "0.179.0",
    "prompts": {
        strategy: astra.comparison_prompt(strategy) for strategy in astra.STRATEGIES
    },
}


def write_contexts(trial, turns, effort="persistent", model=ASTRA["model"]):
    path = trial / "codex/sessions/rollout-simulated.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        {"type": "session_meta", "payload": {"id": THREAD}},
        *(
            {
                "type": "turn_context",
                "payload": {"turn_id": turn, "model": model, "effort": effort},
            }
            for turn in turns
        ),
    ]
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))


def write_astra_trial(trial, index, row, settings=ASTRA):
    """A correct attempt whose every turn ran on the given model and effort."""
    if trial.exists():
        trial.rmdir()
    write_correct_trial(trial, index, row)
    (trial / "finished.json").unlink()
    rewrite(
        trial / "trial.json",
        lambda saved: saved.update(
            model=settings["model"], reasoning_effort=settings["effort"]
        ),
    )
    turns = ["first", "woken"] if row["strategy"] == "walkaway" else ["first"]
    write_contexts(trial, turns, **settings)
    ending = iter(turns)
    events = []
    started = set()
    for event in read_events(trial):
        params = event["message"].get("params")
        if params:
            if event["message"]["method"] == "turn/completed":
                turn = next(ending)
                params["turn"]["id"] = turn
            else:
                woken = "woken" in started or is_wake_up(params)
                turn = "woken" if woken else "first"
            params["turnId"] = turn
            if turn not in started:
                started.add(turn)
                begun = {"threadId": THREAD, "turnId": turn, "turn": {"id": turn}}
                events.append(
                    {
                        "at_ns": event["at_ns"],
                        "message": {"method": "turn/started", "params": begun},
                    }
                )
        events.append(event)
    write_events(trial, events)


def is_wake_up(params):
    content = params.get("item", {}).get("content", [{}])
    return content[0].get("text", "").startswith("Walkaway Wake-up")


def keep_events(trial, keep):
    events = [event for event in read_events(trial) if keep(event["message"])]
    write_events(trial, events)
    return events


def submits(message):
    item = message.get("params", {}).get("item", {})
    return "task.py submit" in item.get("command", "")


def reach_usage_limit(trial, *, submitted):
    if not submitted:
        for answer in (trial / "workspace/answers").iterdir():
            answer.unlink()
        (trial / "check.json").unlink()
        keep_events(trial, lambda message: not submits(message))
    count = len(read_events(trial))
    write(trial / "observation.json", {**USAGE_LIMIT, "events": count})


def kill_observer(trial, *, job="running"):
    """Leave what survives when the runner and observer both die mid-wait."""
    for name in ("observation.json", "check.json", "evidence.json"):
        (trial / name).unlink()
    for answer in (trial / "workspace/answers").iterdir():
        answer.unlink()
    path = trial / f"walkaway-state/{JOB}.json"
    if path.exists():
        write(path, delegated(state=job, wake_up=None))
        wait = lambda message: message.get("params", {}).get("turnId") != "woken"
    else:
        wait = lambda message: (
            "result.json" not in json.dumps(message)
            and not submits(message)
            and message.get("method") != "turn/completed"
        )
    keep_events(trial, wait)


def ample_quota(now):
    """An account that nothing else uses and that never runs short."""
    window = {"usedPercent": 0, "resetsAt": now + 5 * 3600}
    limits = {
        "primary": {**window, "windowDurationMins": 300},
        "secondary": {**window, "windowDurationMins": 10080},
    }
    return {"ordinaryUsageAllowed": True, "rateLimits": limits}


class Run:
    """One private run directory. Every restart knows nothing but its path."""

    def __init__(self, directory):
        directory.chmod(0o700)
        self.directory = directory
        self.environment = dict(FROZEN)
        self.launched = []
        self.retired = []
        self.jobs = []
        self.outcomes = {}
        self.slept = 0

    def launch(self, trial, seconds, strategy, frozen):
        self.launched.append((trial.name, seconds))
        index = int(trial.name[:2])
        row = {"seconds": seconds, "strategy": strategy}
        # Like a real launch, run whatever the schedule froze.
        settings = {key: frozen.get(key, ASTRA[key]) for key in ASTRA}
        write_astra_trial(trial, index, row, settings)
        self.outcomes.get(index, lambda trial: None)(trial)

    @property
    def quota(self):
        def sleep(seconds):
            self.slept += seconds

        def clock():
            return time.time() + self.slept

        return Quota(lambda: ample_quota(clock()), clock, sleep)

    def start(self, **options):
        options.setdefault("model", ASTRA["model"])
        options.setdefault("observe", lambda frozen: dict(self.environment))
        astra_schedule.run(
            self.directory,
            launch=self.launch,
            retire=self.retired.append,
            find_jobs=lambda directory: self.jobs,
            quota=self.quota,
            **options,
        )

    def status(self):
        return astra_schedule.summary(
            self.directory, lambda directory: self.jobs, model=ASTRA["model"]
        )

    def reconcile(self, note):
        return astra_schedule.reconcile(self.directory, note, self.retired.append)

    @property
    def plan(self):
        return json.loads((self.directory / "plan.json").read_text())["assignments"]

    def slots(self, first=1, last=30):
        return [
            (f"{index:02d}-{row['strategy']}", row["seconds"])
            for index, row in enumerate(self.plan, 1)
            if first <= index <= last
        ]


@pytest.fixture
def run(tmp_path):
    return Run(tmp_path)


def test_schedule_has_three_pairs_per_duration_shortest_first(run):
    run.start(seed=7)
    rows = run.plan
    assert [row["seconds"] for row in rows] == [
        seconds for seconds in (120, 300, 900, 1800, 3600) for _ in range(6)
    ]
    pairs = [(rows[at]["strategy"], rows[at + 1]["strategy"]) for at in range(0, 30, 2)]
    assert set(pairs) == {("native", "walkaway"), ("walkaway", "native")}
    assert run.launched == run.slots()
    status = run.status()
    assert status["state"] == "complete"
    assert status["finished"] == {"correct": 30, "failed": 0, "unresolved": 0}
    run.start()  # A repeated handoff of a finished run launches nothing.
    assert len(run.launched) == 30


def interrupt(trial):
    raise KeyboardInterrupt


def test_whole_schedule_survives_every_kind_of_interruption(run):
    """Each restart gets only the run location, as a fresh coordinator would."""
    order = astra_schedule.schedule(11)
    native = [i for i, row in enumerate(order, 1) if row["strategy"] == "native"]
    delegates = [i for i, row in enumerate(order, 1) if row["strategy"] == "walkaway"]

    def during_wait(trial):
        kill_observer(trial)
        interrupt(trial)

    def uncertain(trial):
        kill_observer(trial, job="uncertain")
        interrupt(trial)

    in_pair = next(i for i in native if i % 2 == 0)
    accepted, held = (i for i in delegates[3:5])
    early, late = (i for i in native[8:10])
    run.outcomes = {
        in_pair: during_wait,
        accepted: during_wait,
        held: uncertain,
        early: lambda trial: reach_usage_limit(trial, submitted=False),
        late: lambda trial: reach_usage_limit(trial, submitted=True),
        # A failed attempt is finished work and stops nothing.
        30: lambda trial: rewrite(
            trial / "check.json",
            lambda check: check.update(incorrect=True, passed=False),
        ),
    }
    options = {"seed": 11}
    stops = {
        in_pair: KeyboardInterrupt,
        accepted: KeyboardInterrupt,
        held: KeyboardInterrupt,
    }
    frozen = None
    for index in sorted(stops):
        with pytest.raises(stops[index]):
            run.start(**options)
        options = {}
        frozen = frozen or run.plan
        assert run.plan == frozen == order
        assert run.launched == run.slots(last=index)
        status = run.status()
        name = run.slots(index, index)[0][0]
        assert status["open"]["trial"] == name
        assert status["next_slot"] == run.slots(index + 1, index + 1)[0][0]
        if index == held:
            for _ in range(2):
                with pytest.raises(astra_schedule.Held, match="handoff"):
                    run.start()
            assert run.launched == run.slots(last=index)
            assert run.status()["state"] == "held"
            assert run.reconcile("The job never started") == [name]
        else:
            assert status["state"] == "interrupted"
    # The runner itself settles the two usage limits and waits for each reset.
    assert run.slept < 5
    run.start()
    assert 9.9 * 3600 < run.slept < 10.1 * 3600
    assert run.launched == run.slots()  # In order, one launch per slot.
    status = run.status()
    assert status["state"] == "complete"
    assert status["finished"] == {"correct": 25, "failed": 1, "unresolved": 4}
    assert {row["trial"]: row["cause"] for row in status["deviations"]} == {
        run.slots(in_pair, in_pair)[0][0]: "interrupted",
        run.slots(accepted, accepted)[0][0]: "interrupted",
        run.slots(held, held)[0][0]: "reviewed",
        run.slots(early, early)[0][0]: "usage limit",
        run.slots(late, late)[0][0]: "usage limit",
    }

    report = astra_schedule.export(run.directory, run.directory / "public.json")
    assert report["assignments"] == order
    rows = {int(row["trial"]): row for row in report["trials"]}
    assert len(rows) == 30
    assert rows[early]["status"] == "unresolved"
    assert "usage_limit" in rows[early]["failure_reasons"]
    assert rows[early]["usage"]["usage_missing"] is True
    assert rows[early]["usage"]["total_tokens"] == 1000 + early
    assert rows[early]["usage"]["model_requests"] is None
    assert rows[late]["status"] == "correct"
    assert rows[late]["conversation_error"] == "usage_limit"
    assert rows[accepted]["status"] == "unresolved"
    assert "job never started" not in (run.directory / "public.json").read_text()


def test_restart_between_trials_continues_at_the_next_slot(run):
    def observe(frozen):
        if len(run.launched) == 3:
            raise KeyboardInterrupt
        return dict(FROZEN)

    with pytest.raises(KeyboardInterrupt):
        astra_schedule.run(
            run.directory,
            3,
            run.launch,
            observe,
            run.retired.append,
            lambda directory: [],
            run.quota,
            model=ASTRA["model"],
        )
    assert run.status()["state"] == "ready"
    run.start()
    assert run.launched == run.slots()
    assert not run.retired


def test_run_ends_after_the_requested_stage_and_continues_later(run):
    """The short attempts can be checked before any longer wait starts."""
    run.outcomes = {4: interrupt}
    with pytest.raises(KeyboardInterrupt):
        run.start(seed=7, through=300)
    # A fresh coordinator that repeats the printed command keeps the limit.
    assert "--through 300" in run.status()["runner_command"]
    run.start(through=300)
    assert run.launched == run.slots(last=12)
    status = run.status()
    assert status["state"] == "ready"
    assert status["next_slot"] == run.slots(13, 13)[0][0]
    assert sum(status["finished"].values()) == 12
    assert "Check the finished attempts" in status["next_action"]
    assert "--through" not in status["runner_command"]
    run.start(through=300)  # Repeating a finished stage launches nothing.
    assert len(run.launched) == 12
    run.start()
    assert run.launched == run.slots()


def test_last_slot_of_a_requested_stage_can_be_recovered(run):
    """No recovery path may lead past the check into the longer waits."""
    run.outcomes = {12: interrupt}
    with pytest.raises(KeyboardInterrupt):
        run.start(seed=7, through=300)
    status = run.status()
    assert "--through 300" in status["runner_command"]
    assert run.slots(13, 13)[0][0] not in status["next_action"]
    assert "ends" in status["next_action"]

    trial = run.directory / run.slots(12, 12)[0][0]
    change_mode(trial)
    with pytest.raises(astra_schedule.Held):
        run.start(through=300)
    run.reconcile("The mode had changed")
    status = run.status()
    assert "last_stop" in status["next_action"]
    assert "Check the finished attempts" in status["next_action"]
    assert len(run.launched) == 12


def test_run_refuses_a_stage_that_is_not_scheduled(run):
    with pytest.raises(ValueError, match="duration"):
        run.start(seed=7, through=400)
    assert not run.launched
    assert not (run.directory / "plan.json").exists()


def test_random_order_is_saved_when_no_seed_is_given(run, tmp_path):
    run.outcomes = {1: interrupt}
    with pytest.raises(KeyboardInterrupt):
        run.start()
    saved = json.loads((run.directory / "plan.json").read_text())
    assert saved["assignments"] == astra_schedule.schedule(saved["seed"])
    with pytest.raises(ValueError, match="seed"):
        run.start(seed=saved["seed"] + 1)


@contextmanager
def surviving_observer(trial):
    """Hold the lock that an observer inherits, as if its runner were killed."""
    with (trial / "launch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def test_restart_reconnects_to_a_trial_that_is_still_observed(run):
    run.outcomes = {2: interrupt}
    with pytest.raises(KeyboardInterrupt):
        run.start(seed=7)
    second = run.directory / run.slots(2, 2)[0][0]
    saved = (second / "observation.json").read_bytes()
    (second / "observation.json").unlink()
    with surviving_observer(second):
        assert run.status()["state"] == "observing"
        with pytest.raises(RuntimeError, match="still being observed"):
            run.reconcile("Too early")
        worker = threading.Thread(target=run.start)
        worker.start()
        time.sleep(0.3)
        assert len(run.launched) == 2
        assert not run.retired
        assert run.status()["state"] == "running"
        assert run.status()["open"]["trial"] == second.name
        (second / "observation.json").write_bytes(saved)
    worker.join(30)
    assert run.launched == run.slots()
    assert run.retired == [second]
    assert run.status()["finished"]["correct"] == 30


def test_launch_lock_outlives_a_killed_runner(host, monkeypatch):  # noqa: F811
    """The observer inherits the lock, so a restart can tell that it is alive."""
    python = host / "bin/python"
    python.write_text("#!/bin/sh\nsleep 1 >/dev/null 2>&1 &\n")
    python.chmod(0o700)
    monkeypatch.setattr(environment.sys, "executable", str(python))
    trial = host / "trial"
    trial.mkdir(mode=0o700)
    environment.launch(trial, 1, "native", literal=True)
    assert environment.being_observed(trial)
    environment.wait_for_observer(trial)
    assert not environment.being_observed(trial)


def test_only_one_runner_is_active(run):
    entered, release = threading.Event(), threading.Event()

    def hold(trial):
        entered.set()
        assert release.wait(10)

    run.outcomes = {1: hold}
    worker = threading.Thread(target=run.start, kwargs={"seed": 7})
    worker.start()
    assert entered.wait(10)
    try:
        assert run.status()["state"] == "running"
        with pytest.raises(RuntimeError, match="already"):
            run.start()
        with pytest.raises(RuntimeError, match="already"):
            run.reconcile("Impatient")
    finally:
        release.set()
        worker.join(30)
    assert run.launched == run.slots()


def test_drift_holds_the_run_until_it_is_reviewed(run):
    def update(trial):
        run.environment["daemon_version"] = "0.180.0"

    run.outcomes = {4: update}
    with pytest.raises(environment.EnvironmentDrift):
        run.start(seed=7)
    status = run.status()
    assert status["state"] == "held"
    assert "drift-01" in status["next_action"]
    run.environment = dict(FROZEN)
    with pytest.raises(astra_schedule.Held, match="drift-01"):
        run.start()
    run.reconcile("Restored the release")
    run.start()
    assert run.launched == run.slots()
    assert run.status()["deviations"][0]["trial"] == "drift-01"


def call_tool(trial, script):
    """Append a tool call to the transcript, as Codex records it."""
    call = {"type": "custom_tool_call", "call_id": script, "input": script}
    with (trial / "codex/sessions/rollout-simulated.jsonl").open("a") as transcript:
        transcript.write(json.dumps({"type": "response_item", "payload": call}) + "\n")


def test_polls_made_inside_a_script_are_counted(tmp_path):
    """The server reports no terminal interaction for them (#105)."""
    row = {"seconds": 300, "block": 1, "strategy": "native"}
    trial = tmp_path / "01-native"
    write_astra_trial(trial, 1, row)
    assert astra.measurement(trial, 1, row)["observed_waits"]["terminal_polls"] == 0
    call_tool(
        trial,
        "for (;;) { const r = await tools.write_stdin({session_id:7,"
        'chars:"",yield_time_ms:300000}); if (r.output) {text(r);break} }',
    )
    call_tool(trial, 'text(await tools.write_stdin({session_id:7,chars:"y"}))')
    call_tool(trial, 'text(await tools.exec_command({cmd:"cat result.json"}))')
    assert astra.measurement(trial, 1, row)["observed_waits"]["terminal_polls"] == 1


def change_mode(trial):
    turns = ["first", "woken"] if trial.name.endswith("walkaway") else ["first"]
    write_contexts(trial, turns, effort="high")


def fail_launch(trial):
    (trial / "failure.txt").write_text("CalledProcessError: observer")


def lose_job_record(trial):
    kill_observer(trial)
    for path in (trial / "walkaway-state").glob("*.json"):
        path.unlink()

    def unfinished(message):
        item = message.get("params", {}).get("item", {})
        return not (
            message.get("method") == "item/completed"
            and "walkaway run" in item.get("command", "")
        )

    keep_events(trial, unfinished)


def change_mode_and_cut_the_transcript(trial):
    change_mode(trial)
    kill_observer(trial)
    with (trial / "codex/sessions/rollout-simulated.jsonl").open("a") as rollout:
        rollout.write('{"type": "turn_con')


def abort_observer(trial):
    """An observer that outlived its runner stops itself, and nobody hears why."""
    kill_observer(trial)
    write(trial / "observation.json", {})


def lose_accepted_record(trial):
    kill_observer(trial)
    (trial / f"walkaway-state/{JOB}.json").unlink()


@pytest.mark.parametrize(
    ("damage", "strategy", "reason"),
    [
        (change_mode_and_cut_the_transcript, "native", "settings"),
        (abort_observer, "native", "failed"),
        (lose_accepted_record, "walkaway", "handoff"),
        (change_mode, "native", "settings"),
        (change_mode, "walkaway", "settings"),
        (fail_launch, "native", "failed"),
        (lose_job_record, "walkaway", "handoff"),
    ],
)
def test_ambiguous_evidence_is_held_for_review(run, damage, strategy, reason):
    def stop(trial):
        damage(trial)
        raise ValueError("The attempt could not be verified")

    index = next(
        i
        for i, row in enumerate(astra_schedule.schedule(7), 1)
        if row["strategy"] == strategy
    )
    run.outcomes = {index: stop}
    with pytest.raises(ValueError, match="verified"):
        run.start(seed=7)
    with pytest.raises(astra_schedule.Held, match=reason):
        run.start()
    status = run.status()
    assert status["state"] == "held"
    assert reason in status["open"]["reason"]
    assert run.reconcile("Reviewed") == [run.slots(index, index)[0][0]]
    run.start()
    assert run.launched == run.slots()


@pytest.mark.parametrize(
    "extra",
    [
        ("walkaway run --help", "usage: walkaway run", 0),
        ("walkaway run -- python3 task.py start || python3 task.py start", "", 0),
        ("walkaway run --label Wait -- python3 task.py start", "refused", 1),
    ],
)
def test_settled_handoff_commands_are_not_uncertain(run, extra):
    text, output, code = extra

    def stop(trial):
        kill_observer(trial)
        events = read_events(trial)
        added = command(1_699_999_990, 1_699_999_991, "extra", text, output)
        added[1]["message"]["params"]["item"]["exitCode"] = code
        write_events(trial, [*events, *added])
        interrupt(trial)

    index = next(
        i
        for i, row in enumerate(astra_schedule.schedule(7), 1)
        if row["strategy"] == "walkaway"
    )
    run.outcomes = {index: stop}
    with pytest.raises(KeyboardInterrupt):
        run.start(seed=7)
    run.start()
    assert run.launched == run.slots()


def test_slot_stays_open_if_its_runner_died_before_the_prompt(run):
    """Nothing was asked of an agent, so the slot has had no attempt yet."""

    def die_in_preflight(trial):
        run.outcomes = {}
        shutil.rmtree(trial)
        trial.mkdir(mode=0o700)
        (trial / "daemon.log").write_text("starting")
        interrupt(trial)

    run.outcomes = {4: die_in_preflight}
    with pytest.raises(KeyboardInterrupt):
        run.start(seed=7)
    fourth = run.slots(4, 4)[0][0]
    status = run.status()
    assert status["state"] == "interrupted"
    assert status["next_slot"] == fourth
    run.start()
    assert run.launched == [*run.slots(last=4), *run.slots(first=4)]
    kept = run.directory / "unstarted-01" / fourth / "daemon.log"
    assert kept.read_text() == "starting"
    status = run.status()
    assert status["finished"]["correct"] == 30
    [deviation] = status["deviations"]
    assert (deviation["trial"], deviation["cause"]) == (fourth, "no prompt was sent")
    report = astra_schedule.export(run.directory, run.directory / "public.json")
    assert report["deviations"] == [{"trial": fourth, "cause": "no prompt was sent"}]


def test_failure_to_save_progress_uses_up_no_slot(run, monkeypatch):
    save = astra_schedule.write_json

    def full_disk(path, value):
        if path.name == "progress.json" and len(run.launched) == 2:
            raise OSError("No space left on device")
        save(path, value)

    monkeypatch.setattr(astra_schedule, "write_json", full_disk)
    with pytest.raises(OSError, match="No space"):
        run.start(seed=7)
    assert len(list(run.directory.glob("[0-9][0-9]-*"))) == 2
    monkeypatch.undo()
    run.start()
    assert run.launched == run.slots()


def test_status_says_why_nothing_could_be_frozen(run):
    run.environment["revision"] = None
    with pytest.raises(RuntimeError, match="revision"):
        run.start(seed=7)
    status = run.status()
    assert status["state"] == "not started"
    assert "revision" in status["last_stop"]
    assert "last_stop" in status["next_action"]
    del run.environment["revision"]
    run.start()
    assert run.status()["last_stop"] is None


def test_runner_job_and_progress_are_saved(run):
    run.jobs = [{"id": "c" * 32, "state": "running", "exit_code": None}]
    seen = []

    def look(trial):
        seen.append(json.loads((run.directory / "progress.json").read_text()))

    run.outcomes = {3: look, 4: interrupt}
    with pytest.raises(KeyboardInterrupt):
        run.start(seed=7)
    [progress] = seen
    assert progress["state"] == "running"
    assert progress["next_slot"] == run.slots(3, 3)[0][0]
    assert progress["finished"]["correct"] == 2
    runners = json.loads((run.directory / "runners.json").read_text())["runners"]
    assert runners[0]["job"] == "c" * 32
    # Walkaway has not confirmed the exit yet, so nobody should hand off again.
    assert run.status()["state"] == "running"
    run.jobs[0].update(state="unresolved")
    status = run.status()
    assert status["state"] == "interrupted"
    assert status["runner_jobs"] == run.jobs
    run.jobs = None  # `walkaway status` cannot answer.
    assert "walkaway status" in run.status()["next_action"]


def test_run_finds_its_own_jobs_in_walkaway(tmp_path, monkeypatch):
    directory = tmp_path / "run"
    directory.mkdir()
    link = tmp_path / "link"
    link.symlink_to(directory)

    def job(name, *arguments):
        words = ["python", "-m", "benchmarks.waiting.astra_schedule", *arguments]
        return {"id": name, "state": "failed", "exit_code": 1, "argv": words}

    listed = [
        job("mine", "run", str(directory)),
        job("linked", "run", str(link), "--seed", "3"),
        job("other", "run", str(tmp_path / "other")),
        job("status", "status", str(directory)),
        {"id": "watch", "state": "watching"},
    ]
    binaries = tmp_path / "bin"
    binaries.mkdir()
    walkaway = binaries / "walkaway"
    (tmp_path / "jobs.json").write_text(json.dumps(listed))
    walkaway.write_text(f"#!/bin/sh\ncat {tmp_path}/jobs.json\n")
    walkaway.chmod(stat.S_IRWXU)
    monkeypatch.setenv("PATH", f"{binaries}:/usr/bin:/bin")
    found = astra_schedule.runner_jobs(directory)
    assert [entry["id"] for entry in found] == ["mine", "linked"]
    assert found[0]["exit_code"] == 1
    assert "argv" not in found[0]
    walkaway.write_text("#!/bin/sh\nexit 1\n")
    assert astra_schedule.runner_jobs(directory) is None


def test_fresh_coordinator_reads_the_status_from_the_command_line(run):
    before = subprocess.run(
        [
            astra_schedule.sys.executable,
            "-m",
            "benchmarks.waiting.astra_schedule",
            "status",
            str(run.directory),
            "--model",
            "gpt-6.2-sol",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    status = json.loads(before.stdout)
    assert status["state"] == "not started"
    assert "walkaway run" in status["runner_command"]
    assert str(run.directory.resolve()) in status["runner_command"]
    assert "--model gpt-6.2-sol" in status["runner_command"]
    assert not list(run.directory.iterdir())  # Looking changes nothing.


def test_prompts_never_reveal_the_duration(run):
    run.outcomes = {1: interrupt}
    with pytest.raises(KeyboardInterrupt):
        run.start(seed=7)
    for row in run.plan:
        prompt = astra.comparison_prompt(row["strategy"])
        assert str(row["seconds"]) not in prompt
        assert "minute" not in prompt


@pytest.mark.parametrize("model", ["gpt-6.2-sol", "gpt-6-luna"])
def test_replication_checks_both_turns_against_the_frozen_model(tmp_path, model):
    trial = tmp_path / "01-walkaway"
    write_astra_trial(trial, 1, {"seconds": 120, "strategy": "walkaway"})
    config = {"model": model, "effort": "low"}
    write(tmp_path / "plan.json", {"configuration": config})
    assert not astra.turn_evidence(trial)[0]
    rewrite(
        trial / "trial.json",
        lambda saved: saved.update(model=model, reasoning_effort="low"),
    )
    path = trial / "codex/sessions/rollout-simulated.jsonl"
    write_contexts(trial, ["first", "woken"], effort="low")
    path.write_text(path.read_text().replace(ASTRA["model"], model, 1))
    assert not astra.turn_evidence(trial)[0]
    path.write_text(path.read_text().replace(ASTRA["model"], model))
    assert astra.turn_evidence(trial)[0]


LOW_EFFORT = ["gpt-6.2-sol", "gpt-6-luna"]


@pytest.fixture
def real_settings(monkeypatch):
    """Let the schedule observe its own settings, on a pretend installation."""
    monkeypatch.setattr(astra, "configuration", lambda frozen=None: dict(FROZEN))
    return {"observe": None}


@pytest.mark.parametrize("model", LOW_EFFORT)
def test_low_effort_schedule_pins_its_model_and_resumes_without_a_repeat(
    run, real_settings, model
):
    def during_wait(trial):
        kill_observer(trial)
        interrupt(trial)

    run.outcomes = {2: during_wait}
    with pytest.raises(KeyboardInterrupt):
        run.start(seed=11, model=model, **real_settings)
    assert f"--model {model}" in run.status()["runner_command"]
    run.start(model=None, **real_settings)  # The saved plan names the model.
    assert run.launched == run.slots()
    saved = json.loads((run.directory / "plan.json").read_text())["configuration"]
    assert (saved["model"], saved["effort"]) == (model, "low")
    report = astra_schedule.export(run.directory, run.directory / "public.json")
    assert {
        (turn["model"], turn["effort"])
        for row in report["trials"]
        for turn in row["turns"]
    } == {(model, "low")}
    assert report["reconciliation"]["correct"] == 29


def test_a_resumed_schedule_refuses_another_model(run, real_settings):
    run.start(seed=7, through=120, model="gpt-6.2-sol", **real_settings)
    with pytest.raises(ValueError, match="another model"):
        run.start(model="gpt-6-luna", **real_settings)
    assert len(run.launched) == 6


def test_a_new_schedule_has_to_name_its_model(run):
    """Without one, a forgotten option would repeat the finished Astra run."""
    with pytest.raises(ValueError, match="--model"):
        run.start(seed=7, model=None)
    assert not run.launched
    assert not (run.directory / "plan.json").exists()
    status = astra_schedule.summary(run.directory, lambda directory: [])
    assert status["runner_command"] is None
    assert "--model" in status["next_action"]


@pytest.mark.parametrize("model", LOW_EFFORT)
@pytest.mark.parametrize("change", ["effort", "reroute"])
def test_changed_low_effort_settings_hold_the_run(run, real_settings, model, change):
    def stop(trial):
        kill_observer(trial)
        if change == "effort":
            write_contexts(trial, ["first"], "medium", model)
        else:
            events = read_events(trial)
            rerouted = {"method": "model/rerouted", "params": {"threadId": THREAD}}
            write_events(trial, [*events, {"at_ns": 0, "message": rerouted}])
        raise ValueError("The attempt could not be verified")

    run.outcomes = {1: stop}
    with pytest.raises(ValueError, match="verified"):
        run.start(seed=7, model=model, **real_settings)
    with pytest.raises(astra_schedule.Held, match="settings"):
        run.start(model=None, **real_settings)
    assert len(run.launched) == 1
