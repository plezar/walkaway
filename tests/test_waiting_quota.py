"""Pause and resume the Astra schedule across simulated quota resets."""

import json
import shlex
import tempfile
from itertools import pairwise
from pathlib import Path

import pytest
from test_waiting_schedule import Run, kill_observer, reach_usage_limit
from waiting_cohort import write

from benchmarks.waiting import astra_schedule
from benchmarks.waiting.quota import Quota
from walkaway import lifecycle, rendezvous

HOUR = 3600
FIVE_HOURS = 300
WEEK = 10080
START = 1_800_000_000


class Account:
    """A subscription on a simulated clock. Only its reading reaches the runner."""

    def __init__(self):
        self.now = START
        self.used = {FIVE_HOURS: 0, WEEK: 0}
        self.resets = {FIVE_HOURS: START + 5 * HOUR, WEEK: START + 7 * 24 * HOUR}
        self.faults = []
        self.reads = []
        self.asleep = lambda: None

    def pass_time(self, seconds):
        self.now += seconds
        for minutes in self.resets:
            while self.now >= self.resets[minutes]:
                self.resets[minutes] += minutes * 60
                self.used[minutes] = 0

    def sleep(self, seconds):
        assert seconds > 0
        self.asleep()
        self.pass_time(seconds)

    def reading(self):
        def window(minutes):
            return {
                "usedPercent": self.used[minutes],
                "windowDurationMins": minutes,
                "resetsAt": self.resets[minutes],
            }

        return {
            "ordinaryUsageAllowed": max(self.used.values()) < 100,
            "rateLimits": {"primary": window(FIVE_HOURS), "secondary": window(WEEK)},
        }

    def read(self):
        self.reads.append(self.now)
        if self.faults:
            return self.faults.pop(0)(self)
        return self.reading()


class QuotaRun(Run):
    """The schedule on an account whose attempts take time and quota."""

    def __init__(self, directory):
        super().__init__(directory)
        self.account = Account()
        self.costs = {}
        self.usual = {FIVE_HOURS: 1, WEEK: 0}
        self.launch_times = []
        self.pauses = []
        self.shared = None

    @property
    def quota(self):
        # A restarted runner has nothing but the directory and the account.
        return Quota(
            read=self.account.read,
            clock=lambda: self.account.now,
            sleep=self.account.sleep,
            shared=self.shared,
        )

    def launch(self, trial, seconds, strategy, frozen):
        index = int(trial.name[:2])
        self.launch_times.append(self.account.now)
        before = self.account.reading()
        self.account.pass_time(seconds + 60)
        for minutes, points in self.costs.get(index, self.usual).items():
            self.account.used[minutes] = min(100, self.account.used[minutes] + points)
        try:
            super().launch(trial, seconds, strategy, frozen)
        finally:
            write(trial / "quota-before.json", before)
            write(trial / "quota-after.json", self.account.reading())

    def assert_each_slot_launched_once(self):
        assert self.launched == self.slots()
        assert self.status()["state"] == "complete"


@pytest.fixture
def run(tmp_path):
    return QuotaRun(tmp_path)


def test_low_reserve_between_attempts_waits_for_the_reset(run):
    """The first attempt of a pair used up what the benchmark may spend."""
    run.costs = {3: {FIVE_HOURS: 47}}
    seen = []

    def look():
        if not seen:
            seen.append(json.loads((run.directory / "progress.json").read_text()))
            seen.append(run.status())

    run.account.asleep = look
    run.start(seed=7)
    run.assert_each_slot_launched_once()
    assert run.launch_times[2] < START + 5 * HOUR <= run.launch_times[3]
    assert run.launch_times[3] < START + 5 * HOUR + 120
    # The next action was saved before the wait, for a coordinator to read.
    saved, asked = seen
    for status in (saved, asked):
        assert status["state"] == "paused"
        assert status["next_slot"] == run.slots(4, 4)[0][0]
        assert "five-hour" in status["pause"]["reason"]
        assert status["pause"]["until"] == START + 5 * HOUR
        assert "Launch nothing" in status["next_action"]
    assert run.status()["pause"] is None


def test_five_hour_and_weekly_limits_are_waited_out_in_turn(run):
    run.costs = {3: {FIVE_HOURS: 47}}
    weekly_reset = run.account.resets[WEEK]

    def other_work():
        run.account.used[WEEK] = 60 if run.account.now < weekly_reset else 0

    run.account.asleep = other_work
    run.start(seed=7)
    run.assert_each_slot_launched_once()
    assert weekly_reset <= run.launch_times[3] < weekly_reset + 120
    # Checked at the first reset, which was not enough, and at the second.
    assert START + 5 * HOUR in run.account.reads
    assert weekly_reset in run.account.reads


