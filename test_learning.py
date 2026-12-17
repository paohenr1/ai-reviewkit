import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import cloud
import review
import review_hooks
import review_memory


class Learning(unittest.TestCase):
    project = "cloud:example"
    lesson = "Bind cache invalidation to changes in collector inputs."

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = patch.dict(os.environ, REVIEW_HOME=folder.name)
        env.start()
        self.addCleanup(env.stop)
        self.db = review.db_open()
        self.addCleanup(self.db.close)

    def test_existing_hook_cache(self):
        self.db.execute("DROP TABLE recall_seen")
        self.db.execute("CREATE TABLE recall_seen(token TEXT PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP)")
        self.db.execute("INSERT INTO recall_seen(token) VALUES('existing')")
        event = dict(hook_event_name="UserPromptSubmit", session_id="one", prompt="You missed the regression")
        with closing(review.db_open()) as db:
            self.assertIn("correction", str(review_hooks.handle(db, self.project, event)))
            self.assertEqual(db.execute("SELECT count(*) FROM recall_seen WHERE token='existing'").fetchone()[0], 1)
        with closing(review.db_open()) as db:
            self.assertEqual(review_hooks.handle(db, self.project, event), {})

    def propose(self):
        with self.db:
            return review.propose(self.db, self.project, "engineering", self.lesson)

    def verify(self):
        return review.feedback(self.db, self.project, self.propose()["id"], "verified", "Changed one input.")

    def sync(self, origin, revision):
        note = dict(domain="engineering", lessons=[self.lesson], evidence="Changed one input.")
        with patch.object(cloud, "split_notes", return_value=({origin: (revision, note)}, [])), \
                patch.object(cloud, "request", side_effect=AssertionError):
            cloud.sync_lessons(self.db, "example")

    def test_retired_first_sync_and_stale_candidate(self):
        origin = self.propose()["id"]
        self.sync(origin, 1)
        self.assertEqual(self.propose()["status"], "retired")
        self.assertFalse(review.memory_activity(self.db, self.project)["pending"])
        self.assertFalse(review.project_lessons(self.db, self.project))
        self.sync(origin, 2)
        self.assertEqual(review.project_lessons(self.db, self.project), [self.lesson])
        self.sync(origin, 3)
        number, = self.db.execute("SELECT id FROM lessons").fetchone()
        review_memory.change_lesson(self.db, self.project, argparse.Namespace(
            cmd="forget", number=number, confirm=self.lesson))
        self.db.execute("INSERT INTO candidates(project,origin,domain,lesson) VALUES(?,?,?,?)",
                        (self.project, origin, "engineering", self.lesson))
        self.assertEqual(review.feedback(self.db, self.project, origin, "verified", "Late retry")["status"], "retired")
        self.assertFalse(review.project_lessons(self.db, self.project))

    def test_idempotent_activation_and_retention(self):
        origin = self.propose()["id"]
        self.assertEqual(self.propose()["id"], origin)
        self.assertEqual(self.db.execute("SELECT round(julianday(expires)-julianday('now')) FROM candidates").fetchone()[0], 7)
        self.verify()
        self.assertEqual(review.feedback(self.db, self.project, origin, "rejected", "")["status"], "unchanged")
        self.assertEqual(self.propose()["status"], "duplicate")
        report = review.memory_activity(self.db, self.project)
        self.assertEqual((report["week"]["verified"], report["week"]["proposed"]), (1, 1))
        self.assertFalse(self.db.execute("SELECT * FROM reviews").fetchall())

    def test_reminders_and_bounded_hashes(self):
        origin = self.propose()["id"]
        def send(kind, **fields):
            return str(review_hooks.handle(self.db, self.project, dict(session_id="s", hook_event_name=kind, **fields)))
        args = dict(tool_name="mcp__example__delegate")
        self.assertIn(origin, send("PostToolUse", **args))
        self.assertNotIn(origin, send("PostToolUse", **args))
        self.verify()
        self.assertEqual(send("Stop", last_assistant_message="Root cause confirmed"), "{}")
        self.assertEqual(send("UserPromptSubmit", prompt="yes"), "{}")
        next_message = send("UserPromptSubmit", prompt="debug collector cache invalidation")
        self.assertIn(self.lesson, next_message)
        self.assertIn("preceding fix", next_message)
        for i in range(520):
            review.first_notice(self.db, "other", "s", i)
        self.assertEqual(send("UserPromptSubmit", prompt="debug collector cache invalidation"), "{}")
        args = dict(tool_name="Bash", tool_input={"command": "python -m pytest private-code"})
        self.assertEqual(send("PostToolUse", tool_response={"exit_code": 1}, **args), "{}")
        self.assertIn("now passes", send("PostToolUse", tool_response={"exit_code": 0}, **args))
        counts = dict(self.db.execute("SELECT project,count(*) FROM recall_seen GROUP BY project"))
        self.assertEqual(counts, {"other": 512, self.project: 2})
        self.assertEqual(review.memory_activity(self.db, self.project)["week"]["recalls"], 1)
        self.assertNotIn("private-code", " ".join(self.db.iterdump()))

    def test_only_active_relevant_lessons_are_recalled(self):
        for n in range(5):
            self.lesson = f"Verify collector cache policy version {n} against changed inputs."
            self.verify()
        with self.assertRaises(ValueError):
            review.propose(self.db, self.project, "engineering", "password=private")
        self.assertEqual(len(review.recall(self.db, self.project, "collector cache", "engineering")), 3)
        self.assertFalse(review.recall(self.db, self.project, "database rollback", "engineering"))
        self.assertFalse(review.recall(self.db, self.project, "collector cache", "finance"))
        self.assertFalse(review.recall(self.db, self.project, "thanks", "engineering"))
        self.assertFalse(review.recall(self.db, "elsewhere", "collector cache", "engineering"))

    def test_no_remote_writes_for_unconfirmed_or_rejected_input(self):
        origin = self.propose()["id"]
        with self.assertRaises(ValueError):
            review.feedback(self.db, self.project, origin, "verified", "Bearer private")
        self.db.rollback()
        self.assertEqual(review.feedback(self.db, self.project, origin, "rejected", "")["status"], "discarded")
        self.assertFalse(review.project_lessons(self.db, self.project))
        self.propose()
        self.db.execute("UPDATE candidates SET expires=datetime('now','-1 minute')")
        with closing(review.db_open()) as reopened:
            self.assertEqual(review.feedback(reopened, self.project, origin, "verified", "Late")["status"], "no_candidate")

    def test_hook_command_restarts_and_nested_checkout(self):
        self.verify()
        cmd = [sys.executable, "-I", "-B", review_hooks.__file__, "--root", str(self.root),
               "--cloud", "--project-id", "example"]
        def prompt(path, session):
            data = dict(cwd=str(path), hook_event_name="UserPromptSubmit",
                        prompt="investigate collector cache invalidation", session_id=session)
            return json.loads(subprocess.check_output(cmd, input=json.dumps(data), text=True))
        config = json.loads(subprocess.check_output([*cmd, "--config"], text=True))
        self.assertEqual(set(config["hooks"]), {"UserPromptSubmit", "PostToolUse", "Stop"})
        self.assertIn(self.lesson, str(prompt(self.root, "one")))
        self.assertFalse(prompt(self.root, "one"))
        self.assertIn(self.lesson, str(prompt(self.root, "two")))
        nested = self.root / "nested"
        (nested / ".git").mkdir(parents=True)
        self.assertFalse(prompt(nested, "nested"))
        self.assertFalse(prompt(self.root.parent, "elsewhere"))
