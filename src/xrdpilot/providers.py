"""Planners see a bounded numerical summary. Neither credentials nor prompts enter the audit."""
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import urlsplit
import requests

from . import codex_cli


def codex(prompt, shape, model):
    with tempfile.TemporaryDirectory(prefix="xrdpilot-") as tmp:
        dest = Path(tmp) / "plan.json"
        spec = Path(tmp) / "schema.json"
        spec.write_text(json.dumps(shape))
        cmd = [
            "--ephemeral",
            "--ignore-user-config",
            "--skip-git-repo-check",
            "--sandbox",
            "read-only",
            "--disable",
            "shell_tool",
            "--disable",
            "unified_exec",
            "--disable",
            "apps",
            "--disable",
            "plugins",
            "-c",
            'web_search="disabled"',
            "--output-schema",
            str(spec),
            "-o",
            str(dest),
        ]
        if model:
            cmd += ["--model=" + model]
        code = codex_cli.execute(cmd, prompt, tmp)
        if code or not dest.is_file():
            raise RuntimeError(f"Codex CLI 调用失败 ({code})，请检查登录状态、模型与网络")
        return dest.read_text()


def api(prompt, base, model, key):
    require_cloud(dict(kind="api", base=base))
    if not model or not key:
        raise ValueError("需要指定模型和 API Key")
    headers = {"Authorization": "Bearer " + key}
    with requests.Session() as session:
        session.trust_env = False
        response = session.post(
            base.rstrip("/") + "/chat/completions",
            headers=headers,
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"},
            },
            timeout=(8, 90),
            allow_redirects=False,
        )
        if response.status_code != 200:
            raise RuntimeError(f"模型 API 返回 HTTP {response.status_code}")
        return response.json()["choices"][0]["message"]["content"]


def require_cloud(provider):
    if not provider or provider.get("kind") not in {"api", "codex"}:
        raise ValueError("多轮反馈需要 Codex CLI 或远程 API")
    if provider["kind"] == "api":
        from ipaddress import ip_address

        base = provider.get("base") or ""
        parts = urlsplit(base)
        if (
            any(c.isspace() or c in ("@", chr(92)) for c in base)
            or parts.username
            or parts.query
            or parts.fragment
        ):
            raise ValueError("Invalid API base")
        host = (parts.hostname or "").lower().rstrip(".")
        if (
            parts.scheme != "https"
            or "." not in host
            or host.endswith((".local", ".localhost", ".internal", ".lan"))
        ):
            raise ValueError("多轮反馈需要远程 HTTPS 地址")
        try:
            address = ip_address(host)
        except ValueError:
            if all(p.isdigit() or p.startswith("0x") for p in host.split(".")):
                raise ValueError("Invalid API hostname")
            address = None
        if address and not address.is_global:
            raise ValueError("多轮反馈不接受本地 API")


DIAGNOSES = {
    "missing_phase": "缺相假设",
    "position": "峰位偏移",
    "width": "峰宽失配",
    "background": "宽背景",
    "intensity": "相对强度",
    "uncertain": "证据不足",
    "fixed": "固定顺序",
}


