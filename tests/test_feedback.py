import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from xrdpilot import agent, core, feedback, providers

RAW = Path("examples/demo.xy")
CIF = Path("examples/demo.cif")
CLOUD = {"kind": "codex"}


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def session(self, **kwargs):
        return feedback.Session(
            self.root,
            RAW,
            [CIF],
            [],
            "fullprof",
            1.5406,
            12,
            "pilot.local.toml",
            progress=lambda msg: None,
            **kwargs,
        )

    def test_interior_minimum_of_squared_width(self):
        job = self.root / "checked"
        core.prepare(RAW, [CIF], job)
        # Both ends are positive, but the squared width at tan(theta)=0.5 is negative.
        params = {":0:U": 1, ":0:V": -1, ":0:W": 0.23}
        result = dict(
            parameters=params,
            range=[10, 80],
            converged=True,
            warnings=[],
            phases=[dict(wt_percent=100)],
        )
        self.assertTrue(agent.checks(job, result))
        params[":0:W"] = 0.26
        self.assertFalse(agent.checks(job, result))

    @unittest.skipUnless(Path("pilot.local.toml").is_file(), "Requires FullProf")
    def test_reserve_untried_profiles_before_stopping(self):
        s = self.session(patience=4, budget=6)
        s.begin(CLOUD)
        with patch.object(core, "execute", side_effect=RuntimeError("trial failed")):
            for action in ("background", "lorentz", "resolution"):
                s.step(s.state(), dict(action=action, reason="check"))
            self.assertEqual(s.state()["allowed"], ["instrument_width"])
            s.step(s.state(), dict(action="instrument_width", reason="last width"))
            self.assertIsNone(s.state())
            self.assertEqual(s.log["selected"], "baseline")

    def test_wrong_reference_stops_before_engine_or_model(self):
        seed = self.root / "seed"
        core.prepare(RAW, [CIF], seed)
        (seed / "result.json").write_text(json.dumps(dict(engine="fullprof", Rwp=10)))
        changed = self.root / RAW.name
        changed.write_bytes(RAW.read_bytes() + b"\n")
        s = self.session(seed=seed)
        s.raw = changed
        with patch.object(core, "execute") as engine, patch.object(
            providers, "codex"
        ) as model:
            with self.assertRaisesRegex(ValueError, "不匹配"):
                feedback.run_group([s], CLOUD)
            engine.assert_not_called()
            model.assert_not_called()

    @unittest.skipUnless(Path("pilot.local.toml").is_file(), "Requires FullProf")
    def test_feedback_keeps_accepted_fit_after_rejection(self):
        requests = []
        updates = []
        actions = iter(["width", "strain", "stop"])

        def next_step(prompt, shape, model):
            self.assertEqual(updates[-1].stage, "planning")
            self.assertEqual(updates[-2].stage, "result")
            self.assertTrue((updates[-2].folder / "profile.csv").exists())
            requests.append(json.loads(prompt.splitlines()[-1])["tasks"]["T1"])
            return json.dumps(
                {
                    "T1": dict(
                        action=next(actions), reason="profile check", diagnosis="width"
                    )
                }
            )

        s = self.session(on_event=updates.append)
        native = core.execute

        def execute(engine, folder, config, **kwargs):
            if folder.name != "baseline":
                decision = updates[-1]
                self.assertEqual(decision.stage, "decision")
                self.assertEqual(decision.reason, "profile check")
                self.assertEqual(
                    folder.name, f"r{decision.number:02}_{decision.action}"
                )
            return native(engine, folder, config, **kwargs)

        with patch.object(
            providers, "codex", side_effect=next_step
        ) as model, patch.object(core, "execute", side_effect=execute):
            (chosen,) = feedback.run_group([s], CLOUD)
        a = json.loads((self.root / "fullprof/audit.json").read_text())
        baseline, accepted, rejected = [e for e in updates if e.stage == "result"]
        self.assertEqual(baseline.retained, a["baseline"])
        self.assertEqual(accepted.outcome, "采纳")
        self.assertEqual(rejected.outcome, "回退")
        self.assertEqual(rejected.folder, accepted.folder)
        self.assertEqual(rejected.retained, chosen["Rwp"])
        self.assertEqual(rejected.trial, a["rounds"][1]["trial_Rwp"])
        self.assertTrue(rejected.issues)
        self.assertEqual(updates[-2].stage, "stop")
        self.assertEqual(len(requests), 3)
        self.assertIsNone(requests[0]["last"])
        self.assertFalse(requests[1]["last"]["rejected"])
        self.assertIn("changed", requests[1]["last"])
        self.assertEqual(requests[2]["profile"], "width")
        self.assertTrue(requests[2]["last"]["rejected"])
        self.assertNotIn("strain", requests[2]["allowed"])
        self.assertEqual(chosen["Rwp"], a["rounds"][0]["trial_Rwp"])
        self.assertLess(chosen["Rwp"], a["baseline"])
        for call in model.call_args_list:
            for token in (
                "demo",
                str(self.root),
                "2θ",
                str(a["baseline"]),
                str(chosen["Rwp"]),
                '"Rwp":',
                '"Rp":',
                '"trial_Rwp":',
                "CIF",
            ):
                self.assertNotIn(token, call.args[0])

    @unittest.skipUnless(Path("pilot.local.toml").is_file(), "Requires FullProf")
    def test_failed_trial_keeps_seed_and_triggers_patience(self):
        updates = []
        s = self.session(patience=1, on_event=updates.append)
        native = core.execute

        def execute(engine, folder, config, **kwargs):
            if folder.name == "baseline":
                return native(engine, folder, config, **kwargs)
            raise RuntimeError("native error with private file name")

        answer = json.dumps(
            {"T1": dict(action="width", reason="test", diagnosis="width")}
        )
        with patch.object(core, "execute", side_effect=execute), patch.object(
            providers, "codex", return_value=answer
        ) as model:
            (result,) = feedback.run_group([s], CLOUD)
        self.assertEqual(model.call_count, 1)
        self.assertEqual(result["Rwp"], s.log["baseline"])
        self.assertEqual(s.log["stop"], "连续未改善")
        self.assertTrue(s.last["rejected"])
        self.assertNotIn("private", str(s.last))
        failed = [e for e in updates if e.stage == "result"][-1]
        self.assertIsNone(failed.trial)
        self.assertEqual(failed.retained, result["Rwp"])
        self.assertEqual(failed.outcome, "失败")
