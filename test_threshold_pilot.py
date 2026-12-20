import unittest


class ThresholdTest(unittest.TestCase):
    def test_threshold_selection_excludes_holdout_and_handles_close_scores(self):
        from threshold_pilot import tune, pick
        rows = [dict(split="dev", score=.63, gap=.16, best=0, expected=0),
                dict(split="dev", score=.67, gap=.02, best=0, expected=None)]
        rule = tune(rows, True)
        self.assertEqual([pick(r, rule) for r in rows], [0, None])
        self.assertEqual(tune(rows, False), (.35, 0))
        with self.assertRaises(ValueError):
            tune([*rows, dict(rows[0], split="test")], True)
