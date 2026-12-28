"""The Agent host boundary.

Each Agent host supplies a conversation type that can be built from the
launching environment or from a saved record, and that can preflight, deliver
and reconcile a Wake-up. Everything else about a Wake-up's lifecycle is
host-neutral and lives in `delivery` and `lifecycle`.
"""

from typing import Protocol, Self

from . import claude, codex, lifecycle

# Records saved before Agent hosts existed belong to Codex.
DEFAULT = codex.NAME


class Conversation(Protocol):
    @staticmethod
    def detected() -> bool:
        """Whether this process inherited the host's session variables."""
        ...

    @classmethod
    def originating(cls, home) -> Self:
        """The conversation that launched this process, or SystemExit."""
        ...

    @classmethod
    def from_record(cls, home, job: dict) -> Self: ...

    def address(self) -> dict:
        """The record fields that address this conversation."""
        ...

    def describe(self) -> str:
        """The conversation, named for the user."""
        ...

    def process(self) -> str | None:
        """The identity of the host process now holding the conversation, if
        the host can tell. An unconfirmed Wake-up is sent again only to a
        different one. Raises `lifecycle.Unreachable` when none is running."""
        ...

    def preflight(self) -> None:
        """Raise unless this conversation can receive a Wake-up."""
        ...

    def deliver(
        self, wake_id: str, message: str, before_send
    ) -> str | lifecycle.Queued | None:
        """Send the Wake-up and return a receipt, queue acceptance, or None.

        `message` starts with `lifecycle.wake_up_marker(wake_id)`, which
        `reconcile` looks for. Calls `before_send` immediately before the
        message can reach the host, with the process it goes to if `process`
        names one. Raises `lifecycle.DeliveryRejected` when the host refuses
        it, and `lifecycle.Unreachable` when no process can receive it now.
        """
        ...

    def reconcile(
        self, wake_id: str, *, queued: bool = False
    ) -> str | lifecycle.Queued | None:
        """Recover delivery or queue acceptance for an earlier send."""
        ...


HOSTS: dict[str, type[Conversation]] = {
    codex.NAME: codex.Thread,
    claude.NAME: claude.Session,
}
# Failures that leave a Wake-up's delivery to be retried.
ERRORS = codex.ERRORS


def present() -> list[str]:
    """The Agent hosts whose session variables this process inherited."""
    return [name for name, host in HOSTS.items() if host.detected()]


def detect(requested: str | None = None) -> str:
    """The launching Agent host. `requested` only breaks a tie."""
    found = present()
    if not found:
        raise SystemExit(
            "Walkaway found no Agent host: run it from a Codex or Claude Code "
            "agent session (CODEX_THREAD_ID or CLAUDECODE unset)"
        )
    if requested is not None:
        if requested not in found:
            raise SystemExit(
                f"--host {requested} does not match this environment, "
                f"which belongs to {' and '.join(found)}"
            )
        return requested
    if len(found) > 1:
        raise SystemExit(
            "Both Codex and Claude Code session variables are present, so the "
            "originating Conversation is ambiguous. Pass --host codex or "
            "--host claude to name the Agent host you are running in"
        )
    return found[0]


def originating(home, requested: str | None = None) -> tuple[str, Conversation]:
    """Resolve the host before preflight selects the delivery address."""
    host = detect(requested)
    return host, HOSTS[host].originating(home)


def conversation_of(home, job: dict) -> Conversation:
    return HOSTS[job.get("host", DEFAULT)].from_record(home, job)
