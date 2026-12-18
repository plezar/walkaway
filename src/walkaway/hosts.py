"""The Agent host boundary.

Each Agent host supplies a conversation type that can be built from the
launching environment or from a saved record, and that can preflight, deliver
and reconcile a Wake-up. Everything else about a Wake-up's lifecycle is
host-neutral and lives in `lifecycle`.
"""

from typing import Protocol, Self

from . import codex

# Records saved before Agent hosts existed belong to Codex.
DEFAULT = codex.NAME


class Conversation(Protocol):
    @classmethod
    def originating(cls, home) -> Self:
        """The conversation that launched this process, or SystemExit."""
        ...

    @classmethod
    def from_record(cls, home, job: dict) -> Self: ...

    def address(self) -> dict:
        """The record fields that address this conversation."""
        ...

    def preflight(self) -> None:
        """Raise unless this conversation can receive a Wake-up."""
        ...

    def deliver(self, wake_id: str, message: str, before_send) -> str | None:
        """Send the Wake-up and return its receipt, or None to retry later.

        `message` starts with `lifecycle.wake_up_marker(wake_id)`, which
        `reconcile` looks for. Calls `before_send` immediately before the message can reach the host.
        Raises `lifecycle.DeliveryRejected` when the host refuses it.
        """
        ...

    def reconcile(self, wake_id: str) -> str | None:
        """Return the receipt of an earlier delivery of this Wake-up, if any."""
        ...


HOSTS: dict[str, type[Conversation]] = {codex.NAME: codex.Thread}
# Failures that leave a Wake-up's delivery to be retried.
ERRORS = codex.ERRORS


def originating(home) -> tuple[Conversation, dict]:
    """The launching conversation and the origin fields a new job records."""
    conversation = HOSTS[DEFAULT].originating(home)
    return conversation, {"host": DEFAULT, **conversation.address()}


def conversation_of(home, job: dict) -> Conversation:
    return HOSTS[job.get("host", DEFAULT)].from_record(home, job)
