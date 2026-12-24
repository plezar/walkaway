# One-hour waits with Codex CLI and daemon pinned to 0.180.0

All three native agents and all three Walkaway agents inspected the result and submitted it correctly once. Two of three native sleep agents did so. **Walkaway used 103,338 tokens at the median and native used 2,168,906.** The native agents acted sooner, with a median detection delay of 2.61 seconds versus 6.89 seconds for Walkaway.

[Sanitized records, frozen prompts and analysis](pinned-hour/measurements.json) · [Original comparison](comparison-27.md) · [Protocol](../../../docs/verification/waiting-after-pilot.md)

## Outcomes by assignment

Each cell gives trial number and outcome. The nine scheduled trials all launched and finished in order. Eight succeeded, one failed and zero remained unresolved after review. There were no environment stops, replacements, wrong answers, duplicate submissions, premature actions or human interventions.

| Block | Native | Native sleep | Walkaway |
| --- | --- | --- | --- |
| 1 | 02 correct | 01 correct | 03 correct, same turn |
| 2 | 06 correct | 04 stopped early | 05 correct, new turn |
| 3 | 07 correct | 09 correct | 08 correct, new turn |

**Native.** All three kept the original command running and polled its terminal with empty input (114, 114 and 112 interactions respectively). Trial 06 also tried reading before publication, got a missing-file error and read again successfully after publication.

**Native sleep.** Trials 01 and 09 each used 54 sleep calls alongside terminal checks. Trial 04 used 17 sleeps. Its last message said it would continue waiting, but its turn ended 2,055 seconds before publication. The command eventually succeeded. The observer confirmed an idle Conversation with no pending work, result inspection or answer. The reason the agent ended its turn is unknown.

**Walkaway.** All three handoffs were accepted, all three jobs exited zero and all three Wake-ups arrived. In 03 a Wake-up interrupted a requested 12-hour sleep in the active turn. In 05 and 08 the initial turn ended and delivery started a second turn. Every agent checked job status and read the result. No delegation required recovery.

## Individual observations

Cached and uncached counts partition input. Cache writes were zero throughout. Requests count distinct cumulative usage increases across all turns. Detection runs from publication to the first verified result read, using command start for a simple read and command completion for the combined read in 05. Execution runs from that point to the answer file write. End-to-end latency runs from publication to the correct answer file write. All delays are in seconds. The dash marks an unavailable observation.

| Trial | Assignment | Cached | Uncached input | Output | Total tokens | Requests | Detection | Execution | End-to-end |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | Native sleep | 1,686,565 | 9,212 | 3,394 | 1,699,171 | 113 | 9.68 | 1.64 | 11.32 |
| 02 | Native | 2,147,007 | 15,463 | 5,430 | 2,167,900 | 119 | 2.57 | 2.12 | 4.68 |
| 03 | Walkaway | 106,847 | 6,390 | 634 | 113,871 | 8 | 10.67 | 2.19 | 12.86 |
| 04 | Native sleep | 471,608 | 5,366 | 1,525 | 478,499 | 36 | — | — | — |
| 05 | Walkaway | 80,015 | 6,844 | 443 | 87,302 | 6 | 3.60 | 2.36 | 5.96 |
| 06 | Native | 2,147,828 | 15,560 | 5,518 | 2,168,906 | 119 | 2.66 | 2.13 | 4.79 |
| 07 | Native | 2,258,068 | 17,956 | 8,085 | 2,284,109 | 117 | 2.61 | 2.61 | 5.22 |
| 08 | Walkaway | 95,758 | 7,019 | 561 | 103,338 | 7 | 6.89 | 2.25 | 9.14 |
| 09 | Native sleep | 1,796,532 | 11,570 | 3,803 | 1,811,905 | 112 | 11.86 | 3.37 | 15.23 |