def test_concurrent_use_counts_and_a_restart_keeps_the_reserve(run):
    """Half of the window was free at first, so the ceiling stays at 60%."""
    run.account.used[FIVE_HOURS] = 20
    run.outcomes = {
        2: lambda trial: run.account.used.update({FIVE_HOURS: 59}),
    }

    def killed():
        raise KeyboardInterrupt

    run.account.asleep = killed
    for _ in range(2):
        with pytest.raises(KeyboardInterrupt):
            run.start(**({} if run.launched else {"seed": 7}))
        assert run.launched == run.slots(last=2)
        status = run.status()
        assert status["state"] == "ready"
        assert status["next_slot"] == run.slots(3, 3)[0][0]
        assert status["pause"]["until"] == START + 5 * HOUR
        assert "60%" in status["pause"]["reason"]
    run.account.asleep = lambda: None
    run.start()
    run.assert_each_slot_launched_once()
    assert run.launch_times[2] >= START + 5 * HOUR
    # One pause, however many runners it outlived.
    saved = json.loads((run.directory / "quota.json").read_text())["pauses"]
    assert [pause["next"] for pause in saved].count(run.slots(3, 3)[0][0]) == 1


def unavailable(account):
    raise OSError("The daemon is gone")


def without_weekly_limit(account):
    reading = account.reading()
    reading["rateLimits"]["secondary"] = None
    return reading


def from_the_previous_window(account):
    reading = account.reading()
    reading["rateLimits"]["primary"]["resetsAt"] = account.now - 1
    return reading


def not_allowed(account):
    return {**account.reading(), "ordinaryUsageAllowed": False}


def permission_unknown(account):
    return {**account.reading(), "ordinaryUsageAllowed": None}


def test_unusable_readings_are_retried_at_increasing_intervals(run):
    faults = [
        unavailable,
        lambda account: {},
        lambda account: None,
        without_weekly_limit,
        from_the_previous_window,
        not_allowed,
        permission_unknown,
    ]
    run.account.faults = list(faults)
    run.start(seed=7)
    run.assert_each_slot_launched_once()
    checks = run.account.reads[: len(faults) + 1]
    intervals = [b - a for a, b in pairwise(checks)]
    assert intervals == [30, 60, 120, 300, 600, 1800, 1800]
    # The first fresh reading was enough.
    assert run.launch_times[0] == checks[-1]


def test_stale_reading_after_a_reset_does_not_launch(run):
    run.costs = {3: {FIVE_HOURS: 47}}
    run.outcomes = {
        3: lambda trial: run.account.faults.extend(
            [Account.reading, *[from_the_previous_window] * 2]
        )
    }
    run.start(seed=7)
    run.assert_each_slot_launched_once()
    # Two stale readings after the reset cost a retry each, of 30 and 60 seconds.
    assert run.launch_times[3] == START + 5 * HOUR + 90


@pytest.mark.parametrize("submitted", [False, True])
def test_usage_limit_during_an_attempt_resumes_after_the_reset(run, submitted):
    """The coordinator shares the account, so it could not take a turn either."""

    def exhaust(trial):
        reach_usage_limit(trial, submitted=submitted)
        # The limit was reached although the reading lags behind.
        run.account.used[FIVE_HOURS] = 10

    run.outcomes = {5: exhaust}
    run.start(seed=7)
    run.assert_each_slot_launched_once()
    assert run.launch_times[4] < START + 5 * HOUR <= run.launch_times[5]
    status = run.status()
    assert status["finished"]["unresolved"] == (0 if submitted else 1)
    [deviation] = status["deviations"]
    assert deviation["trial"] == run.slots(5, 5)[0][0]
    assert deviation["cause"] == "usage limit"


def test_runner_killed_during_an_attempt_checks_the_quota_again(run):
    def killed(trial):
        kill_observer(trial)
        run.account.used[FIVE_HOURS] = 70
        raise KeyboardInterrupt

    run.outcomes = {4: killed}
    with pytest.raises(KeyboardInterrupt):
        run.start(seed=7)
    run.start()
    run.assert_each_slot_launched_once()
    assert run.launch_times[4] >= START + 5 * HOUR
    assert run.status()["finished"] == {"correct": 29, "failed": 0, "unresolved": 1}


def test_idle_window_without_a_reset_time_does_not_block(run):
    """A window can have no reset yet if nothing was used since the last one."""

    def idle(account):
        reading = account.reading()
        reading["rateLimits"]["primary"].update(usedPercent=0, resetsAt=None)
        return reading

    run.account.faults = [idle]
    run.start(seed=7)
    run.assert_each_slot_launched_once()
    assert run.launch_times[0] == START


def second_of_a_pair_crosses_a_reset(run, spent):
    """Slot 4 starts just before the five-hour reset and uses the next window."""

    def delay(trial):
        run.account.pass_time(5 * HOUR - 60 - (run.account.now - START))

    def spend(trial):
        run.account.used[FIVE_HOURS] = spent

    run.outcomes = {3: delay, 4: spend}


def test_usage_limit_after_a_reset_waits_for_the_next_one(run):
    second_of_a_pair_crosses_a_reset(run, 100)
    spend = run.outcomes[4]

    def exhaust(trial):
        spend(trial)
        reach_usage_limit(trial, submitted=False)
        # The reading that follows lags behind.
        run.account.faults.append(
            lambda account: account.used.update({FIVE_HOURS: 10}) or account.reading()
        )

    run.outcomes[4] = exhaust
    run.start(seed=7)
    run.assert_each_slot_launched_once()
    assert START + 5 * HOUR - 120 < run.launch_times[3] < START + 5 * HOUR
    assert run.launch_times[4] >= START + 10 * HOUR


