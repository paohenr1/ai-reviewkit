"""Offline checks for synthetic task scoring and routing accounting."""
import unittest
from decimal import Decimal

from benchmark import routing_report, score


class BenchmarkTests(unittest.TestCase):
    def test_multifile_requires_both_edits_and_preserves_unrelated_values(self):
        from benchmark import MULTI, score_files
        _, sources, changes = MULTI[0]
        edits = [dict(source=name, before='"page_size": 20', after='"page_size": 40')
                 for name in ("app.json", "worker.json")]
        self.assertTrue(score_files(sources, edits, changes))
        self.assertFalse(score_files(sources, edits[:1], changes))
        self.assertFalse(score_files(sources, edits + [dict(source="app.json", before='"retries": 2',
                                                            after='"retries": 4')], changes))
        self.assertFalse(score_files(sources, edits + [dict(source="extra.json", before="1", after="2")], changes))

    def test_original_offsets_and_unrelated_changes(self):
        edits = [dict(before="10", after="2"), dict(before="2", after="4")]
        self.assertTrue(score(edits, {"rows": 2, "tabs": 4}))
        self.assertFalse(score(edits, {"rows": 2}))
        self.assertFalse(score([dict(before="2", after='4, "tabs":4')], {"tabs": 4}))

    def test_selective_replay_charges_four_classifications(self):
        rows = [dict(strategy=mode, task=i, model=mode, passed=i != 5,
                     openai_usd=.001, jev_tokens=1000 if mode == "jev" else 0, delegate_seconds=1)
                for mode in ("baseline", "explicit-terra", "jev") for i in range(6)]
        report = list(routing_report(rows))
        self.assertEqual(report[-1]["models"], ["explicit-terra"]*2 + ["jev"]*4)
        self.assertEqual(report[-1]["failed"], [5])
        self.assertEqual(Decimal(report[-1]["total_usd"]), Decimal("0.006168"))
        self.assertEqual(Decimal(report[-1]["usd_per_success"]), Decimal("0.0012336"))
        for invalid in (rows[:-1], rows + [rows[-1]], [dict(rows[0], suite="multi"), *rows[1:]]):
            with self.assertRaises(ValueError):
                list(routing_report(invalid))

    def test_multiple_file_capacity_boundaries(self):
        from benchmark import MULTI
        _, files, changes = MULTI[-1]
        workers = [files[k] for k in ("east.json", "west.json")]
        def peak(rows):
            return sum(w["replicas"] * (w["overhead_kib"] + rows*w["per_row_kib"]) for w in workers)
        available = (files["host.json"]["total_mib"]-files["host.json"]["reserve_mib"])*1024
        alignment = files["layout.json"]["alignment"]
        rows = changes["east.json"]["rows"]
        self.assertEqual(rows, changes["west.json"]["rows"])
        self.assertEqual(rows % alignment, 0)
        self.assertEqual(peak(rows), changes["monitor.json"]["peak_kib"])
        self.assertLessEqual(peak(rows), available)
        self.assertGreater(peak(rows+alignment), available)

    def test_sol_replay_replaces_only_astra_attempts(self):
        baseline = [dict(suite="multi", strategy="baseline", task=i, model="sol" if i < 4 else "astra",
                         passed=True, openai_usd=.001, jev_tokens=0, delegate_seconds=1)
                    for i in range(6)]
        rows = baseline + [dict(r, strategy="explicit-terra", model="terra") for r in baseline]
        controls = [dict(rows[i], model="sol", strategy="sol-control", openai_usd=.002)
                    for i in (4, 5)]
        with self.assertRaises(ValueError):
            list(routing_report(rows + controls[:1]))
        report = list(routing_report(rows + controls))[-1]
        self.assertEqual(report["models"], ["sol"]*6)
        self.assertEqual(Decimal(report["total_usd"]), Decimal("0.008"))
