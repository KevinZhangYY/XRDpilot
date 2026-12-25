"""Bounded propose → refine → validate loop. Providers may rank actions, never write jobs."""
import json
from pathlib import Path
import shutil
import math
import numpy as np
import gemmi
from . import core, screen, events


def checks(folder, r):
    params = r["parameters"]
    issues = []
    if not r["converged"]:
        issues.append("未收敛")
    if {"Cell drift > 2.5%", "Negative background"}.intersection(r["warnings"]):
        issues.append("晶胞漂移或背景异常")
    for k, v in params.items():
        if not math.isfinite(v):
            issues.append("非有限参数")
        if "Zero" in k and abs(v) > 0.25:
            issues.append("零点偏移超出 0.25°")
        if (
            k.startswith(
                ("W-Cagl", "U-Cagl", "X-tan", "Y-cos", ":0:U", ":0:W", ":0:X", ":0:Y")
            )
            and v < 0
        ):
            issues.append("峰宽参数为负")
        if (
            k.startswith("Or1_") or "Pref1" in k or "MD" in k or "Pref_1" in k
        ) and not 0.5 < v < 2:
            issues.append("择优取向修正过大")
    # V may be negative. Check the minimum of the quadratic in tan(theta)
    # over the entire measured interval, including its stationary point.
    for key, v in params.items():
        if key == ":0:V" or key.startswith("V-Cagl"):
            u, w = (params[key.replace("V", k, 1)] for k in ("U", "W"))
            lo, hi = np.tan(np.deg2rad(np.asarray(r["range"]) / 2))
            t = np.clip(-v / (2 * u), lo, hi) if u > 0 else lo
            if min(u * x * x + v * x + w for x in (lo, hi, t)) <= 0:
                issues.append("测量范围内高斯宽度平方非正")
    job = json.loads((folder / "job.json").read_text())
    for orig, phase in zip(job["phases"], r["phases"]):
        if phase["wt_percent"] <= 0:
            issues.append("物相比例非正")
        if not (job["options"]["oxygen"] or job["options"].get("axial")):
            continue
        delta = np.array(phase["xyz"]) - np.array([s["xyz"] for s in orig["sites"]])
        ortho = np.array(gemmi.UnitCell(*phase["cell"]).orth.mat)
        if np.max(np.linalg.norm((delta - np.round(delta)) @ ortho.T, axis=1)) > 0.15:
            issues.append("原子位移超过 0.15 Å")
    return list(dict.fromkeys(issues))


def improvement(new, old):
    # BIC difference, same counts, weights and grid; unknown residual variance.
    n = new["points"]
    return 2 * n * math.log(max(new["Rwp"], 1e-12) / max(old["Rwp"], 1e-12)) + (
        len(new["parameters"]) - len(old["parameters"])
    ) * math.log(n)


def phase_support(parent, trial, entry):
    x, y, _, _, d = np.loadtxt(parent / "profile.csv", delimiter=",", skiprows=1).T
    diff = np.loadtxt(trial / "profile.csv", delimiter=",", skiprows=1)[:, -1]
    gain = (d * d - diff * diff) / np.maximum(y, 1)
    return [a for a in entry["hits"] if gain[abs(x - a) < 0.14].sum() > 9]


def assess(folder, r, record, previous=None, extra=None):
    issues = checks(folder, r)
    record.update(
        Rwp=r["Rwp"],
        Rp=r["Rp"],
        parameters=len(r["parameters"]),
        warnings=r["warnings"],
    )
    if previous:
        delta = improvement(r, previous[1])
        record["delta_BIC"] = round(delta, 3)
        if r["Rwp"] >= previous[1]["Rwp"] or delta >= -6:
            issues.append("Rwp 或 BIC 改善不足")
    if extra:
        support = phase_support(previous[0], folder, extra)
        record.update(support=support, wt_percent=r["phases"][-1]["wt_percent"])
        if len(support) < 2 or not set(support).intersection(extra["major_lines"][:3]):
            issues.append("缺少两条改善的独立反射或强峰支持")
        if r["phases"][-1]["wt_percent"] < 0.3 or previous[1]["Rwp"] - r["Rwp"] < 0.10:
            issues.append("新增相比例或改善不足")
    record["reasons"] = issues
    record["accepted"] = not issues
    return issues


