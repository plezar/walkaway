# Reproducing the published waiting comparisons

[Issue #77](https://github.com/plezar/walkaway/issues/77) covers the
[27-trial comparison](../../benchmarks/waiting/results/comparison-27.md) (#70)
and the [pinned one-hour repeat](../../benchmarks/waiting/results/pinned-hour.md)
(#73). It also covers the
[three parallel one-hour Native trials](../../benchmarks/waiting/results/parallel-native-hour.md)
(#86), which have an overlap and two summaries but no pairs or figures. The check also covers two later cohorts, which use the current objective
and are separate from both: the
[15-minute cohort](../../benchmarks/waiting/results/current-quarter-hour.md)
(#78) and the
[2- and 60-minute cohort](../../benchmarks/waiting/results/current-two-and-sixty-minutes.md)
(#82). The earlier nine-trial pilot (#68) has its own
[report](../../benchmarks/waiting/results/pilot-nine-trial.md),
[trial procedure](../../benchmarks/waiting/README.md#three-strategy-pilot-64) and
[offline report command](../../benchmarks/waiting/README.md#offline-benchmark-reports-66).

There are three different things a reader can do.

| Goal | Needs | Starts trials | Shows |
| --- | --- | --- | --- |
| [Reproduce offline](#reproduce-offline) | A clone of this repository | No | The published analysis and figures follow from the published records |
| [Rescore private evidence](#rescore-private-evidence) | The retained private run directory | No | The published records follow from the transcripts |
| [Run a fresh experiment](#run-a-fresh-experiment) | A ChatGPT subscription, Codex and many hours | Yes | New observations, which will differ |

## Reproduce offline

You need Git and [uv](https://docs.astral.sh/uv/). Clone with full history,
because the check reads the publishing revisions. No Codex, ChatGPT login or private
file is needed. The first run may download the locked Python packages.

```sh
git clone https://github.com/plezar/walkaway.git
cd walkaway
uv run --locked python -m benchmarks.waiting.reproduce
```

The command checks each cohort in two ways.

- **Publishing harness.** It unpacks the publishing revision into a temporary
  directory and runs that revision's own analysis and plots with its own locked
  packages. It then compares today's published files with the outcome. For #70
  that is `f1dc321` with three figures, for #73 `bab2371` with six, for #78
  `55bac3b` with three and for #82 `98d61eb` with three.
  For #86 it is `53a8497`, without figures.
- **Current harness.** It runs today's analysis and plots on the published
  records, so a harness change that would alter a published value is noticed.

| Exit code | Meaning |
| ---: | --- |
| 0 | Every published value and plot matches |
| 1 | A value, report passage or plot changed. Each one is listed |
| 2 | A harness could not run, for example in a shallow clone, or a published file is missing |

Nothing under `benchmarks/waiting/results` is written. To keep the regenerated
files, name a new directory. `--cohort` and `--harness` narrow the check.

```sh
uv run --locked python -m benchmarks.waiting.reproduce --output /tmp/waiting-reproduced
```

### The consolidated findings

[When to delegate a wait](../../benchmarks/waiting/findings.md) (#79) quotes
figures from all of these cohorts and the pilot. This command recalculates its
result tables and main figures from the published records and starts nothing.
It exits with 1 and prints the calculated passage if the page differs.

```sh
uv run --locked python -m benchmarks.waiting.findings
```

### The Astra Persistent comparison

The README table and report of the Astra Persistent run (#100) have
[their own check](../../benchmarks/waiting/README.md#the-readme-table-and-the-report).
It recalculates both from sanitized records and leaves the cohorts above alone.
It covers the [live report](../../benchmarks/waiting/results/astra-persistent.md) with
all 30 attempts and a controlled example.

### What counts as a change

A published field with another value, a missing field and a different number of
trials all fail. So does a missing, extra or different figure.

Every paragraph and table of a report above its reproduction section must also
still be there as published, in the same order. Correct a published report by
adding a passage, not by editing one. The report text is compared with the
publishing revision and is not recalculated from the records.

A field that only the newer side has is listed as a later schema addition and
does not fail. The current harness adds four to every group of #70:
`not_attempted`, `failed`, `unsuccessful` and `handoffs`. They came with the
harness work in #72. #70 and #73 also gain `successful_medians`, `matched` and
`end_to_end_seconds` from #78. The published files stay without them. Passages added
to a report are listed in the same way, such as the one on the scorer of #74 in
the #73 report.

### Formatting

Figures are compared line by line, ignoring whitespace at the end of a line.
Nothing else is normalized. Matplotlib writes such whitespace, and it was
removed from the published #73 figures in `f8ede82`. The three #70 figures
match byte for byte, and the three figures each of #78 and #82 match after
removing it. Of the six #73 figures, three match byte for byte because
`hour_figures.py` removes the whitespace itself, and the other three match
after removing it.

Personal matplotlib settings are ignored. Verified on 2026-12-26, and with #82 on
2026-12-27, on macOS arm64 with Python 3.13. Other platforms were not tried. Rounding there could move a
coordinate in its last digit and would be reported as a changed plot.

## Revisions

| | #70, 27 trials | #73, pinned hour | #78, 15 minutes | #82, 2 and 60 minutes |
| --- | --- | --- | --- | --- |
| Workload, prompts and settings | `72862c9` | `09251f9` | `051be47` | `051be47` |
| Scoring behind the published outcomes | `f1dc321` | `09251f9`, with trial 05 reviewed by hand | `051be47` | `98d61eb` |
| Records and first three figures | `f1dc321` | `c7f3ce8`, whitespace removed in `f8ede82` | `55bac3b` | `98d61eb` |
| Figures comparing the cohorts | None | `1a6724c`, final set of three in `bab2371` | None | None |
| Codex CLI | 0.179.0 | 0.180.0 | 0.180.0 | 0.180.0 |
| App-server daemon | 0.179.0 in trials 01–20, 0.180.0 in 21–27 | 0.180.0 | 0.180.0 | 0.180.0 |
| Seed | 70427 | 73060 | 78015 | 82002 |

**Daemon change in #70.** The harness at `72862c9` looked up the installed
daemon again for every trial, and the host updated it between trials 20 and 21.
The first one-hour block therefore mixes versions. The published configuration
has no daemon release, but every trial records its own version. `f1dc321` added
a pinned release for later runs, and #72 made any difference stop the stage.

**Scoring change in #70.** The scorer at `72862c9` left trial 27 unresolved,
because the agent read the result at the end of
`walkaway status && cat <saved output>.out && cat result.json`. After a review
of the transcript, `f1dc321` added a rule for that command. The one-hour
Walkaway count went from 2/3 to 3/3.

**Scoring change in #73.** The scorer at `09251f9` left trial 05 unresolved,
because it did not know `walkaway status && cat result.json`. The trial was
reviewed by hand and published as correct. `9b7293f` added a rule for that
command (#74), and `c01c8ba` kept it from delaying an overlapping simple read.
With them the scorer gives the published outcome without the manual step.

**Timing change in #78.** The harness at `051be47` overstated one field of
trial 02, `seconds_from_work_to_turn_end`, because it counted a command that
outlived the turn. The next commit corrected it before publication. No outcome,
token count or delay changed.

**Scoring change in #82.** The scorer at `051be47` left trial 10 unresolved,
because it did not know `walkaway status; cat result.json`. The publishing
commit added a rule for that command. The one-hour Walkaway count went from 2/3
to 3/3, and no trial of #78 changed. The timing correction of #78 also applies
to this trial.

**Parallel batch in #86.** The trials ran and were scored at `b22d792`, and their
records were published in `53a8497`. Codex CLI and app server were 0.180.0. There
is no seed, because nothing was shuffled. Its second summary also reads the
published records of #82.

## Rescore private evidence

Scoring reads the transcripts, answer files, publication times and Walkaway job
records of every trial. These hold account details, identifiers and the random
values, so they are not published. Only someone with the retained run directory
can do the following.

- Turn transcripts into the outcomes, token counts and delays of the records.
- Repeat the scoring changes described above, or apply a newer scorer.
- Check the evidence reviews in the reports.

The pinned report has the [commands for #73](../../benchmarks/waiting/results/pinned-hour.md#from-the-retained-evidence),
including the original tally of the frozen scorer, the 15-minute report has
[those for #78](../../benchmarks/waiting/results/current-quarter-hour.md#from-the-retained-evidence)
and the 2- and 60-minute report has
[those for #82](../../benchmarks/waiting/results/current-two-and-sixty-minutes.md#from-the-retained-evidence). The same export works for
#70 with its own directory and seed. It only reads the run directory.

```sh
output=$(mktemp -d)
uv run --locked python -m benchmarks.waiting.comparison "$directory" --seed 70427 --export "$output/measurements.json"
```

A current export has the later schema additions, in the trial records as well as
the analysis, and replaces `failure_reason` with `failure_reasons`. The
[harness validation](waiting-harness.md#original-cohort) lists the differences.

Offline reproduction cannot detect a scoring mistake. It starts from the
published outcomes.

## Run a fresh experiment

The [benchmark guide](../../benchmarks/waiting/README.md#randomized-27-trial-comparison-70)
starts new trials. They use subscription quota and take more than eleven hours
for all three durations.

An old seed does not repeat an old experiment. It only fixes the order of the
assignments. The current harness gives the agent a different objective:

- **#70 and #73** told it to "Continue waiting until the computation finishes,
  even if it takes a long time", that a missing result is expected and not to
  abandon the task.
- **Since `847453a`** (#75) all suites share a shorter objective without that
  persistence wording. The Walkaway instructions changed in the same revision.

The current text is `OBJECTIVE` in
[native_trial.py](../../benchmarks/waiting/native_trial.py). The earlier one is
kept next to it only to recognize old plans in an export, and no option selects
it. Every published `measurements.json` holds the exact prompts it used.

To use the earlier objective, run from a clean checkout of `09251f9`, as the
[pinned report](../../benchmarks/waiting/results/pinned-hour.md#reproduction)
describes. Even then the random values, the agent's choices and possibly the
model behind the same name are new. Publish such a run as a separate cohort.