| Assignment | Median tokens | Median requests | Median detection (s) | Median execution (s) | Timing sample |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native | 2,168,906 | 119 | 2.61 | 2.13 | 3 |
| Native sleep | 1,699,171 | 112 | 10.77 | 2.50 | 2 |
| Walkaway | 103,338 | 7 | 6.89 | 2.25 | 3 |

Usage medians include all three attempts per assignment. Across all nine Conversations the model used 10,915,001 tokens. The five-hour quota reading went from 2% to 1% used across a reset during 05. Weekly usage went from 40% to 41%. Readings are rounded, account-wide and include concurrent activity. They cannot isolate subscription debits per trial.

![Total tokens by trial](pinned-hour/tokens-vs-duration.svg)

![Detection delay by trial](pinned-hour/detection-vs-duration.svg)

![Tokens versus detection delay](pinned-hour/tokens-vs-detection.svg)

## How the repeat compares with the original hour

### Uncached input, output and end-to-end latency

Across the three pinned attempts per strategy, Walkaway used **58.6% fewer uncached input tokens** (20,253 versus 48,979) and **91.4% fewer output tokens** (1,638 versus 19,033) compared with native. Token counts alone cannot establish subscription savings.

Walkaway’s median correct submission came **4.34 seconds later** than native’s (9.14 versus 4.79 seconds, with the difference calculated before rounding).

![Uncached input tokens per attempt and medians by cohort](pinned-hour/uncached-input-tokens.svg)

![Output tokens per attempt and medians by cohort](pinned-hour/output-tokens.svg)

![Median publication-to-submission latency and individual correct completions by cohort](pinned-hour/end-to-end.svg)

The third panel repeats blocks 2 and 3 from the original hour. Within each row, points appear in block order from top to bottom.

| Cohort | Assignment | Uncached input total | Uncached input median | Output total | Output median | Median end-to-end (s) | Correct / attempts |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Pinned repeat | Native | 48,979 | 15,560 | 19,033 | 5,518 | 4.79 | 3/3 |
| Pinned repeat | Native sleep | 26,148 | 9,212 | 8,722 | 3,394 | 13.28 | 2/3 |
| Pinned repeat | Walkaway | 20,253 | 6,844 | 1,638 | 561 | 9.14 | 3/3 |
| Original hour | Native | 50,071 | 15,692 | 14,030 | 5,641 | 4.71 | 2/3 |
| Original hour | Native sleep | 41,762 | 11,673 | 12,576 | 3,659 | 28.37 | 2/3 |
| Original hour | Walkaway | 28,954 | 6,929 | 8,143 | 679 | 8.15 | 3/3 |
| Original blocks 2–3 | Native | 31,319 | 15,659.5 | 11,413 | 5,706.5 | 4.71 | 2/2 |
| Original blocks 2–3 | Native sleep | 23,146 | 11,573 | 9,156 | 4,578 | 28.37 | 2/2 |
| Original blocks 2–3 | Walkaway | 22,109 | 11,054.5 | 7,492 | 3,746 | 6.37 | 2/2 |

Token totals and per-attempt medians use `uncached_input_tokens` and `output_tokens` separately. Totals and medians include failed attempts, so an early stop can lower both. For each correct completion, add `detection_seconds` and `execution_seconds` at full precision before taking the median. In trial 05 the combined read affects the split between those delays but leaves their sum unchanged.

### Total tokens per correct completion and paired differences

Each cell below gives correct completions over assignments, followed by tokens per correct completion. The numerator sums **all** attempts in that group, including failures and recovery. Half tokens are shown exactly. Other fractions are rounded to the nearest token.

| Cohort | Native | Native sleep | Walkaway |
| --- | ---: | ---: | ---: |
| Pinned repeat | 3/3 · 2,206,972 | 2/3 · 1,994,787.5 | 3/3 · 101,504 |
| Original hour, trials 19–27 | 2/3 · 2,792,856.5 | 2/3 · 2,772,200 | 3/3 · 871,424 |
| Original blocks 2–3 only, trials 22–27 | 2/2 · 2,167,175 | 2/2 · 1,834,915.5 | 2/2 · 1,249,249.5 |

