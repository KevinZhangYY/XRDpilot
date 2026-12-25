"""Local Streamlit workbench with opt-in model planning."""
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import tomllib

import streamlit as st
from xrdpilot import pattern, workflow, diagnostics, structure
from xrdpilot.controls import consent, controls, show_audit
from xrdpilot.workbench import comparison, stylesheet
from xrdpilot.live import LiveView
from xrdpilot.figures import load, LABEL

st.set_page_config(page_title="XRDpilot · 精修工作台", page_icon="◈", layout="wide")
stylesheet()

FORMATS = ["raw", "xy", "txt", "csv", "dat", "xye", "ras", "xrdml", "xml"]
CONFIG = Path("pilot.local.toml")
NEW, RESULTS = "新建精修", "项目与结果"


def local_upload(file, dest):
    path = dest / Path(file.name).name
    if path.exists() or path.name.startswith("."):
        raise ValueError("文件名重复或不可见，请重命名后再上传")
    path.write_bytes(file.getvalue())
    return path


def upload_section(title, hint):
    st.html(f'<div class="file-label"><b>{title}</b><span>{hint}</span></div>')


def uploads(folder, auto):
    st.html('<h2 class="pilot-section">导入文件</h2>')
    upload_section("衍射谱", "必填 · 单个文件")
    raw = st.file_uploader(
        "衍射谱",
        type=FORMATS,
        key="scan",
        label_visibility="collapsed",
    )
    if not raw:
        st.caption("支持 " + "、".join(t.upper() for t in FORMATS))
    upload_section("初始物相 CIF", "必填 · 至少一个文件")
    cifs = st.file_uploader(
        "初始物相 CIF",
        type=["cif"],
        accept_multiple_files=True,
        key="initial",
        label_visibility="collapsed",
    )
    if auto:
        with st.expander("添加候选物相 CIF（可选）", icon=":material/add:"):
            st.caption("仅上传需要试加的物相，留空时只优化初始物相。")
            others = st.file_uploader(
                "候选物相 CIF",
                type=["cif"],
                accept_multiple_files=True,
                key="candidates",
                label_visibility="collapsed",
            )
    else:
        others = []

    # Report input errors here, before launching an engine or requesting a plan.
    try:
        scan = None
        if raw:
            scan = local_upload(raw, folder)
            x, y = pattern.read(scan)
        phases = []
        for i, cif in enumerate(cifs, 1):
            path = local_upload(cif, folder)
            try:
                structure.phase(path, i)
            except (ValueError, RuntimeError) as exc:
                raise ValueError(f"{path.name} 无法读取晶体结构，请检查晶胞、空间群和原子坐标。") from exc
            phases.append(path)
        candidates = [local_upload(c, folder) for c in others]
    except Exception as exc:
        st.error(str(exc))
        return None, "请检查上传的文件"
    if scan:
        with st.expander("预览衍射谱", expanded=True):
            st.line_chart({"2θ (°)": x, "强度": y}, x="2θ (°)", height=155)
    missing = []
    if not raw:
        missing.append("衍射谱")
    if not cifs:
        missing.append("初始物相 CIF")
    return (scan, phases, candidates), "请上传" + "和".join(missing) if missing else ""


