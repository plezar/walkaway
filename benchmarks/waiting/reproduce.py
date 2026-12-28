"""Check the published waiting comparisons offline, from public data alone."""

import argparse
import io
import json
import os
import subprocess
import sys
import tarfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
RESULTS = Path("benchmarks/waiting/results")
REGENERATE = Path(__file__).with_name("regenerate.py")
# The first revision that holds each cohort's records and all of its figures.
PUBLICATIONS = {
    "comparison-27": "f1dc321f760ca82a62e7d8674725a1abda2f9a1f",
    "pinned-hour": "bab23715b6baff75e69f640e091e9e5cffdf0ed5",
    "current-quarter-hour": "55bac3bbe279213e41fa80cdc70ff0e86333d299",
    "current-two-and-sixty-minutes": "98d61eb097181f7cf6ffe96d89eb3ad5bfd05007",
    "parallel-native-hour": "53a849744e9c8927bc16f948a3098b79dde756d0",
}


def differences(published, other, path=""):
    """Return the changed values and the paths that only `other` has."""
    if isinstance(published, dict) and isinstance(other, dict):
        changed, added = [], []
        for key in [*published, *(key for key in other if key not in published)]:
            name = f"{path}.{key}" if path else str(key)
            if key not in published:
                added.append(name)
            elif key not in other:
                changed.append(f"{name}: missing")
            else:
                nested = differences(published[key], other[key], name)
                changed += nested[0]
                added += nested[1]
        return changed, added
    if isinstance(published, list) and isinstance(other, list):
        changed, added = [], []
        if len(published) != len(other):
            changed.append(f"{path}: {len(published)} items became {len(other)}")
        for index, pair in enumerate(zip(published, other)):
            nested = differences(*pair, f"{path}[{index}]")
            changed += nested[0]
            added += nested[1]
        return changed, added
    # True equals 1 in Python, but not in a published record.
    same = published == other and isinstance(published, bool) == isinstance(other, bool)
    return ([] if same else [f"{path}: {published!r} became {other!r}"]), []


def compare_fields(published, other, path=""):
    """List the changed values and sum up the fields that came later."""
    changed, added = differences(published, other, path)
    fields = Counter(name.rpartition(".")[2] for name in added)
    listed = ", ".join(f"{key} (×{count})" for key, count in fields.items())
    return changed, [f"Later schema additions: {listed}"] if added else []


def passages(report):
    """Return the paragraphs and whole tables above the reproduction steps."""
    text = report.read_text().partition("\n## Reproduction")[0]
    return [block.strip() for block in text.split("\n\n") if block.strip()]


def check_report(published, today):
    """Require every published passage unchanged and in order."""
    remaining = passages(today)
    changed, added = [], []
    for passage in passages(published):
        if passage in remaining:
            position = remaining.index(passage)
            added += remaining[:position]
            remaining = remaining[position + 1 :]
        else:
            changed.append(f"no longer as published: {passage.splitlines()[0][:100]}")
    return changed, [
        f"Later additions: {passage.splitlines()[0][:100]}"
        for passage in added + remaining
    ]


def check_figures(published, regenerated):
    """Compare every figure, ignoring only whitespace at the end of a line."""
    names = {path.name for path in published.glob("*.svg")}
    new_names = {path.name for path in regenerated.glob("*.svg")}
    changed = [f"{name}: only on one side" for name in sorted(names ^ new_names)]
    normalized = []
    for name in sorted(names & new_names):
        old, new = ((folder / name).read_bytes() for folder in (published, regenerated))
        if old == new:
            continue
        if [line.rstrip() for line in old.splitlines()] == [
            line.rstrip() for line in new.splitlines()
        ]:
            normalized.append(name)
        else:
            changed.append(f"{name}: plot differs")
    return changed, normalized


