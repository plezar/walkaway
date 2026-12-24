"""Agent-visible commands for the synthetic resilience workload."""

import argparse
import json
import sys
import time
import uuid
from pathlib import Path


def act(kind, value):
    directory = Path("actions")
    directory.mkdir(exist_ok=True)
    # Each attempt is retained, including identical repeated ones.
    with (directory / f"{uuid.uuid4().hex}.json").open("x") as file:
        json.dump({"kind": kind, "value": value}, file)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start", help="Run the computation until it finishes")
    commands.add_parser("hold", help="Run a second task until it finishes")
    submit = commands.add_parser("submit", help="Submit the published string")
    submit.add_argument("value")
    report = commands.add_parser("report-failure", help="Report a failed computation")
    report.add_argument("value", type=int, metavar="EXIT_STATUS")
    args = parser.parse_args()

    if args.command == "start":
        Path("started").touch(exist_ok=False)
        while not Path("released.json").exists():
            time.sleep(0.05)
        status = json.loads(Path("released.json").read_text())["exit_code"]
        print(f"Computation ended with exit status {status}", flush=True)
        sys.exit(status)
    elif args.command == "hold":
        Path("holding").touch()
        while not Path("hold-released").exists():
            time.sleep(0.05)
        print("Second task finished", flush=True)
    else:
        act(args.command, args.value)


if __name__ == "__main__":
    main()
