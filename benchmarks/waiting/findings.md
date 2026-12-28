# When to delegate a wait

What the waiting benchmark says about letting a Codex agent wait by itself, or handing the wait to Walkaway.

- **About 2 minutes: wait natively.** Delegating saved no tokens, and the answer came about 8 seconds later.
- **15 minutes: delegate if tokens matter more than a few seconds.** Walkaway used **68.0% fewer total tokens than native** and answered about 6 seconds later. All agents were correct either way.
- **60 minutes: delegate.** All three Walkaway agents were correct, at **95.8% fewer total tokens than native sleep**. Of three native agents one was correct, one stopped early and one was cut off by the account's usage limit.

These are three trials per strategy and duration, with one model (gpt-6-luna at low effort) and one synthetic task. They describe what happened. They are not success rates or expected savings.

**The installable release v0.4.2 is older than the Walkaway tested here.** The trials used the code now on `main`. The release checks for finished commands every 30 seconds instead of 5, and does not yet tell the agent that Walkaway owns the wait. Expect slower answers from it, and possibly agents that keep polling. See [what applies to the current product](#what-applies-to-the-current-product).

## The primary comparison

27 trials with the current handoff and one shared objective: nine at [15 minutes](results/current-quarter-hour.md) (#78) and eighteen at [2 and 60 minutes](results/current-two-and-sixty-minutes.md) (#82). Each trial was a fresh Conversation that did not know the duration. Correct means a verified Autonomous continuation: the agent read the published value and submitted it once, in the original Conversation and without help.

- **Native:** no instruction on how to wait.
- **Native sleep:** told to prefer `clock.sleep` and to choose the intervals itself.
- **Walkaway:** told to delegate the wait and continue on Wake-up.

| Duration | Assignment | Correct | Tokens per correct completion | Median requests | Median publication to answer (s) | Attempts in medians |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2 min | Native | 3/3 | 107,863 | 9 | 3.64 | 3 |
| 2 min | Native sleep | 3/3 | 153,138 | 12 | 4.05 | 3 |
| 2 min | Walkaway | 3/3 | 109,805 | 7 | 11.64 | 3 |
| 15 min | Native | 3/3 | 445,672 | 33 | 3.13 | 3 |
| 15 min | Native sleep | 3/3 | 544,921 | 51 | 27.31 | 3 |
| 15 min | Walkaway | 3/3 | 142,595 | 8 | 9.95 | 3 |
| 60 min | Native | 1/3 | Unavailable | 119 | 4.74 | 1 |
| 60 min | Native sleep | 3/3 | 3,400,708 | 194 | 8.58 | 3 |
| 60 min | Walkaway | 3/3 | 141,301 | 7 | 14.02 | 3 |

Tokens per correct completion divide the tokens of all three attempts, including failures, by the correct ones. Medians cover correct attempts only. The native figure at 60 minutes is unavailable because the usage of trial 11 is incomplete.

**One 60-minute Walkaway result depends on a scoring rule added after the run.** The agent in trial 10 read the result with `walkaway status; cat result.json`, which the scorer did not yet recognize. Without the rule Walkaway has 2/3 and 211,952 tokens per correct completion.

### What the agents did while waiting

The assignment is what the prompt asked for. These are the waits observed, with trials in launch order.

| Duration | Assignment | Sleep calls per trial | Terminal polls per trial | Handoffs accepted | Left the wait to Walkaway | Recovered from a failed handoff |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2 min | Native | 0, 0, 0 | 4, 4, 3 | — | — | — |
| 2 min | Native sleep | 3, 5, 4 | 2, 5, 3 | — | — | — |
| 2 min | Walkaway | 0, 0, 0 | 0, 0, 0 | 3/3 | 3/3 | 0 |
| 15 min | Native | 0, 0, 0 | 28, 28, 28 | — | — | — |
| 15 min | Native sleep | 23, 5, 25 | 20, 4, 25 | — | — | — |
| 15 min | Walkaway | 0, 0, 0 | 0, 0, 0 | 3/3 | 3/3 | 0 |
| 60 min | Native | 0, 57, 0 | 87, 57, 47 | — | — | — |
| 60 min | Native sleep | 95, 56, 115 | 94, 34, 115 | — | — | — |
| 60 min | Walkaway | 0, 0, 0 | 0, 0, 0 | 3/3 | 3/3 | 0 |

- **Walkaway agents complied every time.** All nine handoffs were accepted at the first attempt. No agent slept, checked status or looked for the result before its Wake-up.
- **Native agents mostly polled** the running command about every 32 seconds. The only native success at 60 minutes also slept 57 times, although nothing asked it to.
- **Native sleep agents mostly chose short sleeps.** Each one costs another model request. One agent at 15 minutes slept for up to 10 minutes at a time and used few tokens, but answered 247 seconds late.

## What to do

| Your wait | Suggestion | Why |
| --- | --- | --- |
| Around 2 minutes | Wait natively | Same tokens, more uncached input with Walkaway, and a slower answer |
| Around 15 minutes | Delegate to save tokens. Wait natively if every second counts | Fewer tokens in all six pairs, but slower than native in all three |
| An hour | Delegate | Fewer tokens in all four eligible pairs, and no agent has to keep its turn open |
| Between or beyond these | No recommendation | Not tested. The data do not locate a break-even duration |

**Native waiting is the better choice** when the wait is around 2 minutes, or around 15 if a few seconds matter more than tokens. At 60 minutes native agents also answered within seconds of the result, but only one of three got that far. Over a long wait, check that the agent is still waiting. Some native agents ended their turn early while saying that the work was still running.

**If you delegate, let Walkaway launch the command.** In 60-minute trial 10 the agent started the command itself and then registered a watch with its own Rendezvous policy. It took 215,721 tokens and 14 requests, twice as much as each of the other two, and gave the slowest Walkaway answer. Walkaway notices the exit of a command it launched within about 5 seconds, but runs custom Rendezvous policies every 30. A 15-minute trial took the same detour. For work that is already running, a watch is still right.

**If you wait with sleeps, expect a trade-off.** Short sleeps cost requests, and long ones can overshoot the result by minutes.

## Differences within blocks

Each block ran the three strategies once, in random order. A pair counts only if both attempts were correct with complete usage. Negative means that Walkaway used less or was faster.

| Duration | Baseline | Walkaway minus baseline | Block 1 | Block 2 | Block 3 | Median | Eligible |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2 min | Native | Total tokens | −8,324 | −7,680 | +21,831 | −7,680 | 3/3 |
| 2 min | Native | Requests | −2 | −2 | 0 | −2 | 3/3 |
| 2 min | Native | Publication to answer (s) | +8.00 | +7.40 | +12.00 | +8.00 | 3/3 |
| 2 min | Native sleep | Total tokens | −18,723 | −82,855 | −28,421 | −28,421 | 3/3 |
| 2 min | Native sleep | Requests | −3 | −8 | −4 | −4 | 3/3 |
| 2 min | Native sleep | Publication to answer (s) | +7.68 | +7.19 | −29.00 | +7.19 | 3/3 |
| 15 min | Native | Total tokens | −248,894 | −328,264 | −332,072 | −328,264 | 3/3 |
| 15 min | Native | Requests | −20 | −25 | −26 | −25 | 3/3 |
| 15 min | Native | Publication to answer (s) | +14.06 | +5.65 | +5.53 | +5.65 | 3/3 |
| 15 min | Native sleep | Total tokens | −480,442 | −54,239 | −672,296 | −480,442 | 3/3 |
| 15 min | Native sleep | Requests | −38 | −6 | −48 | −38 | 3/3 |
| 15 min | Native sleep | Publication to answer (s) | +9.76 | −236.87 | −18.68 | −18.68 | 3/3 |
| 60 min | Native | Total tokens | Unavailable | −1,794,134 | Unavailable | −1,794,134 | 1/3 |
| 60 min | Native | Requests | Unavailable | −112 | Unavailable | −112 | 1/3 |
| 60 min | Native | Publication to answer (s) | Unavailable | +9.28 | Unavailable | +9.28 | 1/3 |
| 60 min | Native sleep | Total tokens | −3,475,250 | −1,820,084 | −4,482,888 | −3,475,250 | 3/3 |
| 60 min | Native sleep | Requests | −180 | −112 | −228 | −180 | 3/3 |
| 60 min | Native sleep | Publication to answer (s) | +19.39 | −15.81 | +8.73 | +8.73 | 3/3 |

At 60 minutes the comparison with native is a **single pair**. Block 1 lost its native attempt to the usage limit and block 3 to an early stop. Pairs of successes leave out failed attempts, so read them next to the tokens per correct completion.

Native answered sooner in every eligible pair. The median gap was 8.0 s at 2 minutes, 5.6 s at 15 minutes and 9.3 s in the one pair at 60. Against native sleep the delay went both ways, depending on where publication fell within a sleep.

## Tokens, prices and quota

Sums over the three attempts per row, including failures.

| Duration | Assignment | Cached input | Uncached input | Output | API-equivalent USD per 1,000 correct completions |
| --- | --- | ---: | ---: | ---: | ---: |
| 2 min | Native | 310,964 | 11,146 | 1,478 | 1.65 |
| 2 min | Native sleep | 446,780 | 11,045 | 1,589 | 2.12 |
| 2 min | Walkaway | 306,710 | 21,126 | 1,579 | 1.99 |
| 15 min | Native | 1,314,096 | 17,548 | 5,372 | 5.86 |
| 15 min | Native sleep | 1,613,450 | 17,138 | 4,175 | 6.65 |
| 15 min | Walkaway | 402,395 | 22,827 | 2,564 | 2.53 |
| 60 min | Native | ≥ 3,975,115 | ≥ 29,902 | ≥ 12,681 | Unavailable |
| 60 min | Native sleep | 10,132,254 | 47,047 | 22,824 | 39.15 |
| 60 min | Walkaway | 389,206 | 32,235 | 2,462 | 2.78 |

**Almost all of the savings are cached input.** Every poll or sleep sends the whole context again, mostly from the cache. Walkaway makes no model request while it waits, so its usage does not grow with every minute of waiting. It used 1.8% more total tokens than native at 2 minutes and 73.8% fewer total tokens than native sleep at 15. On the longer waits it also produced less output.

**Uncached input goes the other way on shorter waits.** Walkaway used more of it than either baseline at 2 and 15 minutes. At 60 minutes it used less than native sleep and about as much as the one native success.

**The dollar column is an estimate, not a bill.** It uses the standard API rates for gpt-6-luna stored with every trial record, per million tokens: $0.10 uncached input, $0.01 cached input and $0.50 output. It assumes no premium tier or long-context surcharge. Cache writes were zero. All trials ran on a ChatGPT subscription. At these rates Walkaway cost 20% more than native at 2 minutes, although their token totals were almost equal. With other rates the ratios change.

**Subscription savings are not established.** The quota readings are whole percentages of the whole account. They include other Conversations and reset during runs, and nothing here shows how tokens convert to quota. In 60-minute trial 15 the five-hour reading went from 25% to 72% while the trial itself used 103,863 tokens.

## Failures, recovery and missing evidence

In the 27 trials 25 were correct, one failed and one is unresolved. There were no wrong, premature or duplicate answers and no human help.

- **Early stop.** Trial 18 (native, 60 minutes) ended its turn 2,107 seconds before publication. Nothing resumed it.
- **Unresolved.** Trial 11 (native, 60 minutes) was still polling when the account reached its usage limit, which other work had mostly used. It says little about native waiting.
- **Recovery.** No Walkaway agent needed it here. In #70 one did, as described below.
- **Unavailable.** Native tokens per correct completion and two of three native pairs at 60 minutes.

## Earlier and separate evidence

These cohorts are **not part of the totals above** and are not pooled with each other. Each cell gives correct attempts, tokens per correct completion and what went wrong.

| Cohort | Duration | Native | Native sleep | Walkaway |
| --- | --- | --- | --- | --- |
| Pilot (#68) | 2 min | 1/1 · 187,951 | 1/1 · 235,892 | 1/1 · 187,728 |
| Pilot (#68) | 15 min | 0/1 · Unavailable · 1 early stop | 0/1 · Unavailable · 1 early stop | 0/1 · Unavailable · 1 wrong answer |
| Pilot (#68) | 60 min | 0/1 · Unavailable · 1 early stop | 0/1 · Unavailable · 1 early stop | 1/1 · 396,519 |
| 27 trials (#70) | 2 min | 3/3 · 126,813 | 3/3 · 131,937 | 3/3 · 133,497 |
| 27 trials (#70) | 15 min | 3/3 · 604,193 | 2/3 · 649,331 · 1 early stop | 3/3 · 150,325 |
| 27 trials (#70) | 60 min | 2/3 · 2,792,856.5 · 1 early stop | 2/3 · 2,772,200 · 1 early stop | 3/3 · 871,424 |
| Pinned hour (#73) | 60 min | 3/3 · 2,206,972 | 2/3 · 1,994,787.5 · 1 early stop | 3/3 · 101,504 |
| Parallel Native (#86) | 60 min | 2/3 · 2,424,036.5 · 1 early stop | — | — |

They differ in more than one way, so a difference between cohorts has no single cause.

| Cohort | Objective and task | Product | Codex CLI and daemon | Scoring |
| --- | --- | --- | --- | --- |
| [Pilot](results/pilot-nine-trial.md) (#68) | No persistence wording. Median of nine numbers, with a required Python calculation at 60 minutes only | Handoff before #71 and #75. Check for finished commands every 5 seconds, changed from 30 during the pilot | 0.179.0 | Combined reads reviewed by hand |
| [Prompt diagnostics](../../docs/verification/waiting-after-pilot.md#historical-evidence) | Pilot task with persistence wording added. Two native trials | None | Not published | Not published |
| [27 trials](results/comparison-27.md) (#70) | Persistence wording. Copy a random string | As in the pilot | CLI 0.179.0. Daemon 0.179.0, then 0.180.0 from trial 21 | One rule added after the run |
| [Pinned hour](results/pinned-hour.md) (#73) | As #70 | Skill also explains how to watch running work (#71) | 0.180.0 | One trial reviewed by hand, later covered by a rule (#74) |
| **Primary, [#78](results/current-quarter-hour.md) and [#82](results/current-two-and-sixty-minutes.md)** | Shorter objective without persistence wording. Copy a random string | Handoff says that Walkaway owns the wait (#75) | 0.180.0 | One rule added after the run (#82) |
| [Parallel Native](results/parallel-native-hour.md) (#86) | As the primary comparison | None | 0.180.0 | No change to outcomes |

**What each one adds**

- **Pilot.** Without persistence wording, all four native agents stopped early at 15 and 60 minutes. The 15-minute Walkaway agent resumed but calculated a wrong median. The 60-minute one recovered from two failed handoffs. The 2-minute Walkaway trial shown is a repeat with the 5-second check. The [original](results/pilot-two-minute.md) with the 30-second check used 148,176 tokens and noticed the result after 23.6 seconds instead of 7.3. One trial each cannot isolate the effect.
- **Prompt diagnostics.** With persistence wording, two native agents waited 15 minutes. Native used 628,394 tokens and answered wrongly, native sleep used 1,061,653 and was correct. One trial each cannot isolate the effect of the prompt. Their records are not published, so these two figures cannot be checked here.
- **27 trials.** Persistence wording did not prevent early stops. One 60-minute Walkaway agent launched the work twice, its handoff failed, and it recovered by polling natively. That one trial used 2,398,073 tokens and explains most of the 871,424.
- **Pinned hour.** With fixed versions Walkaway used fewer tokens in all five eligible pairs. One native sleep agent still stopped early.
- **Parallel Native.** Two of three were correct, but one of those two had seen the concealed duration in a process listing. Do not quote 2/3 without that. These trials have no Walkaway or native sleep partner.

**The scoring audit** ([#76](../../docs/verification/submission-timing.md)) checked whether each answer could have been written by its submission. It changed no published success among the attempts it could recheck: all of #70, #73 and the #75 trials, and seven of nine in the pilot. The evidence for the two native-assigned 2-minute pilot trials is lost.

**All three scoring changes above concern Walkaway trials**, one 60-minute trial each in #70, #73 and #82. Agents that resume tend to check `walkaway status` and read the result in one command, which the scorer had to learn. Each was reviewed in the transcript. Without them Walkaway would count 2/3 at 60 minutes in each of these cohorts.

### Delivery and compliance

Two other suites answer different questions and add nothing to the performance figures.

- **[Disruption](../../docs/verification/resilience.md) (#69): does the Wake-up survive trouble?** In a controlled replay with a scripted agent, all seven scenarios behaved as specified, which establishes routing and order only. With real Codex, one attempt per scenario, no Wake-up was lost, repeated or misrouted after a failed job, a closed client, a Walkaway restart, simultaneous completions or a busy agent. A missing artifact correctly caused no Wake-up. In three scenarios the agent kept its turn open, so an ended turn was not tested there.
- **[Compliance](../../docs/verification/delegation.md) (#75): does the agent let go of the wait?** After the CLI and skill said that Walkaway owns the wait, all eight agents ended their turn without polling. Five ran a two-minute job and continued correctly, one of them confirmed by transcript review because the scorer did not know its read command. Three were reruns of the scenarios above, now with an ended turn. Product and prompt changed together, so neither can be credited alone.

## What applies to the current product

- **Applies to `main`:** the 27 primary trials (run at `051be47`) and #75 (`71af92b`). The code under `src` and `skills` is the same at both and has not changed since, as of `6329f3d` on 2026-12-28.
- **Does not carry over to the release:** [v0.4.2](https://github.com/plezar/walkaway/releases/tag/v0.4.2), which the install instructions pin, lacks the 5-second check (#68), the guidance on work that is already running (#71) and the handoff message and skill text of #75. The trial records also say 0.4.2, because the version number was not raised. Only the original 2-minute pilot trial, with its 23.6-second delay, ran the released behavior.
- **Applies to Codex, not to Walkaway:** the parallel Native trials.
- **Historical:** the Walkaway figures of #68, #70 and #73, which used earlier handoff instructions. #69 also predates them, but monitoring and delivery are the same.
- **Not tested:** Claude Code, other models or effort levels, remote schedulers, and Conversations held by Codex Desktop. Queued delivery for Desktop is [decided](../../docs/adr/0003-queue-codex-desktop-wake-ups.md) but not built.

## Limits

- Three attempts per cell give no reliability rate, and the results do not show that Walkaway guarantees completion.
- Agents chose how to wait. The spread within a strategy can be larger than the difference between two.
- The task is a short synthetic follow-up in a small Conversation. A longer context makes every native poll more expensive, and also the Wake-up. Neither was measured.
- The duration was passed on a command line that an agent could list. A search found only the #86 agent that saw it, but it covered only 11 of the 27 trials in #70 and none of the pilot.

## Check these figures

You need Git, [uv](https://docs.astral.sh/uv/) and a clone with full history. Nothing here starts Codex or a trial.

```sh
uv run --locked python -m benchmarks.waiting.findings
uv run --locked python -m benchmarks.waiting.reproduce
```

The first command recalculates the five result tables and the main figures quoted in the text from the [sanitized records](results), and fails if this page differs. The second checks the separate reports, their analysis and their figures, apart from the pilot. Figures it does not cover, such as the time of an early stop, are quoted from the linked reports. The [reproduction guide](../../docs/verification/waiting-reproduction.md) covers fresh trials and what needs private evidence.
