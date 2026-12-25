"""Controls shared by old projects and new agent runs."""
import json
from pathlib import Path
import streamlit as st
from xrdpilot import codex_cli, providers

PROFILES = {
    "resolution": "高斯展宽 · U + V + W",
    "instrument_width": "高斯展宽 · U + W",
    "lorentz": "洛伦兹展宽 · X + Y",
    "size_width": "尺寸展宽 + W",
    "caglioti": "角度展宽 + U + V + W",
    "standard": "标准 · 角度展宽",
    "fixed": "固定峰形",
    "width": "角度展宽 + W",
    "strain": "角度展宽 + U",
    "gaussian": "角度展宽 + U + W",
    "shape": "角度展宽 + W + 洛伦兹项",
}
PROVIDERS = {
    "codex": "个人 Codex CLI",
    "api": "远程模型 API",
    "fixed": "固定搜索（等轮数）",
    "local": "固定规则（无模型）",
}


def change_account(sign_in):
    # Run before the editor is redrawn so file upload widgets stay mounted.
    st.session_state.pop("send_codex", None)
    try:
        if sign_in:
            with st.spinner("请在本机浏览器中完成登录…"):
                if codex_cli.login(interactive=False):
                    st.session_state[
                        "account_error"
                    ] = "登录未完成，可在终端运行 xrdpilot login --device-auth"
        else:
            codex_cli.logout()
    except RuntimeError as exc:
        st.session_state["account_error"] = str(exc)


def codex_account():
    try:
        ready = codex_cli.logged_in()
        with st.container(horizontal=True, vertical_alignment="center", key="account"):
            if ready:
                st.markdown(":material/check_circle: 个人账号已登录", width="content")
                st.button(
                    "退出登录",
                    type="tertiary",
                    key="codex_logout",
                    on_click=change_account,
                    args=(False,),
                )
            else:
                st.button(
                    "登录 Codex",
                    icon=":material/login:",
                    key="codex_login",
                    on_click=change_account,
                    args=(True,),
                )
                st.button("刷新状态", type="tertiary", key="codex_refresh")
        return st.session_state.pop("account_error", "" if ready else "请先登录个人 Codex 账号")
    except RuntimeError as exc:
        return str(exc)


