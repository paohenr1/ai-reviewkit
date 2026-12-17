import argparse
import importlib.util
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

    def test_check_recall_and_learning_require_distinct_evidence(self):
        case = dict(id="price", title="Closing price units", component="Quotes",
                    category="numbers", keywords=[], check="Compare cents against dollars.")
        review_memory.index_collection(self.db, self.project, "a"*64, [case])
        task = "Verify closing price units"
        result = review.recall(self.db, self.project, task, "engineering")
        self.assertEqual(result, [case["check"]])
        event = dict(hook_event_name="UserPromptSubmit", session_id="prices", prompt=task)
        response = review_hooks.handle(self.db, self.project, event)
        self.assertIn(case["check"], response["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(review_hooks.handle(self.db, self.project, event), {})
        self.assertEqual(review.recall(self.db, self.project, task, "finance"), [])
        self.assertEqual(review.recall(self.db, self.project, "Change theme color", "engineering"), [])
        self.assertEqual(review.propose(self.db, self.project, "engineering", result[0])["status"], "duplicate")
        self.lesson = "Convert closing price units from cents before displaying dollars."
        origin = self.propose()["id"]
        with self.assertRaisesRegex(ValueError, "observation"):
            review.feedback(self.db, self.project, origin, "verified", self.lesson)
        self.db.rollback()
        self.assertEqual(review.feedback(self.db, self.project, origin, "verified",
                                         "125 cents displayed as 1.25 dollars.")["status"], "activated")
        self.assertEqual(review.recall(self.db, self.project, task, "engineering"), [case["check"], self.lesson])
        number = self.db.execute("SELECT id FROM lessons WHERE basis='collection'").fetchone()[0]
        review_memory.change_lesson(self.db, self.project, argparse.Namespace(cmd="retire", number=number))
        self.assertEqual(review.recall(self.db, self.project, task, "engineering"), [self.lesson])

    def test_recall_ratings_expire_and_do_not_store_prompts(self):
        number = self.verify()["lesson"]
        receipt = {}
        review.recall(self.db, self.project, "collector cache private-marker", "engineering", receipt=receipt)
        lookup = receipt["lookup"]
        self.assertEqual(receipt["lesson_numbers"], [number])
        self.assertEqual(review.memory_activity(self.db, self.project)["week"]["unrated"], 1)
        with self.assertRaises(ValueError):
            review.rate_recall(self.db, self.project, lookup, number, "missed")
        review.rate_recall(self.db, self.project, lookup, number, "ignored")
        report = review.memory_activity(self.db, self.project)
        self.assertEqual(report["active"][0]["ratings"], {"ignored": 1})
        self.assertIn("1 ignored", review.activity_markdown(report))
        self.assertNotIn("private-marker", " ".join(self.db.iterdump()))
        self.db.execute("UPDATE recall_results SET created=datetime('now','-8 days')")
        with closing(review.db_open()) as db:
            self.assertEqual(review.memory_activity(db, self.project)["week"]["ignored"], 0)
            with self.assertRaises(ValueError):
                review.rate_recall(db, self.project, lookup, number, "ignored")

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

    @unittest.skipUnless(sys.version_info >= (3, 11) and importlib.util.find_spec('mcp'), 'MCP installation required')
    def test_user_setup_and_project_routing(self):
        import tomllib
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        import asyncio

        app = self.root / "tiny bookstore"
        app.mkdir()
        other = self.root / "weather"
        other.mkdir()
        script = Path(review_hooks.__file__)
        def registration(name, root, flags):
            args = ["-B", str(script.with_name("review_mcp.py")), "--memory", "--project-id", name,
                    "--root", str(root), *flags]
            return f'[mcp_servers.{name}]\ncommand="python"\nargs={json.dumps(args)}\n'
        settings = self.root / "config.toml"
        settings.write_text(registration("books", app, []), encoding="utf8")
        path = self.root / "hooks.json"
        original = {"hooks": [{"type": "command", "command": "echo unrelated"}]}
        path.write_text(json.dumps({"hooks": {"Stop": [original]}}))
        env = dict(os.environ, CODEX_HOME=str(self.root))
        cmd = [sys.executable, "-I", "-B", str(script), "--install"]
        subprocess.check_output(cmd, env=env)
        before = settings.read_bytes(), path.read_bytes()
        subprocess.check_output(cmd, env=env)
        self.assertEqual(before, (settings.read_bytes(), path.read_bytes()))
        hooks = json.loads(path.read_bytes())["hooks"]
        self.assertEqual(hooks["Stop"][0], original)
        self.assertEqual(set(hooks), {"UserPromptSubmit", "Stop", "PostToolUse"})
        with settings.open("a", encoding="utf8") as f:
            f.write(registration("example", other, ["--cloud"]))
        self.verify()
        origin = review.propose(self.db, "mcp:books", "engineering", "Check cache invalidation on changed prices.")["id"]
        server = tomllib.loads(settings.read_text(encoding="utf8"))["mcp_servers"]["reviewkit-hooks"]
        nested = other / "separate"
        (nested / ".git").mkdir(parents=True)

        async def exercise():
            params = StdioServerParameters(**server, env=env)
            async with stdio_client(params) as io, ClientSession(*io) as client:
                await client.initialize()
                async def send(name, cwd, **fields):
                    spec = hooks[name][-1]["hooks"][0]
                    self.assertEqual((spec["type"], spec["server"]), ("mcp_tool", "reviewkit-hooks"))
                    fields.update(cwd=str(cwd), session_id="abc")
                    event = {k: fields[v[2:-1]] if v.startswith("${") else v
                             for k, v in spec["input"]["event"].items()}
                    result = await client.call_tool(spec["tool"], {"event": event})
                    self.assertFalse(result.isError)
                    return json.loads(result.content[0].text)
                for folder in (nested, self.root):
                    self.assertEqual(await send("UserPromptSubmit", folder, prompt="debug cache invalidation"), {})
                for tool in ("example", "books"):
                    msg = await send("PostToolUse", app, tool_name=f"mcp__{tool}__delegate",
                                     tool_input={}, tool_response={})
                    self.assertEqual(origin in str(msg), tool == "books")
                self.assertEqual(await send("Stop", other, last_assistant_message="Root cause fixed"), {})
                msg = await send("UserPromptSubmit", other, prompt="debug collector cache invalidation")
                self.assertIn("preceding fix", str(msg))
                self.assertIn(self.lesson, str(msg))
                self.assertNotIn(origin, str(msg))
                self.assertEqual(await send("UserPromptSubmit", other, prompt="debug collector cache invalidation"), {})
        asyncio.run(exercise())
        self.assertEqual(path.read_bytes(), before[1])
        with settings.open("a", encoding="utf8") as f:
            f.write(registration("conflict", app, []))
        self.assertIsNone(review_hooks.projects(tomllib.loads(settings.read_text(encoding="utf8")))[app.resolve()])
