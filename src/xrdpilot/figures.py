"""Shared figures for native engine results; no smoothing or baseline editing."""
import json
from pathlib import Path
import gemmi
import numpy as np
import matplotlib as mpl
from matplotlib import font_manager
from matplotlib.figure import Figure
from matplotlib.ticker import AutoMinorLocator

LABEL = {"gsas2": "GSAS-II", "fullprof": "FullProf"}
COLOR = ["#176B93", "#CD7927", "#7A56A1", "#248265"]


def style():
    for font in (Path.home() / "Library/Fonts").glob("SourceHanSansCN-*.otf"):
        font_manager.fontManager.addfont(font)
    mpl.rcParams.update(
        {
            "font.family": "Source Han Sans CN",
            "pdf.fonttype": 3,
            "svg.fonttype": "path",
            "font.size": 11,
            "axes.linewidth": 1.15,
            "axes.unicode_minus": False,
            "axes.formatter.use_mathtext": False,
        }
    )


def load(folder):
    return json.loads((folder / "result.json").read_text())


def ticks(p, cell, lam, low, high):
    cell = gemmi.UnitCell(*cell)
    sg = gemmi.find_spacegroup_by_name(p["sg"])
    dmin = lam / (2 * np.sin(np.deg2rad(high / 2)))
    if cell.volume / dmin**3 > 3e5:
        return []
    hkl = gemmi.make_miller_array(cell, sg, dmin)
    t = 2 * np.rad2deg(np.arcsin(lam / 2 / cell.calculate_d_array(hkl)))
    return np.unique(np.round(t[t >= low], 4))


def panel(ax, folder):
    r = load(folder)
    job = json.loads((folder / "job.json").read_text())
    x, obs, calc, bg, diff = np.loadtxt(
        folder / "profile.csv", skiprows=1, delimiter=","
    ).T
    y, c, b, d = np.array([obs, calc, bg, diff]) * 100 / obs.max()
    offset = min(0, b.min(), c.min()) - max(0, d.max()) - 8
    top = max(100, c.max()) + 31
    ax.plot(x, y, "o", ms=2, mfc="none", mec="#222932", mew=0.55, label="Observed")
    ax.plot(x, c, color="#CD4137", lw=1.1, label="Calculated")
    ax.plot(x, b, "--", color="#858993", lw=0.95, label="Background")
    ax.plot(x, d + offset, color="#245F98", lw=0.8, label="Difference")
    ypos = offset + d.min() - 10
    for i, (p, m) in enumerate(zip(r["phases"], job["phases"])):
        t = ticks(m, p["cell"], job["wavelength"], x[0], x[-1])
        color = COLOR[i % len(COLOR)]
        ax.vlines(t, ypos - 3.5, ypos + 3.5, color=color, lw=0.85)
        ypos -= 11
    ax.set(
        xlim=(x[0], x[-1]),
        ylim=(ypos + 2, top),
        xlabel="2θ (°)",
        ylabel="Intensity (normalized)",
    )
    ax.set_yticks([0, 50, 100])
    ax.tick_params(which="both", direction="in", top=True, right=True)
    ax.xaxis.set_minor_locator(AutoMinorLocator())
    ax.text(
        0.018,
        0.965,
        r["sample"].replace("_", " ")[:22],
        transform=ax.transAxes,
        va="top",
        weight="bold",
        fontsize=12,
    )
    label = f"Rwp = {r['Rwp']:.2f}%    Rp = {r['Rp']:.2f}%"
    if len(r["phases"]) == 1:
        label += f"\na = {r['phases'][0]['cell'][0]:.5f} Å"
    else:
        for idx, phase in enumerate(r["phases"][:3]):
            ax.text(
                0.98,
                0.885 - idx * 0.063,
                f"P{idx+1}   a = {phase['cell'][0]:.5f} Å",
                color=COLOR[idx],
                transform=ax.transAxes,
                ha="right",
                va="top",
                fontsize=10,
            )
    ax.text(0.98, 0.963, label, transform=ax.transAxes, va="top", ha="right")
    ax.set_title(LABEL[r["engine"]], loc="left", size=13, weight="bold", pad=7)


