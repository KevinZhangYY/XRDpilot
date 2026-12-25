"""A single live view for the active engine, updated on the Streamlit thread."""
from html import escape

import altair as alt
import pandas as pd
import streamlit as st

from . import workbench
from .controls import PROFILES
from .figures import LABEL, load
from .providers import DIAGNOSES


STAGES = {
    "scale_background": "标度与背景",
    "cell_zero": "晶胞与零点",
    "profile": "峰形",
    "texture": "择优取向",
    "coordinates": "原子坐标",
}
ACTIONS = {
    **PROFILES,
    "baseline": "基准精修",
    "linear_medium": "分段线性背景",
    "linear_fine": "加密背景节点",
    "background": "多项式背景",
    "axial": "重元素 z 坐标",
    "oxygen": "氧原子坐标",
    "texture": "择优取向",
    "unlock": "放开末相约束",
    "angular": "角度响应",
    "doublet": "Cu 双线",
    "doublet_width": "Cu 双线与峰宽",
    "combined": "角度响应与 Cu 双线",
    "stop": "结束试算",
}


def action_label(event):
    name = event.action.removeprefix("diagnostic_")
    if name.startswith("phase_"):
        return "试加 " + (event.candidate or name[6:])
    if name.startswith("tail_"):
        return "末相 · " + " + ".join(
            {"cell": "晶胞", "texture": "取向"}.get(k, k) for k in name.split("_")[1:]
        )
    return ACTIONS.get(name, name)