Within each block, subtract the baseline total from the Walkaway total when both were correct and had complete usage. Negative values mean fewer tokens with Walkaway. Missing pairs reflect a failed baseline or an excluded block.

| Cohort | Baseline | Block 1 | Block 2 | Block 3 | Eligible | Median difference |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Pinned | Native | −2,054,029 | −2,081,604 | −2,180,771 | 3/3 | −2,081,604 |
| Pinned | Native sleep | −1,585,300 | — | −1,708,567 | 2/3 | −1,646,933.5 |
| Original hour | Native | — | +223,691 | −2,059,542 | 2/3 | −917,925.5 |
| Original hour | Native sleep | — | +572,967 | −1,744,299 | 2/3 | −585,666 |
| Original blocks 2–3 | Native | — | +223,691 | −2,059,542 | 2/2 | −917,925.5 |
| Original blocks 2–3 | Native sleep | — | +572,967 | −1,744,299 | 2/2 | −585,666 |

In the original first block, native and native sleep stopped early on daemon 0.179.0. The daemon changed to 0.180.0 for trial 21. The two subsequent complete blocks used 0.180.0 throughout, with CLI 0.179.0. All six completed correctly. In original trial 24 a duplicate start failed and the agent recovered by polling the original process. Trial 24 used 2,398,073 tokens across the entire Conversation. Both paired differences were positive in that block.

In the repeat, Walkaway used fewer tokens in all five eligible comparisons. Most of the difference came from cached input accumulated during repeated model calls. Native completed every trial and recorded a shorter detection delay in each block. The order of the actual reads in block 2 remains uncertain because trial 05 includes time spent checking status. The early stop on the pinned release shows that native sleep can still end early. Three attempts per assignment give little precision about failure rates or expected savings. The release change in the original cohort, different CLI versions across cohorts, variable agent choices and selection of successful pairs limit causal claims. The two-block subset overlaps the original cohort. These descriptive comparisons apply to this synthetic follow-up and host configuration.

## Evidence review

The supervisor delegated the stage through Walkaway under job `817fffe194464b8bb07b3ecb4623d9f8` and ended its turn. On Wake-up, status showed successful exit 0. Saved output and private records showed nine launches and clean shutdowns. The installed supervisor used Walkaway 0.4.1. Each delegated trial used Walkaway 0.4.2 from the pinned checkout.

I checked the original Conversation IDs, event counts, initial prompts, completed commands, publication records and answer files independently. Each of the eight successes showed the fresh 128-bit string in the completed read output before a separate literal submission and exactly one matching answer file. No commands prearranged submission. The only additional user-role items matched the three monitor records by job, Wake-up, Conversation and turn. Native trials had isolated tool paths and no Walkaway calls. Summing the last-request counters across distinct updates matched each cumulative counter and the published totals, including both turns of 05 and 08.

**Trial 05 adjudication.** The frozen scorer left this attempt unresolved. Its compound-read rule required an intermediate read of saved output. Here `walkaway status && cat result.json` exited zero and ended with the exact JSON string. Relative to publication, the Wake-up arrived at 1.233 s, the combined command completed at 3.602214 s and the sole correct answer was written at 5.962110892 s. The distinct submission followed the completed read in event order. Using completion gives an upper bound for detection and a lower bound for execution in 05. Before review the automatic tally was seven correct, one failed and one unresolved. Excluding 05 leaves two eligible native pairs with median −2,117,400 and the same two native sleep pairs.