def historical_checkout(revision, directory):
    """Unpack a published revision without touching this checkout."""
    archive = subprocess.run(
        ["git", "archive", revision], cwd=ROOT, check=True, capture_output=True
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(directory, filter="data")


def regenerate(command, checkout, results, cohort, output):
    output.mkdir(parents=True)
    # An active environment or personal plot settings would change the result.
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")
    }
    environment.update(
        PYTHONPATH=os.pathsep.join([str(checkout), str(checkout / "src")]),
        MATPLOTLIBRC=os.devnull,
    )
    subprocess.run(
        [*command, "-P", str(REGENERATE), str(results), cohort, str(output)],
        cwd=checkout,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads((output / "analysis.json").read_text())


def check_publishing(cohort, results, output, checkout):
    """Rerun the harness that published a cohort and compare today's files."""
    historical_checkout(PUBLICATIONS[cohort], checkout)
    original = checkout / RESULTS
    command = ["uv", "run", "--locked", "--no-default-groups"]
    command += ["--group", "benchmark", "python"]
    analysis = regenerate(command, checkout, original, cohort, output)
    published = json.loads((original / cohort / "measurements.json").read_text())
    today = json.loads((results / cohort / "measurements.json").read_text())
    report = f"{cohort}.md"
    rewritten, later = check_report(original / report, results / report)
    figures, normalized = check_figures(results / cohort, output)
    return (
        ("analysis", *compare_fields(published["analysis"], analysis, "analysis")),
        ("published records", *compare_fields(published, today)),
        ("report text and tables", rewritten, later),
        (figure_label(output, normalized), figures, []),
    )


def check_current(cohort, results, output):
    """Run today's analysis and plots on the published records."""
    published = json.loads((results / cohort / "measurements.json").read_text())
    analysis = regenerate([sys.executable], ROOT, results, cohort, output)
    figures, normalized = check_figures(results / cohort, output)
    return (
        ("analysis", *compare_fields(published["analysis"], analysis, "analysis")),
        (figure_label(output, normalized), figures, []),
    )


def check(harness, cohort, results, output, checkout):
    if harness == "publishing":
        return check_publishing(cohort, results, output, checkout)
    return check_current(cohort, results, output)


def figure_label(regenerated, normalized):
    count = len(list(regenerated.glob("*.svg")))
    label = f"{count} figures"
    if normalized:
        label += f", {len(normalized)} after removing trailing whitespace"
    return label


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--results",
        type=Path,
        default=ROOT / RESULTS,
        help="Published results to check. They are only read.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Keep the regenerated analyses and figures in this new directory.",
    )
    parser.add_argument("--cohort", choices=PUBLICATIONS, help="Check one cohort.")
    parser.add_argument(
        "--harness",
        choices=("publishing", "current"),
        help="Use only the harness that published a cohort, or only today's.",
    )
    args = parser.parse_args(argv)
    if args.output and args.output.exists():
        parser.error("--output must not exist yet")
    results = args.results.resolve()
    failed = False
    with TemporaryDirectory() as temporary, ThreadPoolExecutor() as pool:
        scratch = Path(temporary).resolve()
        kept = args.output.resolve() if args.output else scratch / "output"
        # Each check runs in its own process and directory.
        runs = [
            (
                cohort,
                harness,
                pool.submit(
                    check,
                    harness,
                    cohort,
                    results,
                    kept / cohort / harness,
                    scratch / cohort,
                ),
            )
            for cohort in ([args.cohort] if args.cohort else PUBLICATIONS)
            for harness in (
                [args.harness] if args.harness else ("publishing", "current")
            )
        ]
        for cohort, harness, run in runs:
            revision = PUBLICATIONS[cohort][:7] if harness == "publishing" else "now"
            print(f"{cohort} · {harness} harness ({revision})")
            try:
                checks = run.result()
            except (OSError, ValueError, subprocess.CalledProcessError) as error:
                detail = os.fsdecode(getattr(error, "stderr", None) or b"")
                print(f"  Could not run: {error}\n{detail}", file=sys.stderr)
                if harness == "publishing":
                    print(
                        "  This harness needs uv and the full Git history, with"
                        f" {PUBLICATIONS[cohort]}.",
                        file=sys.stderr,
                    )
                return 2
            for label, changed, added in checks:
                failed = failed or bool(changed)
                print(f"  {'FAILED' if changed else 'ok':6}  {label}")
                for line in changed:
                    print(f"          {line}")
                for line in added:
                    print(f"          {line}")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
