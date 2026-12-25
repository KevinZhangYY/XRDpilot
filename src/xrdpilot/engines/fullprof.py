"""Constant-wavelength X-ray PCR, one pattern, Npr=7 (TCH)."""
import json
from pathlib import Path
import re
import numpy as np


def pcr(job, x, y, scales=None):
    lam = job["wavelength"]
    phases = job["phases"]
    o = job["options"]
    sent = 45.0 if o["geometry"] == "angular" else 0.0
    second = "1.54442 0.5" if o["doublet"] else f"{lam} 0.0"
    nba = job["coeffs"] if o["linear"] else -5
    lines = [
        "COMM XRDpilot",
        "!Job Npr Nph Nba Nex Nsc Nor Dum Iwg Ilo Ias Res Ste Nre Cry Uni Cor Opt Aut",
        f"0 7 {len(phases)} {nba} 0 0 1 0 0 0 0 0 0 0 0 0 0 0 1",
        "!Ipr Ppl Ioc Mat Pcr Ls1 Ls2 Ls3 NLI Prf Ins Rpa Sym Hkl Fou Sho Ana",
        "0 0 0 0 1 0 0 0 0 3 10 0 0 0 0 0 0",
        f"{lam} {second} 40.0 15.0 1.0 0.0 0.0 0.0 0.0",
        f"120 0.05 1.0 1.0 0.65 0.8 {x[0]:.7f} {x[1]-x[0]:.9f} {x[-1]:.7f} 0 {sent}",
        *(
            [
                f"{a:.7f} {np.percentile(y,15):.4f} 1.0"
                for a in np.linspace(x[0], x[-1], nba)
            ]
            if o["linear"]
            else []
        ),
        "0 ! parameters",
        f"0 {int(scales is not None and o['zero'])} 0 0 0 0 0 0 0",
    ]
    for offset in range(0, 0 if o["linear"] else 24, 6):
        lines.append(f"{np.percentile(y,15) if not offset else 0:.4f} 0 0 0 0 0")
        lines.append(
            " ".join(str(int(i < job["coeffs"])) for i in range(offset, offset + 6))
        )
    for idx, p in enumerate(phases):
        active = scales is not None and idx < len(phases) - int(o["fixed_last"]) - int(
            o["fixed_previous"]
        )
        tail = (
            scales is not None
            and o["fixed_last"]
            and idx == len(phases) - 1 - int(o["fixed_previous"])
        )
        profile = o["profile"] if active else o["tail_width"] if tail else "fixed"
        width = {
            "fixed": "0 0 0 0 0 0 0",
            "W": "0 0 1 0 0 0 0",
            "UW": "1 0 1 0 0 0 0",
            "X": "0 0 0 1 0 0 0",
            "lorentz": "0 0 0 1 1 0 0",
            "resolution": "1 1 1 0 0 0 0",
            "size_width": "0 0 1 0 1 0 0",
            "caglioti": "1 1 1 1 0 0 0",
            "instrument_width": "1 0 1 0 0 0 0",
            "standard": "0 0 0 1 0 0 0",
            "strain": "1 0 0 1 0 0 0",
            "width": "0 0 1 1 0 0 0",
            "shape": "0 0 1 1 1 0 0",
            "gaussian": "1 0 1 1 0 0 0",
        }[profile]
        lines.extend(
            [
                p["name"],
                f"{len(p['sites'])} 0 0 0 0 1 0 0 0 0 0 0 0 7 0",
                p["sg"].removesuffix(":2") + "        <--Space group symbol",
            ]
        )
        for i, s in enumerate(p["sites"]):
            el = s["element"]
            occ = s["occ"] * s["mult"] / p["general"]
            xyz = " ".join(f"{v:.8f}" for v in s["xyz"])
            lines.extend(
                [
                    f"{el}{i} {el.upper()} {xyz} {s['b']:.5f} {occ:.8f} 0 0 0 0",
                    "1 1 1 0 0"
                    if active
                    and o["oxygen"]
                    and el == "O"
                    and s["mult"] == p["general"]
                    else "0 0 1 0 0"
                    if active and o["axial"] and s["axial"]
                    else "0 0 0 0 0",
                ]
            )
        codes = {
            "cubic": "1 0 0 0 0 0",
            "tetragonal": "1 0 1 0 0 0",
            "hexagonal": "1 0 1 0 0 0",
            "orthorhombic": "1 1 1 0 0 0",
            "monoclinic": "1 1 1 0 1 0",
            "triclinic": "1 1 1 1 1 1",
        }[p["system"]]
        if not ((active and o["cell"]) or (tail and o["tail_cell"])):
            codes = "0 0 0 0 0 0"
        value = scales[idx] if scales is not None else 1e-5
        lines.extend(
            [
                f"{value:.8E} 0 0 0 0 0 0",
                "1 0 0 0 0 0",
                "0.0044 0 0.0016 0.05 0.03 0 0 0",
                width,
                " ".join(map(str, p["cell"])),
                codes,
                "1 0 0 0 0 0 0 0",
                f"{int((active and o['texture']) or (tail and o['tail_texture']))} 0 0 0 0 0 0 0",
            ]
        )
    return "\n".join(lines) + "\n"


