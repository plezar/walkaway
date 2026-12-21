"""Verify the offline report through its command-line interface."""

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "benchmarks/waiting/report.py"


def test_report_from_controlled_records(tmp_path):
    records = [
        {
            "assignment": {"strategy": "native", "seconds": 120, "subscription": True},
            "usage": {
                "total_tokens": 100,
                "cached_input_tokens": 50,
                "uncached_input_tokens": 40,
                "output_tokens": 10,
                "cache_write_input_tokens": 0,
                "model_requests": 2,
                "context_growth_tokens": 5,
                "estimated_api_equivalent_usd": 0.0000095,
                "pricing_usd_per_million_tokens": {
                    "uncached_input": 0.1,
                    "cached_input": 0.01,
                    "cache_write_input": 0.125,
                    "output": 0.5,
                    "api_key": "SECRET",
                },
                "usage_missing": False,
            },
            "timing": {
                "workload_seconds": 121,
                "detection_seconds": 2,
                "execution_seconds": 3,
            },
            "outcome": {"correct_continuation": True, "unresolved_evidence": False},
            "raw_transcript": "SECRET",
        },
        {
            "assignment": {"strategy": "walkaway", "seconds": 120},
            "usage": {"total_tokens": 70, "usage_missing": True},
            "timing": {"workload_seconds": 122},
            "outcome": {
                "correct_continuation": False,
                "unresolved_evidence": False,
                "incorrect_result": True,
                "duplicate_actions": True,
            },
        },
        {
            "assignment": {"strategy": "native-sleep", "seconds": 120},
            "outcome": {"correct_continuation": False, "unresolved_evidence": True},
        },
    ]
    source = tmp_path / "records.json"
    source.write_text(json.dumps({"seed": 27, "trials": records}))
    output = tmp_path / "report"
    command = [sys.executable, str(SCRIPT), str(source), str(output)]
    subprocess.run(command, check=True)
    report = json.loads((output / "measurements.json").read_text())
    assert report["seed"] == 27
    rows = report["trials"]
    assert rows[0]["usage"]["total_tokens"] == 100
    assert rows[0]["usage"]["model_requests"] == 2
    assert rows[0]["timing"]["execution_seconds"] == 3
    assert rows[0]["subscription"] is True
    assert rows[1]["usage"]["total_tokens"] == 70
    assert rows[2]["usage"]["total_tokens"] is None
    matrix = report["outcome_matrix"]
    assert matrix["native"]["attempts"] == matrix["native"]["correct_continuation"] == 1
    assert matrix["walkaway"]["failed"] == matrix["walkaway"]["incorrect_result"] == 1
    assert matrix["walkaway"]["duplicate_actions"] == 1
    assert matrix["native-sleep"]["unresolved"] == 1
    assert matrix["native-sleep"]["failed"] == 0
    assert "SECRET" not in (output / "measurements.json").read_text()
    figures = {p.name: p.read_bytes() for p in output.glob("*.svg")}
    assert set(figures) == {
        "tokens-vs-duration.svg",
        "detection-vs-duration.svg",
        "tokens-vs-detection.svg",
    }
    for name, figure in figures.items():
        assert b"native-sleep" in figure
        assert b"Missing coordinates" in figure
        assert b"03 native-sleep (unresolved)" in figure
        if name != "tokens-vs-duration.svg":
            assert b"02 walkaway (failed)" in figure
        assert b"SECRET" not in figure
    subprocess.run(command, check=True)
    assert figures == {p.name: p.read_bytes() for p in output.glob("*.svg")}
