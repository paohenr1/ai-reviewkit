"""Offline checks for synthetic task scoring and routing accounting."""
import unittest
from decimal import Decimal

from benchmark import routing_report, score


class BenchmarkTests(unittest.TestCase):
    def test_cost_pilot_requires_matched_trials(self):
        from cost_pilot import report
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            report([])

    def test_cost_pilot_includes_correction_and_classifier(self):
        from cost_pilot import summarize
        first = dict(passed=False, openai_usd=.01, jev_tokens=1000, inputs=240, outputs=10, elapsed=1)
        retry = dict(passed=True, openai_usd=.02, jev_tokens=0, inputs=290, outputs=20, elapsed=4)
        self.assertEqual(summarize([[first, retry]]),
                         dict(first=0, final=1, rework=1, usd=.030042, jev_tokens=1000,
                              inputs=530, outputs=30, median_seconds=4))

    def test_shortlist_keeps_separate_routing_independent(self):
        from shortlist_pilot import MODES, payload, tasks, decisions, report
        rows = []
        for name, bank, query, *_ in tasks():
            for mode in MODES:
                body = payload(query, bank[:3], mode)
                answers = {k:("bounded" if k=="scope" else "answers" if k=="lesson_1" else "unrelated")
                           for k in body["questions"]}
                rows.append(dict(name=name, mode=mode, ids=[0,1,2], answers=answers,
                                 tokens=100, seconds=.1))
        plan = list(decisions(rows))
        self.assertEqual([(m,model,h,len(c)) for _,m,model,h,c in plan[:5]], [
            ("route","sol",None,1), ("repeat","sol",None,1), ("combined1","sol",None,1),
            ("combined3","sol",1,1), ("separate3","sol",1,2)])
        self.assertEqual(list(report(rows))[-1]["median_ms"],200)
        with self.assertRaises(ValueError):
            list(report(rows, []))

    def test_jev_pilot_keeps_candidate_out_of_task_only_requests(self):
        from jev_pilot import payload
        for mode in ("scope", "intent", "candidate"):
            body = payload("arena", "Choose a roster size.", "Private rule", mode)
            self.assertEqual(body["state"].get("candidate"), "Private rule" if mode=="candidate" else None)
            self.assertIn("scope", body["questions"])
            self.assertEqual("match" in body["questions"], mode=="candidate")

    def test_jev_pilot_rejects_incomplete_replay(self):
        from jev_pilot import report
        with self.assertRaises(ValueError):
            list(report([]))

    def test_threshold_selection_excludes_holdout_and_handles_close_scores(self):
        from threshold_pilot import tune, pick
        rows = [dict(split="dev", score=.63, gap=.16, best=0, expected=0),
                dict(split="dev", score=.67, gap=.02, best=0, expected=None)]
        rule = tune(rows, True)
        self.assertEqual([pick(r, rule) for r in rows], [0, None])
        self.assertEqual(tune(rows, False), (.35, 0))
        with self.assertRaises(ValueError):
            tune([*rows, dict(rows[0], split="test")], True)

    def test_retrieval_fallback_and_abstention(self):
        from retrieval_pilot import search
        bank = ["audit export format", "draft recovery"]
        index = {bank[0]: [1,0], bank[1]: [0,1],
                 "audit export": [0,1], "unsaved work": [0,1], "weather": [-1,0]}
        self.assertEqual(search(bank, "audit export", {"local":index}),
                         dict(keyword=0, local=1, hybrid_local=0))
        self.assertEqual(search(bank, "unsaved work", {"local":index}),
                         dict(keyword=None, local=1, hybrid_local=1))
        self.assertEqual(search(bank, "weather", {"local":index}),
                         dict(keyword=None, local=None, hybrid_local=None))

    def test_general_replay_separates_capture_from_retrieval(self):
        from general_pilot import CASES, report
        rows = [dict(project=p, guided=g, lesson=None, seconds=1, usd=0.01)
                for p in CASES for g in (True, False)]
        mobile = next(r for r in rows if r["project"] == "mobile" and r["guided"])
        mobile["lesson"] = "Preserve drafts in the editor."
        with self.assertRaises(ValueError):
            list(report(rows))
        mobile["verified"] = True
        recent, selective = list(report(rows))[-2:]
        self.assertEqual(recent["unrelated"], ["mobile"])
        self.assertEqual(selective["unrelated"], [])
        self.assertEqual(selective["hits"], 1)
        mobile["verified"] = False
        self.assertEqual(list(report(rows))[-1]["hits"], 0)
        with self.assertRaises(ValueError):
            list(report(rows[:-1]))

    def test_capture_fixture_requires_exact_edit_and_consistent_limit(self):
        from learning_pilot import correct, supported
        source = {"rows":80, "tabs":2}
        edits = [dict(source="settings.json", before="80", after="37")]
        self.assertTrue(correct("settings.json", source, edits, "rows", 37))
        self.assertFalse(correct("settings.json", source, [], "rows", 37))
        self.assertFalse(correct("other.json", source, edits, "rows", 37))
        self.assertTrue(supported("rows", "Queue batch limit 37. Never exceed 37."))
        self.assertFalse(supported("rows", "Queue batch limit 37 or 38."))

    def test_convention_retry_replays_only_missing_answers(self):
        from convention_pilot import report
        rows = [dict(task=key, arm=arm, seconds=2, usd=0.01,
                     passed=arm != "plain" or key == "tabs")
                for key in ("page_size", "rows", "tabs")
                for arm in ("plain", "memory", "inline")]
        results = {r["policy"]:r for r in report(rows)}
        self.assertEqual(results["plain"]["passed"], 1)
        self.assertEqual(results["plain-then-inline"],
                         dict(policy="plain-then-inline", passed=3, calls=5, usd="0.05", median_seconds=4))
        with self.assertRaises(ValueError):
            list(report(rows[:-1] + [rows[0]]))

    def test_memory_comparison_retries_only_the_failed_arm(self):
        from memory_pilot import report
        rows = [dict(case=case, model=model, memory=memory, seconds=2,
                     usd=0.02 if model == "sol" else 0.01,
                     status="failed" if case == "99c1402" and model == "terra" and not memory else "passed")
                for case in ("99c1402", "9c05876")
                for model, memory in (("terra", True), ("terra", False), ("sol", False))]
        replay = {r["memory"]: r for r in report(rows) if r["retry"]}
        self.assertEqual(replay[False]["usd"], "0.04")
        self.assertEqual(replay[True]["usd"], "0.02")
        self.assertEqual(replay[False]["failed"], [])
        with self.assertRaises(ValueError):
            list(report(rows[:-1] + [rows[0]]))

    def test_repair_retry_counts_both_attempts_and_retains_double_failure(self):
        import contextlib
        import io
        import json
        from coding_pilot import CASES, MODELS, fingerprint, report
        rows = []
        for i, case in enumerate(CASES):
            base = dict(case=case, digest=fingerprint(case), seconds=1)
            rows.append(dict(base, selected="sol", jev_tokens=100))
            for model in MODELS:
                failed = (i < 2 and model == "terra") or (i == 1 and model == "sol")
                rows.append(dict(base, model=model, usd=0.01, status="failed" if failed else "passed"))
        data = b"\n".join(json.dumps(row).encode() for row in rows)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            report(data)
        policies = {r["policy"]: r for r in map(json.loads, output.getvalue().splitlines())}
        retry = policies["terra-then-sol"]
        self.assertEqual(retry["failed"], ["pages"])
        self.assertEqual(Decimal(retry["usd"]), Decimal("0.08"))
        self.assertEqual(Decimal(policies["jev"]["usd"]), Decimal("0.0600252"))
        with self.assertRaises(ValueError):
            report(data.rsplit(b"\n", 1)[0])

    def test_repair_edits_use_original_locations(self):
        from coding_pilot import apply_edits
        source = {"a.py": "abc"}
        edits = [dict(source="a.py", before="a", after="bc"),
                 dict(source="a.py", before="bc", after="d")]
        self.assertEqual(apply_edits(source, edits), {"a.py": "bcd"})
        self.assertEqual(source, {"a.py": "abc"})
        for extra in (dict(source="a.py", before="ab", after=""),
                      dict(source="b.py", before="a", after="")):
            with self.assertRaises(ValueError):
                apply_edits(source, edits + [extra])

    def test_repair_grade_requires_exact_reviewed_bytes(self):
        from coding_pilot import grade
        import hashlib
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            grade(b"changed", hashlib.sha256(b"original").hexdigest())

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