def test_own_use_after_a_reset_does_not_shrink_the_reserve(run):
    second_of_a_pair_crosses_a_reset(run, 30)
    ceilings = []

    def look(trial):
        saved = json.loads((run.directory / "quota.json").read_text())
        ceilings.append(saved["windows"][str(FIVE_HOURS)]["ceiling"])

    run.outcomes[5] = look
    run.start(seed=7)
    run.assert_each_slot_launched_once()
    assert ceilings == [50]


def test_one_long_overhead_does_not_delay_later_pairs(run):
    """The Mac slept for three hours during an attempt."""
    run.outcomes = {1: lambda trial: run.account.pass_time(3 * HOUR)}
    run.start(seed=7)
    run.assert_each_slot_launched_once()
    assert run.launch_times[4] < START + 5 * HOUR


def test_pairs_stay_in_one_window_and_leave_half_of_it(run):
    """Attempts cost 1 point per 6 minutes, and an hour takes 10 points."""
    seconds = [row["seconds"] for row in astra_schedule.schedule(7)]
    run.costs = {
        i: {FIVE_HOURS: max(1, s // 360), WEEK: s // 1800}
        for i, s in enumerate(seconds, 1)
    }
    peaks = []
    run.outcomes = dict.fromkeys(
        range(1, 31), lambda trial: peaks.append(dict(run.account.used))
    )
    run.start(seed=7)
    run.assert_each_slot_launched_once()
    assert max(peak[FIVE_HOURS] for peak in peaks) <= 50
    assert max(peak[WEEK] for peak in peaks) <= 50

    def window(at):
        return (at - START) // (5 * HOUR)

    for first in range(0, 30, 2):
        end = run.launch_times[first + 1] + seconds[first + 1] + 60
        assert window(run.launch_times[first]) == window(end)


def test_expensive_attempts_still_make_progress(run):
    """An estimate above the reserve must not defer an attempt forever."""
    run.usual = {FIVE_HOURS: 60, WEEK: 0}
    run.start(seed=7)
    run.assert_each_slot_launched_once()


def test_policy_wakes_the_coordinator_when_the_runner_ends(run, tmp_path_factory):
    home = tmp_path_factory.mktemp("walkaway")
    words = shlex.split(run.status()["runner_command"])
    policy = words[words.index("--policy") + 1]
    job = {
        **lifecycle.new_job({"thread": "coordinator"}, []),
        "kind": "local",
        "state": "running",
        "policy_executable": policy,
        "policy_cwd": str(home),
    }
    lifecycle.save(home, job)
    record = lifecycle.job_path(home, job["id"])

    def check():
        rendezvous.evaluate(home, lifecycle.read_job(record))
        latest = lifecycle.read_job(record)
        assert "policy_error" not in latest
        return latest["wake_up"] is not None

    during = []

    def look():
        if len(during) < 2:
            during.append((run.status()["state"], check()))

    run.costs = {3: {FIVE_HOURS: 47}}
    run.account.asleep = look
    run.start(seed=7)
    run.assert_each_slot_launched_once()
    assert during == [("paused", False)] * 2
    assert not check()
    for exit_code in (0, 1, -9, None):  # Complete, stopped, killed, not started.
        lifecycle.save(home, {**job, "state": "failed", "exit_code": exit_code})
        assert check()


def two_schedules(tmp_path):
    """The schedules of two models, on one account of one host."""
    first, second = (QuotaRun(Path(tempfile.mkdtemp(dir=tmp_path))) for _ in range(2))
    first.shared = second.shared = tmp_path / "shared"
    second.account = first.account
    return first, second


def ceiling(run):
    saved = json.loads((run.directory / "quota.json").read_text())
    return saved["windows"][str(FIVE_HOURS)]["ceiling"]


def test_another_schedule_cannot_raise_the_ceiling_of_a_window(tmp_path):
    first, second = two_schedules(tmp_path)
    account = first.account
    account.used[FIVE_HOURS] = 20  # The ceiling of this window is 60%.
    first.start(seed=7, through=120)
    account.used[FIVE_HOURS] = 40
    second.start(seed=7, through=120)
    assert ceiling(second) == 60
    # The other way around, in a window that the second schedule saw first.
    account.pass_time(5 * HOUR)
    second.start(through=300)  # Unused so far, so the ceiling is 50%.
    account.used[FIVE_HOURS] = 30
    first.start(through=300)
    assert ceiling(first) == 50


def test_only_one_schedule_runs_at_a_time(tmp_path):
    first, second = two_schedules(tmp_path)

    def start_the_other(trial):
        with pytest.raises(RuntimeError, match="another schedule"):
            second.start(seed=7)

    first.outcomes = {1: start_the_other}
    first.start(seed=7, through=120)
    assert len(first.launched) == 6
    assert not second.launched
