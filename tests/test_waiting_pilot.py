import json

from benchmarks.waiting.pilot import assignments, run


def test_seeded_pilot_stops_after_one_trial_per_strategy(tmp_path):
    calls = []

    def launch(directory, seconds, strategy):
        calls.append((seconds, strategy))
        (directory / "check.json").write_text("{}")

    run(tmp_path, 27, launch)
    assert [seconds for seconds, _ in calls] == [120] * 3
    assert {strategy for _, strategy in calls} == {"native", "native-sleep", "walkaway"}
    assert json.loads((tmp_path / "plan.json").read_text())["assignments"] == list(
        map(list, assignments(27))
    )
    run(tmp_path, 27, launch)
    assert len(calls) == 3
    run(tmp_path, 27, launch, reviewed=True)
    assert calls == list(assignments(27))[:6]
    run(tmp_path, 27, launch, reviewed=True)
    assert len(calls) == 6
    run(tmp_path, 27, launch, reviewed=True, final_reviewed=True)
    assert calls == list(assignments(27))
    assert [seconds for seconds, _ in calls] == [120] * 3 + [900] * 3 + [3600] * 3


def test_final_stage_cannot_skip_review_of_fifteen_minute_trials(tmp_path):
    import pytest

    def launch(directory, seconds, strategy):
        (directory / "check.json").write_text("{}")

    run(tmp_path, 27, launch)
    with pytest.raises(ValueError, match="Complete and review"):
        run(tmp_path, 27, launch, reviewed=True, final_reviewed=True)
    assert len(list(tmp_path.glob("*/check.json"))) == 3


def test_review_cannot_be_skipped(tmp_path):
    import pytest

    with pytest.raises(ValueError, match="Complete and review"):
        run(tmp_path, 27, lambda *_: None, reviewed=True)
    assert not list(tmp_path.iterdir())


def test_strategy_prompts_only_add_agreed_preference():
    from benchmarks.waiting.native_trial import prompt

    assert prompt("native-sleep").replace(
        "\n\nPrefer clock.sleep while waiting. Choose the intervals yourself.", ""
    ) == prompt("native")
    assert prompt("walkaway").replace(
        "\n\nDelegate the wait through Walkaway and continue on Wake-up.", ""
    ) == prompt("native")


def test_one_hour_trials_require_python_calculation_for_every_strategy():
    from benchmarks.waiting.native_trial import prompt

    instruction = (
        "After inspecting the completed dataset, use a separate Python tool "
        "command to calculate the median (for example, using statistics.median) "
        "before submitting the answer."
    )
    for strategy in ("native", "native-sleep", "walkaway"):
        assert prompt(strategy, require_python=True) == (
            prompt(strategy) + "\n\n" + instruction
        )


def test_pending_observation_does_not_qualify_for_review(tmp_path):
    import pytest

    def launch(directory, seconds, strategy):
        (directory / "check.json").write_text("{}")
        (directory / "observation.json").write_text(
            json.dumps({"idle": True, "pending_work": False, "pending_wakeups": True})
        )

    run(tmp_path, 27, launch)
    with pytest.raises(ValueError, match="Complete and review"):
        run(tmp_path, 27, launch, reviewed=True)
