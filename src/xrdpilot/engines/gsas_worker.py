"""Executed in the external GSAS-II Python, not the frontend interpreter."""
import json
import os
from pathlib import Path
import numpy as np
from GSASII import GSASIIscriptable as G, git_verinfo

job = json.loads(Path("job.json").read_text())
lam = job["wavelength"]
o = job["options"]
wave = f"Lam1:{lam};Lam2:1.54442;I(L2)/I(L1):0.5" if o["doublet"] else f"Lam:{lam}"
Path("lab.instprm").write_text(
    "#GSAS-II instrument parameter file for lab data\nType:PXC;Bank:1\n"
    f"{wave};Zero:0.0;Polariz.:0.5;Azimuth:0.0\n"
    "U:8.0;V:0.0;W:2.8854;X:3.0;Y:5.0;Z:0.0;SH/L:0.002\n"
)
proj = G.G2Project(newgpx="fit.gpx")
h = proj.add_powder_histogram("scan.xye", "lab.instprm", fmthint="xye")
phases = [
    proj.add_phase(p["name"] + ".cif", phasename=p["name"], histograms=[h])
    for p in job["phases"]
]
proj.set_Controls("cycles", 12)
h.set_refinements(
    {
        "Background": {
            "type": "lin interpolate" if o["linear"] else "chebyschev-1",
            "no. coeffs": job["coeffs"],
            "refine": True,
        }
    }
)
h.data["Sample Parameters"]["Scale"][1] = False
for phase in phases:
    phase.set_HAP_refinements({"Scale": True})
if o["geometry"] == "angular":
    h.data["Sample Parameters"].update(
        {
            "Type": "Bragg-Brentano",
            "SurfRoughA": [0.035, False],
            "SurfRoughB": [0.37, False],
            "Shift": [0.0, False],
            "Transparency": [0.0, False],
        }
    )
history = []
n_active = len(phases) - int(o["fixed_last"]) - int(o["fixed_previous"])
major = phases[:n_active]
widths = {
    "standard": ["Y"],
    "width": ["Y", "W"],
    "shape": ["Y", "W", "X"],
    "gaussian": ["Y", "U", "W"],
    "strain": ["Y", "U"],
    "fixed": [],
    "lorentz": ["X", "Y"],
    "resolution": ["U", "V", "W"],
    "size_width": ["X", "W"],
    "caglioti": ["U", "V", "W", "Y"],
    "instrument_width": ["U", "W"],
}
stages = ["scale_background"]
if o["cell"] or o["zero"]:
    stages.append("cell_zero")
if widths[o["profile"]]:
    stages.append("profile")
if o["texture"]:
    stages.append("texture")
if o["oxygen"] or o["axial"]:
    stages.append("coordinates")
preview = os.environ.get("XRDPILOT_STAGE_DIR")
for index, stage in enumerate(stages):
    if stage == "cell_zero":
        if o["cell"]:
            for phase in major:
                phase.set_refinements({"Cell": True})
        if o["zero"]:
            h.set_refinements({"Instrument Parameters": ["Zero"]})
    if stage == "profile":
        h.set_refinements({"Instrument Parameters": widths[o["profile"]]})
    if stage == "texture":
        for phase in major:
            phase.data["Histograms"][h.name]["Pref.Ori."][3] = [0, 0, 1]
            phase.set_HAP_refinements({"Pref.Ori.": True})
    if stage == "coordinates":
        for phase, model in zip(major, job["phases"]):
            flags = {
                f"{s['element']}{i}": "X"
                for i, s in enumerate(model["sites"])
                if (
                    o["oxygen"]
                    and s["element"] == "O"
                    and s["mult"] == model["general"]
                )
                or (o["axial"] and s["axial"])
            }
            if flags:
                phase.set_refinements({"Atoms": flags})
    proj.refine()
    h = proj.histogram(0)
    phases = proj.phases()
    major = phases[:n_active]
    history.append(dict(stage=stage, Rwp=float(h.get_wR())))
    print("STAGE", history[-1])
    if preview and index < len(stages) - 1:
        # Only publish whole snapshots, never a partially written profile.
        pending = Path(preview) / "pending.npy"
        try:
            np.save(
                pending,
                np.array(
                    [
                        np.asarray(h.getdata(k))
                        for k in ("X", "Yobs", "Ycalc", "Background")
                    ]
                ),
            )
            pending.replace(pending.with_name(f"{index}-{stage}.npy"))
        except (ValueError, OSError) as exc:
            print("Preview unavailable:", exc)
    proj.save()
info = []
mass_scales = []
for p in phases:
    cell, esd = p.get_cell_and_esd()
    mass_scales.append(
        p.data["General"]["Mass"] * p.data["Histograms"][h.name]["Scale"][0]
    )
    info.append(
        dict(
            cell=list(p.get_cell().values())[:6],
            a_esd=esd.get("length_a"),
            xyz=[list(a.coordinates) for a in p.atoms()],
            scale=p.data["Histograms"][h.name]["Scale"][0],
        )
    )
for row, mass in zip(info, mass_scales):
    row["wt_percent"] = 100 * mass / sum(mass_scales)
np.savetxt(
    "native.txt",
    np.column_stack(
        [np.asarray(h.getdata(k)) for k in ("X", "Yobs", "Ycalc", "Background")]
    ),
)
cov = proj.data["Covariance"]["data"]
Path("native.json").write_text(
    json.dumps(
        dict(
            phases=info,
            history=history,
            Rwp=h.get_wR(),
            version=git_verinfo.git_versiontag,
            converged=cov["Rvals"].get("converged"),
            parameters=dict(zip(cov["varyList"], cov["variables"])),
        ),
        default=float,
    )
)
