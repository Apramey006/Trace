"""Report figures (static PNGs; the report tables carry the same numbers)."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from sklearn.metrics import precision_recall_curve  # noqa: E402

BLUE, ORANGE = "#257de0", "#f47230"  # IF, rules: fixed per detector
INK, MUTED, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
NAMES = {"if": "Isolation Forest", "rules": "Rules"}
COLORS = {"if": BLUE, "rules": ORANGE}


def _style(ax):
    ax.grid(color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    ax.tick_params(colors=MUTED, labelsize=8, length=0)
    for side, spine in ax.spines.items():
        spine.set_visible(side in ("left", "bottom"))
        spine.set_color(AXIS)
    ax.xaxis.label.set_color(MUTED)
    ax.yaxis.label.set_color(MUTED)
    ax.title.set_color(INK)


def pr_curves(panels, path):
    """panels: list of (title, y, {detector: score})."""
    fig, axes = plt.subplots(1, len(panels), figsize=(3.6 * len(panels), 3.6), squeeze=False)
    for ax, (title, y, scores) in zip(axes[0], panels):
        for name in ("if", "rules"):
            if name not in scores:
                continue
            precision, recall, _ = precision_recall_curve(y, scores[name])
            ax.step(recall, precision, where="post", lw=2, color=COLORS[name],
                    ls="-" if name == "if" else (0, (4, 2)), label=NAMES[name])
        ax.set(title=title, xlabel="Recall", ylabel="Precision", xlim=(0, 1.02), ylim=(0, 1.05))
        ax.title.set_fontsize(10)
        _style(ax)
    handles, names = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, names, loc="lower center", ncol=2, frameon=False, fontsize=9,
               labelcolor=INK)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(path, dpi=130)
    plt.close(fig)


def timeline(event, detections, thresholds, path):
    """IF score per entity type (max over AGVs), with rule hits and the fault."""
    fig, axes = plt.subplots(3, 1, figsize=(9, 6.2), sharex=True)
    for ax, (kind, d) in zip(axes, detections.items()):
        t = d["table"].assign(score=d["scores"]["if"], rule=d["flags"].get("rules", False))
        t = t[t["episode_id"] == event.episode_id]
        g = t.groupby("window_end").agg(score=("score", "max"), rule=("rule", "max"))
        cut = thresholds["if"][kind]["threshold"]
        if event.kind != "normal":
            ax.axvspan(event.t0, event.end_s, color=GRID, lw=0, zorder=0, label="Fault interval")
        ax.plot(g.index, g["score"], color=BLUE, lw=2, label="IF score")
        ax.axhline(cut, color=MUTED, lw=1, ls="--", label="IF threshold")
        hit = g[g["rule"].astype(bool)]
        ax.plot(hit.index, hit["score"], "o", ms=8, color=ORANGE, mec="white", mew=1.5,
                ls="none", label="Rule hit")
        ax.set(ylabel="Score", title=kind + (" (max over 5 AGVs)" if kind == "agv" else ""))
        ax.title.set_fontsize(10)
        _style(ax)
    axes[-1].set_xlabel("Window end (s), when the window can first be scored")
    handles, names = axes[0].get_legend_handles_labels()
    fig.legend(handles, names, loc="lower center", ncol=4, frameon=False, fontsize=9,
               labelcolor=INK)
    fig.suptitle(f"{event.episode_id}: {event.kind.replace('_', ' ')}", color=INK, fontsize=12)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.savefig(path, dpi=130)
    plt.close(fig)
