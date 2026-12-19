"""Read-only dashboard for Delegated jobs."""

import os
import select
import shlex
import sys
import termios
import time
import tty
from pathlib import Path

from rich import box
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import delivery, hosts, lifecycle

DAY_NS = 24 * 60 * 60 * 10**9
POLICY_NAMES = {
    frozenset(outcomes): name for name, outcomes in lifecycle.WAKE_POLICIES.items()
}


def read_jobs(home: Path, now_ns: int, *, show_all: bool = False) -> list[dict]:
    jobs = [lifecycle.with_cancellation(home, job) for job in lifecycle.jobs(home)]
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


def policy_name(job: dict) -> str:
    if executable := job.get("policy_executable"):
        return executable
    return POLICY_NAMES.get(frozenset(job["policy"]), ", ".join(job["policy"]))


def command(job: dict) -> str:
    argv = job.get("argv", [])
    if argv[:2] == ["/bin/sh", "-c"] and len(argv) >= 3:
        return argv[2] + (" " + shlex.join(argv[3:]) if len(argv) > 3 else "")
    return shlex.join(argv)


def job_title(job: dict) -> Text:
    label = job.get("label")
    if label:
        title = Text(label)
    elif job.get("kind") == "watch":
        title = Text(f"⌁ {Path(job['policy_executable']).name}", style="dim")
    elif lifecycle.is_sge_job(job):
        title = Text(f"CRC {job.get('scheduler_id') or '—'}", style="dim")
    else:
        title = Text(command(job), style="dim")
    if policy_name(job) != "success-or-failure" and (
        label or job.get("kind") != "watch"
    ):
        marked = Text()
        marked.append("⌁ ", style="dim")
        marked.append_text(title)
        return marked
    return title


