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


def main(results, cohort, output):
    def trials(name):
        return json.loads((results / name / "measurements.json").read_text())["trials"]

    rows = trials(cohort)
    if cohort == "comparison-27":
        # The harness that published this cohort takes no durations.
        analysis = paired_analysis(rows)
        repeated_comparison_figures(rows, output)
    else:
        from benchmarks.waiting.hour_figures import hour_figures

        analysis = paired_analysis(rows, (3600,))
        repeated_comparison_figures(rows, output, (3600,))
        hour_figures(rows, trials("comparison-27"), output)
    (output / "analysis.json").write_text(json.dumps(analysis, indent=2) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
