"""Save and read private run records that must survive an interruption."""

import fcntl
import json
import os
from contextlib import contextmanager


def read_json(path):
    """Return the saved object, or None if it is absent or unreadable."""
    try:
        value = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def write_json(path, value):
    """Replace a record at once, so a reader never sees part of it."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    os.replace(temporary, path)


@contextmanager
def exclusive(path, message):
    """Hold a lock that the operating system releases if this process dies."""
    with path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError(message) from error
        yield