def controls(auto, defaults, selected=None):
    if not auto:
        profile = st.selectbox(
            "峰形",
            list(PROFILES),
            index=list(PROFILES).index("standard"),
            format_func=PROFILES.get,
        )
        with st.container(horizontal=True, gap="medium"):
            cell = st.checkbox("晶胞", True)
            zero = st.checkbox("零点", True)
        with st.expander("结构与取向"):
            oxygen = st.checkbox("一般位置氧坐标")
            axial = st.checkbox("重元素特殊位置 z 坐标")
            texture = st.checkbox("择优取向 [001]")
        linear = st.checkbox("等距分段线性背景")
        with st.expander("仪器选项"):
            doublet = st.checkbox("Cu Kα₁ + Kα₂")
            angular = st.checkbox("经验角度响应")
            st.caption("双线固定强度比 2∶1。请依据仪器设置核实后再使用。")
        return (
            dict(
                options=dict(
                    profile=profile,
                    cell=cell,
                    zero=zero,
                    oxygen=oxygen,
                    axial=axial,
                    linear=linear,
                    texture=texture,
                    doublet=doublet,
                    geometry="angular" if angular else "standard",
                )
            ),
            "",
        )
    kind = st.selectbox("优化策略", list(PROVIDERS), format_func=PROVIDERS.get)
    provider = None
    pending = ""
    if kind == "fixed":
        provider = {"kind": "fixed"}
        st.caption("按预设顺序试算。选择相同基准、候选结构和轮数与云端策略对照。")
    elif kind == "local":
        st.caption("本机按固定顺序试算，根据差谱筛相。无需登录。")
    else:
        provider = {"kind": kind}
        if kind == "codex":
            pending = codex_account()
            if pending:
                with st.expander("安装与终端登录"):
                    st.caption("在运行工作台的电脑上安装独立的 Codex CLI。登录后刷新状态。")
                    st.code(
                        "npm install -g @openai/codex\nxrdpilot login\nxrdpilot login --status",
                        language="shell",
                    )
                    st.caption("浏览器未自动打开时，可运行 xrdpilot login --device-auth。")
        if kind == "api":
            if not defaults.get("base", "").startswith("https://"):
                defaults = {}
            base = st.text_input(
                "远程 API 地址", defaults.get("base", ""), placeholder="https://…/v1"
            )
            provider.update(
                base=base.strip(),
                key=st.text_input(
                    "API Key", type="password", help="密钥仅用于当前服务", key="auth_" + base
                ),
            )
        with st.expander("模型与精修偏好", expanded=kind == "api"):
            provider["model"] = st.text_input(
                "模型名称",
                placeholder="默认模型" if kind == "codex" else "必填",
                value=defaults.get("model", "") if kind == "api" else "",
            ).strip()
            provider["instruction"] = st.text_area(
                "精修偏好", max_chars=800, placeholder="例如，优先试算峰宽与背景。"
            )
        if kind == "api":
            if not all(provider[k] for k in ("model", "base", "key")):
                pending = "请填写 API 地址、密钥和模型名称"
            else:
                try:
                    providers.require_cloud(provider)
                except ValueError:
                    pending = "请填写有效的远程 HTTPS 地址"
    with st.expander("试算轮数与物相筛选"):
        budget = (
            st.slider("反馈轮数上限", 1, 20, 6) if provider else st.slider("参数方案上限", 1, 7, 5)
        )
        limit = st.slider("新增物相试算上限", 0, 12, 3)
        if provider:
            exact = kind == "fixed" or st.checkbox("用满试算轮数", help="关闭提前结束。失败和回退也计入预算。")
            extras = {
                "exact": exact,
                "patience": 4 if exact else st.slider("连续未改善时停止（轮）", 1, 10, 4),
            }
            if selected and len(selected) == 1:
                seeds = [
                    p.parent
                    for p in sorted(Path("runs").glob("*/*/result.json"))
                    if p.parent.name == selected[0]
                    or p.parent.name.endswith("-" + selected[0])
                ]
                if seeds:
                    seed = st.selectbox(
                        "基准工程",
                        [None, *seeds],
                        format_func=lambda s: str(s.relative_to("runs"))
                        if s
                        else "从上传数据开始",
                    )
                    if seed:
                        extras["seed"] = seed
                        if selected == ["fullprof"] and json.loads(
                            (seed / "job.json").read_text()
                        )["options"].get("fixed_last"):
                            extras["split_tail"] = st.checkbox(
                                "仅比较末相晶胞、取向和峰宽", help="限 15 轮，其他物相延续已有精修设置。"
                            )
                        st.caption("按原顺序上传基准所用的原谱和全部 CIF。将复核文件和 Rwp，并沿用原背景及峰形。")
        else:
            extras = {
                "instrument": st.checkbox(
                    "附加仪器响应对照", help="试算经验角度响应及适用的 Cu 双线模型。独立记录，不替换主结果。"
                )
            }
    return (
        dict(
            agent_settings=dict(
                provider=provider,
                budget=budget,
                max_candidates=limit,
                **extras,
            )
        ),
        pending,
    )


def consent(options):
    provider = options.get("agent_settings", {}).get("provider") or {}
    kind = provider.get("kind")
    if kind not in {"codex", "api"}:
        return True
    target = "个人账号的 Codex 服务" if kind == "codex" else "所选 API"
    return st.checkbox(
        f"同意向{target}发送精修摘要和偏好",
        help="每轮发送分段残差占比及峰形分类计数、参数变化摘要、相对改善、"
        "候选匹配数、试算判定和精修偏好。原始谱、峰位、CIF 和绝对 Rwp 留在本机。",
        key="send_" + kind + provider.get("base", ""),
    )


