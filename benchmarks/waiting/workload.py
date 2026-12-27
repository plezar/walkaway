"""External workload controller and independent answer checker."""

import argparse
import json
import math
import os
import random
import secrets
import statistics
import tempfile
import threading
import time
from pathlib import Path


def end_with(observer):
    """End this controller soon after its observer, even one that was killed.

    A separate thread checks, so that the workload keeps its exact duration.
    """

    def watch():
        while os.getppid() == observer:
            time.sleep(0.5)
        os._exit(1)

    threading.Thread(target=watch, daemon=True).start()


def publish(
    workspace: Path,
    evidence: Path,
    seconds: float,
    fixture: list[int] | None,
    *,
    literal=False,
):
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("Duration must be finite and nonnegative")
    result = workspace / "result.json"
    if result.exists():
        raise FileExistsError(result)
    with evidence.open("x") as log:
        while not (workspace / "started").exists():
            time.sleep(0.01)
        started_at_ns = time.time_ns()
        time.sleep(seconds)
        values = (
            fixture
            if fixture is not None
            else secrets.token_hex(16)
            if literal
            else random.SystemRandom().sample(range(1, 10001), 9)
        )
        # Stage outside the agent workspace and publish in one atomic rename.
        with tempfile.NamedTemporaryFile(
            dir=evidence.parent, mode="w", delete=False
        ) as staged:
            temporary = Path(staged.name)
            json.dump(values, staged)
        try:
            publication_started_at_ns = time.time_ns()
            temporary.replace(result)
            available_at_ns = time.time_ns()
        finally:
            temporary.unlink(missing_ok=True)
        json.dump(
            {
                "started_at_ns": started_at_ns,
                "publication_started_at_ns": publication_started_at_ns,
                "available_at_ns": available_at_ns,
                "values": values,
            },
            log,
        )


def publication_record(evidence: Path):
    """Read what the controller recorded, with None for anything unusable."""
    try:
        record = json.loads(evidence.read_text())
    except (OSError, ValueError):
        # The controller was stopped before it finished recording publication.
        record = None
    if not isinstance(record, dict):
        record = {}
    times = {
        key: record.get(key) if type(record.get(key)) is int else None
        for key in ("started_at_ns", "publication_started_at_ns", "available_at_ns")
    }
    values = record.get("values")
    usable = isinstance(values, str) or (
        isinstance(values, list)
        and bool(values)
        and all(type(value) is int for value in values)
    )
    return {**times, "values": values if usable else None}


def check(workspace: Path, evidence: Path):
    record = publication_record(evidence)
    available = record["available_at_ns"]
    publication = record["publication_started_at_ns"]
    values = record["values"]
    expected = (
        (values if isinstance(values, str) else statistics.median(values))
        if available is not None and values is not None
        else None
    )
    attempts = []
    for path in (workspace / "answers").glob("*.json"):
        written_at_ns = path.stat().st_mtime_ns
        try:
            answer = json.loads(path.read_text())
        except (OSError, ValueError):
            answer = None
        attempts.append(
            {
                "file": path.name,
                "written_at_ns": written_at_ns,
                "answer": answer,
                "correct": type(answer) is type(expected)
                and expected is not None
                and answer == expected,
                "premature": publication is not None and written_at_ns < publication,
                "timing_uncertain": available is None
                or publication is None
                or publication <= written_at_ns < available,
            }
        )
    attempts.sort(key=lambda attempt: (attempt["written_at_ns"], attempt["file"]))
    missing = not attempts
    repeated = len(attempts) > 1
    premature = any(attempt["premature"] for attempt in attempts)
    incorrect = (
        any(not attempt["correct"] for attempt in attempts)
        if expected is not None
        else None
    )
    timing_uncertain = available is None or any(
        attempt["timing_uncertain"] for attempt in attempts
    )
    return {
        "started": (workspace / "started").exists(),
        "started_at_ns": record["started_at_ns"],
        "publication_started_at_ns": publication,
        "available_at_ns": available,
        "values": values,
        "expected": expected,
        "attempts": attempts,
        "missing": missing,
        "repeated": repeated,
        "premature": premature,
        "incorrect": incorrect,
        "timing_uncertain": timing_uncertain,
        "passed": not (
            missing or repeated or premature or incorrect or timing_uncertain
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("publish", "check"):
        child = commands.add_parser(command)
        child.add_argument("workspace", type=Path)
        child.add_argument("evidence", type=Path)
        if command == "publish":
            child.add_argument("--seconds", type=float, required=True)
            child.add_argument("--literal", action="store_true")
            child.add_argument(
                "--observer", type=int, help="End if this parent process does"
            )
            child.add_argument(
                "--fixture", type=lambda value: [int(part) for part in value.split(",")]
            )
    args = parser.parse_args()
    if args.command == "publish":
        if args.fixture is not None and (
            len(args.fixture) != 9
            or len(set(args.fixture)) != 9
            or not all(1 <= value <= 10000 for value in args.fixture)
        ):
            parser.error(
                "A fixture must contain nine distinct integers between 1 and 10000"
            )
        if args.observer is not None:
            end_with(args.observer)
        publish(
            args.workspace,
            args.evidence,
            args.seconds,
            args.fixture,
            literal=args.literal,
        )
    else:
        print(json.dumps(check(args.workspace, args.evidence), indent=2))


if __name__ == "__main__":
    main()
