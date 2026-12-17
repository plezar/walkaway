# Walkaway

Walkaway monitors delegated jobs and wakes the original agent conversation when a configured outcome occurs.

## Language

**Delegated job**:
A unit of background work explicitly handed to Walkaway by an agent for evaluation under a **Rendezvous policy**.

**Rendezvous policy**:
The condition that warrants a **Wake-up**. The submitter can select confirmed local exit outcomes or supply an executable that evaluates evidence during or after a **Delegated job**.

**Wake-up**:
The handoff to the agent in the original conversation when a **Rendezvous policy** is satisfied. The resumed agent's actions are governed by its host and the user's instructions.
