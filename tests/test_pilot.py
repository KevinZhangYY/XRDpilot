from pathlib import Path
import json
import struct
import tempfile
import unittest
import numpy as np
from xrdpilot import core, pattern, structure


class TestPipeline(unittest.TestCase):
    def setUp(self):
        ctx = tempfile.TemporaryDirectory()
        self.addCleanup(ctx.cleanup)
        self.root = Path(ctx.name)

    def test_fi_range_and_truncation(self):
        header = bytearray(200)
        header[:2] = b"FI"
        struct.pack_into("<5f", header, 98, 20, 10, 80, 0.02, 20)
        block = b"DA\0\0" + struct.pack("<IIHHI", 12, 8 + 4 * 3501, 4, 1, 3501)
        y = np.arange(3501, dtype="<f4")
        p = self.root / "a.raw"
        p.write_bytes(header + block + y.tobytes())
        xx, yy = pattern.read(p)
        np.testing.assert_array_equal(y, yy)
        np.testing.assert_allclose(xx[[0, -1]], [10, 80])
        p.write_bytes(p.read_bytes()[:-4])
        with self.assertRaises(ValueError):
            pattern.read(p)

    def test_mixed_site(self):
        p = self.root / "mix.cif"
        p.write_text(
            Path("examples/demo.cif")
            .read_text()
            .replace("Fe1 Fe", "M1 '0.70Zr + 0.30Ta'")
        )
        model = structure.phase(p, 1)
        self.assertEqual(
            [(s["element"], s["occ"], s["mult"]) for s in model["sites"]],
            [("Zr", 0.7, 1), ("Ta", 0.3, 1)],
        )

    def test_reject_out_of_range_and_recompute(self):
        root = self.root / "run"
        _, x, y = core.prepare("examples/demo.xy", ["examples/demo.cif"], root)
        (root / "engine.log").write_text("")
        info = dict(
            Rwp=10,
            converged=True,
            phases=[dict(wt_percent=100, scale=1, cell=[3.5] * 3 + [90] * 3)],
        )
        (root / "native.json").write_text(json.dumps(info))
        a = np.c_[x, y, 0.9 * y, y * 0]
        np.savetxt(root / "native.txt", a[6:])
        with self.assertRaises(ValueError):
            core.verify("fullprof", root)
        np.savetxt(root / "native.txt", a)
        result = core.verify("fullprof", root)
        self.assertAlmostEqual(result["Rwp"], 10)
        self.assertAlmostEqual(result["Rp"], 10)

    @unittest.skipUnless(
        Path("pilot.local.toml").is_file(), "Requires both external engines"
    )
    def test_engines(self):
        for engine in ("gsas2", "fullprof"):
            with self.subTest(engine=engine):
                dest = self.root / engine
                _, x, y = core.prepare("examples/demo.xy", ["examples/demo.cif"], dest)
                previews = []
                core.execute(engine, dest, on_event=previews.append)
                self.assertFalse((dest / "result.json").exists())
                self.assertTrue(previews)
                for e in previews:
                    angle, observed, calc, _, diff = e.preview
                    np.testing.assert_allclose(angle, x)
                    np.testing.assert_allclose(observed, y)
                    np.testing.assert_allclose(diff, y - calc)
                    self.assertGreater(e.trial, 0)
                    self.assertIsNone(e.retained)
                result = core.verify(engine, dest)
                self.assertTrue(result["converged"])
                self.assertLess(abs(result["phases"][0]["cell"][0] - 3.5), 0.001)
                self.assertLess(result["Rwp"], 12)
