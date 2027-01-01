"""Keep half of the account's quota for other work, and wait out its resets.

The gate runs before every launch. It asks the host's Codex daemon for the
account's limits, which takes no model turn, and sleeps in the runner's own
process until they allow the next attempt. `quota.json` holds what a restarted
runner needs to know. The schedules of one account also share their ceilings, so
that a second one cannot spend the reserve of the first.
"""

import statistics
import time
from datetime import datetime

from walkaway import codex

from .comparison import reported_limits
from .storage import read_json, write_json

FIVE_HOUR = 300
WINDOWS = {FIVE_HOUR: "five-hour", 10080: "weekly"}  # By duration in minutes.
# Every number below that counts quota is in points of 100 per window.
RESERVE_SHARE = 0.5
# The estimate of a two-minute attempt before there is anything to go by.
FIRST_GUESS = 5
# A larger estimate would never fit beside the reserve, not even after a reset.
LARGEST_ESTIMATE = 45
OVERHEAD_SECONDS = 300
LONGEST_PAIR_SECONDS = 4 * 3600
RETRY_SECONDS = (30, 60, 120, 300, 600, 1800)
# Short naps, because a sleeping Mac stops the timer but not the clock.
NAP_SECONDS = 60


class Unusable(ValueError):
    """The account's reading is missing, incomplete or out of date."""


def read_account():
    with codex.connect(codex.daemon_socket(start=True)) as call:
        return call("account/rateLimits/read")


def windows(reading):
    """Return the used points and the reset of each window that was reported.

    An unused window may have no reset yet, which is then None.
    """
    found = {}
    for window in (reported_limits(reading) or {}).values():
        used, resets_at = window.get("usedPercent"), window.get("resetsAt")
        minutes = window.get("windowDurationMins")
        if used is None or minutes not in WINDOWS:
            continue
        if resets_at is not None or used == 0:
            found[minutes] = {"used": used, "resets_at": resets_at}
    return found


def _limit_reset(directory, name, attempt):
    """When the five-hour window in which an attempt hit the limit resets.

    The attempt may have crossed a reset, so its own last reading counts too.
    """
    last = windows(read_json(directory / name / "quota-after.json"))
    reported = last.get(FIVE_HOUR, {}).get("resets_at") or 0
    return max(attempt["resets_at"], reported)


def local_time(at):
    return datetime.fromtimestamp(at).astimezone().isoformat(timespec="minutes")


def saved(directory):
    empty = {"windows": {}, "attempts": {}, "pauses": []}
    return {**empty, **(read_json(directory / "quota.json") or {})}


def current_pause(directory):
    """The pause that no launch has followed yet, or None."""
    pauses = saved(directory)["pauses"]
    return pauses[-1] if pauses and pauses[-1]["resumed_at"] is None else None


def _samples(directory, attempts, seconds):
    """Return what each full attempt of up to this duration took."""
    found = []
    for name, attempt in attempts.items():
        elapsed = attempt["elapsed_seconds"]
        # An attempt that ended early says little about a full wait.
        if elapsed is None or not attempt["seconds"] <= elapsed:
            continue
        if attempt["seconds"] > seconds:
            continue
        before, after = (
            windows(read_json(directory / name / f"quota-{when}.json"))
            for when in ("before", "after")
        )
        ended_at = attempt["started_at"] + elapsed
        points = {
            minutes: max(0, after[minutes]["used"] - before[minutes]["used"])
            for minutes in before.keys() & after.keys()
            # The difference across a reset means nothing.
            if ended_at < (before[minutes]["resets_at"] or float("inf"))
        }
        found.append({**attempt, "points": points})
    return found


def _points(samples, minutes, row):
    """Estimate one attempt from the longest attempts so far.

    Attempts of the same strategy come first. Quota is assumed to grow with the
    duration. The extra point covers readings that are rounded to whole ones.
    """
    known = [sample for sample in samples if minutes in sample["points"]]
    alike = [s for s in known if s["strategy"] == row["strategy"]] or known
    if not alike:
        return FIRST_GUESS * row["seconds"] / 120
    longest = max(sample["seconds"] for sample in alike)
    return max(
        (sample["points"][minutes] + 1) * row["seconds"] / longest
        for sample in alike
        if sample["seconds"] == longest
    )


