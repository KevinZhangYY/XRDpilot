"""Plot three reflections from the bundled cubic example, before and after search."""
from pathlib import Path
import sys

import numpy as np
from matplotlib import font_manager
from matplotlib.figure import Figure

from xrdpilot.figures import style

OUT = Path(__file__).resolve().parents[1] / "docs" / "assets"
# hkl, 2θ ticks, count ticks, difference ticks. Same angular span in each column.
WINDOWS = [
    ("100", [25.2, 25.4, 25.6], [0, 1200, 2400], [-400, -200, 0, 200]),
    ("110", [36.1, 36.3, 36.5], [0, 800, 1600], [-120, 0, 120]),
    ("210", [58.8, 59.0, 59.2], [0, 300, 600], [-80, 0, 80]),
]


def render(x, obs, first, last, dark):
    ink, muted, rule, before, after = (
        ("#e6edf3", "#b5bec8", "#465262", "#ffae78", "#61dace")
        if dark
        else ("#17202b", "#435063", "#c5cdd4", "#ce632c", "#007c80")
    )
    fig = Figure(figsize=(11.5, 4.85), dpi=200)
    panels = fig.subplots(2, 3, sharex="col", gridspec_kw=dict(height_ratios=(2.6, 1)))
    fig.subplots_adjust(
        left=0.095, right=0.989, top=0.835, bottom=0.18, wspace=0.31, hspace=0.13
    )
    for (hkl, xticks, counts, delta), (top, bottom) in zip(WINDOWS, panels.T):
        low, high = xticks[1] - 0.31, xticks[1] + 0.31
        keep = (x >= low) & (x <= high)
        t = x[keep]
        for ax in (top, bottom):
            ax.spines[["top", "right"]].set_visible(False)
            ax.spines[["left", "bottom"]].set(color=rule, linewidth=0.8)
            ax.tick_params(labelsize=12, color=rule, labelcolor=muted, pad=5, length=3)
            ax.set_xlim(low - 0.004, high + 0.004)
        top.set_yticks(counts)
        top.set_ylim(0, counts[-1] * 1.2)
        top.tick_params(bottom=False)
        top.text(
            0.04,
            0.93,
            f"({hkl})",
            transform=top.transAxes,
            va="top",
            fontsize=13.5,
            weight="bold",
            color=ink,
        )
        bottom.set_xticks(xticks, [f"{v:.1f}" for v in xticks])
        bottom.set_yticks(delta)
        bottom.set_ylim(delta[0] * 1.15, delta[-1] * 1.15)
        bottom.axhline(0, lw=0.85, color=rule)
        (points,) = top.plot(
            t, obs[keep], "o", ms=4.7, mew=1.05, mfc="none", mec=ink, zorder=3
        )
        for axis, y0, y1 in ((top, first, last), (bottom, obs - first, obs - last)):
            (l0,) = axis.plot(t, y0[keep], lw=1.65, color=before, ls=(0, (3, 1.7)))
            (l1,) = axis.plot(t, y1[keep], lw=1.85, color=after)
    panels[0, 0].set_ylabel("Counts", labelpad=9, fontsize=13, color=ink)
    panels[1, 0].set_ylabel("ΔI", labelpad=9, fontsize=13, color=ink)
    fig.align_ylabels(panels[:, 0])
    fig.text(0.54, 0.015, "2θ (°)", ha="center", va="bottom", fontsize=13.5, color=ink)
    fig.legend(
        [points, l0, l1],
        ["Observed", "Initial fit", "Refined fit"],
        loc="upper center",
        bbox_to_anchor=(0.53, 1.0),
        ncol=3,
        labelcolor=ink,
        frameon=False,
        handlelength=2.5,
        handletextpad=0.6,
        columnspacing=2.4,
        fontsize=13,
    )
    fig.savefig(OUT / ("peaks-dark.png" if dark else "peaks.png"), transparent=True)


if __name__ == "__main__":
    style()
    font_manager.findfont("Source Han Sans CN", fallback_to_default=False)
    root = Path(sys.argv[1])
    x, obs, first = np.loadtxt(
        root / "trials/fullprof/baseline/profile.csv",
        delimiter=",",
        skiprows=1,
        usecols=(0, 1, 2),
    ).T
    x2, obs2, last = np.loadtxt(
        root / "fullprof/profile.csv", delimiter=",", skiprows=1, usecols=(0, 1, 2)
    ).T
    if not (np.array_equal(x, x2) and np.array_equal(obs, obs2)):
        raise ValueError("Both fits must use the same observations")
    for dark in (False, True):
        render(x, obs, first, last, dark)
