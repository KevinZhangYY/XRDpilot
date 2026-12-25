"""Render the README cover and fixed-search comparison from the synthetic demo."""
from itertools import product
from pathlib import Path
import csv
import sys
import numpy as np
from matplotlib.figure import Figure
from matplotlib.patches import Circle
from matplotlib import font_manager
from xrdpilot.figures import style

OUT = Path(__file__).resolve().parents[1] / "docs" / "assets"


def cover():
    fig = Figure(figsize=(12, 3.5), dpi=160)
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set(xlim=(0, 1200), ylim=(0, 350))
    ax.set_axis_off()
    y, x = np.mgrid[0:350:560j, 0:1200:1920j]
    r = np.hypot(x - 924, y - 176)
    bg = np.exp(-((r / 255) ** 2))[..., None] * [4, 58, 64] + [9, 24, 41]
    bg += np.exp(-(((x - 60) / 470) ** 2) - (y / 330) ** 2)[..., None] * [4, 18, 22]
    for radius, power in [
        (190, 0.68),
        (201, 0.15),
        (253, 0.4),
        (306, 0.22),
        (371, 0.08),
    ]:
        dr = abs(r - radius)
        bg += (
            power
            * (np.exp(-dr / 1.1) + 0.18 * np.exp(-dr / 8))[..., None]
            * [66, 215, 211]
        )
    ax.imshow(np.clip(bg / 255, 0, 1), extent=(0, 1200, 0, 350), origin="lower")
    rng = np.random.default_rng(7)
    for radius in [190, 253, 306]:
        t = rng.uniform(0, 2 * np.pi, 1450)
        rad = radius + rng.normal(0, 2, len(t))
        ax.scatter(
            924 + rad * np.cos(t),
            176 + rad * np.sin(t),
            s=rng.uniform(0.1, 1.3, len(t)),
            color="#cbfffa",
            alpha=0.4,
            lw=0,
        )
    # Orthographic view of a simple cubic lattice
    nodes = np.array(list(product([-1, 0, 1], repeat=3)))
    u, v = np.radians([32, 22])
    a, b, c = nodes.T
    across = np.cos(u) * a - np.sin(u) * b
    rear = np.sin(u) * a + np.cos(u) * b
    above = np.cos(v) * c + np.sin(v) * rear
    depth = np.cos(v) * rear - np.sin(v) * c
    centres = np.c_[924 + across * 85, 176 + above * 85]
    for i in np.argsort(-depth):
        for j in np.nonzero(
            (np.linalg.norm(nodes - nodes[i], axis=1) == 1) & (depth > depth[i])
        )[0]:
            ax.plot(
                *centres[[i, j]].T,
                c="#94e3ed",
                alpha=0.57 - 0.18 * depth[i],
                lw=1.25,
                zorder=3 - depth[i] - 0.01,
            )
        p = centres[i]
        size = 9 - depth[i] * 1.45
        col = (
            np.array([0.30, 0.96, 0.84])
            if sum(nodes[i]) % 2
            else np.array([0.50, 0.77, 1])
        )
        for s in np.linspace(1, 0.01, 24):
            rgb = col * (1.02 - 0.57 * s**3) + (0.46 * (1 - s) ** 3)
            ax.add_patch(
                Circle(
                    p + size * (1 - s) * np.array([-0.38, 0.51]),
                    size * s,
                    fc=np.clip(rgb * (1 - 0.16 * depth[i]), 0, 1),
                    lw=0,
                    zorder=3 - depth[i],
                )
            )
    ax.text(
        70,
        257,
        "GSAS-II     /     FullProf",
        color="#6ce6d3",
        fontsize=15,
        weight="bold",
    )
    ax.text(64, 142, "XRDpilot", weight="bold", color="#f4fafd", fontsize=68)
    ax.text(70, 72, "Rietveld refinement for powder XRD", color="#bed7e5", fontsize=21)
    fig.savefig(OUT / "xrdpilot.png")


def comparison(run, dark):
    paper, ink, label, rule, teal, blue, red = (
        ("#101b29", "#eef4fb", "#b8ccdf", "#314357", "#54dac3", "#91baff", "#ff8f77")
        if dark
        else (
            "#f7fafc",
            "#172e42",
            "#445e71",
            "#d5e1e9",
            "#03776e",
            "#2e61be",
            "#d44c33",
        )
    )
    fig = Figure(figsize=(12, 4.65), dpi=160, facecolor=paper)
    fig.text(0.062, 0.87, "FullProf   /   全谱拟合", fontsize=16, color=ink, weight="bold")
    fig.text(0.634, 0.87, "Rwp   /   逐轮试算", fontsize=16, color=ink, weight="bold")
    left = fig.add_axes((0.064, 0.18, 0.485, 0.56))
    right = fig.add_axes((0.641, 0.18, 0.326, 0.56))
    for ax in (left, right):
        ax.set_facecolor(paper)
        ax.tick_params(colors=label, labelsize=11, length=0, pad=7)
        ax.spines[:].set_visible(False)
        ax.spines["bottom"].set_visible(True)
        ax.spines["bottom"].set_color(rule)
        ax.grid(axis="y", color=rule, lw=0.75)
        ax.set_axisbelow(True)
    x, obs, calc, _, diff = np.loadtxt(
        run / "fullprof/profile.csv", skiprows=1, delimiter=","
    ).T
    scale = 100 / obs.max()
    left.plot(x, obs * scale, "o", ms=2.8, mfc="none", mec=ink, mew=0.6, label="观测值")
    left.plot(x, calc * scale, lw=1.3, c=red, label="计算值")
    left.plot(x, diff * scale - 20, lw=0.8, c=teal, label="差谱")
    left.set(
        xlim=(10, 100),
        ylim=(-31, 110),
        xticks=np.arange(10, 101, 15),
        yticks=[0, 50, 100],
    )
    left.set_ylabel("相对强度 (%)", color=label, fontsize=11)
    left.set_xlabel("2θ (°)", color=label, fontsize=12, labelpad=7)
    left.legend(
        loc="upper right", fontsize=11, frameon=False, labelcolor=ink, markerscale=1.9
    )
    with (run / "rounds.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for engine, color in [("GSAS-II", blue), ("FullProf", teal)]:
        series = [s for s in rows if s["engine"] == engine]
        best = [float(series[0]["prior_Rwp"])] + [
            float(s["retained_Rwp"]) for s in series
        ]
        right.plot(range(5), best, "o-", lw=2, ms=6, c=color, label=engine)
        for i, s in enumerate(series, 1):
            if s["accepted"] == "False":
                trial = float(s["trial_Rwp"])
                right.plot([i, i], [trial, best[i]], lw=1.25, ls=":", c=color)
                right.plot(i, trial, "o", ms=7, mew=1.6, mfc=paper, mec=color)
    right.set(
        xlim=(-0.18, 4.18),
        ylim=(8.715, 9.215),
        xticks=np.arange(5),
        yticks=np.arange(8.8, 9.21, 0.1),
    )
    right.set_xlabel("试算轮次", color=label, fontsize=12, labelpad=7)
    right.set_ylabel("Rwp (%)", color=label, fontsize=11)
    right.legend(
        loc="upper right",
        ncol=2,
        columnspacing=1.3,
        fontsize=11,
        frameon=False,
        labelcolor=ink,
        handlelength=1.5,
    )
    fig.savefig(OUT / ("demo-dark.png" if dark else "demo.png"))


if __name__ == "__main__":
    style()
    font_manager.findfont("Source Han Sans CN", fallback_to_default=False)
    cover()
    for mode in (False, True):
        comparison(Path(sys.argv[1]), mode)
