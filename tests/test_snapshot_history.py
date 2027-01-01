"""The weekly odds history must count points already won.

Pass mark, set on 1 January 2027 before the fix was written: every club's
title, top-four and relegation chance is within 3 percentage points of
``stakes`` in model.json, which pins the played results. Sampling noise
between the two runs (10,000 and 20,000 seasons) has a standard error of up to 0.6,
so 3 points only fails when the two are simulating different things.
"""

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import snapshot_history  # noqa: E402

PASS_MARK = 3.0


class SnapshotHistoryTest(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        os.chdir(ROOT)
        self.addCleanup(os.chdir, self._cwd)

    def test_matches_published_stakes(self):
        with open("model.json", encoding="utf-8") as fh:
            stakes = json.load(fh)["stakes"]["clubs"]
        clubs = snapshot_history.build_entry()["clubs"]
        self.assertEqual(set(clubs), set(stakes))
        for team, odds in clubs.items():
            for key in ("title", "top4", "rel"):
                self.assertAlmostEqual(odds[key], 100 * stakes[team][key],
                                       delta=PASS_MARK, msg=f"{team} {key}")

    def test_a_result_that_fits_no_fixture_stops_the_run(self):
        stray = [{"md": 1, "home": "Arsenal", "away": "Arsenal", "hg": 1, "ag": 0}]
        with self.assertRaises(ValueError):
            snapshot_history.build_entry(results=stray)


if __name__ == "__main__":
    unittest.main()