def trend(points, axis):
    """The retained line carries through rollbacks. Missing trials have no mark."""
    frame = pd.DataFrame(points, columns=["step", "value", "trial", "label"])
    steps = list(frame.step)
    ticks = steps[:: max(1, (len(steps) + 6) // 7)]
    if ticks[-1] != steps[-1]:
        ticks.append(steps[-1])
    # Do not magnify roundoff into a full-height change or repeat tick labels.
    values = [v for _, best, trial, _ in points for v in (best, trial) if v is not None]
    low, high = min(values), max(values)
    center = (low + high) / 2
    radius = max(0.025, (high - low) / 2)
    scale = alt.Scale(
        domain=[max(0, center - radius), center + radius], zero=False, padding=12
    )
    x = alt.X(
        "step:Q",
        title=axis,
        axis=alt.Axis(grid=False, values=ticks, format="d"),
        scale=alt.Scale(
            domain=[steps[0], max(steps[0] + 1, steps[-1])], nice=False, padding=8
        ),
    )
    base = alt.Chart(frame).encode(x=x)

    def y(field):
        return alt.Y(
            field + ":Q",
            title=None,
            scale=scale,
            axis=alt.Axis(tickCount=5, format=".3~f"),
        )

    label = alt.Tooltip("label:N", title="方案" if axis == "轮次" else "阶段")
    line = base.mark_line(
        color="#219f98", strokeWidth=2.2, point={"color": "#219f98", "filled": True}
    ).encode(
        y=y("value"),
        tooltip=[label, alt.Tooltip("value:Q", title="Rwp (%)", format=".5f")],
    )
    trial = (
        base.transform_filter("isValid(datum.trial)")
        .mark_point(
            color="#db913b",
            size=92,
            strokeWidth=1.8,
            opacity=1,
        )
        .encode(
            y=y("trial"),
            tooltip=[
                label,
                alt.Tooltip("trial:Q", title="试算 (%)", format=".5f"),
                alt.Tooltip("value:Q", title="保留 (%)", format=".5f"),
            ],
        )
    )
    return (
        (line + trial)
        .configure_axis(
            labelFont="Source Han Sans CN",
            titleFont="Source Han Sans CN",
            titleFontWeight=400,
            labelFontSize=11,
            titleFontSize=12,
            gridOpacity=0.4,
        )
        .configure_view(stroke=None)
    )


def percent(value):
    return "—" if value is None else f"{value:.3f}%"


def decision_row(event):
    outcome = event.outcome or ("停止" if event.stage == "stop" else "试算中")
    diagnosis = DIAGNOSES.get(event.diagnosis, "")
    detail = (
        " · ".join(filter(None, [diagnosis, event.reason]))
        if event.diagnosis != "fixed"
        else ""
    )
    warning = ""
    if event.issues:
        issue = event.issues[0]
        if issue.startswith("Check weights or grid"):
            issue = "内核与复算的 Rwp 不一致"
        elif outcome == "失败":
            issue = "内核运行或结果校验失败"
        if len(event.issues) > 1:
            issue += f"等 {len(event.issues)} 项"
        warning = f'<div class="pilot-warning" title="{escape(" / ".join(event.issues))}">{escape(issue)}</div>'
    return (
        f"<tr><td>{event.number}</td><td>{escape(action_label(event))}</td>"
        f"<td>{escape(detail)}{warning}</td>"
        f"<td>{percent(event.trial)}</td><td>{percent(event.retained)}</td>"
        f'<td data-state="{outcome}">{outcome}</td></tr>'
    )


class LiveView:
    def __init__(self, sample, settings):
        self.sample = sample
        self.auto = settings is not None
        provider = (settings or {}).get("provider") or {}
        self.ai = provider.get("kind") in ("codex", "api")
        self.budget = settings["budget"] if provider else None
        self.completed = []
        self.header = st.empty()
        self.status = st.empty()
        with st.container(key="monitor"):
            left, right = st.columns([2, 1], gap="medium")
            self.title = left.empty()
            self.plot = left.empty()
            self.key = right.empty()
            self.chart = right.empty()
        self.history = st.empty()
        self.notice = st.empty()

    def __call__(self, event):
        try:
            self.update(event)
        except Exception:
            self.notice.warning("部分进度未能显示，计算仍会继续。")
            raise

    def update(self, e):
        stage = e.stage
        if stage == "start":
            self.rounds, self.stages, self.rows = [], [], {}
            self.last_folder = None
            self.stop = ""
            for slot in [self.plot, self.title, self.chart, self.key, self.history]:
                slot.empty()
            self.score(e)
            self.message("正在计算基准谱" if self.auto else "正在精修")
        elif stage in ("preview", "manual", "result"):
            self.score(e)
            self.draw(e)
            if e.number:
                self.record(e)
            self.message(
                f"正在精修 · 已完成{STAGES[e.action]}"
                if stage == "preview"
                else f"第 {e.number} 轮 · {e.outcome}"
                if e.number
                else "基准精修完成"
                if self.auto
                else "精修完成"
            )
        elif stage in ("planning", "decision", "stop"):
            count = f"{e.number} / {self.budget}" if self.budget else str(e.number)
            if stage == "planning":
                text = "AI 正在分析残差" if self.ai else "正在选择方案"
            else:
                self.record(e)
                text = "正在试算" if stage == "decision" else "AI 建议停止"
                text += " · " + action_label(e)
            self.message(f"第 {count} 轮　{text}")
        elif stage == "finish":
            self.stop = e.reason
        elif stage == "export":
            self.message(" · ".join(filter(None, [self.stop, "正在导出精修图"])))
        elif stage == "done":
            self.completed.append(f"{LABEL[e.engine]}　{percent(e.retained)}")
        elif stage == "error":
            self.completed.append(f"{LABEL[e.engine]} 未完成")
            self.message("精修中断")
        elif stage == "summary":
            self.message("正在汇总结果")

    def message(self, text):
        self.status.html(f'<div role="status" class="live-status">{escape(text)}</div>')

    def score(self, e):
        metrics = ""
        if e.stage == "preview":
            metrics = f"<span>阶段 Rwp <b>{percent(e.trial)}</b></span>"
        elif e.retained is not None:
            title = "保留 Rwp" if self.auto else "Rwp"
            metrics = f"<span>{title} <b>{percent(e.retained)}</b></span>"
            if e.number:
                baseline = self.rounds[0][1]
                metrics += (
                    f"<span>基准 <b>{percent(baseline)}</b></span>"
                    f"<span>较基准 <b>{e.retained-baseline:+.3f}</b> 个百分点</span>"
                )
        self.header.html(
            f'<div class="pilot-score live-score"><strong>{escape(self.sample)} · {LABEL[e.engine]}</strong>'
            f'{"　".join(self.completed)}{metrics}</div>'
        )

    def draw(self, e):
        chart_id = f"{e.engine}-{e.stage}-{e.number}-{e.action}"
        if e.stage == "preview":
            self.stages.append((len(self.stages) + 1, e.trial, None, STAGES[e.action]))
            points, axis = self.stages, "阶段"
            fit, label = workbench.spectrum(e.preview), "阶段预览"
        else:
            fit = None
            if e.folder != self.last_folder:
                r = load(e.folder)
                fit = workbench.profile(e.folder, r, workbench.phase_colors([r]))
                self.last_folder = e.folder
            label = "保留方案" if self.auto else "精修图"
            if e.stage == "manual":
                axis = "阶段" if e.engine == "gsas2" else "联合精修循环"
                points = [
                    (i, t["Rwp"], None, STAGES.get(t.get("stage"), f"循环 {i}"))
                    for i, t in enumerate(r["history"], 1)
                ]
            else:
                self.rounds.append(
                    (
                        e.number,
                        e.retained,
                        e.trial if e.number else None,
                        action_label(e),
                    )
                )
                points, axis = self.rounds, "轮次"
        if fit is not None:
            self.title.html(
                f'<div class="live-title"><b>{label}</b>{workbench.legend()}</div>'
            )
            self.plot.altair_chart(
                fit, width="stretch", height=264, key="profile-" + chart_id
            )
        legend = (
            '<span class="live-line">保留</span><span class="live-dot">试算</span>'
            if axis == "轮次"
            else ""
        )
        self.key.html(f'<div class="live-title"><b>Rwp (%)</b>{legend}</div>')
        self.chart.altair_chart(
            trend(points, axis), width="stretch", height=264, key="trend-" + chart_id
        )

    def record(self, e):
        self.rows[e.number] = decision_row(e)
        title = "AI 决策" if self.ai else "试算方案"
        self.history.html(
            '<div class="pilot-table live-log"><table><thead>'
            f"<tr><th>轮次</th><th>{title}</th><th>判断与依据</th>"
            "<th>试算 Rwp</th><th>保留 Rwp</th><th>状态</th></tr>"
            "</thead><tbody>"
            + "".join(reversed(self.rows.values()))
            + "</tbody></table></div>"
        )
