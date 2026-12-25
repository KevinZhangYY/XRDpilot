"""Fast, independent powder-line screen; it never replaces the engine fit."""
import gemmi
import numpy as np
from . import structure


def lines(model, wavelength, low, high):
    # Full orbit and all signed hkl give the special-site and reflection multiplicities.
    cell = gemmi.UnitCell(*model["cell"])
    sg = gemmi.find_spacegroup_by_name(model["sg"])
    dmin = wavelength / (2 * np.sin(np.deg2rad(high / 2)))
    if cell.volume / dmin**3 > 40000:
        raise ValueError("Reflection list too large")
    h = gemmi.make_miller_array(cell, sg, dmin, unique=True)
    stol = 0.5 / cell.calculate_d_array(h)
    t = 2 * np.rad2deg(np.arcsin(stol * wavelength))
    ops = list(sg.operations())
    sf = np.zeros(len(h), complex)
    for s in model["sites"]:
        orbit = np.array([op.apply_to_xyz(s["xyz"]) for op in ops])
        f = gemmi.Element(s["element"]).it92
        ff = np.array([f.calculate_sf(q) for q in stol**2])
        sf += (
            s["occ"]
            * s["mult"]
            * ff
            * np.exp(-s["b"] * stol**2)
            * np.exp(2j * np.pi * (h @ orbit.T)).mean(axis=1)
        )
    mult = np.array(
        [
            len(
                {
                    tuple(sign * np.array(op.apply_to_hkl(row)))
                    for op in ops
                    for sign in [-1, 1]
                }
            )
            for row in h
        ]
    )
    theta = np.deg2rad(t / 2)
    intensity = (
        abs(sf) ** 2
        * mult
        * (1 + np.cos(2 * theta) ** 2)
        / (np.sin(theta) ** 2 * np.cos(theta))
    )
    peaks = {}
    for angle, value in zip(t, intensity):
        if low <= angle <= high:
            key = round(float(angle), 3)
            peaks[key] = peaks.get(key, 0) + float(value)
    merged = []
    for angle, power in sorted(peaks.items(), key=lambda item: -item[1]):
        if not any(abs(angle - v[0]) < 0.32 for v in merged):
            merged.append((angle, power))
        if len(merged) == 12:
            break
    return [
        (a, w / merged[0][1]) for a, w in merged if w > 0 and w >= 0.07 * merged[0][1]
    ]


def rank(folder, candidates, wavelength):
    x, y, c, b, d = np.loadtxt(folder / "profile.csv", delimiter=",", skiprows=1).T
    z = d / np.sqrt(np.maximum(y, 1))
    rows = []
    for i, path in enumerate(candidates):
        entry = {"id": f"C{i+1}", "file": path.name, "score": 0.0, "hits": []}
        rows.append(entry)
        try:
            model = structure.phase(path, 1)
            peaks = lines(model, wavelength, x[0], x[-1])
            entry["elements"] = sorted({s["element"] for s in model["sites"]})
            entry["sg"] = model["sg"]
            entry["major_lines"] = [a for a, _ in peaks]
            for a, w in peaks:
                mask = abs(x - a) < 0.14
                if not mask.any():
                    continue
                projection = z[mask].sum() / np.sqrt(mask.sum())
                # Count a line only if not already explained by a strong host reflection.
                if projection > 3.5 and (c - b)[mask].max() < 0.06 * y.max():
                    entry["hits"].append(a)
                    entry["score"] += round(float(np.sqrt(w) * min(projection, 25)), 3)
        except Exception as exc:
            entry["error"] = str(exc)[:200]
    return sorted(rows, key=lambda r: -r["score"])


def match(folder, candidates, wavelength, features, zero=0.0):
    """Match one independent positive lobe per reflection; exclude host shoulders."""
    rows = rank(folder, candidates, wavelength)
    for row in rows:
        if row.get("error"):
            continue
        evidence = []
        used = set()
        for angle in row["major_lines"]:
            options = []
            for idx, peak in enumerate(features["events"]):
                if peak["kind"] != "isolated" or idx in used:
                    continue
                error = peak["angle"] - (angle + zero)
                tol = float(np.clip(0.45 * peak["width"] + 0.045, 0.07, 0.14))
                if abs(error) <= tol and any(
                    abs(a - angle) < 0.001 for a in row["hits"]
                ):
                    options.append((abs(error) / tol, idx))
            if not options:
                continue
            _, idx = min(options)
            used.add(idx)
            e = features["events"][idx]
            evidence.append(
                dict(
                    line=angle,
                    observed=e["angle"],
                    width=e["width"],
                    band=e["band"],
                    prominence=e["prominence"],
                )
            )
        strong = sum(m["line"] in row["major_lines"][:3] for m in evidence)
        row.update(
            matches=evidence,
            hits=[m["line"] for m in evidence],
            strong=strong,
            bins=[sum(m["band"] == b for m in evidence) for b in range(3)],
            score=round(
                sum(min(m["prominence"], 15) for m in evidence) + 4 * strong, 3
            ),
        )
    return sorted(rows, key=lambda r: -r["score"])
