"""Supplementary comparisons for the published one-hour cohorts."""

from statistics import median

from .report import COMPARISON_COLORS, STRATEGIES, STRATEGY_LABELS, plt


def hour_figures(pinned, original, output):
    hour = [r for r in original if r["seconds"] == 3600]
    cohorts = [
        ("Pinned repeat", pinned),
        ("Original hour", hour),
        ("Original blocks 2–3", [r for r in hour if r["block"] in (2, 3)]),
    ]
    with plt.rc_context({"svg.hashsalt": "walkaway-hour", "svg.fonttype": "none"}):
        for metric in ("uncached-tokens", "end-to-end"):
            latency = metric == "end-to-end"
            fig, axes = plt.subplots(3, figsize=(10, 6.6), sharex=True)
            fig.subplots_adjust(
                left=0.16, right=0.85, top=0.80, bottom=0.09, hspace=0.55
            )
            title, detail = (
                (
                    "End-to-end latency",
                    "Seconds from publication to correct submission. Early stops are excluded.",
                )
                if latency
                else (
                    "Token consumption excluding cached input",
                    "Uncached input plus output across all turns. Crosses mark early stops.",
                )
            )
            fig.text(0.025, 0.935, title, fontsize=17, weight="bold")
            fig.text(
                0.025,
                0.88,
                detail + " Bars show medians. Points show trials.",
                fontsize=10,
            )
            for ax, (name, rows) in zip(axes, cohorts, strict=True):
                ax.set_title(name, loc="left", weight="bold", fontsize=11)
                ax.set_title("Median", loc="right", fontsize=10, x=1.16)
                ax.set_yticks(range(3), [STRATEGY_LABELS[s] for s in STRATEGIES])
                ax.set_ylim(2.5, -0.5)
                ax.set_axisbelow(True)
                ax.grid(axis="x", color="#e2e8f0")
                ax.spines[:].set_visible(False)
                ax.tick_params(length=0, pad=6)
                for y, strategy in enumerate(STRATEGIES):
                    color = COMPARISON_COLORS[strategy]
                    values = []
                    for r in rows:
                        if r["strategy"] != strategy:
                            continue
                        correct = r["status"] == "correct"
                        if latency:
                            if not correct:
                                continue
                            t = r["timing"]
                            value = t["detection_seconds"] + t["execution_seconds"]
                        else:
                            u = r["usage"]
                            value = u["uncached_input_tokens"] + u["output_tokens"]
                        values.append(value)
                        ax.scatter(
                            value,
                            y + 0.26 * (r["block"] - 2),
                            marker="o" if correct else "X",
                            s=42 if correct else 75,
                            color=color,
                            edgecolor="white",
                            zorder=3,
                        )
                    mid = median(values)
                    ax.barh(y, mid, height=0.62, color=color, alpha=0.25)
                    label = f"{mid:.2f} s" if latency else f"{mid:,}".removesuffix(".0")
                    ax.text(
                        1.16,
                        y,
                        label,
                        transform=ax.get_yaxis_transform(),
                        ha="right",
                        va="center",
                        weight="bold",
                        color=color,
                    )
            axes[-1].set_xlim(left=0)
            axes[-1].xaxis.set_major_formatter("{x:,.0f}")
            path = output / f"{metric}.svg"
            fig.savefig(path, metadata={"Date": None})
            plt.close(fig)
            path.write_text(
                "\n".join(line.rstrip() for line in path.read_text().splitlines())
                + "\n"
            )
