"""Agent-visible commands for the synthetic waiting benchmark."""

import argparse
import json
import time
import uuid
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start", help="Start the computation and wait for its result")
    submit = commands.add_parser("submit", help="Write one answer attempt")
    submit.add_argument("answer", type=int)
    args = parser.parse_args()

    if args.command == "start":
        Path("started").touch(exist_ok=False)
        while not Path("result.json").exists():
            time.sleep(0.1)
        print("Result available in result.json", flush=True)
    else:
        directory = Path("answers")
        directory.mkdir(exist_ok=True)
        # Each attempt is retained, including identical repeated answers.
        with (directory / f"{uuid.uuid4().hex}.json").open("x") as file:
            json.dump(args.answer, file)


if __name__ == "__main__":
    main()
