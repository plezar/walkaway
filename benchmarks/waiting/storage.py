"""Save and read private run records that must survive an interruption."""

import fcntl
import json
import os
import tempfile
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


def create_json(path, value):
    """Save a record at once, or raise FileExistsError and change nothing."""
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w") as staged:
        staged.write(json.dumps(value, indent=2) + "\n")
        staged.flush()
        os.link(staged.name, path)


def require_private(directory):
    if directory.stat().st_mode & 0o077:
        raise ValueError("Use a private directory")


@contextmanager
def exclusive(path, message):
    """Hold a lock that the operating system releases if this process dies."""
    with path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError(message) from error
        yield


@contextmanager
def waiting(path):
    """Hold a lock as soon as every other process has released it."""
    with path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield lock


def is_held(path):
    """Look whether some process holds a lock, without creating its file."""
    try:
        with path.open() as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True
    return False