def duration(ns: int) -> str:
    seconds = max(0, ns // 10**9)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {seconds}s"
    return f"{seconds}s"


def state_text(
    job: dict, now_ns: int, show_time: bool, accent: str, spinner: str
) -> Text:
    state = job["state"]
    glyph, style = {
        "running": (spinner, accent),
        "queued": ("·", "dim"),
        "accepted": ("·", "dim"),
        "submitting": ("·", "dim"),
        "watching": ("·", "dim"),
        "succeeded": ("✓", ""),
        "condition-met": ("✓", ""),
        "failed": ("✗", "red"),
        "cancelled": ("–", ""),
        "active": (spinner, accent),
    }.get(state, ("?", "dim"))
    text = Text()
    text.append(glyph, style=style)
    text.append(f" {state.replace('-', ' ')}", style="" if style == accent else style)
    if show_time:
        if state in lifecycle.TERMINAL_OUTCOMES | {"condition-met"}:
            end = job.get("finished_at_ns")
        elif state in {
            "running",
            "queued",
            "accepted",
            "active",
            "watching",
            "submitting",
        }:
            end = now_ns
        else:
            end = None
        text.append(
            " " + (duration(end - job["submitted_at_ns"]) if end is not None else "—"),
            style="dim",
        )
    return text


def wake_text(job: dict, accent: str) -> Text:
    wake = job.get("wake_up")
    if wake:
        if wake["state"] == "delivered":
            return Text("✓ delivered", style=accent)
        if error := wake.get("error"):
            return Text(
                "! held" if "held" in error.lower() else "! unreachable", style="red"
            )
        if wake["state"] == "uncertain":
            if delivery.awaits_approval(wake):
                return Text("! held", style="red")
            return Text("↻ sending")
    elif (
        job["state"] in lifecycle.TERMINAL_OUTCOMES
        and not job.get("policy_executable")
        and job["state"] not in job["policy"]
    ):
        return Text()
    return Text("· waiting", style="dim")


def conversation(job: dict) -> tuple[str, str]:
    host = job.get("host", hosts.DEFAULT)
    return host, job.get("session", job.get("thread", "—"))


def script_summary(job: dict) -> str:
    script = " ".join(job.get("script", "").split())
    return script if len(script) <= 160 else script[:159] + "…"


def details(job: dict) -> Panel:
    host, conversation_id = conversation(job)
    text = Text()
    fields = [
        ("ID", job["id"]),
        ("Conversation", f"{host} {conversation_id}"),
    ]
    if job.get("kind") == "local":
        fields.append(("Command", shlex.join(job.get("argv", []))))
    elif job.get("kind") == "watch":
        fields.append(("Watch", job["policy_executable"]))
    else:
        fields.extend(
            [
                ("CRC script", script_summary(job)),
                ("Scheduler ID", job.get("scheduler_id") or "—"),
            ]
        )
    fields.append(("Rendezvous policy", policy_name(job)))
    if stdout := job.get("stdout"):
        fields.append(("Stdout", stdout))
    if cancellation := job.get("cancellation"):
        fields.append(("Cancellation", cancellation.get("status", "pending")))
    for label, value in fields:
        text.append(f"{label}  ", style="dim")
        text.append(f"{value}\n")
    for label, error in [
        ("Wake-up error", (job.get("wake_up") or {}).get("error")),
        ("Policy error", job.get("policy_error")),
    ]:
        if error:
            text.append(f"{label}  {error}\n", style="red")
    text.rstrip()
    return Panel(text, box=box.ROUNDED, border_style="dim", padding=(0, 1))


def render(
    jobs: list[dict],
    width: int,
    now_ns: int,
    *,
    accent: str = "#B5D334",
    selected: int = 0,
    show_all: bool = False,
    spinner: str = "◠",
    row_limit: int | None = None,
) -> Group | Text:
    running = sum(job["state"] in {"running", "active"} for job in jobs)
    waiting = sum(
        lifecycle.is_outstanding(job) and job["state"] not in {"running", "active"}
        for job in jobs
    )
    failed = sum(job["state"] == "failed" for job in jobs)
    header = Text("walkaway", style=accent)
    header.append(f"  {running} running · {waiting} waiting · ")
    header.append(f"{failed} failed", style="red" if failed else "")
    header.append("  ·  " + ("all" if show_all else "last 24h"), style="dim")
    footer = Text("↑/↓ j/k select  ·  a all/recent  ·  q quit", style="dim")
    if not jobs:
        hint = Text("no jobs · walkaway run -- <command>", style="dim")
        return Group(header, hint, footer) if row_limit is not None else hint
    start = 0
    if row_limit is not None:
        start = max(0, min(selected - row_limit // 2, len(jobs) - row_limit))
        if len(jobs) > row_limit:
            header.append(
                f"  ·  {start + 1}–{min(start + row_limit, len(jobs))} of {len(jobs)}",
                style="dim",
            )
    table = Table(
        box=None,
        expand=True,
        padding=(0, 1) if width >= 50 else (0, 0),
        header_style="dim",
    )
    table.add_column("ID", width=8, min_width=8, style="dim", no_wrap=True)
    table.add_column("JOB", ratio=1, min_width=3, overflow="ellipsis", no_wrap=True)
    table.add_column(
        "STATE", no_wrap=True, min_width=5, max_width=13 if width < 50 else None
    )
    table.add_column(
        "WAKE-UP", no_wrap=True, min_width=7, max_width=13 if width < 50 else None
    )
    if width >= 80:
        table.add_column(
            "CONVERSATION", no_wrap=True, overflow="ellipsis", max_width=22
        )
    for index, job in enumerate(
        jobs[start : start + row_limit] if row_limit is not None else jobs, start
    ):
        marker = Text()
        marker.append("❯ " if index == selected else "  ", style=accent)
        marker.append_text(job_title(job))
        row = [
            Text(job["id"][:8]),
            marker,
            state_text(job, now_ns, width >= 72, accent, spinner),
            wake_text(job, accent),
        ]
        if width >= 80:
            host, conversation_id = conversation(job)
            row.append(Text(f"{host} {conversation_id[:8]}"))
        table.add_row(*row)
    return Group(header, table, details(jobs[selected]), footer)


def dashboard(home: Path):
    console = Console()
    now_ns = time.time_ns()
    accent = "color(149)" if console.color_system == "256" else "#B5D334"
    if sys.stdout.isatty():
        live_dashboard(home, console, accent)
    else:
        console.print(
            render(read_jobs(home, now_ns), console.width, now_ns, accent=accent)
        )


def live_dashboard(home: Path, console: Console, accent: str):
    input_fd = sys.stdin.fileno()
    owns_input = False
    if not os.isatty(input_fd):
        try:
            input_fd = os.open("/dev/tty", os.O_RDONLY)
            owns_input = True
        except OSError:
            input_fd = -1
    settings = None
    show_all = False
    selected = 0
    jobs: list[dict] = []
    next_read = 0.0
    next_frame = 0.0
    frame = 0
    keys = b""
    try:
        if input_fd >= 0:
            settings = termios.tcgetattr(input_fd)
            tty.setcbreak(input_fd)
        with Live(console=console, auto_refresh=False) as live:
            while True:
                now = time.monotonic()
                if now >= next_read:
                    selected_id = jobs[selected]["id"] if jobs else None
                    jobs = read_jobs(home, time.time_ns(), show_all=show_all)
                    selected = next(
                        (i for i, job in enumerate(jobs) if job["id"] == selected_id),
                        max(0, min(selected, len(jobs) - 1)),
                    )
                    next_read = now + 1
                if now >= next_frame:
                    detail_height = (
                        len(console.render_lines(details(jobs[selected])))
                        if jobs
                        else 0
                    )
                    row_limit = max(1, console.height - detail_height - 4)
                    live.update(
                        render(
                            jobs,
                            console.width,
                            time.time_ns(),
                            accent=accent,
                            selected=selected,
                            show_all=show_all,
                            spinner="◜◠◝◞◡◟"[frame % 6],
                            row_limit=row_limit,
                        ),
                        refresh=True,
                    )
                    frame += 1
                    next_frame = now + 0.125
                if not select.select(
                    [input_fd] if input_fd >= 0 else [],
                    [],
                    [],
                    max(0, next_frame - time.monotonic()),
                )[0]:
                    keys = b""
                    continue
                data = os.read(input_fd, 1024)
                if not data:
                    return
                keys += data
                while keys:
                    if keys.startswith(b"\x1b"):
                        if keys in (b"\x1b", b"\x1b[", b"\x1bO"):
                            break
                        if keys[:2] in (b"\x1b[", b"\x1bO"):
                            end = next(
                                (
                                    i
                                    for i in range(2, len(keys))
                                    if 0x40 <= keys[i] <= 0x7E
                                ),
                                None,
                            )
                            if end is None:
                                break
                            key = {b"A": b"k", b"B": b"j"}.get(keys[end : end + 1], b"")
                            keys = keys[end + 1 :]
                        else:
                            key, keys = b"", keys[2:]
                    else:
                        key, keys = keys[:1], keys[1:]
                    if key in (b"q", b"\x03"):
                        return
                    if key == b"j":
                        selected = min(selected + 1, max(0, len(jobs) - 1))
                    elif key == b"k":
                        selected = max(0, selected - 1)
                    elif key == b"a":
                        show_all = not show_all
                        next_read = 0
    except KeyboardInterrupt:
        pass
    finally:
        try:
            if settings is not None:
                termios.tcsetattr(input_fd, termios.TCSAFLUSH, settings)
        finally:
            if owns_input:
                os.close(input_fd)