def save_grid(folders, target, cols=1, dpi=350):
    style()
    rows = (len(folders) + cols - 1) // cols
    fig = Figure(figsize=(7.4 * cols, 4.65 * rows + 0.5))
    axs = fig.subplots(rows, cols, squeeze=False).flat
    for ax, folder in zip(axs, folders):
        panel(ax, folder)
    for ax in list(axs)[len(folders) :]:
        ax.set_visible(False)
    h, l = fig.axes[0].get_legend_handles_labels()
    fig.legend(h, l, ncol=4, loc="upper center", frameon=False, markerscale=2)
    fig.subplots_adjust(
        left=0.105 / cols,
        right=1 - 0.03 / cols,
        top=1 - 0.93 / (4.65 * rows + 0.5),
        bottom=0.66 / (4.65 * rows + 0.5),
        hspace=0.36,
        wspace=0.17,
    )
    fig.savefig(target.with_suffix(".pdf"))
    fig.savefig(target.with_suffix(".svg"))
    fig.savefig(target.with_suffix(".png"), dpi=dpi)


def summarize(root):
    import csv

    def order(folder):
        r = load(folder)
        n = r["sample"].split("min")[0]
        return (int(n) if n.isdigit() else 9999, r["sample"], r["engine"] != "gsas2")

    folders = sorted((p.parent for p in root.glob("*/result.json")), key=order)
    if not folders:
        raise ValueError("No verified results")
    with (root / "summary.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            "sample engine points Rwp_pct Rp_pct phase a_A a_esd b_A c_A alpha beta gamma model_wt_pct converged warnings".split()
        )
        for folder in folders:
            r = load(folder)
            for p in r["phases"]:
                writer.writerow(
                    [
                        r["sample"],
                        LABEL[r["engine"]],
                        r["points"],
                        r["Rwp"],
                        r["Rp"],
                        p["source"],
                        p["cell"][0],
                        p["a_esd"],
                        *p["cell"][1:],
                        p["wt_percent"],
                        r["converged"],
                        "; ".join(r["warnings"]),
                    ]
                )
    audits = [
        (folder, json.loads((folder / "audit.json").read_text()))
        for folder in folders
        if (folder / "audit.json").exists()
    ]
    if audits:
        with (root / "optimization.csv").open(
            "w", encoding="utf-8-sig", newline=""
        ) as f:
            writer = csv.writer(f)
            writer.writerow(
                "sample engine planner model baseline_Rwp after_parameters_Rwp final_Rwp reduction_pp selected added_phase conditional_Rwp conditional_options".split()
            )
            for folder, a in audits:
                r = load(folder)
                alt = a.get("conditional", {})
                writer.writerow(
                    [
                        r["sample"],
                        LABEL[r["engine"]],
                        a["provider"],
                        a.get("model", ""),
                        a["baseline"],
                        a["after_parameters"],
                        a["final"],
                        a["baseline"] - a["final"],
                        a["selected"],
                        r["phases"][-1]["source"]
                        if a["selected"].startswith("phase_")
                        else a.get("added_phase", ""),
                        alt.get("Rwp", ""),
                        json.dumps(alt["options"]) if alt else "",
                    ]
                )
    feedback = [
        (load(folder), a) for folder, a in audits if a.get("mode") == "feedback"
    ]
    if feedback:
        feedback_summary(root, feedback)
    for i in range(0, len(folders), 12):
        group = folders[i : i + 12]
        save_grid(
            group,
            root / ("comparison" if not i else f"comparison_{i//12+1}"),
            cols=min(len(group), 2),
            dpi=220,
        )