def read_profile(path):
    lines = path.read_text().splitlines()
    header = next(i for i, t in enumerate(lines) if "Yobs" in t)
    rows = []
    for line in lines[header + 1 :]:
        fields = line.split("\t")
        if len(fields) >= 5 and fields[1].strip():
            rows.append([float(fields[j]) for j in (0, 1, 2, 4)])
    return np.asarray(rows)


def run(exe, folder, env, launch, preview=None):
    job = json.loads((folder / "job.json").read_text())
    x, y, s = np.loadtxt(folder / "scan.xye").T
    np.savetxt(
        folder / "fit.dat",
        np.c_[x, y, s],
        fmt="%.10f",
        header="XRDpilot\ncounts\n2theta\nIntensity\nsigma\nData",
    )
    (folder / "scale.pcr").write_text(pcr(job, x, y))
    launch(
        [exe, "scale", "fit"],
        folder,
        dict(env, FULLPROF=str(Path(exe).parent)),
        log="scale.log",
    )
    scales = [
        float(v)
        for v in re.findall(
            r"!  Scale +Shape1[^\n]*\n\s*([0-9.E+-]+)",
            (folder / "scale.pcr").read_text(),
        )
    ]
    if len(scales) != len(job["phases"]) or min(scales) <= 0:
        raise RuntimeError("Initial FullProf scale fit failed; inspect scale.log")
    if preview:
        try:
            initial = read_profile(folder / "scale.prf")
        except (OSError, StopIteration, IndexError, ValueError):
            pass
        else:
            preview("scale_background", initial.T)
    (folder / "fit.pcr").write_text(pcr(job, x, y, scales))
    (folder / "start.pcr").write_text((folder / "fit.pcr").read_text())
    launch([exe, "fit"], folder, dict(env, FULLPROF=str(Path(exe).parent)))

    log = (folder / "engine.log").read_text(errors="replace")
    if "Normal end" not in log or "NaN" in log:
        raise RuntimeError("FullProf did not finish: " + log[-400:])
    np.savetxt(folder / "native.txt", read_profile(folder / "fit.prf"))
    out = (folder / "fit.out").read_text(errors="replace")
    params = {
        k: (float(v), float(esd))
        for k, v, esd in re.findall(
            r"Parameter number\s+\d+ :\s+(\S+)\s+([-\d.E+]+)\s*\(\s*\+/-\s*([-\d.E+]+)",
            out,
        )
    }
    text = (folder / "fit.pcr").read_text()
    cells = re.findall(r"#\s*Cell Info\s*\n([^\n]+)", text)
    summary = (folder / "fit.sum").read_text()
    weights = re.findall(r"Fract\(%\):\s*([\d.]+)", summary)
    phases = []
    for i, cell in enumerate(cells, 1):
        phases.append(
            dict(
                cell=list(map(float, cell.split()[:6])),
                xyz=[
                    [
                        params.get(
                            f"{coord}_{site['element']}{idx}_ph{i}", (site["xyz"][j],)
                        )[0]
                        for j, coord in enumerate("XYZ")
                    ]
                    for idx, site in enumerate(job["phases"][i - 1]["sites"])
                ],
                a_esd=params.get(f"Cell_A_ph{i}_pat1", (None, None))[1],
                scale=params[f"Scale_ph{i}_pat1"][0],
                wt_percent=float(weights[i - 1]),
            )
        )
    history = [
        dict(cycle=i, Rwp=float(v))
        for i, v in enumerate(re.findall(r"R-Factors:\s*[\d.]+\s+([\d.]+)", log), 1)
    ]
    result = dict(
        phases=phases,
        history=history,
        Rwp=history[-1]["Rwp"],
        converged="Convergence reached" in log,
        parameters={k: v[0] for k, v in params.items()},
        version=re.search(r"PROGRAM FullProf.*?\)", log).group(),
    )
    (folder / "native.json").write_text(json.dumps(result))
