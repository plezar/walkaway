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


def recompute_batch(published, results):
    # Imported here, because the harness of an older cohort has no such module.
    from benchmarks.waiting.native_trials import batch_analysis, sequential_native

    schedule = published["assignments"]
    sequential = (
        sequential_native(results, schedule[0]["seconds"])
        if "with_sequential" in published["analysis"]
        else ()
    )
    return batch_analysis(published["trials"], len(schedule), sequential)


def recompute_comparison(rows, results, cohort, output):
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

        original = read(results, "comparison-27")["trials"]
        hour_figures(rows, original, output)
    return analysis


def read(results, cohort):
    return json.loads((results / cohort / "measurements.json").read_text())


def main(results, cohort, output):
    published = read(results, cohort)
    # The value of `native_trials.DESIGN`.
    if published.get("design") == "parallel-native":
        analysis = recompute_batch(published, results)
    else:
        analysis = recompute_comparison(published["trials"], results, cohort, output)
    (output / "analysis.json").write_text(json.dumps(analysis, indent=2) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
