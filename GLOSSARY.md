# Walkaway

Walkaway monitors delegated jobs and wakes the original agent conversation when a configured outcome occurs.

## Language

**Delegated job**:
A unit of background work that Walkaway has accepted for monitoring under a **Rendezvous policy**. Walkaway takes responsibility for the wait until **Wake-up** unless the user explicitly asks the agent to monitor the work too.

**Label**:
A one-line description, written by the agent at handoff, of what a **Delegated job** is for. It names the job to the user and to the agent that receives its **Wake-up**.

**Rendezvous policy**:
The condition that warrants a **Wake-up**. The submitter can select confirmed local exit outcomes or supply an executable that evaluates evidence during or after a **Delegated job**.

**Agent host**:
The coding-agent product that owns the **Conversation** that handed off a **Delegated job**, such as Codex or Claude Code. Each **Delegated job** belongs to exactly one Agent host.

**Conversation**:
The thread of exchanges between a user and an agent, within one **Agent host**, that handed off a **Delegated job**. A Conversation can outlive the process or session that first hosted it.
_Avoid_: session, thread (when the Conversation is meant rather than a host's process or record)

**Wake-up**:
The handoff to the agent in the originating **Conversation**, wherever it now continues within its **Agent host**, when a **Rendezvous policy** is satisfied. The resumed agent's actions are governed by its host and the user's instructions.

**Autonomous continuation**:
The agent recognizes the actual outcome of the work and correctly performs the requested follow-up in the original **Conversation** without human intervention. A **Wake-up** alone does not establish autonomous continuation.
