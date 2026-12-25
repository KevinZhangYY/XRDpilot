import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from xrdpilot import benchmark, core, diagnostics, feedback, providers, screen

DEMO = Path("examples/demo.cif")


class PeakEvidenceTests(unittest.TestCase):
    def setUp(self):
        ctx = tempfile.TemporaryDirectory()
        self.addCleanup(ctx.cleanup)
        self.root = Path(ctx.name)

    def test_distinguish_shift_halo_and_unexplained_lines(self):
        x = np.arange(10, 80, 0.02)

        def bump(mu, sigma=0.075):
            return 500 * np.exp(-0.5 * ((x - mu) / sigma) ** 2)

        bg = np.full_like(x, 400.0)
        cal = bg + bump(25)
        obs = bg + bump(25.06) + bump(37) + bump(45) + bump(60, 1.1)
        np.savetxt(
            self.root / "profile.csv",
            np.c_[x, obs, cal, bg, obs - cal],
            delimiter=",",
            header="profile",
        )
        features = diagnostics.peaks(self.root)
        events = features["events"]
        self.assertEqual(
            {round(e["angle"]) for e in events if e["kind"] == "isolated"}, {37, 45}
        )
        self.assertTrue(any(e["kind"] == "shift" for e in events))
        self.assertTrue(any(e["kind"] == "broad" for e in events))
        with patch.object(
            screen, "lines", return_value=[(37, 1), (45, 0.7), (25, 0.5), (60, 0.4)]
        ):
            item = screen.match(self.root, [DEMO], 1.5406, features)[0]
        self.assertEqual(item["hits"], [37, 45])
        self.assertEqual(item["strong"], 2)
        self.assertEqual(sum(item["bins"]), 2)
        self.assertNotIn("angle", str(features["bins"]))

    def test_phases_require_matching_diagnosis(self):
        states = {"T1": dict(allowed=["phase_C1", "width"], evidence=[])}
        for a, d in (
            ("phase_C1", "width"),
            ("width", "missing_phase"),
            ("phase_C2", "missing_phase"),
        ):
            fake = {"T1": dict(action=a, diagnosis=d, reason="check")}
            with patch.object(providers, "codex", return_value=json.dumps(fake)):
                with self.assertRaises(ValueError):
                    providers.next_steps({"kind": "codex"}, states)

    def test_candidate_does_not_unfreeze_previous_tail(self):
        s = feedback.Session(
            self.root, "scan", [DEMO, DEMO], [DEMO], "fullprof", 1.54, 12, "config"
        )
        s.job, _, _ = core.prepare(
            "examples/demo.xy",
            [DEMO, DEMO],
            self.root / "base",
            options=dict(fixed_last=True),
        )
        s.best = (
            None,
            dict(options=s.job["options"], coeffs=12, range=[10, 80], points=3500),
        )
        s.log["screen"] = [dict(id="C1", hits=[20, 40], strong=1)]
        o, n, e = s.choices()["phase_C1"]
        self.assertTrue(o["fixed_last"] and o["fixed_previous"])
        self.assertFalse(s.choices()["unlock"][0]["fixed_last"])
        s.log["screen"][0]["strong"] = 0
        self.assertNotIn("phase_C1", s.choices())

    def test_mismatched_benchmark_never_exported(self):
        with patch.object(
            benchmark,
            "collect",
            side_effect=[
                {("demo", "gsas2"): (1, [12, 11])},
                {("demo", "gsas2"): (1, [12, 11, 10])},
            ],
        ):
            with self.assertRaises(ValueError):
                benchmark.compare(self.root, self.root)
        self.assertFalse((self.root / "benchmark.csv").exists())

    @unittest.skipUnless(Path("pilot.local.toml").is_file(), "Requires native engines")
    def test_background_is_refined_and_all_nodes_counted(self):
        for engine in ("gsas2", "fullprof"):
            dest = self.root / engine
            core.prepare(
                "examples/demo.xy", [DEMO], dest, coeffs=36, options=dict(linear=True)
            )
            core.execute(engine, dest)
            r = core.verify(engine, dest)
            self.assertTrue(r["converged"])
            self.assertEqual(
                sum("Back;" in k or "Bck_" in k for k in r["parameters"]), 36
            )
            self.assertTrue(r["Rwp"] < 12)
