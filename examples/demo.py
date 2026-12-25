"""Synthetic primitive cubic powder. Independent Gaussian simulation, not measurements."""
from pathlib import Path
from itertools import product
from collections import Counter
import numpy as np
import gemmi

out = Path(__file__).resolve().parent
(out / "demo.cif").write_text(
    """data_demo
_symmetry_space_group_name_H-M 'P m -3 m'
_cell_length_a 3.502
_cell_length_b 3.502
_cell_length_c 3.502
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_occupancy
_atom_site_B_iso_or_equiv
Fe1 Fe 0 0 0 1 1
"""
)
x = np.linspace(10, 100, 4501)
y = 105 + 50 * np.exp(-x / 50)
mult = Counter(h * h + k * k + l * l for h, k, l in product(range(-4, 5), repeat=3))
for n, count in mult.items():
    stol = np.sqrt(n) / (2 * 3.5)
    if n == 0 or stol * 1.5406 >= 1:
        continue
    t = np.arcsin(stol * 1.5406)
    f = gemmi.Element("Fe").it92.calculate_sf(stol**2) * np.exp(-(stol**2))
    lp = (1 + np.cos(2 * t) ** 2) / (np.sin(t) ** 2 * np.cos(t))
    dx = x - np.degrees(2 * t)
    width = 0.081 + 0.08 * np.tan(t)
    y += (
        0.002
        * count
        * f
        * f
        * lp
        / width
        * (
            0.55 * np.exp(-4 * np.log(2) * (dx / width) ** 2)
            + 0.45 / (1 + 4 * (dx / width) ** 2)
        )
    )
np.savetxt(
    out / "demo.xy", np.c_[x, np.random.default_rng(27).poisson(y)], fmt="%.3f %.0f"
)
