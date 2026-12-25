import hashlib
from concurrent.futures import ThreadPoolExecutor, wait
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import tomllib
import numpy as np
from . import events, pattern, structure

WORKER = Path(__file__).parent / "engines" / "gsas_worker.py"


def prepare(raw, cifs, folder, wavelength=1.5406, coeffs=12, options=None):
    opts = dict(
        profile="standard",
        geometry="standard",
        oxygen=False,
        zero=True,
        cell=True,
        texture=False,
        doublet=False,
        fixed_last=False,
        fixed_previous=False,
        linear=False,
        axial=False,
        tail_cell=False,
        tail_texture=False,
        tail_width="fixed",
    )
    if options:
        if set(options) - set(opts):
            raise ValueError("Unknown refinement options")
        opts.update(options)
    if opts["profile"] not in (
        "fixed",
        "standard",
        "width",
        "shape",
        "gaussian",
        "strain",
        "lorentz",
        "resolution",
        "size_width",
        "caglioti",
        "instrument_width",
    ) or opts["geometry"] not in ("standard", "angular"):
        raise ValueError("Unsupported profile or geometry")
    if opts["tail_width"] not in {"fixed", "W", "UW", "X"}:
        raise ValueError("Invalid partial phase width")
    if not opts["fixed_last"] and (
        opts["tail_cell"] or opts["tail_texture"] or opts["tail_width"] != "fixed"
    ):
        raise ValueError("Partial refinement requires a frozen phase")
    if any(
        type(opts[k]) != bool for k in set(opts) - {"profile", "geometry", "tail_width"}
    ):
        raise ValueError("Boolean option required")
    if opts["doublet"] and abs(wavelength - 1.5406) > 0.0001:
        raise ValueError("Doublet is for Cu Kα only")
    raw, folder = Path(raw), Path(folder)
    cifs = [Path(c) for c in cifs]
    frozen = int(opts["fixed_last"]) + int(opts["fixed_previous"])
    if opts["fixed_previous"] and not opts["fixed_last"] or frozen >= len(cifs):
        raise ValueError("Require at least one active structure")
    if (
        not cifs
        or not 0.1 < wavelength < 4
        or not 3 <= coeffs <= (48 if opts["linear"] else 24)
    ):
        raise ValueError("Check phases, wavelength and background size")
    x, y = pattern.read(raw)
    if opts["linear"] and ((x[-1] - x[0]) / (coeffs - 1) < 1.5 or len(x) < 30 * coeffs):
        raise ValueError(
            "Background nodes require at least 1.5 degrees and 30 points per interval"
        )
    phases = [structure.phase(c, i) for i, c in enumerate(cifs, 1)]
    folder.mkdir(parents=True, exist_ok=False)
    job = dict(
        options=opts,
        sample=raw.stem,
        wavelength=wavelength,
        coeffs=coeffs,
        phases=phases,
        inputs=[
            dict(file=p.name, sha256=hashlib.sha256(p.read_bytes()).hexdigest())
            for p in [raw, *cifs]
        ],
    )
    (folder / "job.json").write_text(json.dumps(job, indent=2))
    for p in phases:
        (folder / (p["name"] + ".cif")).write_text(structure.cif(p))
    np.savetxt(folder / "scan.xye", np.c_[x, y, np.sqrt(np.maximum(y, 1))], fmt="%.14g")
    return job, x, y


def launch(cmd, folder, env, log="engine.log"):
    with (folder / log).open("w") as f:
        result = subprocess.run(
            cmd,
            cwd=folder,
            env=env,
            stdout=f,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            timeout=180,
        )
    if result.returncode:
        raise RuntimeError(
            f"Engine exit {result.returncode}: {(folder/log).read_text(errors='replace')[-450:]}"
        )


def _gsas_preview(cmd, folder, env, preview):
    # The external interpreter writes the snapshots. Keep the UI callback
    # on the calling thread and let launch enforce its normal timeout.
    with TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(launch, cmd, folder, dict(env, XRDPILOT_STAGE_DIR=tmp))
        while True:
            finished, _ = wait([future], timeout=0.12)
            for path in sorted(Path(tmp).glob("[0-9]-*.npy")):
                try:
                    data = np.load(path, allow_pickle=False)
                except (ValueError, OSError):
                    continue
                path.unlink()
                preview(path.stem.split("-", 1)[1], data)
            if finished:
                return future.result()


