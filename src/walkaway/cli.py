import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
import unicodedata
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from xml.etree.ElementTree import ParseError

from . import (
    claude,
    codex,
    deployment,
    hosts,
    lifecycle,
    local,
    notification,
    service,
    sge,
    top,
)

CHECK_INTERVAL = 30
OBSERVATION_ERRORS = (OSError, ValueError, ParseError, subprocess.SubprocessError)

WAKE_POLICIES = {
    "success-or-failure": ("succeeded", "failed"),
    "success-only": ("succeeded",),
    "failure-only": ("failed",),
}


def verify_wake_up(home, conversation):
    try:
        service.require_monitor(home, conversation)
        conversation.preflight()
    except hosts.ERRORS as error:
        raise SystemExit(
            f"Walkaway preflight refused the handoff before launch: {error}\n"
            "Continue with ordinary execution and polling under your project's resource rules."
        ) from error


def run_local(home, args):
    conversation, origin = hosts.originating(home, args.host)
    verify_wake_up(home, conversation)
    if args.label is not None:
        origin["label"] = args.label
    if not args.argv:
        return local.watch(home, origin, args.policy)
    try:
        outcomes = [] if args.policy else list(WAKE_POLICIES[args.wake_on])
        return local.launch(home, origin, args.argv[1:], outcomes, args.policy)
    except OSError as error:
        raise SystemExit(f"Could not start local job: {error}") from error


def accept_submission(job, scheduler_id, *, recovered=False):
    lifecycle.accept(job, scheduler_id, recovered=recovered)
    if array_range := job.get("array_range"):
        job["tasks"] = {
            str(task): {"state": "accepted"} for task in sge.task_ids(array_range)
        }


def observe_submission(job, scheduler_id):
    clear_observation_error(job)
    if scheduler_id:
        accept_submission(job, scheduler_id, recovered=True)
    elif job["state"] == "submitting":
        lifecycle.uncertain(job, "No scheduler reply was saved")


