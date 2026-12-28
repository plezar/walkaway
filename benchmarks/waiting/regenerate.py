"""Recompute one published cohort with whichever harness is importable.

`reproduce.py` runs this file against the current harness and against the
historical ones, so it may only use what every published revision offers.
It reads sanitized records and starts no Codex, workload or Walkaway process.
"""

import json
import sys
from pathlib import Path

from benchmarks.waiting.comparison import paired_analysis
from benchmarks.waiting.report import repeated_comparison_figures

# The cohort whose Native trials a parallel batch is summarized with.
SEQUENTIAL = "current-two-and-sixty-minutes"


def main(results, cohort, output):
    def published(name):
        return results / name / "measurements.json"

    def trials(name):
        return json.loads(published(name).read_text())["trials"]

    batch = json.loads(published(cohort).read_text())
    if batch.get("design") == "parallel-native":
        # Older revisions lack this module and never publish such a batch.
        from benchmarks.waiting.native_trials import batch_analysis, sequential_native

        schedule = batch["assignments"]
        sequential = None
        if "with_sequential" in batch["analysis"]:
            sequential = sequential_native(
                published(SEQUENTIAL), schedule[0]["seconds"]
            )
        analysis = batch_analysis(batch["trials"], schedule, sequential)
        (output / "analysis.json").write_text(json.dumps(analysis, indent=2) + "\n")
        return

    rows = trials(cohort)
    if cohort == "comparison-27":
        # The harness that published this cohort takes no durations.
        analysis = paired_analysis(rows)
        repeated_comparison_figures(rows, output)
    else:
        durations = tuple(sorted({row["seconds"] for row in rows}))
        analysis = paired_analysis(rows, durations)
        repeated_comparison_figures(rows, output, durations)
    if cohort == "pinned-hour":
        from benchmarks.waiting.hour_figures import hour_figures

        hour_figures(rows, trials("comparison-27"), output)
    (output / "analysis.json").write_text(json.dumps(analysis, indent=2) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
