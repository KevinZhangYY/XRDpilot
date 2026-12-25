"""Convert one asymmetric unit to explicit neutral, isotropic sites."""
import re
import gemmi
import numpy as np


def phase(path, index):
    block = next(
        (
            b
            for b in gemmi.cif.read_file(str(path))
            if b.find_value("_cell_length_a") and b.find_loop("_atom_site_fract_x")
        ),
        None,
    )
    if block is None:
        raise ValueError("No CIF block with a cell and atom sites")
    model = gemmi.make_small_structure_from_block(block)
    sg = model.spacegroup
    if not sg or not model.sites:
        raise ValueError("Space group or sites missing")
    system = sg.crystal_system_str()
    if system not in {
        "cubic",
        "tetragonal",
        "orthorhombic",
        "hexagonal",
        "monoclinic",
        "triclinic",
    } or (system == "monoclinic" and sg.monoclinic_unique_axis() != "b"):
        raise ValueError("Unsupported setting: " + sg.xhm())
    sites = []
    ops = sg.operations()
    for site in model.sites:
        xyz = np.array(list(site.fract))
        orbit = np.array([op.apply_to_xyz(xyz) for op in ops])
        delta = orbit - xyz
        delta -= np.round(delta)
        fixes = np.max(np.abs(delta), axis=1) < 0.0002
        xyz += delta[fixes].mean(axis=0)
        mult = len(ops) / int(fixes.sum())
        if not mult.is_integer():
            raise ValueError("Ambiguous site multiplicity")
        # z must be the sole free coordinate of this special site.
        rotations = np.array([np.asarray(op.rot) / op.DEN for op in ops])[fixes]
        constraints = (rotations - np.eye(3)).reshape(-1, 3)
        z_only = not constraints[:, 2].any() and np.linalg.matrix_rank(constraints) == 2
        mixed = re.findall(r"([\d.]+)\s*([A-Z][a-z]?)", site.type_symbol)
        if mixed:
            if not np.isclose(sum(float(t) for t, _ in mixed), 1):
                raise ValueError("Check mixed-site fractions")
        else:
            mixed = [(1, site.element.name)]
        for fraction, element in mixed:
            occ = site.occ * float(fraction)
            if gemmi.Element(element).atomic_number == 0 or not (0 < occ <= 1):
                raise ValueError("Invalid atom or occupancy: " + site.label)
            sites.append(
                dict(
                    element=element,
                    xyz=xyz.tolist(),
                    occ=occ,
                    mult=int(mult),
                    axial=bool(
                        z_only
                        and gemmi.Element(element).atomic_number > 20
                        and len(mixed) == 1
                    ),
                    b=8 * np.pi**2 * site.u_iso if site.u_iso > 0 else 1.0,
                )
            )
    return dict(
        name=f"phase{index}",
        source=path.name,
        block=block.name,
        sg=sg.xhm(),
        system=system,
        cell=list(model.cell.parameters),
        sites=sites,
        general=len(ops),
    )


def cif(p):
    rows = ["data_" + p["name"], "_symmetry_space_group_name_H-M '" + p["sg"] + "'"]
    for k, v in zip(
        "length_a length_b length_c angle_alpha angle_beta angle_gamma".split(),
        p["cell"],
    ):
        rows.append(f"_cell_{k} {v}")
    rows.append("loop_")
    for (
        key
    ) in "label type_symbol fract_x fract_y fract_z occupancy B_iso_or_equiv".split():
        rows.append("_atom_site_" + key)
    for i, s in enumerate(p["sites"]):
        el = s["element"]
        rows.append(" ".join(map(str, [el + str(i), el, *s["xyz"], s["occ"], s["b"]])))
    return "\n".join(rows) + "\n"