def cancel(home, job_id):
    directory = lifecycle.cancellation_dir(home)
    directory.mkdir(mode=0o700, exist_ok=True)
    with (directory / "cancel.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        job = next((job for job in lifecycle.jobs(home) if job["id"] == job_id), None)
        if job is not None and not lifecycle.is_sge_job(job):
            raise SystemExit("Cancellation is only supported for SGE jobs")
        if job is None or not job["scheduler_id"]:
            raise SystemExit("Specify the Walkaway ID of an accepted job")
        existing = lifecycle.with_cancellation(home, job)
        if "cancellation" in existing or job["state"] in lifecycle.TERMINAL_OUTCOMES:
            return existing

        request = {
            "id": job_id,
            "scheduler_id": job["scheduler_id"],
            "requested_at": datetime.now(UTC).isoformat(),
            "status": "uncertain",
        }
        lifecycle.save(directory, request)
        request.update(sge.cancel(job))
        lifecycle.save(directory, request)
        return lifecycle.with_cancellation(home, job)


def check(home, *, force=False):
    with (home / "submit.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        tracked = [
            job
            for job in lifecycle.jobs(home)
            if lifecycle.is_sge_job(job)
            and job["state"] not in lifecycle.TERMINAL_OUTCOMES
            and (
                force
                or time.time()
                >= max(job.get("next_check_at", 0), job.get("next_evidence_at", 0))
            )
        ]
        if tracked:
            try:
                queue = sge.queue()
            except OBSERVATION_ERRORS as error:
                for job in tracked:
                    record_observation_error(job, error)
                    lifecycle.save(home, job)
            else:
                check_jobs(home, tracked, queue, force=force)

    jobs = lifecycle.jobs(home)
    for job in jobs:
        if job["wake_up"] and job["wake_up"]["state"] != "delivered":
            notify(home, job)

    for job in jobs:
        if not job.get("policy_executable") or job["wake_up"]:
            continue
        record = lifecycle.job_path(home, job["id"])
        # Launch holds this lock until the worker is started or startup fails.
        with local.policy_record_lock(home, job):
            job = lifecycle.read_job(record)
        if not local.check_policy(job):
            continue
        with local.policy_record_lock(home, job):
            latest = lifecycle.read_job(record)
            latest["wake_up"] = job["wake_up"]
            if "finished_at_ns" in job:
                latest.setdefault("finished_at_ns", job["finished_at_ns"])
            if latest.get("kind") == "watch" and latest["wake_up"]:
                latest["state"] = "condition-met"
            latest.pop("policy_error", None)
            if "policy_error" in job:
                latest["policy_error"] = job["policy_error"]
            lifecycle.save(home, latest)
        if latest["wake_up"]:
            notify(home, latest)


def record_observation_error(job, error):
    unreachable = isinstance(error, (OSError, subprocess.TimeoutExpired)) or (
        isinstance(error, subprocess.CalledProcessError) and error.returncode == 255
    )
    if unreachable:
        job["crc_reachable"] = False
    else:
        job.pop("crc_reachable", None)
    delay = min(300, 2 * job.get("retry_delay", CHECK_INTERVAL))
    job.update(
        observation_error=str(error),
        retry_delay=delay,
        next_check_at=time.time() + delay,
    )


def clear_observation_error(job):
    if "observation_error" in job:
        for key in (
            "observation_error",
            "crc_reachable",
            "retry_delay",
            "next_check_at",
        ):
            job.pop(key, None)


def check_jobs(home, tracked, queue, *, force):
    states = {
        (row.scheduler_id, row.name, task): row.state
        for row in queue
        for task in row.tasks
    }
    for job in tracked:
        tracked_job = lifecycle.with_cancellation(home, job)
        try:
            if not job["scheduler_id"]:
                scheduler_id = sge.submission_id(job, queue)
                observe_submission(job, scheduler_id)
            if "tasks" in job:
                check_array(job, states, tracked_job.get("cancellation"), force=force)
            elif job["scheduler_id"]:
                state = states.get(
                    (job["scheduler_id"], sge.job_name(job), None),
                    states.get((job["scheduler_id"], "", None)),
                )
                if state:
                    lifecycle.observe(job, state)
                else:
                    lifecycle.note_queue_disappearance(job)
                    result, reason = sge.read_marker(job)
                    if result:
                        job["scheduler_state"] = None
                        lifecycle.confirm(job, result.outcome, result.evidence)
                    elif reason is not sge.MarkerIssue.CONFLICTING and (
                        cancellation := sge.deletion_evidence(tracked_job)
                    ):
                        job["scheduler_state"] = None
                        lifecycle.confirm(job, "cancelled", cancellation)
                    else:
                        lifecycle.await_evidence(job, reason or sge.MarkerIssue.MISSING)
        except OBSERVATION_ERRORS as error:
            record_observation_error(job, error)
        else:
            clear_observation_error(job)
        lifecycle.save(home, job)


def check_array(job, states, cancellation, *, force):
    absent = []
    for task_id, task in job["tasks"].items():
        if task["state"] in lifecycle.TERMINAL_OUTCOMES:
            continue
        state = states.get((job["scheduler_id"], sge.job_name(job), task_id))
        if state:
            lifecycle.observe(task, state)
        elif force or time.time() >= task.get("next_evidence_at", 0):
            lifecycle.note_queue_disappearance(task)
            if task["state"] == "accepted":
                lifecycle.observe(task, None)
            absent.append(task_id)

    deletions = dict(sge.array_deletions(job, cancellation, absent))
    try:
        for task_id, (marker, reason) in sge.read_array_markers(job, absent):
            task = job["tasks"][task_id]
            if marker:
                lifecycle.clear_evidence_wait(task)
                task.update(
                    state=marker.outcome, evidence=marker.evidence, scheduler_state=None
                )
            elif task_id in deletions and reason is not sge.MarkerIssue.CONFLICTING:
                lifecycle.clear_evidence_wait(task)
                task.update(
                    state="cancelled", evidence=deletions[task_id], scheduler_state=None
                )
            else:
                lifecycle.await_evidence(task, reason or sge.MarkerIssue.MISSING)
    finally:
        lifecycle.reconcile_array(job)


@contextmanager
def delivery_lock(home, job):
    # The monitor and the SessionStart hook may deliver at the same time.
    with (home / f"{job['id']}.delivery.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def notify(home, job):
    custom = job.get("policy_executable")
    with (
        local.policy_record_lock(home, job) if custom else nullcontext(),
        delivery_lock(home, job),
    ):
        job = lifecycle.read_job(lifecycle.job_path(home, job["id"]))
        wake = job["wake_up"]
        if wake and wake["state"] != "delivered":
            deliver_wake_up(home, job)


def deliver_wake_up(home, job):
    wake: lifecycle.WakeUp = job["wake_up"]

    def before_send(process=None):
        lifecycle.begin_delivery(wake, process)
        lifecycle.save(home, job)

    match job.get("kind"):
        case "local":
            subject = f"Local job {job['id']}"
        case "watch":
            subject = f"Watch {job['id']}"
        case _:
            subject = f"CRC job {job['scheduler_id']}"
    if job.get("label"):
        subject += f' "{job["label"]}"'
    outcome = (
        "met its Rendezvous condition" if job.get("policy_executable") else job["state"]
    )

    try:
        conversation = hosts.conversation_of(home, job)
        receipt = None
        should_send = wake["state"] == "pending"
        if not should_send:
            receipt = conversation.reconcile(wake["id"])
            should_send = not receipt and lifecycle.may_resend(
                wake, conversation.process()
            )
            if not receipt and not should_send and lifecycle.awaits_approval(wake):
                post_notification(
                    wake,
                    "held",
                    f"{subject} {outcome}. Approve Walkaway's message in "
                    f"{conversation.describe()} to receive its Wake-up.",
                )
        if should_send:
            message = lifecycle.wake_up_message(wake["id"], subject, outcome)
            receipt = conversation.deliver(wake["id"], message, before_send)
        if receipt:
            lifecycle.acknowledge(wake, receipt)
            wake.pop("error", None)
        elif wake["state"] == "pending":
            wake.pop("error", None)
    except lifecycle.DeliveryRejected as error:
        lifecycle.reject_delivery(wake, str(error))
    except lifecycle.Unreachable as error:
        wake["error"] = str(error)
        post_notification(wake, "unreachable", f"{subject} {outcome}. {error}")
    except hosts.ERRORS as error:
        wake["error"] = str(error)
    lifecycle.save(home, job)


def post_notification(wake: lifecycle.WakeUp, reason: str, text: str):
    """Notify the user once per reason that a Wake-up waits on them."""
    notified = wake.setdefault("notified", [])
    if reason in notified:
        return
    try:
        notification.post(text)
    except (OSError, subprocess.SubprocessError) as error:
        # Retried on the next pass.
        print(f"Could not post a notification: {error}", file=sys.stderr)
    else:
        notified.append(reason)


def session_start(home):
    """Claude Code's SessionStart hook: record the session's process and
    deliver its pending Wake-ups. Prints nothing, so it adds nothing to the
    session's context."""
    try:
        hook_input = json.load(sys.stdin)
        if not isinstance(hook_input, dict):
            raise TypeError("The SessionStart hook input is not a JSON object")
        session_id = claude.record_session_start(home, hook_input)
    except (OSError, ValueError, TypeError) as error:
        raise SystemExit(f"Walkaway SessionStart hook: {error}") from error
    if session_id is None:
        return
    members = claude.conversation_endpoints(home, session_id)
    for job in lifecycle.jobs(home):
        wake = job.get("wake_up")
        if (
            job.get("host") == claude.NAME
            and job.get("session") in members
            and wake
            and wake["state"] != "delivered"
        ):
            notify(home, job)


def monitor(home, once):
    with (home / "monitor.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            try:
                check(home, force=once)
            except (OSError, ValueError) as error:
                if once:
                    raise
                print(error, file=sys.stderr, flush=True)
            if once:
                return
            time.sleep(CHECK_INTERVAL)


def add_wake_on(policy_options):
    policy_options.add_argument(
        "--wake-on",
        choices=WAKE_POLICIES,
        default="success-or-failure",
        help="Rendezvous policy (default: %(default)s). Place before --.",
    )


def job_label(text: str) -> str:
    if (
        not text.strip()
        or len(text) > 80
        or any(unicodedata.category(char) in {"Cc", "Zl", "Zp"} for char in text)
    ):
        raise argparse.ArgumentTypeError(
            "label must be 1–80 characters, non-blank, without newlines or control characters"
        )
    return text.strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--version", action="version", version=f"walkaway {version('walkaway')}"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    local_command = commands.add_parser(
        "run",
        help="Launch a command or watch existing work.",
        description="Launch a command after --, or watch existing work with --policy.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Examples:\n"
        "  walkaway run -- ./launch-work\n"
        "  walkaway run --policy ./check-report",
    )
    run_policy = local_command.add_mutually_exclusive_group()
    add_wake_on(run_policy)
    run_policy.add_argument(
        "--policy",
        type=Path,
        metavar="EXECUTABLE",
        help="Use an executable Rendezvous policy for new or existing work.",
    )
    local_command.add_argument(
        "--label",
        type=job_label,
        metavar="TEXT",
        help="Short description of the Delegated job (up to 80 characters). Place before --.",
    )
    local_command.add_argument(
        "--host",
        choices=hosts.HOSTS,
        help="Agent host to wake, needed only when both Codex and Claude Code "
        "session variables are present. Place before --.",
    )
    local_command.add_argument("argv", nargs=argparse.REMAINDER, metavar="COMMAND")
    setup = commands.add_parser("setup")
    setup.add_argument("--deployment", type=Path, help="Plugin release declaration")
    setup.add_argument("--bin-dir", type=Path, help="Public uv tool bin directory")
    setup.add_argument(
        "--repair",
        action="store_true",
        help="Align to the pinned release for compatibility repair",
    )
    commands.add_parser(
        "session-start",
        help="Claude Code SessionStart hook: record the session and deliver "
        "its pending Wake-ups. Reads the hook input on stdin.",
    )
    commands.add_parser("status")
    commands.add_parser("top", help="Show a read-only job dashboard.")
    commands.add_parser("cancel").add_argument("job_id", metavar="WALKAWAY_ID")
    commands.add_parser("monitor").add_argument("--once", action="store_true")
    args = parser.parse_args()
    home = Path(os.getenv("WALKAWAY_HOME", "~/.walkaway")).expanduser()
    if args.command == "top":
        return top.snapshot(home)
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.command == "setup":
        try:
            if args.deployment is not None:
                if args.bin_dir is None:
                    setup.error("--deployment requires --bin-dir")
                result = deployment.deploy(
                    home.resolve(), args.deployment, args.bin_dir, repair=args.repair
                )
            else:
                if args.bin_dir is not None or args.repair:
                    setup.error("--bin-dir and --repair require --deployment")
                result = service.install(home.resolve())
        except codex.ERRORS as error:
            raise SystemExit(
                f"Walkaway setup failed: {error}\n"
                "Check the plugin release, uv installation, and monitor.log before retrying."
            ) from error
    elif args.command == "run":
        if args.argv and (
            len(args.argv) < 2 or args.argv[0] != "--" or not args.argv[1]
        ):
            local_command.error(
                "specify a command as walkaway run -- COMMAND [ARG ...]"
            )
        if not args.argv:
            if args.policy is None:
                local_command.error(
                    "specify --policy EXECUTABLE or -- COMMAND [ARG ...]"
                )
            if not args.policy.is_file() or not os.access(args.policy, os.X_OK):
                local_command.error("--policy must point to an executable file")
        with service.setup_lock(home):
            result = run_local(home.resolve(), args)
    elif args.command == "session-start":
        return session_start(home.resolve())
    elif args.command == "cancel":
        result = cancel(home, args.job_id)
    else:
        if args.command == "monitor":
            monitor(home, args.once)
        result = [
            local.with_observation(home, lifecycle.with_cancellation(home, job))
            for job in lifecycle.jobs(home)
        ]
    print(json.dumps(result, indent=2, default=str))
