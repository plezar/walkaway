"""Verify the offline report through its command-line interface."""

import json
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "benchmarks/waiting/report.py"


SVG = "{http://www.w3.org/2000/svg}"


def plotted_points(figure):
    root = ElementTree.fromstring(figure)
    groups = list(root.iter(f"{SVG}g"))

    def data_coordinate(position, axis):
        ticks = [
            group for group in groups if group.get("id", "").startswith(f"{axis}tick_")
        ]
        tick_values = []
        for tick in ticks[:2]:
            label = tick.find(f".//{SVG}text")
            marker = tick.find(f".//{SVG}use")
            assert label is not None and label.text is not None and marker is not None
            tick_values.append((float(marker.attrib[axis]), float(label.text)))
        (pixel_a, value_a), (pixel_b, value_b) = tick_values
        return value_a + (position - pixel_a) * (value_b - value_a) / (
            pixel_b - pixel_a
        )

    points = []
    for group in groups:
        if not group.get("id", "").startswith("PathCollection_"):
            continue
        marker = group.find(f".//{SVG}use")
        shape = group.find(f".//{SVG}path")
        assert marker is not None and shape is not None
        points.append(
            (
                data_coordinate(float(marker.attrib["x"]), "x"),
                data_coordinate(float(marker.attrib["y"]), "y"),
                marker.attrib["style"],
                shape.attrib["d"],
            )
        )
    return points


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
    expected = {
        "tokens-vs-duration.svg": [(121, 100), (122, 70)],
        "detection-vs-duration.svg": [(121, 2)],
        "tokens-vs-detection.svg": [(2, 100)],
    }
    for name, figure in figures.items():
        points = plotted_points(figure)
        assert len(points) == len(expected[name])
        for point, coordinates in zip(points, expected[name]):
            assert point[:2] == pytest.approx(coordinates)
        assert "#0072b2" in points[0][2]
        assert "C " in points[0][3]  # Circular success marker.
        if len(points) == 2:
            assert "#d55e00" in points[1][2]
            assert points[1][3].count("L ") == 11  # X-shaped failure marker.
        assert b"native-sleep" in figure
        assert b"Missing coordinates" in figure
        assert b"03 native-sleep (unresolved)" in figure
        if name != "tokens-vs-duration.svg":
            assert b"02 walkaway (failed)" in figure
        assert b"SECRET" not in figure
    subprocess.run(command, check=True)
    assert figures == {p.name: p.read_bytes() for p in output.glob("*.svg")}


def test_complete_pilot_figures_label_each_strategy_and_outcome(tmp_path):
    source = SCRIPT.parent / "results/pilot-nine-trial.json"
    subprocess.run(
        [sys.executable, str(SCRIPT), str(source), str(tmp_path)], check=True
    )

    tokens = (tmp_path / "tokens-vs-duration.svg").read_text()
    latency = (tmp_path / "detection-vs-duration.svg").read_text()
    tradeoff = (tmp_path / "tokens-vs-detection.svg").read_text()
    for figure in (tokens, latency, tradeoff):
        for label in (
            "Native",
            "Native sleep",
            "Walkaway",
            "2 min",
            "15 min",
            "60 min",
        ):
            assert label in figure
        assert "Incorrect answer" in figure
        assert "No answer" in figure
    assert "396,519" in tokens
    assert "152,019" in tokens
    assert latency.count("No detection recorded") == 4
    assert "6.16 s" in latency and "7.51 s" in latency
    assert "Trials without both measurements" in tradeoff
    assert "Walkaway · 60 min" in tradeoff