class Quota:
    """Admit attempts one at a time, as the account's limits allow."""

    def __init__(
        self, read=read_account, clock=time.time, sleep=time.sleep, shared=None
    ):
        self.read = read
        self.clock = clock
        self.sleep = sleep
        # The directory that the schedules of one account have in common.
        self.shared = shared

    def admit(self, directory, name, rows, limited, checkpoint):
        """Return once the next attempt may start, however long that takes.

        `rows` holds what should fit: both attempts of a new pair, or the one
        that is left. `limited` names the previous attempt if it ended at the
        usage limit. `checkpoint` saves the progress before each wait.
        """
        misses = 0
        while True:
            reason, until = self._obstacle(directory, rows, limited)
            if reason is None:
                break
            if until is None:
                delay = RETRY_SECONDS[min(misses, len(RETRY_SECONDS) - 1)]
                until = self.clock() + delay
                misses += 1
            else:
                misses = 0
            self._save_pause(directory, name, reason, until)
            checkpoint()
            while (left := until - self.clock()) > 0:
                self.sleep(min(left, NAP_SECONDS))
        self._start(directory, name, rows[0])

    def finish(self, directory, name):
        """Note how long an attempt took, including its setup."""
        state = saved(directory)
        attempt = state["attempts"][name]
        attempt["elapsed_seconds"] = self.clock() - attempt["started_at"]
        write_json(directory / "quota.json", state)

    def _obstacle(self, directory, rows, limited):
        """Say why the next attempt cannot start, and until when if known."""
        now = self.clock()
        state = saved(directory)
        if limited in state["attempts"]:
            reset = _limit_reset(directory, limited, state["attempts"][limited])
            if now < reset:
                # A delayed reading may not show yet that the limit was reached.
                return "The last attempt reached the usage limit", reset
        try:
            reading = self.read()
            found = windows(reading)
            if missing := WINDOWS.keys() - found.keys():
                names = " and ".join(WINDOWS[minutes] for minutes in sorted(missing))
                raise Unusable(f"no {names} limit was reported")
            now = self.clock()
            for minutes, window in found.items():
                if window["resets_at"] is None:
                    window["resets_at"] = now + minutes * 60
                if window["resets_at"] <= now:
                    raise Unusable(f"the {WINDOWS[minutes]} limit is out of date")
        except codex.ERRORS as error:
            return f"The account's limits are unknown: {error}", None

        if self.shared:
            self._take_over(state, self.shared / "ceilings.json", now)
        for minutes, window in found.items():
            self._set_ceiling(state, minutes, window, now)
        write_json(directory / "quota.json", state)
        if self.shared:
            write_json(self.shared / "ceilings.json", state["windows"])
        samples = _samples(directory, state["attempts"], rows[0]["seconds"])
        obstacles = [
            (reason, window["resets_at"])
            for minutes, window in sorted(found.items())
            if (
                reason := self._shortage(
                    minutes, state["windows"][str(minutes)], samples, rows, now
                )
            )
        ]
        if obstacles:
            reasons, resets = zip(*obstacles)
            return ". ".join(reasons), max(resets)
        if reading.get("ordinaryUsageAllowed") is not True:
            return "The account does not confirm that it may be used", None
        return None, None

    @staticmethod
    def _take_over(state, path, now):
        """Adopt a lower ceiling that another schedule set for an open window."""
        for key, other in (read_json(path) or {}).items():
            own = state["windows"].get(key)
            if other["resets_at"] > now and (
                own is None
                or own["resets_at"] <= now
                or other["ceiling"] < own["ceiling"]
            ):
                state["windows"][key] = other

    @staticmethod
    def _set_ceiling(state, minutes, window, now):
        """Fix how far the benchmark may go in this window.

        Later use cannot raise the ceiling before the window's reset, so the
        reserve does not shrink with every reading or restart.
        """
        known, key = state["windows"], str(minutes)
        previous = known.get(key)
        opened_at = window["resets_at"] - minutes * 60
        others = window["used"]
        lowest = 100
        if previous and now < previous["resets_at"]:
            lowest = previous["ceiling"]
        elif any(
            attempt["elapsed_seconds"] is None
            or attempt["started_at"] + attempt["elapsed_seconds"] > opened_at
            for attempt in state["attempts"].values()
        ):
            # An attempt crossed the reset. Its own use is not other work.
            others = 0
        ceiling = min(lowest, others + (100 - others) * (1 - RESERVE_SHARE))
        known[key] = {**window, "ceiling": ceiling}

    @staticmethod
    def _shortage(minutes, window, samples, rows, now):
        points = min(
            LARGEST_ESTIMATE, sum(_points(samples, minutes, row) for row in rows)
        )
        is_pair = len(rows) == 2
        what = "pair" if is_pair else "attempt"
        if window["used"] + points > window["ceiling"]:
            return (
                f"The {WINDOWS[minutes]} limit is at {window['used']:g}%. The next "
                f"{what} may take {points:.0f} points and has to stay within "
                f"{window['ceiling']:g}%"
            )
        overheads = [s["elapsed_seconds"] - s["seconds"] for s in samples]
        # The median, because the Mac may have slept during one attempt.
        overhead = statistics.median_low(overheads or [OVERHEAD_SECONDS])
        seconds = min(
            LONGEST_PAIR_SECONDS, sum(row["seconds"] + overhead for row in rows)
        )
        # A pair that is already split gains nothing from waiting.
        if is_pair and now + seconds > window["resets_at"]:
            return f"The {WINDOWS[minutes]} limit resets before the next pair can end"
        return None

    def _save_pause(self, directory, name, reason, until):
        state = saved(directory)
        if current_pause(directory) is None:
            state["pauses"].append({"started_at": self.clock(), "resumed_at": None})
        state["pauses"][-1].update(next=name, reason=reason, until=until)
        write_json(directory / "quota.json", state)

    def _start(self, directory, name, row):
        state = saved(directory)
        now = self.clock()
        if current_pause(directory):
            state["pauses"][-1]["resumed_at"] = now
        state["attempts"][name] = {
            "strategy": row["strategy"],
            "seconds": row["seconds"],
            "started_at": now,
            "elapsed_seconds": None,
            "resets_at": state["windows"][str(FIVE_HOUR)]["resets_at"],
        }
        write_json(directory / "quota.json", state)