def show_audit(folder, engine):
    file = folder / "audit.json"
    if not file.exists():
        st.caption("当前为手动精修或早期工程，未生成策略记录。")
        return
    a = json.loads(file.read_text())
    st.caption(
        (
            PROVIDERS[a["provider"]]
            if a.get("mode") == "feedback"
            else "历史方案 · " + a["provider"]
        )
        + "  ·  选中方案 "
        + a["selected"]
    )
    if a.get("mode") == "feedback":
        rounds = a["rounds"]
        ml, mr = st.columns(2)
        ml.metric("基准 Rwp", f"{a['baseline']:.3f}%")
        mr.metric(
            "保留 Rwp",
            f"{a['final']:.3f}%",
            f"{a['final']-a['baseline']:+.3f} 个百分点",
            delta_color="inverse",
        )
        st.caption(
            f"已试算 {len(rounds)} 轮，采纳 {sum(t['accepted'] for t in rounds)} 轮 · {a['stop']}"
        )
        st.line_chart(
            {
                "轮次": list(range(len(rounds) + 1)),
                "保留值": [a["baseline"]] + [t["best"] for t in rounds],
                "试算值": [a["baseline"]] + [t["trial_Rwp"] for t in rounds],
            },
            x="轮次",
            height=230,
        )
        if rounds:
            trial_id = st.selectbox(
                "查看本轮决策",
                list(range(1, len(rounds) + 1)),
                key="round-" + engine + "-" + str(folder),
            )
            t = rounds[trial_id - 1]
            row = a["trials"][trial_id]
            st.text(
                t["action"]
                + "   ·   "
                + ("采纳" if t["accepted"] else "回退")
                + "   ·   "
                + t["reason"]
            )
            if t.get("diagnosis"):
                st.caption(
                    "本轮判断 · "
                    + providers.DIAGNOSES[t["diagnosis"]]
                    + (" · " + row["candidate"] if row.get("candidate") else "")
                )
            if t.get("feedback", {}).get("evidence"):
                with st.expander("决策前的峰形证据"):
                    st.dataframe(
                        [
                            dict(
                                区间=band,
                                独立正峰=d["isolated"],
                                宽峰=d["broad"],
                                峰位偏移=d["shift"],
                                峰宽失配=d["width"],
                                慢变占比=f'{d["slow"]}%',
                            )
                            for band, d in zip(
                                ("低角", "中角", "高角"), t["feedback"]["evidence"]
                            )
                        ],
                        hide_index=True,
                    )
                    if t["feedback"]["candidates"]:
                        st.json(t["feedback"]["candidates"])
            if row["reasons"]:
                st.caption(" / ".join(row["reasons"]))
            with st.expander("本轮差谱与参数变化"):
                if row.get("windows"):
                    st.dataframe(row["windows"], hide_index=True)
                st.json(row.get("changes", {}), expanded=False)
        if a.get("stop_reason"):
            st.text(a["stop_reason"])
    else:
        legacy_metrics(a)
    screening(a, file, folder, engine)


def legacy_metrics(a):
    metrics = st.columns(3)
    for col, title, key in zip(
        metrics, ["基准 Rwp", "参数优化后", "物相筛选后"], ["baseline", "after_parameters", "final"]
    ):
        col.metric(title, f"{a[key]:.3f}%")
    if a.get("decision"):
        st.caption("模型建议  ·  " + a.get("model", "") + "  /  以实际试算为准")
        st.text(" → ".join(a["decision"]["actions"]))
        with st.expander("模型原始说明 · 未经验证"):
            st.text(a["decision"]["reason"])


def screening(a, file, folder, engine):
    if a.get("screen"):
        st.write("物相筛选")
        st.dataframe(
            [
                {
                    "编号": item["id"],
                    "候选结构": item["file"],
                    "评分": round(item["score"], 2),
                    "匹配的 2θ (°)": ", ".join(map(str, item["hits"])) or "—",
                    "筛选": item.get("error")
                    or (
                        "选中 · 待核实"
                        if a["selected"] == "phase_" + item["id"]
                        or a.get("added_phase") == item["file"]
                        else "缺少强反射"
                        if item.get("strong") == 0 and len(item["hits"]) >= 2
                        else "不足两条反射"
                        if len(item["hits"]) < 2
                        else "已试算"
                        if any(t.get("candidate") == item["file"] for t in a["trials"])
                        else "预算外"
                    ),
                }
                for item in a["screen"]
            ],
            hide_index=True,
            width="stretch",
        )
        st.caption("评分用于安排试算顺序。选中的物相仍需结合独立反射与化学证据核实。")

    def table(diagnostic):
        rows = []
        for t in a["trials"]:
            if t["diagnostic"] != diagnostic:
                continue
            state = (
                "选中"
                if t["action"] == a["selected"]
                else "通过"
                if t["accepted"]
                else "淘汰"
            )
            rows.append(
                {
                    "方案": t["action"]
                    if a.get("rounds")
                    else t.get("candidate", t["action"]),
                    "比较基准": t.get("parent", "—"),
                    "背景项": t["coeffs"],
                    "Rwp (%)": round(t["Rwp"], 3) if "Rwp" in t else None,
                    "ΔBIC": t.get("delta_BIC"),
                    "判定": state,
                    "原因": " / ".join(t["reasons"]),
                }
            )
        if rows:
            st.dataframe(rows, hide_index=True, width="stretch")

    st.write("参数与物相试算")
    table(False)
    if any(t["diagnostic"] for t in a["trials"]):
        with st.expander("仪器响应对照 · 未计入主结果"):
            st.caption("角度响应和双线试算改变仪器假设。采用前需核对实际光路及 Kα₂ 处理。")
            if a.get("conditional"):
                alt = a["conditional"]
                st.text(f"对照 Rwp = {alt['Rwp']:.3f}%   ·   {alt['trial']}")
                st.json(alt["options"], expanded=False)
            table(True)
    st.download_button(
        "下载策略记录", file.read_bytes(), folder.name + "-audit.json", key="audit-" + engine
    )