def next_steps(provider, states):
    """A single simultaneous decision per pattern, using only relative diagnostics."""
    require_cloud(provider)
    shape = {
        "type": "object",
        "additionalProperties": False,
        "required": list(states),
        "properties": {},
    }
    for key, state in states.items():
        shape["properties"][key] = {
            "type": "object",
            "additionalProperties": False,
            "required": ["action", "reason"],
            "properties": {
                "action": {"type": "string", "enum": state["allowed"]},
                "reason": {"type": "string"},
            },
        }
        if "evidence" in state:
            spec = shape["properties"][key]
            spec["required"].append("diagnosis")
            spec["properties"]["diagnosis"] = {
                "type": "string",
                "enum": [k for k in DIAGNOSES if k != "fixed"],
            }
    prompt = """你是粉末 XRD Rietveld 精修规划器。不得用工具。对每个独立任务只选择本轮一个 allowed 动作。
返回 JSON，键为每个任务编号，值为 {"action":"动作名","reason":"结合反馈的中文理由，限40字","diagnosis":"诊断代码"}。
诊断代码限 missing_phase、position、width、background、intensity、uncertain。missing_phase 仅可对应 phase_Cn，试加候选相时必须用该代码。证据不足可判 uncertain。每轮独立判断，不得虚构物相。
evidence 按低、中、高角分段。slow 为慢变差谱能量百分比，isolated 为独立正峰数，broad 为宽残差数，shift 为主峰两侧异号，width 为顶翼反号，host 为其余主峰邻域残差。候选由本机按实际峰位、半高宽和峰距匹配，bands 为三段匹配数，strong 为前三强线匹配数。可靠独立峰匹配应尽早试加。只有宽峰不能证明非晶或缺相。
若多段 slow 高且 broad 多，考虑 linear_medium 或 linear_fine，分别使用较疏或较密的等距分段线性背景，linear 为当前是否启用，background 动作恢复24项多项式。shift 多提示位置误差，unlock 解除已有末相的晶胞与峰形冻结；axial 仅优化对称性允许的重元素 z 坐标以校正相对强度。不要重复已失败的方案。
当前方案看 profile，低中高角等宽三段残差能量百分比看 bands，core_bias 正为峰顶偏低，wing_bias 正为翼部偏低，diffuse 为非主峰区残差占比。last 描述上次试算相对于当时保留模型的变化，rejected 表示回退，delta_pct 负为改善，drift 是最大晶胞相对变化百分比，changed 为参数变化。不要把试算当作确证。
若动作均为 tail 开头，只试算冻结末相。tail_cell 表示只放开该相晶胞，texture 为取向，W 为常数高斯项，UW 为两项高斯宽度，X 为角度洛伦兹项。每个动作完整替换该相的可变参数，未写出的保持固定，标度始终优化。根据残差选择适宜组合。
每个峰形动作都替换旧峰形，其他设置延续。T指洛伦兹tan项，S指sec项。standard=T，width=T+W，strain=T+U，gaussian=T+U+W，shape=T+W+S，lorentz=T+S，size_width=S+W，instrument_width=U+W，resolution=U+V+W，caglioti=U+V+W+T。未放开的峰宽项采用固定初值。V可负，但全角度高斯方差须正。优先试算能解释不同角度峰宽变化的低风险组合，如 resolution、instrument_width、lorentz。oxygen 精修一般位氧坐标，texture 检查非立方相取向，phase_Cn 试加有多条差谱支持的候选相。结合既往失败调整下一步。多次无收益且无可检验新方向才可 stop。固定仪器与波长。
""" + json.dumps(
        {"preference": provider.get("instruction", "")[:800], "tasks": states},
        ensure_ascii=False,
        allow_nan=False,
    )
    model = provider.get("model", "")
    if provider["kind"] == "codex":
        response = codex(prompt, shape, model)
    else:
        response = api(
            prompt,
            provider["base"],
            model,
            provider.get("key", os.getenv("XRDPILOT_API_KEY", "")),
        )
    plans = json.loads(response)
    if not isinstance(plans, dict) or set(plans) != set(states):
        raise ValueError("反馈任务编号不匹配")
    for key, choice in plans.items():
        if (
            not isinstance(choice, dict)
            or set(choice) != set(shape["properties"][key]["required"])
            or (
                "diagnosis" in choice
                and (
                    choice["diagnosis"]
                    not in shape["properties"][key]["properties"]["diagnosis"]["enum"]
                    or (choice["diagnosis"] == "missing_phase")
                    != str(choice["action"]).startswith("phase_")
                )
            )
            or choice["action"] not in states[key]["allowed"]
            or not isinstance(choice["reason"], str)
            or not 1 <= len(choice["reason"]) <= 500
        ):
            raise ValueError("无效的反馈动作")
    return plans
