"""Paired, equal-budget evaluation. Baseline fits do not count as trials."""
import csv
import json
from pathlib import Path
import numpy as np
from matplotlib.figure import Figure
from . import figures


def collect(root, fixed):
    results = {}
    for p in Path(root).glob("*/result.json"):
        r = figures.load(p.parent)
        a = json.loads((p.parent / "audit.json").read_text())
        job = json.loads((p.parent / "job.json").read_text())
        key = r["sample"], r["engine"]
        if key in results or a["provider"] not in (
            {"fixed"} if fixed else {"codex", "api"}
        ):
            raise ValueError(f"Duplicate or unexpected planner for {key}")
        rounds = a["rounds"]
        if (
            not a.get("exact")
            or len(rounds) != a["budget"]
            or len(a["trials"]) != len(rounds) + 1
        ):
            raise ValueError(f"Incomplete budget for {key}")
        values = [a["baseline"]]
        for t, trial in zip(rounds, a["trials"][1:], strict=True):
            if (
                t["before"] != values[-1]
                or t["trial"] != trial["action"]
                or t["accepted"] != trial["accepted"]
                or t["trial_Rwp"] != trial.get("Rwp")
                or t["best"] != (trial["Rwp"] if trial["accepted"] else values[-1])
                or t["best"] > values[-1]
            ):
                raise ValueError(f"Invalid trial sequence for {key}")
            values.append(t["best"])
        if values[-1] != a["final"] or a["final"] != r["Rwp"]:
            raise ValueError(f"Inconsistent final fit for {key}")
        original = job["inputs"][:-1] if a.get("added_phase") else job["inputs"]
        signature = (
            a.get("split_tail", False),
            original,
            job["wavelength"],
            a["max_candidates"],
            a["trials"][0]["settings"],
            a["trials"][0]["coeffs"],
            a["initial_screen"],
            r["points"],
            r["range"],
            r["version"],
        )
        results[key] = (signature, values)
    return results


def compare(cloud, control):
    cloud = Path(cloud)
    a = collect(cloud, False)
    b = collect(control, True)
    if not a or set(a) != set(b):
        raise ValueError("Sample or engine mismatch")
    rows = []

    def order(pair):
        name, engine = pair
        t = name.removesuffix("min")
        return (int(t) if t.isdigit() else 10**9, name, engine != "gsas2")

    for key in sorted(a, key=order):
        sig, ai = a[key]
        ref, fixed = b[key]
        if sig != ref or len(ai) != len(fixed) or abs(ai[0] - fixed[0]) > 0.000001:
            raise ValueError(
                f"Different inputs, screening, baselines or budgets for {key}"
            )
        rows.append((key[0], figures.LABEL[key[1]], fixed, ai))
    with (cloud / "benchmark.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            "sample engine round budget baseline_Rwp fixed_Rwp agent_Rwp fixed_minus_agent_pp".split()
        )
        for name, engine, fixed, ai in rows:
            for i in range(1, len(ai)):
                w.writerow(
                    [
                        name,
                        engine,
                        i,
                        len(ai) - 1,
                        ai[0],
                        fixed[i],
                        ai[i],
                        fixed[i] - ai[i],
                    ]
                )
    render(cloud, rows)
    return rows


def render(root, rows):
    figures.style()
    from matplotlib.backends.backend_pdf import PdfPages

    with PdfPages(root / "benchmark.pdf") as pdf:
        for i in range(0, len(rows), 12):
            group = rows[i : i + 12]
            n = len(group)
            fig = Figure(figsize=(11, 1.6 + 0.56 * n))
            ax = fig.subplots()
            fig.subplots_adjust(
                left=0.035,
                right=0.97,
                top=1 - 0.99 / fig.get_figheight(),
                bottom=0.38 / fig.get_figheight(),
            )
            ax.set(xlim=(0, 1), ylim=(n - 0.5, -0.5))
            ax.axis("off")
            nav = "#18374A"
            blue = "#075F89"
            red = "#B25626"
            fig.text(
                0.035,
                1 - 0.16 / fig.get_figheight(),
                "等次数精修对照",
                weight="bold",
                size=16,
                color=nav,
                va="top",
            )
            fig.text(
                0.97,
                1 - 0.22 / fig.get_figheight(),
                "保留的 Rwp (%)",
                size=11,
                color=nav,
                ha="right",
                va="top",
            )
            for left, t in [
                (0, "样品"),
                (0.15, "内核"),
                (0.26, "轮数"),
                (0.34, "基准"),
                (0.45, "固定搜索"),
                (0.57, "云端 Agent"),
                (0.71, "固定 − 云端"),
                (0.845, "逐轮变化"),
            ]:
                ax.text(
                    left, -0.83, t, size=10.5, weight="bold", color=nav, va="center"
                )
            for j, (name, engine, fixed, ai) in enumerate(group):
                ax.axhline(j - 0.5, color="#D5E0E5", lw=0.7)
                gain = fixed[-1] - ai[-1]
                for left, txt, color in [
                    (0, name[:14], nav),
                    (0.15, engine, nav),
                    (0.26, str(len(ai) - 1), nav),
                    (0.34, f"{ai[0]:.3f}", nav),
                    (0.45, f"{fixed[-1]:.3f}", red),
                    (0.57, f"{ai[-1]:.3f}", blue),
                    (0.71, f"{gain:+.3f}" if abs(gain) > 0.0005 else "0.000", nav),
                ]:
                    ax.text(left, j, txt, size=10.6, color=color, va="center")
                for data, c, ls in [(fixed, red, "-"), (ai, blue, "--")]:
                    x = np.linspace(0.846, 0.996, len(data))
                    y = (
                        j
                        - 0.27
                        + 0.54
                        * (ai[0] - np.array(data))
                        / max(0.10, ai[0] - min(ai[-1], fixed[-1]))
                    )
                    ax.plot(x, y, ls, color=c, lw=1.5, marker="o", ms=2)
            fig.text(
                0.035,
                0.12 / fig.get_figheight(),
                "差值单位为百分点。正值表示云端结果更低。各行曲线按本组降幅缩放，含起始基准。",
                size=9,
                color=nav,
            )
            pdf.savefig(fig)
            if not i:
                fig.savefig(root / "benchmark.png", dpi=155)
