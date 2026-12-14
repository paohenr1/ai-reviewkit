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
