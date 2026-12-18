"""macOS notifications for Wake-ups that wait on the user."""

import subprocess

# The text is passed as an argument, so it needs no AppleScript quoting.
SCRIPT = (
    "on run argv",
    'display notification (item 1 of argv) with title "Walkaway"',
    "end run",
)


def post(text: str):
    """Post a notification; raises OSError or SubprocessError on failure."""
    command = ["osascript"]
    for line in SCRIPT:
        command += ["-e", line]
    subprocess.run([*command, text], check=True, capture_output=True, timeout=10)
