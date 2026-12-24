"""Everything the comparison publishes passes a complete allowlist."""

import json
from pathlib import Path

import pytest
from waiting_cohort import rewrite, write, write_cohort

from benchmarks.waiting.comparison import main
from benchmarks.waiting.native_trial import comparison_prompt

SECRET = "private-note-4417"
PATH = "/Users/private-person/secret/path"
PRIVATE = (SECRET, PATH, "private-person")
CONFIGURATION = {
    "prompts": {
        strategy: comparison_prompt(strategy)
        for strategy in ("native", "native-sleep", "walkaway")
    },
    "model": "gpt-6-luna",
    "effort": "low",
    "approval": "never",
    "sandbox": "danger-full-access",
    "subscription": True,
    "revision": "0123456789abcdef0123456789abcdef01234567",
    "codex_version": "codex-cli 0.180.0",
    "walkaway_version": "walkaway 0.4.2",
    "daemon_release": "0.180.0-aarch64-apple-darwin",
    "daemon_version": "0.180.0",
    "observer_seconds": 2,
    "monitor_seconds": 5,
}


def export(directory, output):
    main([str(directory), "--seed", "7", "--export", str(output / "public.json")])
    files = {path.name: path.read_text() for path in output.iterdir()}
    assert set(files) == {
        "public.json",
        "tokens-vs-duration.svg",
        "detection-vs-duration.svg",
        "tokens-vs-detection.svg",
    }
    return json.loads(files["public.json"]), "".join(files.values())


def test_public_settings_are_exported_in_full(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    write_cohort(run, configuration=CONFIGURATION)
    public, _ = export(run, tmp_path / "output")
    assert public["configuration"] == CONFIGURATION
    assert public["seed"] == 7
    assert len(public["assignments"]) == 27
    assert public["reconciliation"]["scheduled"] == 27
    assert public["reconciliation"]["correct"] == 9
    assert public["environment_stops"] == []


def test_unrecognized_fields_never_leave_the_private_directory(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    trials = write_cohort(run, configuration=CONFIGURATION)

    def taint(value):
        value.update(note=SECRET, path=PATH, nested={"id": SECRET})

    def taint_plan(plan):
        taint(plan)
        taint(plan["configuration"])
        plan["configuration"]["prompts"]["extra"] = SECRET
        for row in plan["assignments"]:
            taint(row)

    rewrite(run / "plan.json", taint_plan)
    for trial in trials:
        for name in ("trial", "check", "evidence", "observation", "finished"):
            rewrite(trial / f"{name}.json", taint)
        for job in (trial / "walkaway-state").glob("*.json"):
            rewrite(job, lambda job: job.update(label=SECRET, argv=[PATH], stdout=PATH))
        quota = {"usedPercent": 3, "planType": SECRET, "resetsAt": SECRET}
        for name in ("quota-before.json", "quota-after.json"):
            write(
                trial / name,
                {"account": SECRET, "rateLimits": {"primary": quota, SECRET: quota}},
            )
    (trials[0] / "failure.txt").write_text(SECRET)
    rewrite(
        trials[0] / "finished.json",
        lambda saved: saved.update(reconciled={"note": SECRET}),
    )
    write(
        run / "drift-01/drift.json",
        {
            "trial": "04",
            "expected": {"daemon_version": "0.179.0", SECRET: PATH},
            "observed": {"daemon_version": "0.180.0", "codex_version": PATH},
            "note": SECRET,
        },
    )
    write(run / "drift-01/reconciled.json", {"note": SECRET})
    public, text = export(run, tmp_path / "output")
    assert not [value for value in PRIVATE if value in text]
    # Answers, identifiers and raw commands stay private too.
    for value in (
        "original-conversation",
        "a" * 32,
        "b" * 32,
        f"{1:032x}",
        "task.py s",
    ):
        assert value not in json.dumps(public["trials"])
    assert public["configuration"] == CONFIGURATION
    assert set(public["assignments"][0]) == {"seconds", "block", "strategy"}
    assert public["environment_stops"] == [
        {
            "trial": "04",
            "expected": {"daemon_version": "0.179.0"},
            "observed": {"codex_version": None, "daemon_version": "0.180.0"},
            "reconciled": True,
        }
    ]


@pytest.mark.parametrize(
    "value", [PATH, SECRET, f"0.180.0 {SECRET}", [SECRET], {"a": PATH}]
)
def test_recognized_fields_with_unexpected_values_are_withheld(tmp_path, value):
    run = tmp_path / "run"
    run.mkdir()
    trials = write_cohort(run, configuration=dict.fromkeys(CONFIGURATION, value))
    rewrite(
        trials[0] / "trial.json",
        lambda saved: saved.update(dict.fromkeys(saved, value)),
    )
    public, text = export(run, tmp_path / "output")
    assert not [private for private in PRIVATE if private in text]
    prompts = public["configuration"].pop("prompts")
    assert set(prompts.values()) == {None}
    assert set(public["configuration"].values()) == {None}


def test_one_hour_cohort_exports_only_its_own_duration(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    write_cohort(run, seconds=3600, durations=(3600,), configuration=CONFIGURATION)
    public, text = export(run, tmp_path / "output")
    assert set(public["analysis"]) == {"3600"}
    assert public["reconciliation"] == {
        "scheduled": 9,
        "observed_attempts": 9,
        "not_attempted": 0,
        "launched": 9,
        "correct": 9,
        "failed": 0,
        "unresolved": 0,
    }
    assert "60 min" in text
    assert "15 min" not in text


def test_altered_schedule_is_not_exported(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    write_cohort(run)
    rewrite(
        run / "plan.json", lambda plan: plan["assignments"][0].update(strategy=SECRET)
    )
    with pytest.raises(ValueError, match="schedule"):
        export(run, tmp_path / "output")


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
