# Queue Wake-ups for Codex Desktop Conversations

Codex Desktop can hold the writer lock on a Conversation that the shared daemon sees as `notLoaded`. For these Conversations, Walkaway will use Codex’s persistent queue so the owning server can process the Wake-up when idle. [ADR-0001](0001-use-codex-shared-daemon.md) still governs direct delivery to Conversations loaded on the shared daemon.

At handoff, Walkaway will identify Desktop automatically from the launching environment and verify queue and history access before launching work. The stored thread source alone cannot distinguish Desktop from VS Code. Ambiguous origins and unsupported capabilities retain the preflight refusal. This decision does not extend queue delivery to VS Code or `codex --no-daemon`.

Walkaway will enqueue the Wake-up once and attempt to resume the same Conversation through the daemon. If Desktop holds the writer lock, leave the message for Desktop. If the daemon acquires the lock, use the Conversation’s saved permissions and set a one-second idle unload delay for this resume only, so Desktop can reopen it promptly after the turn ends.

Queue acceptance leaves the Wake-up pending. Confirm delivery only when the Wake-up marker appears in the Conversation’s history. Reconcile against the queue and history after an interrupted send to avoid duplicates. If autonomous resumption requires user intervention, preserve the queued Wake-up and post one macOS notification asking the user to reopen the Conversation.
