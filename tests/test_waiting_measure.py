"""Controlled observer counters and event timestamps from a fresh Conversation."""

import pytest

from benchmarks.waiting.measure import timing, usage


def snapshot(total, last):
    def counters(values):
        return dict(
            zip(
                (
                    "inputTokens",
                    "cachedInputTokens",
                    "outputTokens",
                    "totalTokens",
                    "cacheWriteInputTokens",
                ),
                values,
            )
        )

    return {"total": counters(total), "last": counters(last)}


def test_cumulative_snapshots_across_turns():
    first = snapshot((100, 30, 5, 105, 0), (100, 30, 5, 105, 0))
    second = snapshot((230, 140, 15, 245, 0), (130, 110, 10, 140, 0))
    result = usage([first, first, second, second])
    assert result["total_tokens"] == 245
    assert result["cached_input_tokens"] == 140
    assert result["uncached_input_tokens"] == 90
    assert result["output_tokens"] == 15
    assert result["model_requests"] == 2
    assert result["context_growth_tokens"] == 30
    assert result["estimated_api_equivalent_usd"] == pytest.approx(0.0000179)
    assert not result["usage_missing"]


def test_gap_and_no_usage():
    later = snapshot((230, 140, 15, 245, 0), (130, 110, 10, 140, 0))
    assert usage([later])["usage_missing"]
    assert usage([later])["model_requests"] is None
    assert usage([])["usage_missing"]


def test_controlled_timing():
    assert timing(0, 30_000_000_000, 32_000_000_000, 35_000_000_000) == {
        "workload_seconds": 30,
        "detection_seconds": 2,
        "execution_seconds": 3,
    }
    assert timing(0, 30_000_000_000, 29_000_000_000, None)["detection_seconds"] is None
    assert timing(0, 30_000_000_000, None, None)["execution_seconds"] is None


def test_incomplete_snapshots_and_unknown_workload_timestamps():
    first = snapshot((100, 30, 5, 105, 0), (100, 30, 5, 105, 0))
    malformed = {"total": {"inputTokens": 130}, "last": {}}
    result = usage([first, malformed])
    assert result["usage_missing"]
    assert result["model_requests"] is None
    assert result["total_tokens"] == 105
    assert timing(None, None, None, None) == {
        "workload_seconds": None,
        "detection_seconds": None,
        "execution_seconds": None,
    }


def test_observe_wake_up_during_active_turn():
    from benchmarks.waiting.measure import observed_choices

    def event(method, item):
        return {"method": method, "params": {"item": item}}

    wake = {
        "type": "userMessage",
        "content": [
            {"type": "text", "text": "Walkaway Wake-up example. Job succeeded."}
        ],
    }
    result = observed_choices(
        [
            event(
                "item/started",
                {
                    "type": "commandExecution",
                    "command": "walkaway run -- python3 task.py start",
                },
            ),
            event("item/started", {"type": "sleep"}),
            event("item/started", wake),
            event("item/completed", wake),
        ]
    )
    assert result == {
        "command_execution": 1,
        "walkaway_run": 1,
        "walkaway_status": 0,
        "sleep": 1,
        "wake_up": 1,
    }