def execute(engine, folder, config="pilot.local.toml", *, on_event=None):
    folder = Path(folder).resolve()
    cfg = tomllib.loads(Path(config).read_text())[engine]
    env = dict(
        os.environ,
        MPLBACKEND="Agg",
        MPLCONFIGDIR=str(folder.parent / ".mpl"),
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
    )
    for key in list(env):
        if key.startswith(("CODEX_", "OPENAI_")) or key == "XRDPILOT_API_KEY":
            del env[key]
    env.pop("XRDPILOT_STAGE_DIR", None)
    preview = None
    if on_event is not None:
        scan = np.loadtxt(folder / "scan.xye").T

        def preview(stage, data):
            try:
                profile, rwp = _profile(scan, data)
            except (ValueError, IndexError):
                return
            events.emit(
                on_event, engine, "preview", action=stage, preview=profile, trial=rwp
            )

    env["MPLCONFIGDIR"] = str(Path(config).resolve().parent / ".cache" / "gsas-mpl")
    if engine == "gsas2":
        options = json.loads((folder / "job.json").read_text())["options"]
        if (
            options.get("tail_cell")
            or options.get("tail_texture")
            or options.get("tail_width", "fixed") != "fixed"
        ):
            raise ValueError("Partial phase release requires FullProf")
        env["PYTHONPATH"] = os.pathsep.join(cfg.get("paths", []))
        cmd = [cfg["python"], str(WORKER)]
        if preview:
            _gsas_preview(cmd, folder, env, preview)
        else:
            launch(cmd, folder, env)
    elif engine == "fullprof":
        from .engines.fullprof import run

        run(cfg["exe"], folder, env, launch, preview)
    else:
        raise ValueError(engine)


def _profile(scan, data):
    x, y, s = scan
    xx, yy, calc, bg = data
    if (
        len(x) != len(xx)
        or not np.allclose(xx, x, rtol=0, atol=0.00011)
        or not np.allclose(yy, y, rtol=1e-7, atol=0.006)
        or not np.isfinite([calc, bg]).all()
    ):
        raise ValueError("Engine output grid or observed counts differ from input")
    diff = y - calc
    rwp = 100 * np.linalg.norm(diff / s) / np.linalg.norm(y / s)
    return (x, y, calc, bg, diff), rwp


def verify(engine, folder):
    job = json.loads((folder / "job.json").read_text())
    result = json.loads((folder / "native.json").read_text())
    scan = np.loadtxt(folder / "scan.xye").T
    data = np.loadtxt(folder / "native.txt").T
    (x, y, calc, bg, diff), rwp = _profile(scan, data)
    yy = data[1]
    rp = 100 * abs(diff).sum() / y.sum()
    result["native_Rwp"] = result["Rwp"]
    if abs(result["Rwp"] - rwp) > 0.12:
        raise ValueError(
            f"Check weights or grid: native={result['Rwp']}, recomputed={rwp}"
        )
    warnings = []
    log = (folder / "engine.log").read_text(errors="replace")
    if "WARNING, parameter" in log:
        warnings.append("Profile parameter reset during iteration; check engine.log")
    if "negative GAUSSIAN" in log or "negative LORENTZIAN" in log:
        warnings.append("Width warning during iteration")
    if not result["converged"]:
        warnings.append("Convergence not confirmed")
    if bg.min() < 0:
        warnings.append("Negative background")
    if abs(sum(p["wt_percent"] for p in result["phases"]) - 100) > 0.15:
        raise ValueError("Model phase fractions do not sum to 100%")
    for p, model in zip(result["phases"], job["phases"], strict=True):
        p["source"] = model["source"]
        if p["scale"] <= 0 or min(p["cell"]) <= 0:
            raise ValueError("Nonphysical scale or cell")
        if np.max(abs(np.array(p["cell"]) / model["cell"] - 1)) > 0.025:
            warnings.append("Cell drift > 2.5%")
    if len(result["phases"]) > 1:
        warnings.append("Model-relative crystalline fractions only")
    if rwp > 15:
        warnings.append("Inspect residuals and phase model")
    result.update(
        options=job.get("options", {}),
        engine=engine,
        sample=job["sample"],
        points=len(x),
        wavelength=job["wavelength"],
        Rwp=rwp,
        Rp=rp,
        warnings=warnings,
        coeffs=job["coeffs"],
        range=[x[0], x[-1]],
        max_count_error=float(abs(y - yy).max()),
    )
    np.savetxt(
        folder / "profile.csv",
        np.c_[x, y, calc, bg, diff],
        delimiter=",",
        fmt="%.14g",
        header="two_theta,observed,calculated,background,difference",
        comments="",
    )
    (folder / "result.json").write_text(json.dumps(result, indent=2, allow_nan=False))
    return result
