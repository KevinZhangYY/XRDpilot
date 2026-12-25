import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
from xrdpilot import agent, core, providers, screen, structure

RAW = Path("examples/demo.xy")
CIF = Path("examples/demo.cif")


class AgentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_model_input_and_plan_boundary(self):
        opts = dict(
            kind="api", model="cloud", base="https://example.org/v1", key="test-key"
        )
        states = {"T1": {"allowed": ["width", "phase_C1"]}}
        answer = {"T1": {"action": "width", "reason": "check width"}}
        with patch.dict(os.environ, XRDPILOT_API_KEY="do-not-forward"), patch(
            "requests.Session.post"
        ) as send:
            send.return_value.status_code = 200
            send.return_value.json.return_value = {
                "choices": [{"message": {"content": json.dumps(answer)}}]
            }
            self.assertEqual(providers.next_steps(opts, states), answer)
            data = send.call_args.kwargs
            self.assertFalse(data["allow_redirects"])
            self.assertNotIn("do-not-forward", str(data))
            self.assertNotIn("test-key", str(data["json"]))
            for bad in [
                {"T2": answer["T1"]},
                {"T1": dict(action="phase_C2", reason="bad")},
                {"T1": dict(action="width", reason="bad", run="shell")},
            ]:
                send.return_value.json.return_value["choices"][0]["message"][
                    "content"
                ] = json.dumps(bad)
                with self.assertRaises(ValueError):
                    providers.next_steps(opts, states)
        for url in (
            "http://example.org/v1",
            "https://localhost:8080",
            "https://127.0.0.1",
            "https://127.1",
            "https://[::1]",
            "https://192.168.1.10",
            "https://model.local",
        ):
            with self.assertRaises(ValueError):
                providers.require_cloud(dict(opts, base=url))

    def test_positive_residuals_exclude_strong_host_peaks(self):
        phase = structure.phase(CIF, 1)
        peaks = screen.lines(phase, 1.5406, 10, 80)
        self.assertGreaterEqual(len(peaks), 3)
        x = np.arange(10, 80, 0.02)
        y = np.full_like(x, 100.0)
        for a, _ in peaks[:3]:
            y[abs(x - a) < 0.08] += 500
        c = np.full_like(x, 100.0)
        c[abs(x - peaks[0][0]) < 0.05] += 130
        np.savetxt(
            self.root / "profile.csv",
            np.c_[x, y, c, np.full_like(x, 100), y - c],
            delimiter=",",
            header="profile",
        )
        row = screen.rank(self.root, [CIF], 1.5406)[0]
        self.assertEqual(row["hits"], [a for a, _ in peaks[1:3]])

    def test_model_selection_checks(self):
        old = dict(Rwp=10.0, points=3000, parameters={"a": 1})
        self.assertGreater(
            agent.improvement(dict(old, Rwp=9.999, parameters=dict(a=1, b=2)), old), 0
        )
        core.prepare(RAW, [CIF], self.root / "trial")
        res = dict(
            converged=True,
            phases=[{"wt_percent": 100}],
            warnings=[],
            parameters={"Or1_ph1_pat1": 2.1, ":0:W": -0.3},
        )
        self.assertEqual(len(agent.checks(self.root / "trial", res)), 2)

    @unittest.skipUnless(Path("pilot.local.toml").is_file(), "Requires both engines")
    def test_manual_freeze_and_agent_rollback(self):
        for engine in ("fullprof", "gsas2"):
            with self.subTest(engine=engine):
                p = self.root / ("fixed-" + engine)
                core.prepare(
                    RAW, [CIF], p, options=dict(cell=False, zero=False, profile="fixed")
                )
                core.execute(engine, p)
                r = core.verify(engine, p)
                self.assertAlmostEqual(r["phases"][0]["cell"][0], 3.502, 5)
                self.assertFalse(any("Zero" in k for k in r["parameters"]))
        chosen = agent.optimize(
            self.root,
            RAW,
            [CIF],
            [],
            "fullprof",
            1.5406,
            12,
            "pilot.local.toml",
            budget=2,
            progress=lambda _: None,
        )
        audit = json.loads((self.root / "fullprof/audit.json").read_text())
        self.assertLess(chosen["Rwp"], audit["baseline"])
        self.assertEqual(audit["selected"], "width")
        self.assertFalse(audit["trials"][-1]["accepted"])
        np.testing.assert_allclose(
            np.loadtxt(self.root / "fullprof/profile.csv", skiprows=1, delimiter=",")[
                :, :2
            ],
            np.loadtxt(RAW)[:, :2],
        )
