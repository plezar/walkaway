# Does Walkaway save tokens while preserving autonomous continuation?

This is an experiment plan. No comparative results are available yet.

## Comparison

Give real agents the same task and follow-up objective under two conditions.
In the control, the agent chooses freely among its Agent host's native capabilities
without Walkaway. In the other condition, the agent delegates the wait to Walkaway.
Allow efficient native waits. Prescribing a polling loop would bias the comparison.

## What counts as evidence

Measure total model tokens from the initial request through the follow-up,
including handoff, monitoring, Wake-up processing and resumed reasoning.
Report cached input, uncached input and output separately, counting each
token once. Also report estimated cost with pricing assumptions, model request
count and context growth. Look for the wait duration at which savings cover
handoff and resumption overhead.

Score [autonomous continuation](../../GLOSSARY.md) against the workload's
actual outcome and the requested action. For example, if a command fails and
the agent correctly reports the failure as requested, the trial can succeed.
If the agent receives a Wake-up and incorrectly reports success, the trial fails.
Record premature actions, duplicates, missed outcomes and continuation latency.
A run that stops early can consume very few tokens. Keep failures visible
alongside token usage when interpreting savings.

## Reproducibility

Publish controlled workloads, a runnable procedure, machine-readable results
and uncertainty estimates for both savings and reliability. Report outcomes
even when Walkaway costs more or the comparison is inconclusive.
