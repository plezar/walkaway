"""Compare a one-hour cohort with the original one in a single export."""

from pathlib import Path

import pytest
from waiting_cohort import write_cohort

from benchmarks.waiting.comparison import main


def test_one_export_adds_the_comparison_with_an_original_cohort(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    write_cohort(run, seconds=3600, durations=(3600,))
    original = Path(__file__).parents[1] / (
        "benchmarks/waiting/results/comparison-27/measurements.json"
    )
    output = tmp_path / "output"
    main(
        [str(run), "--seed", "7", "--original", str(original)]
        + ["--export", str(output / "measurements.json")]
    )
    assert {path.name for path in output.iterdir()} == {
        "measurements.json",
        "tokens-vs-duration.svg",
        "detection-vs-duration.svg",
        "tokens-vs-detection.svg",
        "uncached-input-tokens.svg",
        "output-tokens.svg",
        "end-to-end.svg",
    }


def test_original_cohort_is_only_compared_with_one_hour_waits(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    write_cohort(run)
    output = tmp_path / "output"
    with pytest.raises(ValueError, match="one-hour"):
        main(
            [str(run), "--seed", "7", "--original", str(tmp_path / "unread.json")]
            + ["--export", str(output / "measurements.json")]
        )
    assert not output.exists()
