"""thresholds.py: a cut-off with no answered records must not stop the search."""

import contextlib
import importlib.util
import io
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PATH = ROOT / "skills" / "vakyn-check" / "examples" / "thresholds.py"
spec = importlib.util.spec_from_file_location("thresholds_under_test", PATH)
thresholds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(thresholds)


class EmptyTopCutoff(unittest.TestCase):
    def test_choose_skips_a_top_cutoff_with_no_records(self):
        # 20 records, all right, confidences 0.70 to 0.97: nothing reaches 0.99.
        rows = [{"conf": 0.70 + 0.0142 * i, "pick": "a", "label": "a"} for i in range(20)]
        stats = [thresholds.at(rows, t) for t in thresholds.CANDIDATES]
        self.assertEqual(stats[-1]["n"], 0)  # the 0.99 cut-off answers nothing
        chosen = thresholds.choose(stats, 0.02)
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen["t"], 0.0)
        self.assertEqual(chosen["errors"], 0)

    def test_choose_still_stops_at_a_cutoff_that_misses_the_target(self):
        rows = [{"conf": 0.75, "pick": "a", "label": "b"}] + [{"conf": 0.9, "pick": "a", "label": "a"}] * 10
        chosen = thresholds.choose([thresholds.at(rows, t) for t in thresholds.CANDIDATES], 0.02)
        self.assertEqual(chosen["t"], 0.8)

    def test_noul_sides_skips_a_cutoff_with_no_records(self):
        # no noul at or above 0.95 or at or below 0.01: those cut-offs answer nothing and must be skipped
        rows = [{"noul": 0.92, "label": True}] * 8 + [{"noul": 0.05, "label": False}] * 8
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            thresholds.noul_sides(rows, 0.02)
        self.assertIn("yes: act when noul >= 0.5: 8 records, 0 wrong", out.getvalue())
        self.assertIn("no: act when noul <= 0.5: 8 records, 0 wrong", out.getvalue())


if __name__ == "__main__":
    unittest.main()
