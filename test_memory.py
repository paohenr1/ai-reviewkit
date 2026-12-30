import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


class SemanticRuntime(unittest.TestCase):
    def test_shortlist_cache_refreshes_without_retaining_queries(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        import memory_semantic as semantic
        from engine import fingerprint
        try:
            import numpy as np
        except ImportError:
            self.skipTest("Optional NumPy dependency unavailable")

        def encode(texts):
            return np.array([[float(t), 1] for t in texts])

        ranker = semantic.LessonRanker()
        pool = [str(n) for n in range(18)]
        def search(query):
            return ranker.shortlist(query, pool, fingerprint(pool))

        with patch.object(semantic, "embeddings", side_effect=ValueError("load failed")):
            self.assertEqual(search("1"), ([], "unavailable"))
        barrier = Barrier(2)
        def concurrent_search(query):
            barrier.wait(timeout=10)
            return search(query)

        with patch.object(semantic, "embeddings", side_effect=encode) as embed:
            with ThreadPoolExecutor(max_workers=2) as workers:
                results = list(workers.map(concurrent_search, ["1", "-1"]))
            self.assertEqual(results, [(["17","16","15"],"minilm"), (["0","1","2"],"minilm")])
            self.assertCountEqual([call.args[0] for call in embed.call_args_list],
                                  [pool[15:], ["1",*pool[:15]], ["-1",*pool[:15]]])
            pool[-1] = "99"
            self.assertEqual(search("2")[0], ["99","16","15"])
            pool.pop()
            self.assertEqual(search("3")[0], ["16","15","14"])
            pool.clear()
            self.assertEqual(search("4"), ([], "empty"))
            pool.extend(str(n) for n in range(15))
            self.assertEqual(search("5")[0], ["14","13","12"])

    def test_optional_runtime_retries_and_isolates_concurrent_queries(self):
        import memory_semantic as semantic
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        semantic._load_minilm.cache_clear()
        self.addCleanup(semantic._load_minilm.cache_clear)
        with (
            patch.dict(sys.modules, {'numpy': None}),
            self.assertRaisesRegex(ValueError, 'optional'),
        ):
            semantic.embeddings(["missing"])
        try:
            import numpy as np
            import onnxruntime as ort
            from importlib import import_module
            import_module("tokenizers")
        except ImportError:
            self.skipTest("Optional MiniLM dependencies unavailable")
        with (
            patch.object(Path, 'read_bytes', return_value=b'corrupt'),
            self.assertRaisesRegex(ValueError, 'Unexpected MiniLM asset'),
        ):
            semantic.embeddings(["invalid"])
        folder = Path.home() / ".cache/infertrim/minilm"
        if not all((folder / name).is_file() for name in ("tokenizer.json","model_quint8_avx2.onnx")):
            self.skipTest("Optional MiniLM assets unavailable")
        with (
            patch.object(ort, 'InferenceSession', side_effect=RuntimeError('failed session')),
            self.assertRaisesRegex(RuntimeError, 'failed session'),
        ):
            semantic.embeddings(["failed"])
        texts = ["Cancel a ticket", "Export tabular data", "Restore drafts", "Start the pump"]
        barrier = Barrier(len(texts))
        def query(text):
            barrier.wait(timeout=10)
            return semantic.embeddings([text])[0]
        with patch.object(ort, "InferenceSession", wraps=ort.InferenceSession) as load:
            with ThreadPoolExecutor(max_workers=len(texts)) as workers:
                actual = list(workers.map(query, texts))
            expected = semantic.embeddings(texts)
            self.assertEqual(load.call_count, 1)
        self.assertFalse(np.allclose(expected[0], expected[1]))
        for text, vector in zip(texts, actual, strict=True):
            np.testing.assert_allclose(vector, semantic.embeddings([text])[0], atol=1e-6)


class LocalMemory(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root / "cases.json"
        self.home = self.root / "store"
        self.case = dict(id="price", title="Closing price", category="numbers",
                         component="quotes", revision="v1", correction="v2",
                         finding="Wrong unit", check="Change unit only", expected="Reject cents",
                         status="corrected", evidence=[dict(label="record", text="proof",
                         sha256=hashlib.sha256(b"proof").hexdigest())])
        self.pack = dict(version=1, cases=[self.case])
        self.save()

    def save(self):
        self.file.write_text(json.dumps(self.pack), encoding="utf-8")

    def cli(self, *args, fail=False, flag=()):
        p = subprocess.run([sys.executable, "-B", Path(__file__).with_name("review.py"),
                            "--project", self.root, *flag, "memory", *args],
                           env=dict(os.environ, INFERTRIM_HOME=str(self.home)), capture_output=True)
        self.assertEqual(p.returncode, int(fail), p.stderr)
        return p.stderr if fail else json.loads(p.stdout)

    def journal(self, *args, fail=False):
        return self.cli("preview", "journal.md", *args, fail=fail)

    def test_journal_preview_tracks_sources_without_importing(self):
        note = "## Fix\nP2. Wrong unit\nCheck: Change unit only\nExpected: Reject cents\n"
        (self.root / "journal.md").write_text(
            note * 2 + "## Passed\nAll tests passed.\n[review](history.md#prior)\n")
        (self.root / "history.md").write_text('<a id="prior"></a>\n\n## Older\nP1. Missing row\n')
        self.journal(fail=True)
        result = self.journal("--history", "history.md")
        self.assertEqual(result["counts"], {"candidate": 2, "duplicate": 1, "unclassified": 1})
        self.assertEqual(result["items"][0]["check"], "Change unit only")
        self.assertEqual(result["items"][-1]["source"], "history.md")
        self.assertEqual(result["api_requests"], 0)
        self.assertFalse(self.home.exists())
        (self.root / "history.md").write_text("## Other\nP2. unrelated")
        self.journal("--history", "history.md", fail=True)

    def test_collection_preview_matches_local_cases_and_refuses_to_overwrite(self):
        self.ingest()
        def plan():
            return self.cli("preview", "cases.json")
        self.assertEqual(plan()["counts"], {"existing": 1})
        self.case["expected"] = "Different"
        self.save()
        self.assertEqual(plan()["counts"], {"conflict": 1})
        self.case.update(id="other", status="unresolved")
        self.save()
        self.assertEqual(plan()["counts"], {"held": 1})
        self.assertEqual(self.cli("inspect", "price")["expected"], "Reject cents")

    def test_preview_hashes_exact_bytes_and_groups_subheadings(self):
        raw = (b"\xef\xbb\xbf# Reviews\r\nP2 summary\r\n## Unit\r\n### Finding\r\n"
               b"P2. Wrong unit\r\n### Resolution\r\nCheck: USD\r\n"
               b"~~~\r\n[x](missing.md#example)\r\n~~~\r\n## Current checkpoint\r\nP2 summary")
        (self.root / "journal.md").write_bytes(raw)
        result = self.journal("--usd-per-million", "2")
        self.assertEqual(result["counts"], {"candidate": 1, "unclassified": 1})
        self.assertEqual(result["inputs"]["journal.md"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["items"][0]["check"], "USD")
        self.assertEqual(result["estimated_usd"], result["estimated_tokens"] * 2 / 1e6)

    def test_consolidation_preserves_disagreements_and_source_offsets(self):
        note = "Finding: Incorrect unit\nCheck: Change unit\nExpected: Hold\n"
        (self.root / "journal.md").write_text(
            "## Alpha\n" + note + "## Bravo\n" + note +
            "## Other\n" + note.replace("Hold", "Accept") +
            "## Parser Phase 4 audit\nP2. Wrong date\n## Parser Phase 4 follow-up\nP2. Other issue\n")
        result = self.journal("--consolidate", "--limit", "1")
        self.assertEqual((result["total"], result["members"], result["singletons"]), (2, 4, 1))
        group = result["items"][0]
        self.assertEqual(group["basis"], "matching_check")
        self.assertEqual(group["offsets"], [0, 1])
        self.assertEqual(group["last"]["line"], 5)
        page = self.journal("--consolidate", "--offset", str(result["next_offset"]))
        self.assertEqual(page["items"][0]["basis"], "related_topic")
        self.assertTrue(page["items"][0]["requires_review"])
        self.assertFalse(self.home.exists())

    def test_generic_review_heading_is_not_a_topic(self):
        (self.root / "journal.md").write_text(
            "## Independent re-review of price columns\nP2. Unit\n"
            "## Independent re-review of archive recovery\nP2. Missing object\n")
        result = self.journal("--consolidate")
        self.assertEqual((result["items"], result["singletons"]), ([], 2))

    def test_distill_preserves_conflicting_outcomes_and_sources(self):
        note = ("Finding: Wrong amount\nCause: Unit omitted\nFix: Read unit\n"
                "Check: Use cents\nExpected: Hold\n")
        (self.root / "journal.md").write_text(
            "## One\nRevision: first\n" + note + "## Two\nRevision: second\n" + note +
            "## Three\n" + note.replace("Hold", "Accept") +
            "## Four\nP2. Earlier fix passed. The new variant still admits the wrong amount because it ignores cents. I changed only the unit. It now refuses cents.\n")
        page = self.journal("--distill")
        self.assertEqual((page["total"], page["combined"]), (3, 1))
        first, other, last = page["items"]
        self.assertEqual([ref["revision"] for ref in first["references"]], ["first", "second"])
        self.assertEqual(first["cause"], "Unit omitted")
        self.assertEqual(first["fix"], "Read unit")
        self.assertEqual(other["expected"], "Accept")
        self.assertIn("still admits", last["problem"])
        self.assertEqual(last["leads"]["check"], "I changed only the unit.")
        self.assertIn("ignores cents", last["leads"]["cause"])
        self.assertEqual(last["leads"]["outcome"], "It now refuses cents.")
        self.assertIsNone(last["fix"])
        self.assertEqual(last["status"], "unresolved")
        self.assertIn("cause", last["missing"])
        self.assertFalse(self.home.exists())

    def test_distill_case_revision_is_not_a_fix_description(self):
        page = self.cli("preview", "cases.json", "--distill")
        item = page["items"][0]
        self.assertEqual(item["references"][0]["correction"], "v2")
        self.assertIsNone(item["fix"])
        self.assertEqual(item["status"], "corrected")
        self.assertTrue(item["requires_review"])
        self.journal("--semantic", "--distill", fail=True)

    def test_curate_local_lifecycle(self):
        quote = "A second printed amount conflicts with the selected column."
        (self.root / "source.md").write_text(quote)
        lesson = dict(id="column", title="Column", component="reader", category="scope",
                      problem="Conflict", cause="Missed cell", fix="Scan heading span",
                      check="Add another amount", expected="Hold selected amount",
                      sources=[dict(file="source.md", line=1, quote=quote)])
        def run(items, *args, fail=False):
            p = subprocess.run([sys.executable, "-B", Path(__file__).with_name("review.py"),
                                "--project", self.root, "memory", "curate", *args],
                               env=dict(os.environ, INFERTRIM_HOME=str(self.home)),
                               input=json.dumps(items).encode(), capture_output=True)
            self.assertEqual(p.returncode, int(fail), p.stderr)
            if not fail:
                return json.loads(p.stdout)
            return None
        before = set(self.root.iterdir())
        original = run([lesson])
        self.assertEqual(original["lessons"][0]["status"], "unresolved")
        run([lesson, lesson], fail=True)
        run([dict(lesson, sources=[dict(file="source.md", line=1, quote=quote+"x")])], fail=True)
        run([lesson], "--confirm", "invalid", fail=True)
        self.assertEqual(set(self.root.iterdir()), before)
        run([lesson], "--confirm", original["sha256"])
        self.assertEqual(run([lesson])["changes"], {"lesson-column": "unchanged"})
        updated = dict(lesson, check="Move the amount to another column")
        stale = run([dict(lesson, check="Different")])
        self.assertEqual(run([updated])["changes"], {"lesson-column": "replace"})
        run([updated], "--confirm", run([updated])["sha256"])
        run([dict(lesson, check="Different")], "--confirm", stale["sha256"], fail=True)
        self.assertEqual(self.cli("verify"), dict(verified=1, evidence=1))
        self.assertEqual(self.cli("inspect", "lesson-column")["check"], updated["check"])
        self.assertEqual(self.cli("inspect", "lesson-column")["status"], "confirmed")
        self.assertEqual(set(self.home.iterdir()), {self.home / "memory.sqlite3"})

    def ingest(self):
        pin = self.cli("import", self.file)["sha256"]
        return self.cli("import", self.file, "--confirm", pin)

    def test_preview_retry_export_and_isolation(self):
        preview = self.cli("import", self.file)
        self.assertFalse(self.home.exists())
        self.assertEqual(preview["cases"][0]["id"], "price")
        self.assertEqual(self.ingest()["added"], 1)
        self.assertEqual(self.ingest()["added"], 0)
        self.assertEqual(self.cli("search", "UNIT quotes")[0]["id"], "price")
        self.assertEqual(self.cli("search", "missing"), [])
        self.assertEqual(self.cli("inspect", "price"), self.case)
        self.assertEqual(self.cli("export"), self.pack)
        self.assertEqual(self.cli("verify")["verified"], 1)
        self.assertEqual(self.cli("search", flag=("--project", self.home)), [])
        self.cli("inspect", "price", flag=("--project", self.home), fail=True)
        self.cli("import", self.file, flag=("--cloud", "other"), fail=True)

    def test_invalid_input_and_stale_confirmation(self):
        pin = self.cli("import", self.file)["sha256"]
        self.case["title"] = "New"
        self.save()
        self.cli("import", self.file, "--confirm", pin, fail=True)
        self.pack["cases"].append(self.case)
        self.save()
        self.cli("import", self.file, fail=True)
        self.pack["cases"].pop()
        self.case["evidence"][0]["text"] = "edited"
        self.save()
        self.cli("import", self.file, fail=True)
        self.assertFalse(self.home.exists())

    def test_conflict_is_atomic_and_damage_detected(self):
        import sqlite3
        self.ingest()
        self.pack["cases"].insert(0, dict(self.case, id="extra"))
        self.case["finding"] = "changed"
        self.save()
        self.cli("import", self.file, fail=True)
        self.assertEqual(len(self.cli("search")), 1)
        db = sqlite3.connect(self.home / "memory.sqlite3")
        with db:
            db.execute("UPDATE cases SET body='{}'")
        db.close()
        self.cli("verify", fail=True)
        self.cli("export", fail=True)

    def test_verified_set_requires_integrity_and_verified_status(self):
        import review_memory as memory
        import hashlib
        case = json.loads((Path(__file__).parent / "examples/cases.json").read_text())["cases"][0]
        del case["evidence"]
        def pack(status):
            data = json.dumps(dict(version=2, source="a"*64, cases=[dict(case, status=status)])).encode()
            return data, hashlib.sha256(data).hexdigest()
        data, pin = pack("confirmed")
        self.assertIn(case["id"], memory.lesson_set(data, pin))
        with self.assertRaisesRegex(ValueError, "digest"):
            memory.lesson_set(data + b" ", pin)
        with self.assertRaisesRegex(ValueError, "Invalid"):
            memory.lesson_set(*pack("unresolved"))