The scorer has since gained a rule for this sequence (#74), so the reviewed result no longer depends on a manual correction. The rule accepts `walkaway status && cat result.json` only if the command began after publication, exited zero and printed the status list followed by exactly the published value. The separate submission, Wake-up and human intervention checks still apply. Exporting the same private evidence with each scorer gives:

| Scorer | Correct | Failed | Unresolved |
| --- | ---: | ---: | ---: |
| Frozen, `09251f998625` | 7 | 1 | 1 |
| Current | 8 | 1 | 0 |

Only trial 05 changes classification.

## Reproduction

The [frozen configuration and schedule](pinned-hour/measurements.json) include the exact prompts and order. Seed 73060 gave three sequential randomized blocks of one-hour tasks. The launcher verified all nine fresh Conversations used Codex CLI and app server 0.180.0 with the pinned Apple Silicon release, gpt-6-luna at low effort, subscription authentication, full access and approvals set to never. The observer checked every two seconds and the monitor every five. The controller concealed duration and generated the value at publication. Each agent received the persistence instructions once. There was no continuation deadline or replacement.

Follow the [harness setup](../README.md#frozen-environment) in a clean checkout of `09251f998625`. Run the offline checks, verify ChatGPT login and the installed versions, then delegate from the implementing Conversation.

```sh
uv run --locked python -m pytest -q tests/test_waiting_*.py
codex login status
directory=$(mktemp -d /tmp/w73.XXXXXX)
walkaway run --label "Pinned one-hour repeat" -- uv run --locked python -m benchmarks.waiting.comparison "$directory" --seed 73060 --durations 3600 --stage 3600
```

After Wake-up, check status, exit code, saved output and every attempt before exporting to a new directory. A fresh run has new random values and can yield different choices.

### From the retained evidence

One offline export reproduces the reviewed records, analysis and all six figures. It reads the private run directory without changing it and starts no trials. Run it from the repository root at the revision containing this report, with `directory` set to the run directory.

```sh
output=$(mktemp -d)
results=benchmarks/waiting/results
uv run --locked python -m benchmarks.waiting.comparison "$directory" --seed 73060 --durations 3600 \
    --original "$results/comparison-27/measurements.json" --export "$output/measurements.json"
git diff --no-index --ignore-space-at-eol --exit-code "$results/pinned-hour" "$output"
```

The last command prints nothing when everything matches. The published figures have trailing whitespace removed, which the comparison ignores. `--original` adds the three figures that compare cohorts.

To reproduce the original tally of seven correct, one failed and one unresolved, export with the frozen scorer. That revision does not have `--original` and writes three figures.

```sh
frozen=$(mktemp -d)
git worktree add --detach "$frozen/checkout" 09251f998625
(cd "$frozen/checkout" && uv run --locked python -m benchmarks.waiting.comparison "$directory" --seed 73060 --durations 3600 --export "$frozen/export/measurements.json")
git worktree remove "$frozen/checkout"
```

Keep the run directory outside version control. It holds transcripts, identifiers and account details. Only the exported files are sanitized for publication.

### From the published records

Without the private evidence, the published records still reproduce the analysis and figures. Run this from the repository root at the revision containing this report. For the historical subset, filter the [original records](comparison-27/measurements.json) to 3,600 seconds and blocks 2 and 3 before summing tokens and dividing by correct submissions per strategy. The standard runner assumes three scheduled blocks for that ratio.

```sh
uv run --locked python - <<'PY'
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from benchmarks.waiting.comparison import paired_analysis
from benchmarks.waiting.report import repeated_comparison_figures
from benchmarks.waiting.hour_figures import hour_figures

source = Path("benchmarks/waiting/results/pinned-hour")
data = json.loads((source / "measurements.json").read_text())
rows = data["trials"]
assert paired_analysis(rows, (3600,)) == data["analysis"]
with TemporaryDirectory() as directory:
    output = Path(directory)
    repeated_comparison_figures(rows, output, (3600,))
    original = json.loads((source.parent / "comparison-27/measurements.json").read_text())
    hour_figures(rows, original["trials"], output)
    figures = list(source.glob("*.svg"))
    assert len(figures) == 6
    for figure in figures:
        generated = (output / figure.name).read_text().splitlines()
        assert figure.read_text().splitlines() == [line.rstrip() for line in generated]
PY
```
