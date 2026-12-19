"""Interaction rules for the read-only dashboard, independent of terminal I/O."""

from collections.abc import Callable
from dataclasses import dataclass

from . import lifecycle

DAY_NS = 24 * 60 * 60 * 10**9


def visible_jobs(
    jobs: list[dict], now_ns: int, *, show_all: bool = False
) -> list[dict]:
    return sorted(
        (
            job
            for job in jobs
            if show_all
            or lifecycle.is_outstanding(job)
            or job.get("finished_at_ns", job["submitted_at_ns"]) >= now_ns - DAY_NS
        ),
        key=lambda job: (not lifecycle.is_outstanding(job), -job["submitted_at_ns"]),
    )


@dataclass(frozen=True)
class DashboardFrame:
    jobs: list[dict]
    selected: int
    show_all: bool
    spinner: str

    @property
    def selected_job(self) -> dict | None:
        return self.jobs[self.selected] if self.jobs else None

    def viewport(self, terminal_height: int, detail_height: int) -> range:
        row_limit = max(1, terminal_height - detail_height - 4)
        start = max(0, min(self.selected - row_limit // 2, len(self.jobs) - row_limit))
        return range(start, min(start + row_limit, len(self.jobs)))


class DashboardInteraction:
    def __init__(self):
        self._jobs: list[dict] = []
        self._selected = 0
        self._show_all = False
        self._next_read = 0.0
        self._next_frame = 0.0
        self._frame = 0
        self._keys = b""

    def refresh(self, now: float, snapshot: Callable[[], tuple[int, list[dict]]]):
        if now < self._next_read:
            return
        selected_id = self._jobs[self._selected]["id"] if self._jobs else None
        now_ns, jobs = snapshot()
        self._jobs = visible_jobs(jobs, now_ns, show_all=self._show_all)
        self._selected = next(
            (i for i, job in enumerate(self._jobs) if job["id"] == selected_id),
            max(0, min(self._selected, len(self._jobs) - 1)),
        )
        self._next_read = now + 1

    def frame(self, now: float) -> DashboardFrame | None:
        if now < self._next_frame:
            return None
        frame = DashboardFrame(
            self._jobs, self._selected, self._show_all, "◜◠◝◞◡◟"[self._frame % 6]
        )
        self._frame += 1
        self._next_frame = now + 0.125
        return frame

    def timeout(self, now: float) -> float:
        return max(0, self._next_frame - now)

    def input_timeout(self):
        self._keys = b""

    def input(self, data: bytes) -> bool:
        """Consume a terminal input read; return True when the user quits."""
        if not data:
            return True
        self._keys += data
        while self._keys:
            if self._keys.startswith(b"\x1b"):
                if self._keys in (b"\x1b", b"\x1b[", b"\x1bO"):
                    break
                if self._keys[:2] in (b"\x1b[", b"\x1bO"):
                    end = next(
                        (
                            i
                            for i in range(2, len(self._keys))
                            if 0x40 <= self._keys[i] <= 0x7E
                        ),
                        None,
                    )
                    if end is None:
                        break
                    key = {b"A": b"k", b"B": b"j"}.get(self._keys[end : end + 1], b"")
                    self._keys = self._keys[end + 1 :]
                else:
                    key, self._keys = b"", self._keys[2:]
            else:
                key, self._keys = self._keys[:1], self._keys[1:]
            if key in (b"q", b"\x03"):
                return True
            if key == b"j":
                self._selected = min(self._selected + 1, max(0, len(self._jobs) - 1))
            elif key == b"k":
                self._selected = max(0, self._selected - 1)
            elif key == b"a":
                self._show_all = not self._show_all
                self._next_read = 0
        return False