def feedback_summary(root, pairs):
    import csv

    style()
    with (root / "rounds.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            "sample engine round action prior_Rwp trial_Rwp retained_Rwp accepted delta_BIC cell_change_pct prior_low_mid_high_pct diagnosis reason rejection".split()
        )
        for r, a in pairs:
            for choice, t in zip(a["rounds"], a["trials"][1:], strict=True):
                reason = choice["reason"]
                if reason.lstrip().startswith(("=", "+", "-", "@")):
                    reason = "'" + reason
                w.writerow(
                    [
                        r["sample"],
                        LABEL[r["engine"]],
                        choice["round"],
                        choice["action"],
                        choice["before"],
                        choice["trial_Rwp"],
                        choice["best"],
                        choice["accepted"],
                        t.get("delta_BIC"),
                        t.get("changes", {}).get("drift"),
                        json.dumps(choice["feedback"]["bands"]),
                        choice.get("diagnosis", ""),
                        reason,
                        " / ".join(t["reasons"]),
                    ]
                )
    with (root / "residual_peaks.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as fh:
        w = csv.writer(fh)
        w.writerow(
            "sample engine trial angle_deg width_deg sign prominence kind".split()
        )
        for r, a in pairs:
            for t in a["trials"]:
                for e in t.get("peaks", {}).get("events", []):
                    w.writerow(
                        [
                            r["sample"],
                            LABEL[r["engine"]],
                            t["action"],
                            e["angle"],
                            e["width"],
                            e["sign"],
                            e["prominence"],
                            e["kind"],
                        ]
                    )
    for i in range(0, len(pairs), 16):
        page = pairs[i : i + 16]
        n = len(page)
        fig = Figure(figsize=(10.1, 2.25 + 0.46 * n))
        ax = fig.subplots()
        fig.subplots_adjust(
            left=0.33,
            right=0.685,
            top=1 - 0.98 / fig.get_figheight(),
            bottom=0.77 / fig.get_figheight(),
        )
        gains = [a["baseline"] - a["final"] for r, a in page]
        ax.set(
            xlim=(0, max(0.1, max(gains) * 1.1)),
            ylim=(n - 0.5, -0.5),
            yticks=[],
            xlabel="Rwp 降幅（百分点）",
        )
        ax.spines[:].set_visible(False)
        ax.grid(axis="x", color="#e2e8ec", lw=0.8)
        ax.set_axisbelow(True)
        trans = ax.get_yaxis_transform()

        def label(x, y, s, **kw):
            ax.text(
                x, y, s, transform=trans, ha="left", va="center", clip_on=False, **kw
            )

        for x, t in [
            (-0.835, "样品"),
            (-0.355, "内核"),
            (1.055, "基准 (%)"),
            (1.36, "首轮后 (%)"),
            (1.69, "最终 (%)"),
        ]:
            label(x, -0.96, t, weight="bold", color="#254458", size=10.5)
        for j, (r, a) in enumerate(page):
            color = COLOR[0 if r["engine"] == "gsas2" else 1]
            ax.barh(j, gains[j], height=0.5, color=color)
            if not gains[j]:
                ax.plot(0, j, "o", mfc="white", mec=color, clip_on=False, ms=5)
            label(-0.835, j, r["sample"].replace("_", " ")[:16], size=10.5)
            label(-0.355, j, LABEL[r["engine"]], color=color, size=10.5)
            for x, v in [
                (1.06, a["baseline"]),
                (1.378, a["rounds"][0]["best"]),
                (1.713, a["final"]),
            ]:
                label(
                    x, j, f"{v:.3f}", weight="bold" if x > 1.6 else "normal", size=10.5
                )
        fig.text(
            0.032,
            1 - 0.19 / fig.get_figheight(),
            "多轮精修对比",
            size=15,
            weight="bold",
            va="top",
            color="#15374a",
        )
        name = "feedback" if not i else f"feedback_{i//16+1}"
        fig.savefig(root / (name + ".pdf"))
        fig.savefig(root / (name + ".png"), dpi=210)