def optimize(
    root,
    raw,
    hosts,
    candidates,
    engine,
    wavelength,
    coeffs,
    config,
    progress=print,
    provider=None,
    budget=5,
    max_candidates=3,
    instrument=False,
    on_event=None,
):
    if provider:
        from .feedback import optimize as multi_round

        if instrument:
            raise ValueError("Feedback holds instrument assumptions fixed")
        return multi_round(
            root,
            raw,
            hosts,
            candidates,
            engine,
            wavelength,
            coeffs,
            config,
            progress,
            provider=provider,
            budget=budget,
            max_candidates=max_candidates,
            on_event=on_event,
        )
    root = Path(root)
    work = root / "trials" / engine
    work.mkdir(parents=True, exist_ok=False)
    log = {
        "engine": engine,
        "provider": "local",
        "budget": budget,
        "max_candidates": max_candidates,
        "instrument": instrument,
        "trials": [],
    }

    def save():
        (work / "audit.json").write_text(
            json.dumps(log, indent=2, ensure_ascii=False, allow_nan=False)
        )

    def trial(name, opts, n, previous=None, extra=None, diagnostic=False):
        folder = work / name
        progress(f"{engine} · {name}")
        record = {
            "action": name,
            "coeffs": n,
            "settings": opts,
            "accepted": False,
            "diagnostic": diagnostic,
        }
        if previous:
            record["parent"] = previous[0].name
        log["trials"].append(record)
        idx = len(log["trials"]) - 1
        if previous:
            events.emit(
                on_event,
                engine,
                "decision",
                number=idx,
                action=name,
                candidate=extra["file"] if extra else "",
            )
        fit = previous
        try:
            phases = list(hosts)
            if extra:
                phases.append(candidates[int(extra["id"][1:]) - 1])
                record["candidate"] = extra["file"]
            core.prepare(raw, phases, folder, wavelength, n, opts)
            core.execute(
                engine, folder, config, on_event=None if previous else on_event
            )
            r = core.verify(engine, folder)
            issues = assess(folder, r, record, previous, extra)
            if not issues:
                fit = (folder, r)
        except Exception as e:
            record["failed"] = True
            record["reasons"] = [str(e)[-350:]]
        finally:
            save()
        if fit is None:
            raise RuntimeError("基准模型无效: " + str(record["reasons"]))
        # Instrument checks never replace the main fit. Phase trials all
        # share the same parent, but compete against the retained model.
        retained = best if diagnostic else fit
        if extra and improvement(fit[1], best[1]) >= 0:
            retained = best
        events.result(on_event, engine, idx, record, retained, action=name)
        return retained if extra else fit

    if not 1 <= budget <= 7 or not 0 <= max_candidates <= 12:
        raise ValueError("Invalid trial budget")
    best = trial("baseline", {}, coeffs)
    log["baseline"] = best[1]["Rwp"]
    job = json.loads((best[0] / "job.json").read_text())
    multi = len(hosts) > 1
    actions = [
        "width",
        "strain",
        "background",
        "texture" if multi else "oxygen",
        "gaussian",
        "shape",
        "oxygen" if multi else "texture",
    ]
    if all(p["system"] == "cubic" for p in job["phases"]):
        actions.remove("texture")
    initial = screen.rank(best[0], candidates, wavelength)
    log["initial_screen"] = initial

    def settings(current):
        return current[1]["options"].copy()

    for action in actions[:budget]:
        opts = settings(best)
        n = best[1]["coeffs"]
        if action == "background":
            n = 24 if n < 24 else 18
        elif action in ("oxygen", "texture"):
            opts[action] = True
        else:
            opts["profile"] = action
        best = trial(action, opts, n, best)
    log["after_parameters"] = best[1]["Rwp"]
    ranked = screen.rank(best[0], candidates, wavelength)
    log["screen"] = ranked
    eligible = [e for e in ranked if not e.get("error") and len(e["hits"]) >= 2]
    before = best
    for e in eligible[:max_candidates]:
        opts = dict(settings(before), fixed_last=True)
        best = trial("phase_" + e["id"], opts, before[1]["coeffs"], before, e)
    log["selected"] = best[0].name
    log["final"] = best[1]["Rwp"]
    if instrument:
        alt = best
        for key in ["angular", "doublet", "combined"]:
            if key != "angular" and abs(wavelength - 1.5406) > 0.0001:
                continue
            opts = dict(
                settings(before),
                geometry="standard" if key == "doublet" else "angular",
                doublet=key != "angular",
                profile="standard",
                oxygen=False,
            )
            candidate = trial(key, opts, 24, before, diagnostic=True)
            if candidate[0] == before[0] and key == "doublet":
                candidate = trial(
                    "doublet_width",
                    dict(opts, profile="width"),
                    24,
                    before,
                    diagnostic=True,
                )
            if improvement(candidate[1], alt[1]) < 0:
                alt = candidate
        if alt != best:
            for key in ["width", "oxygen" if not multi else "texture"]:
                opts = settings(alt)
                if key == "width":
                    if opts["profile"] == "width":
                        continue
                    opts["profile"] = "width"
                else:
                    if opts[key]:
                        continue
                    opts[key] = True
                alt = trial(
                    "diagnostic_" + key, opts, alt[1]["coeffs"], alt, diagnostic=True
                )
            log["conditional"] = {
                "trial": alt[0].name,
                "Rwp": alt[1]["Rwp"],
                "options": settings(alt),
            }
    save()
    shutil.copytree(best[0], root / engine)
    shutil.copy2(work / "audit.json", root / engine / "audit.json")
    return best[1]
