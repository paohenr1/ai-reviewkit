import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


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
                           env=dict(os.environ, REVIEW_HOME=str(self.home)), capture_output=True)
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
                               env=dict(os.environ, REVIEW_HOME=str(self.home)),
                               input=json.dumps(items).encode(), capture_output=True)
            self.assertEqual(p.returncode, int(fail), p.stderr)
            if not fail:
                return json.loads(p.stdout)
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

    def test_upload_preview_is_local_and_bound_to_project_and_content(self):
        from unittest.mock import patch
        import review
        import review_memory
        from hashlib import sha256

        def send(project, *args):
            with patch("sys.argv", ["review.py", "--cloud", project, "memory", "upload",
                                    str(self.file), *args]):
                return review_memory.run(review.cli())

        with patch("cloud.request", side_effect=AssertionError("unexpected request")):
            plan = send("alpha")
            self.assertEqual(plan["requests"], 0)
            expected = json.dumps(self.pack, sort_keys=True, ensure_ascii=False,
                                  separators=(",", ":")).encode()
            self.assertEqual(plan["sha256"], sha256(expected).hexdigest())
            with self.assertRaisesRegex(ValueError, "changed"):
                send("beta", "--confirm", plan["confirm"])
            self.case["title"] = "Revised"
            self.save()
            with self.assertRaisesRegex(ValueError, "changed"):
                send("alpha", "--confirm", plan["confirm"])
        self.assertFalse(self.home.exists())

    def test_wrong_download_is_not_saved(self):
        from unittest.mock import patch
        import review
        import review_memory
        dest = self.root / "download.json"
        cmd = ["review.py", "--cloud", "alpha", "memory", "download", "0"*64, str(dest)]
        with patch("sys.argv", cmd), patch("cloud.request", return_value={"content": "{}"}):
            with self.assertRaisesRegex(ValueError, "mismatch"):
                review_memory.run(review.cli())
        self.assertFalse(dest.exists())