def settings_panel():
    config_error = ""
    try:
        cfg = (
            tomllib.loads(CONFIG.read_text(encoding="utf-8"))
            if CONFIG.is_file()
            else {}
        )
    except (OSError, ValueError):
        cfg = {}
        config_error = "无法读取 pilot.local.toml，请检查文件格式和路径。"
    available = [
        e
        for e in LABEL
        if isinstance(cfg.get(e), dict)
        and Path(str(cfg[e].get("python" if e == "gsas2" else "exe", ""))).is_file()
    ]
    st.html('<h2 class="pilot-section">精修设置</h2>')
    mode = st.radio(
        "精修方式",
        ["自动精修", "手动精修"],
        horizontal=True,
        key="mode",
        label_visibility="collapsed",
    )
    auto = mode == "自动精修"
    with st.container(horizontal=True, vertical_alignment="center", key="engines"):
        st.html('<div class="engine-label">计算内核</div>', width="content")
        selected = [
            e
            for e, label in LABEL.items()
            if st.checkbox(label, e in available, key="engine_" + e)
        ]
    kwargs, pending = controls(auto, cfg.get("api", {}), selected)
    with st.expander("波长与背景"):
        lam = st.number_input(
            "单色波长 (Å)", 0.11, 3.99, 1.5406, step=0.0001, format="%.5f"
        )
        coeffs = st.slider(
            "背景系数个数", 3, 48 if kwargs.get("options", {}).get("linear") else 24, 12
        )
    allowed = not pending and consent(kwargs)
    if config_error:
        pending = config_error
    elif not CONFIG.is_file():
        pending = "请在工作目录运行 xrdpilot init 并配置内核"
    elif not available:
        pending = "请在 pilot.local.toml 中配置至少一个可用内核"
    elif not selected:
        pending = "请选择至少一个计算内核"
    else:
        missing = [LABEL[e] for e in selected if e not in available]
        if missing:
            pending = f"请配置{'、'.join(missing)} 的程序路径，或取消勾选"
    if pending:
        st.warning(pending)
    elif not allowed:
        pending = "请确认是否同意发送精修摘要和偏好"
    return (
        auto,
        dict(engines=selected, wavelength=lam, coeffs=coeffs, **kwargs),
        pending,
    )


def new_run(folder, active):
    live = st.empty()
    with st.container(key="setup"):
        left, right = st.columns([1.1, 1], gap="large")
        with right:
            auto, args, pending = settings_panel()
        with left:
            inputs, missing = uploads(folder, auto)
    problem = missing or pending
    with st.container(
        key="runbar",
        horizontal=True,
        vertical_alignment="center",
        horizontal_alignment="distribute",
    ):
        if problem:
            st.caption(problem)
        else:
            st.markdown(":material/check_circle: 可以开始精修")
        start = st.button(
            "开始精修", icon=":material/play_arrow:", type="primary", disabled=bool(problem)
        )
    if not (start and active and not problem):
        return
    scan, phases, candidates = inputs
    project = workflow.project()
    with live.container():
        busy = st.empty()
        busy.html('<div class="pilot-running"></div>')
        view = LiveView(scan.stem, args.get("agent_settings"))
    try:
        done, errors = workflow.refine(
            project,
            scan,
            phases,
            candidates=candidates,
            progress=lambda _: None,
            on_event=view,
            **args,
        )
    except Exception as exc:
        st.error(str(exc))
        return
    finally:
        busy.empty()
    if done:
        st.session_state["completed"] = (project.name, errors)
        st.rerun()
    for eng, err in errors.items():
        st.error(LABEL[eng] + " · " + err)


def project_catalog():
    """Human-readable labels for timestamped runs, without renaming any files."""
    entries = []
    for path in Path("runs").glob("*"):
        results = list(path.glob("*/result.json"))
        if not results:
            continue
        modified = max(f.stat().st_mtime for f in results)
        try:
            when = datetime.strptime(path.name, "%Y%m%d-%H%M%S-%f")
        except ValueError:
            when = datetime.fromtimestamp(modified)
            title = path.name
        else:
            title = next(
                (
                    p.stem
                    for p in (path / "inputs").glob("*")
                    if p.suffix.lower()[1:] in FORMATS
                ),
                path.name,
            )
        entries.append((modified, path.name, f"{title}　{when:%Y-%m-%d %H:%M:%S}"))
    return {name: label for _, name, label in sorted(entries, reverse=True)}


