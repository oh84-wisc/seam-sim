"""T1 helper tests on dummy data (T1-8). No face, no model. Run: .venv/bin/python -m unittest discover -s f0/tests -v"""
import unittest

import numpy as np

import s3_support as S          # noqa: F401  (puts f0/scripts on sys.path)

import h_drift
import t1_lib


class T1Helpers(unittest.TestCase):
    def test_area_pct(self):
        m = np.zeros((100, 100), np.uint8)
        m[:10, :50] = 255
        self.assertAlmostEqual(t1_lib.area_pct(m), 5.0)

    def test_area_check(self):
        p = {"min_area_pct": 0.3, "max_area_pct": 1.8}
        self.assertEqual(t1_lib.area_check(0.29, p), "below_min")
        self.assertEqual(t1_lib.area_check(0.3, p), "ok")
        self.assertEqual(t1_lib.area_check(1.8, p), "ok")
        self.assertEqual(t1_lib.area_check(1.81, p), "above_max")

    def test_swap_gate(self):
        self.assertTrue(t1_lib.swap_gate(500.0))
        self.assertFalse(t1_lib.swap_gate(1024.0))
        self.assertFalse(t1_lib.swap_gate(2901.5))

    def test_drift_helpers_on_dummy_data(self):
        import json
        proc = json.loads((S.HERE.parent / "procedures.json").read_text())["procedures"]["P-03"]
        geom = h_drift.build_geometry(S.stub_landmarks(), proc)
        a = np.full((1024, 1024, 3), 128, np.uint8)
        self.assertEqual(h_drift.drift_metrics(a, a, geom)["drift_outside_mean"], 0.0)
        b = np.clip(a.astype(int) + 20, 0, 255).astype(np.uint8)
        self.assertAlmostEqual(h_drift.drift_metrics(a, b, geom)["drift_outside_mean"], 20.0, delta=0.5)


class T1B2Rules(unittest.TestCase):
    def test_b2_stop_rule_constants_match_f0(self):
        """t1_b2.py uses the F0 numbers: 20 min hard timeout, 10 min slow, +2 GB swap cap (spec 6.1)."""
        import h_rules
        c = h_rules.RULE_CFG_DEFAULT
        self.assertEqual((c.hard_timeout_s, c.slow_s, c.swap_cap_mb), (1200.0, 600.0, 2048.0))


if __name__ == "__main__":
    unittest.main()
