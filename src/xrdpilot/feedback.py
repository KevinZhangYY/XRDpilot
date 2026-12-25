"""One cloud decision per native trial. Only relative, anonymous features leave the machine."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
import json
import shutil
import numpy as np
from . import agent, core, providers, screen, diagnostics, events

PROFILES = (
    "resolution",
    "instrument_width",
    "lorentz",
    "size_width",
    "caglioti",
    "width",
    "strain",
    "gaussian",
    "shape",
    "standard",
)


def residual_shape(path):
    x, y, c, b, d = np.loadtxt(path / "profile.csv", delimiter=",", skiprows=1).T
    z = d / np.sqrt(np.maximum(y, 1))
    weights = z * z / max(float(z @ z), 1e-20)
    p = (c - b) / max(float((c - b).max()), 1e-10)

    def bias(mask):
        return round(float(z[mask].sum() / max(np.abs(z[mask]).sum(), 1e-10)), 2)

    return dict(
        bands=[round(float(a.sum() * 100)) for a in np.array_split(weights, 3)],
        core_bias=bias(p > 0.15),
        wing_bias=bias((p > 0.025) & (p <= 0.15)),
        diffuse=round(float(weights[p <= 0.025].sum() * 100)),
    )


def changes(old, new):
    prior = old["parameters"]
    vals = new["parameters"]
    diff = {
        k: round(float(vals[k] - prior[k]), 8)
        for k in vals.keys() & prior.keys()
        if abs(vals[k] - prior[k]) > 1e-8
    }
    cell = max(
        float(np.max(abs(np.asarray(a["cell"])[:3] / np.asarray(b["cell"])[:3] - 1)))
        for a, b in zip(new["phases"], old["phases"])
    )
    return dict(
        drift=round(cell * 100, 4),
        deltas=diff,
        added=sorted(vals.keys() - prior.keys()),
        removed=sorted(prior.keys() - vals.keys()),
    )


def compact_delta(change):
    # The planner needs changes by parameter family, never atomic coordinates or absolute cell values.
    out = {}
    for name, value in change["deltas"].items():
        group = next(
            (
                g
                for g, tags in (
                    ("zero", ["Zero"]),
                    ("scale", ["Scale"]),
                    ("background", ["Bck_", "Back;"]),
                    (
                        "width",
                        [
                            "Cagl",
                            "-cos",
                            "-tan",
                            ":0:U",
                            ":0:V",
                            ":0:W",
                            ":0:X",
                            ":0:Y",
                        ],
                    ),
                    ("orientation", ["Or1", ":MD"]),
                )
                if any(t in name for t in tags)
            ),
            None,
        )
        if group:
            out.setdefault(group, []).append(value)
    return {
        k: (
            "up"
            if all(x > 0 for x in v)
            else "down"
            if all(x < 0 for x in v)
            else "mixed"
        )
        for k, v in out.items()
    }


class Session:
    def __init__(
        self,
        root,
        raw,
        hosts,
        candidates,
        engine,
        wavelength,
        coeffs,
        config,
        progress=print,
        budget=6,
        max_candidates=3,
        patience=4,
        seed=None,
        exact=False,
        split_tail=False,
        on_event=None,
    ):
        if (
            not 1 <= budget <= 20
            or not 1 <= patience <= 20
            or not 0 <= max_candidates <= 12
        ):
            raise ValueError("试算轮数或停滞上限超出范围")
        self.root = Path(root)
        self.work = self.root / "trials" / engine
        self.raw = raw
        self.hosts = list(hosts)
        self.candidates = list(candidates)
        self.engine = engine
        self.wavelength = wavelength
        self.coeffs = coeffs
        self.config = config
        self.progress = progress
        self.on_event = on_event
        self.seed = Path(seed) if seed else None
        self.exact = exact
        self.split_tail = split_tail
        if split_tail and (engine != "fullprof" or not self.seed or budget > 15):
            raise ValueError("分项试算需要 FullProf 基准工程，最多15轮")
        self.log = dict(
            mode="feedback",
            exact=exact,
            split_tail=split_tail,
            engine=engine,
            budget=budget,
            patience=patience,
            max_candidates=max_candidates,
            trials=[],
            rounds=[],
            screen=[],
        )
        self.stale = 0
        self.visited = set()
        self.tried_phases = set()
        self.extra = None
        self.last = None

    def save(self):
        p = self.work / "audit.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(self.log, ensure_ascii=False, indent=2, allow_nan=False)
        )
        tmp.replace(p)

    def fit(self, name, options, n, extra=None, previous=None):
        folder = self.work / name
        row = dict(
            action=name, settings=options, coeffs=n, diagnostic=False, accepted=False
        )
        if previous:
            row["parent"] = previous[0].name
        self.log["trials"].append(row)
        self.progress(f"{self.engine} · {name}")
        try:
            phases = self.hosts.copy()
            if extra:
                row["candidate"] = extra["file"]
                phases.append(self.candidates[int(extra["id"][1:]) - 1])
            job, _, _ = core.prepare(
                self.raw, phases, folder, self.wavelength, n, options
            )
            if not previous and self.seed and self.seedjob["inputs"] != job["inputs"]:
                raise ValueError("基准工程与原始谱或物相文件不匹配")
            core.execute(
                self.engine,
                folder,
                self.config,
                on_event=None if previous else self.on_event,
            )
            result = core.verify(self.engine, folder)
            issues = agent.assess(
                folder,
                result,
                row,
                previous,
                extra if extra and not self.extra else None,
            )
            row["shape"] = residual_shape(folder)
            row["peaks"] = diagnostics.peaks(folder)
            row["windows"] = diagnostics.residuals(folder)
            if previous:
                row["changes"] = changes(previous[1], result)
                row["delta_Rwp"] = result["Rwp"] - previous[1]["Rwp"]
            if extra and self.extra:
                support = agent.phase_support(self.phase_parent[0], folder, extra)
                row.update(
                    support=support, wt_percent=result["phases"][-1]["wt_percent"]
                )
                if (
                    len(support) < 2
                    or not set(support).intersection(extra["major_lines"][:3])
                    or row["wt_percent"] < 0.3
                ):
                    issues.append("新增物相的反射或比例支持不足")
            row["accepted"] = not issues
            return (folder, result), row
        except Exception as exc:
            row.update(accepted=False, reasons=[str(exc)[-350:]], failed=True)
            if previous is None:
                raise
            return previous, row
        finally:
            self.save()

    def begin(self, provider):
        self.work.mkdir(parents=True, exist_ok=False)
        self.log.update(provider=provider["kind"], model=provider.get("model", ""))
        options = {}
        if self.seed:
            self.seedjob = json.loads((self.seed / "job.json").read_text())
            source = json.loads((self.seed / "result.json").read_text())
            options = self.seedjob["options"]
            if (
                source["engine"] != self.engine
                or self.seedjob["wavelength"] != self.wavelength
                or options["doublet"]
                or options["geometry"] != "standard"
            ):
                raise ValueError("基准工程的内核、波长或仪器假设不匹配")
            if self.split_tail and (
                not options["fixed_last"] or options.get("fixed_previous")
            ):
                raise ValueError("基准需有一个仅拟合标度的末相")
            self.coeffs = self.seedjob["coeffs"]
            self.log["reference_Rwp"] = source["Rwp"]
        self.best, row = self.fit("baseline", options, self.coeffs)
        if not row["accepted"]:
            raise ValueError("基准精修未通过检查：" + str(row["reasons"]))
        r = self.best[1]
        if self.seed and abs(r["Rwp"] - self.log["reference_Rwp"]) > 0.001:
            raise ValueError("基准结果未复现，停止比较")
        self.job = json.loads((self.best[0] / "job.json").read_text())
        self.log.update(baseline=r["Rwp"], after_parameters=r["Rwp"])
        events.result(self.on_event, self.engine, 0, row, self.best, action="baseline")
        self.visited.add(self.signature(r["options"], self.coeffs))
        self.refresh()
        self.log["initial_screen"] = self.log["screen"]
        self.save()
        return self

    def signature(self, options, n):
        return (
            self.extra["id"] if self.extra else None,
            n,
            tuple(sorted(options.items())),
        )

    def refresh(self):
        folder, r = self.best
        self.shape = residual_shape(folder)
        self.log.update(selected=folder.name, final=r["Rwp"])
        self.features = self.log["trials"][-1]["peaks"]
        if not self.extra:
            zero = next((v for k, v in r["parameters"].items() if "Zero" in k), 0.0)
            self.log["screen"] = screen.match(
                folder, self.candidates, self.wavelength, self.features, zero
            )

    def choices(self):
        r = self.best[1]
        opts = r["options"]
        n = r["coeffs"]
        if self.split_tail:
            choices = {}
            for key, (cell, texture, width) in PARTIAL.items():
                o = dict(opts, tail_cell=cell, tail_texture=texture, tail_width=width)
                if self.signature(o, n) not in self.visited:
                    choices[key] = (o, n, None)
            return choices
        choices = {key: (dict(opts, profile=key), n, self.extra) for key in PROFILES}
        if n < 24 or opts["linear"]:
            choices["background"] = (dict(opts, linear=False), 24, self.extra)
        for key, spacing in (("linear_medium", 2.5), ("linear_fine", 1.6)):
            nodes = min(
                48,
                r["points"] // 30,
                int((r["range"][1] - r["range"][0]) / spacing) + 1,
            )
            if nodes >= 3:
                choices[key] = (dict(opts, linear=True), nodes, self.extra)
        if opts["fixed_last"] and not self.extra and not opts["fixed_previous"]:
            choices["unlock"] = (
                dict(
                    opts,
                    fixed_last=False,
                    tail_cell=False,
                    tail_texture=False,
                    tail_width="fixed",
                ),
                n,
                None,
            )
        models = self.job["phases"][
            : len(self.hosts)
            + int(self.extra is not None)
            - int(opts["fixed_last"])
            - int(opts["fixed_previous"])
        ]
        if any(
            s["element"] == "O" and s["mult"] == m["general"]
            for m in models
            for s in m["sites"]
        ):
            choices["oxygen"] = (dict(opts, oxygen=True), n, self.extra)
        if any(s["axial"] for m in models for s in m["sites"]):
            choices["axial"] = (dict(opts, axial=True), n, self.extra)
        if any(m["system"] != "cubic" for m in models):
            choices["texture"] = (dict(opts, texture=True), n, self.extra)
        choices = {
            k: (o, v, m)
            for k, (o, v, m) in choices.items()
            if self.signature(o, v) not in self.visited
        }
        if (
            not self.extra
            and not opts["fixed_previous"]
            and len(self.tried_phases) < self.log["max_candidates"]
        ):
            for e in self.log["screen"]:
                if (
                    not e.get("error")
                    and len(e["hits"]) >= 2
                    and e["strong"] >= 1
                    and e["id"] not in self.tried_phases
                ):
                    choices["phase_" + e["id"]] = (
                        dict(opts, fixed_last=True, fixed_previous=opts["fixed_last"]),
                        n,
                        e,
                    )
        return choices

    def state(self):
        if len(self.log["rounds"]) >= self.log["budget"]:
            self.log["stop"] = "达到轮数上限"
        elif not self.exact and self.stale >= self.log["patience"]:
            self.log["stop"] = "连续未改善"
        choices = self.choices()
        if not choices and not self.log.get("stop"):
            self.log["stop"] = "无剩余方案"
            if self.exact:
                self.save()
                raise ValueError(
                    "Insufficient distinct configurations for the requested trial budget"
                )
        if self.log.get("stop"):
            return None
        r = self.best[1]
        allowed = list(choices)
        # Reserve the last attempts before stagnation for untested width families.
        # Only intervene if there has been no improvement since the baseline.
        remaining = self.log["budget"] - len(self.log["rounds"])
        attempts = min(remaining, self.log["patience"] - self.stale)
        missing = [
            k for k in ("resolution", "instrument_width", "lorentz") if k in choices
        ]
        reserve = (
            missing
            and self.log["selected"] == "baseline"
            and min(self.log["budget"], self.log["patience"]) >= 3
        )
        if not self.exact and reserve and attempts <= len(missing):
            allowed = missing
        elif not self.exact and not reserve and len(self.log["rounds"]) >= 2:
            allowed.append("stop")
        return dict(
            self.shape,
            engine=self.engine,
            profile=r["options"]["profile"],
            evidence=self.features["bins"],
            linear=r["options"]["linear"],
            axial=r["options"]["axial"],
            background=r["coeffs"],
            oxygen=r["options"]["oxygen"],
            texture=r["options"]["texture"],
            allowed=allowed,
            remaining=remaining,
            recent=[(v["action"], v["accepted"]) for v in self.log["rounds"][-6:]],
            candidates={
                k: {
                    "hits": len(e["hits"]),
                    "bands": e["bins"],
                    "strong": len(set(e["hits"]) & set(e["major_lines"][:3])),
                }
                for k, (_, _, e) in choices.items()
                if k.startswith("phase_") and k in allowed
            },
            last=self.last,
        )

    def step(self, state, decision):
        key = decision["action"]
        if key not in state["allowed"]:
            raise ValueError("无效的反馈动作")
        idx = len(self.log["rounds"]) + 1
        if key == "stop":
            self.log.update(stop="模型建议停止", stop_reason=decision["reason"])
            events.emit(self.on_event, self.engine, "stop", number=idx, **decision)
            self.save()
            return
        opts, n, extra = self.choices()[key]
        prev = self.best
        events.emit(
            self.on_event,
            self.engine,
            "decision",
            number=idx,
            **decision,
            candidate=extra["file"] if extra and key.startswith("phase_") else "",
        )
        name = f"r{idx:02}_{key}"
        if key.startswith("phase_"):
            self.tried_phases.add(extra["id"])
        else:
            self.visited.add(self.signature(opts, n))
        trial, row = self.fit(name, opts, n, extra, prev)
        self.last = dict(action=key, rejected=not row["accepted"])
        if row.get("failed"):
            self.last["issue"] = "engine_or_validation_failed"
        else:
            ch = row["changes"]
            self.last.update(
                delta_pct=round(100 * row["delta_Rwp"] / max(prev[1]["Rwp"], 1e-12), 2),
                drift=ch["drift"],
                changed=compact_delta(ch),
                added=len(ch["added"]),
                removed=len(ch["removed"]),
                shape=row["shape"],
                evidence=row["peaks"]["bins"],
                issues=row["reasons"],
            )
        if row["accepted"]:
            self.stale = 0
            if key.startswith("phase_"):
                self.phase_parent = prev
                self.extra = extra
                self.log["added_phase"] = extra["file"]
            self.best = trial
            self.visited.add(self.signature(opts, n))
            if not self.extra:
                self.log["after_parameters"] = trial[1]["Rwp"]
            self.refresh()
        else:
            self.stale += 1
        self.log["rounds"].append(
            dict(
                round=idx,
                trial=name,
                feedback=state,
                **decision,
                accepted=row["accepted"],
                before=prev[1]["Rwp"],
                trial_Rwp=row.get("Rwp"),
                best=self.best[1]["Rwp"],
                outcome=self.last,
            )
        )
        self.progress(
            f'{self.engine} · {key} · {"采纳" if row["accepted"] else "回退"} · Rwp {self.best[1]["Rwp"]:.4f}%'
        )
        self.save()
        events.result(self.on_event, self.engine, idx, row, self.best, **decision)

    def finish(self):
        events.emit(
            self.on_event, self.engine, "finish", reason=self.log.get("stop", "")
        )
        self.save()
        target = self.root / self.engine
        shutil.copytree(self.best[0], target)
        shutil.copy2(self.work / "audit.json", target / "audit.json")
        return self.best[1]


def run_group(sessions, provider, workers=1):
    fixed = provider and provider.get("kind") == "fixed"
    if not fixed:
        providers.require_cloud(provider)
    # Single-engine UI callbacks must run on the Streamlit script thread.
    with (
        ThreadPoolExecutor(max_workers=workers) if workers != 1 else nullcontext()
    ) as pool:
        dispatch = pool.map if pool else map
        jobs = {f"T{i+1}": s for i, s in enumerate(sessions)}
        list(dispatch(lambda s: s.begin(provider), sessions))
        if fixed:
            for s in jobs.values():
                s.log["order"] = list(PARTIAL if s.split_tail else FIXED_ORDER)
        while True:
            states = {k: state for k, s in jobs.items() if (state := s.state())}
            if not states:
                break
            for k in states:
                s = jobs[k]
                events.emit(
                    s.on_event, s.engine, "planning", number=len(s.log["rounds"]) + 1
                )
                s.progress(f"{s.engine} · 第 {len(s.log['rounds'])+1} 轮策略选择")
            try:
                plans = (
                    {k: fixed_step(jobs[k], v) for k, v in states.items()}
                    if fixed
                    else providers.next_steps(provider, states)
                )
            except Exception:
                for k in states:
                    jobs[k].log["stop"] = "策略中断"
                    jobs[k].save()
                raise
            list(dispatch(lambda k: jobs[k].step(states[k], plans[k]), states))
        return [s.finish() for s in sessions]


def optimize(*args, provider=None, **kwargs):
    return run_group([Session(*args, **kwargs)], provider)[0]


# Predefined, data-independent order; skip unavailable or already attempted actions.
FIXED_ORDER = (
    "resolution",
    "instrument_width",
    "lorentz",
    "linear_medium",
    "phase",
    "axial",
    "oxygen",
    "texture",
    "linear_fine",
    "unlock",
    "size_width",
    "caglioti",
    "background",
    "width",
    "strain",
    "gaussian",
    "shape",
    "standard",
)


def fixed_step(session, state):
    allowed = state["allowed"]
    seen = [v["action"] for v in session.log["rounds"]]

    def rank(action):
        name = "phase" if action.startswith("phase_") else action
        order = list(PARTIAL) if session.split_tail else FIXED_ORDER
        return (seen.count(action), order.index(name), allowed.index(action))

    action = min((k for k in allowed if k != "stop"), key=rank)
    return dict(action=action, reason="按预设顺序选择可用方案", diagnosis="fixed")


PARTIAL = {}
for width in ("fixed", "W", "UW", "X"):
    for cell, texture in ((False, False), (True, False), (False, True), (True, True)):
        if width == "fixed" and not (cell or texture):
            continue
        name = (
            "tail"
            + ("_cell" if cell else "")
            + ("_texture" if texture else "")
            + ("_" + width if width != "fixed" else "")
        )
        PARTIAL[name] = (cell, texture, width)