def results_view():
    projects = project_catalog()
    if not projects:
        st.info("还没有精修结果。请先在「新建精修」中完成一次精修。")
        return
    if "project" not in st.session_state and st.session_state.get("viewed") in projects:
        st.session_state["project"] = st.session_state["viewed"]
    with st.container(key="selection"):
        project_box, sample_box = st.columns([3, 2])
        chosen = project_box.selectbox(
            "本地项目",
            list(projects),
            index=None,
            placeholder="按项目、样品或日期查找",
            format_func=projects.get,
            key="project",
        )
    st.session_state["viewed"] = chosen
    if not chosen:
        with st.container(key="recent"):
            st.caption("最近项目")
            for name in list(projects)[:6]:
                st.button(
                    projects[name],
                    key="open_" + name,
                    type="tertiary",
                    icon=":material/folder_open:",
                    width="stretch",
                    on_click=st.session_state.update,
                    kwargs={"project": name},
                )
        return
    if chosen == st.session_state.get("last_run"):
        for eng, err in st.session_state.get("run_errors", {}).items():
            st.error(LABEL[eng] + " · " + err)
    root = Path("runs") / chosen
    groups = {}
    for file in sorted(root.glob("*/result.json")):
        row = load(file.parent)
        groups.setdefault(row["sample"], {})[row["engine"]] = file.parent
    samples = sorted(
        groups,
        key=lambda s: int(s[:-3]) if s.endswith("min") and s[:-3].isdigit() else 99999,
    )
    sample = sample_box.selectbox("样品", samples)
    paths = groups[sample]
    engines = [e for e in LABEL if e in paths]
    tabs = st.tabs(["内核对比", "Agent 记录", "残差诊断", "工程与导出"])
    with tabs[0]:
        comparison({e: paths[e] for e in engines})

    with tabs[1]:
        for e in engines:
            st.subheader(LABEL[e])
            show_audit(paths[e], e)
    with tabs[2]:
        st.caption("按加权残差平方和排序，窗口宽约 0.5°。正值表示计算强度偏低。")
        for e in engines:
            st.subheader(LABEL[e])
            st.dataframe(diagnostics.residuals(paths[e]), hide_index=True)
            with st.expander("残差峰 · " + LABEL[e]):
                evidence = diagnostics.peaks(paths[e])
                classes = {
                    "shift": "峰位偏移",
                    "width": "峰宽失配",
                    "broad": "宽残差",
                    "host": "主峰邻域",
                    "isolated": "独立正峰",
                    "other": "其他",
                }
                st.caption("峰宽为加权差谱半突出度处的宽度。独立正峰需结合候选反射和试算判断。")
                st.dataframe(
                    [
                        {
                            "2θ (°)": evt["angle"],
                            "宽度 (°)": evt["width"],
                            "方向": "正" if evt["sign"] > 0 else "负",
                            "突出度": evt["prominence"],
                            "形状": classes[evt["kind"]],
                        }
                        for evt in evidence["events"]
                    ],
                    hide_index=True,
                )
            with st.expander("精修历史 · " + LABEL[e]):
                st.dataframe(load(paths[e])["history"], hide_index=True)
    with tabs[3]:
        for e in engines:
            st.subheader(LABEL[e])
            folder = paths[e]
            for col, name in zip(
                st.columns(4), ["plot.pdf", "plot.png", "profile.csv", "result.json"]
            ):
                if (folder / name).is_file():
                    col.download_button(
                        name,
                        (folder / name).read_bytes(),
                        f"{sample}-{e}-{name}",
                        key=e + name,
                    )
            st.download_button(
                "保存工程 · " + LABEL[e], workflow.archive(folder), f"{sample}-{e}.zip"
            )
        for name in (
            "summary.csv",
            "comparison.pdf",
            "optimization.csv",
            "rounds.csv",
            "feedback.pdf",
            "benchmark.pdf",
            "benchmark.csv",
            "residual_peaks.csv",
        ):
            if (root / name).is_file():
                st.download_button("全部样品 · " + name, (root / name).read_bytes(), name)


# A new project opens exactly once after a successful run. A fresh session
# always starts in the editor, even if this directory already has results.
if "completed" in st.session_state:
    project_name, errors = st.session_state.pop("completed")
    st.session_state.update(
        page=RESULTS, project=project_name, last_run=project_name, run_errors=errors
    )
st.html('<div class="pilot-brand"><span aria-hidden="true"></span>XRDpilot</div>')
editor, history = st.tabs([NEW, RESULTS], key="page", on_change="rerun")
# Keep file widgets mounted while the user looks up another project.
with editor, TemporaryDirectory() as tmp:
    new_run(Path(tmp), editor.open)
if history.open:
    with history:
        results_view()
