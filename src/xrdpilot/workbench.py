"""Interactive views of verified results. Exported figures use figures.py."""
from html import escape
import json
from pathlib import Path

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from xrdpilot.figures import LABEL, load, ticks


PHASES = ("#249d9b", "#db913b", "#9874ce", "#c5598d", "#739646", "#608bda")
TRACES = {
    "观测": "#8495a7",
    "计算": "#ec684c",
    "背景": "#919295",
    "差谱": "#388ed4",
}
WARNINGS = {
    "Profile parameter reset during iteration; check engine.log": "峰形参数曾重置，请核对日志",
    "Width warning during iteration": "峰宽异常",
    "Convergence not confirmed": "未确认收敛",
    "Negative background": "背景出现负值",
    "Cell drift > 2.5%": "晶胞偏移超过 2.5%",
    "Inspect residuals and phase model": "请复核残差与物相",
}


def stylesheet():
    st.html(Path(__file__).with_name("workbench.css"))


def profile(folder, result, colors):
    data = np.loadtxt(folder / "profile.csv", delimiter=",", skiprows=1).T
    job_file = folder / "job.json"
    job = json.loads(job_file.read_text()) if job_file.exists() else None
    return spectrum(data, job, result, colors)


def spectrum(data, job=None, result=None, colors=None):
    x, obs, calc, bg, diff = data
    # Use the same normalization and difference offset as the Matplotlib export.
    y, c, b, d = np.array([obs, calc, bg, diff]) * 100 / obs.max()
    offset = min(0, b.min(), c.min()) - max(0, d.max()) - 8
    data = pd.DataFrame(
        {
            "angle": x,
            "obs": y,
            "calc": c,
            "bg": b,
            "diff": d + offset,
            "observed": obs,
            "calculated": calc,
            "residual": diff,
        }
    )
    theta = alt.X(
        "angle:Q",
        title="2θ (°)",
        scale=alt.Scale(domain=[x[0], x[-1]]),
        axis=alt.Axis(grid=False, tickCount=8),
    )
    base = alt.Chart(data).encode(x=theta)

    def intensity(field):
        return alt.Y(
            field + ":Q",
            title="相对强度 (%)",
            axis=alt.Axis(values=[0, 50, 100]),
            scale=alt.Scale(nice=False, padding=6),
        )

    layers = [
        base.mark_point(size=8, strokeWidth=0.9, color=TRACES["观测"], clip=True).encode(
            y=intensity("obs"),
            tooltip=[
                alt.Tooltip("angle:Q", title="2θ (°)", format=".3f"),
                alt.Tooltip("observed:Q", title="观测", format=".2f"),
                alt.Tooltip("calculated:Q", title="计算", format=".2f"),
                alt.Tooltip("residual:Q", title="差值", format=".2f"),
            ],
        ),
        base.mark_line(color=TRACES["计算"], strokeWidth=1.35, clip=True).encode(
            y=intensity("calc")
        ),
        base.mark_line(
            color=TRACES["背景"], strokeDash=[4, 3], strokeWidth=1, clip=True
        ).encode(y=intensity("bg")),
        base.mark_line(color=TRACES["差谱"], strokeWidth=1, clip=True).encode(
            y=intensity("diff")
        ),
    ]
    if job:
        for i, (phase, model) in enumerate(zip(result["phases"], job["phases"])):
            refs = ticks(model, phase["cell"], job["wavelength"], x[0], x[-1])
            if len(refs):
                marks = pd.DataFrame(
                    {"angle": refs, "track": offset + d.min() - 10 * (i + 1)}
                )
                layers.append(
                    alt.Chart(marks)
                    .mark_tick(
                        color=colors[phase["source"]],
                        orient="vertical",
                        size=7,
                        thickness=1.25,
                        opacity=1,
                        clip=True,
                    )
                    .encode(x=theta, y=intensity("track"))
                )
    return (
        alt.layer(*layers)
        .configure_axis(
            labelFont="Source Han Sans CN",
            titleFont="Source Han Sans CN",
            labelFontSize=11,
            titleFontSize=12,
            titleFontWeight=400,
            titlePadding=5,
            gridOpacity=0.45,
        )
        .configure_view(stroke=None)
        .interactive(bind_y=False)
    )


def phase_table(results, colors):
    by_engine = {e: {p["source"]: p for p in r["phases"]} for e, r in results.items()}
    headings = "".join(f'<th colspan="2">{LABEL[e]}</th>' for e in results)
    units = '<th>a (Å)</th><th title="所选晶相间归一化的质量分数">wt.%</th>' * len(results)
    rows = []
    for source, color in colors.items():
        name = escape(Path(source).stem)
        cells = [
            f'<th scope="row" title="{escape(source)}">'
            f'<i style="background:{color}"></i>{name}</th>'
        ]
        for phases in by_engine.values():
            p = phases.get(source)
            if not p:
                cells.append("<td>—</td><td>—</td>")
                continue
            sigma = p.get("a_esd")
            tip = f"σ(a) = {sigma:.5g} Å" if sigma is not None else "σ(a) 未提供"
            cells.append(
                f'<td title="{tip}">{p["cell"][0]:.5f}</td>'
                f'<td>{p["wt_percent"]:.2f}</td>'
            )
        rows.append("<tr>" + "".join(cells) + "</tr>")
    st.html(
        '<div class="pilot-table"><table aria-label="各晶相的晶格常数和相对质量分数">'
        f'<thead><tr><th rowspan="2">物相</th>{headings}</tr><tr>{units}</tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )


def phase_colors(results):
    colors = {}
    for r in results:
        for phase in r["phases"]:
            colors.setdefault(phase["source"], PHASES[len(colors) % len(PHASES)])
    return colors


def legend():
    legend = "".join(
        f'<span><i style="border-color:{color}"></i>{label}</span>'
        for label, color in TRACES.items()
    )
    return f'<div class="pilot-legend">{legend}</div>'


def comparison(paths):
    results = {e: load(path) for e, path in paths.items()}
    colors = phase_colors(results.values())
    st.html(legend())
    with st.container(key="comparison"):
        for col, (e, result) in zip(st.columns(len(results)), results.items()):
            with col:
                st.html(
                    f'<div class="pilot-score"><strong>{LABEL[e]}</strong>'
                    f'<span>Rwp <b>{result["Rwp"]:.2f}%</b></span>'
                    f'<span>Rp <b>{result["Rp"]:.2f}%</b></span></div>'
                )
                st.altair_chart(
                    profile(paths[e], result, colors),
                    width="stretch",
                    height=225 if len(results) > 1 else 330,
                )
    phase_table(results, colors)
    for e, result in results.items():
        notices = [
            WARNINGS.get(w, w)
            for w in result["warnings"]
            if w != "Model-relative crystalline fractions only"
        ]
        if not result["converged"] and "未确认收敛" not in notices:
            notices.append("未确认收敛")
        if notices:
            st.html(
                f'<div class="pilot-warning">{LABEL[e]}　{escape("，".join(notices))}</div>'
            )
