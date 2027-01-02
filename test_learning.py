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
import engine
import review
import obsidian
import review_hooks
import review_memory


class PromptContract(unittest.TestCase):
    def test_pre_upgrade_and_review_payloads_keep_original_instruction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "source.md").write_text("Example", encoding="utf8")
            spec = dict(role="develop", action="investigate", model="sol", task="Assess the change",
                        files=["source.md"], learning=True)
            def prompt(**overrides):
                request = dict(spec, **overrides)
                payload, _ = engine.prepare(engine.read_inputs(root, request), request, [])
                return payload["input"][0]["content"]

            self.assertIn("Prior lessons alone", prompt(lesson_prompt="structured-v3"))
            current = prompt(lesson_prompt=engine.LESSON_VERSION)
            self.assertIn("observable trigger", current)
            self.assertLess(len(current), len(prompt(lesson_prompt="structured-v3")))
            self.assertIn("Suggest at most one reusable project rule", prompt())
            self.assertIn("Suggest at most one reusable project rule", prompt(role="code"))
            self.assertNotIn("Prior lessons alone", prompt())
            self.assertNotIn("Prior lessons alone", prompt(role="code"))
            self.assertIn("Prior lessons alone", prompt(lesson_prompt="constraint-v1"))
            self.assertIn("If the source establishes a lasting constraint", prompt(lesson_prompt="constraint-v1"))
            self.assertNotIn("If the source establishes a lasting constraint", prompt(lesson_prompt="constraint-v1", learning=False))


class Learning(unittest.TestCase):
    project = "cloud:example"
    lesson = "Bind cache invalidation to changes in collector inputs."

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        home = patch.object(review, "review_home", return_value=self.root)
        home.start()
        self.addCleanup(home.stop)
        self.db = review.db_open()
        self.addCleanup(self.db.close)

    def test_device_summary_separates_projects_and_excludes_old_or_empty_recall(self):
        self.db.executescript("""
            INSERT INTO memory_events(project,kind,lesson_id) VALUES ('a','included',1), ('b','recall',NULL);
            INSERT INTO memory_events(project,kind,created) VALUES ('a','recall',datetime('now','-8 days'));
            INSERT INTO recall_results(project,lookup,lesson_id,outcome)
                VALUES ('a','x',1,'useful'),('b','y',0,NULL),('c','z',2,NULL);
        """)
        rows = review.activity_summary()
        self.assertEqual([(r["project"], r["inclusions"], r["recalls"], r["useful"], r["unrated"])
                          for r in rows], [("a",1,0,1,0), ("b",0,1,0,0), ("c",0,0,0,1)])

    def test_upgrade_keeps_sources_retirements_and_queued_proof(self):
        self.db.executescript("""
            ALTER TABLE lessons ADD COLUMN domain TEXT;
            ALTER TABLE candidates ADD COLUMN domain TEXT;
            INSERT INTO lessons(id,project,origin,domain,text,evidence,basis,retired) VALUES
              (1,'local','a','finance','Check collector cache keys.','Checked keys','feedback',NULL),
              (2,'local','b','engineering','Obsolete check','Old proof','feedback','2026-01-01');
            INSERT INTO candidates(project,origin,domain,lesson,verification)
              VALUES('local','c','finance','Verify totals','Compared rows');
        """)
        for _ in range(2):
            with closing(review.db_open()) as db:
                self.assertEqual(review.lesson_ids(db, "local"), {"Check collector cache keys.": 1})
                self.assertEqual(db.execute("SELECT id,origin,evidence,retired FROM lessons ORDER BY id").fetchall(),
                                 [(1, "a", "Checked keys", None), (2, "b", "Old proof", "2026-01-01")])
                self.assertEqual(db.execute("SELECT origin,lesson,verification FROM candidates").fetchall(),
                                 [("c", "Verify totals", "Compared rows")])
                for table in ("lessons", "candidates", "recall_results"):
                    self.assertNotIn("domain", [r[1] for r in db.execute(f"PRAGMA table_info({table})")])

    def test_forgotten_rule_stays_forgotten_after_upgrade(self):
        origin = engine.fingerprint(["ordinary", self.project, "finance", self.lesson])[:16]
        self.db.execute("INSERT INTO lessons(project,origin,basis) VALUES(?,?,'deleted')", (self.project, origin))
        self.assertEqual(self.propose()["status"], "retired")

    def test_old_note_and_new_retirement_share_one_origin(self):
        origin = "c"*16
        old = dict(cloud.feedback_note(origin, 0, self.lesson, "Original proof"), domain="finance")
        new = cloud.feedback_note(origin, 1, self.lesson, "Original proof")
        rows = [dict(id=engine.fingerprint(n)[:16], note=n) for n in (new, old)]
        with patch.object(cloud, "request", return_value=rows):
            self.assertEqual(cloud.split_notes("example"), ({origin: (1, new)}, []))

    def test_bank_validates_each_snapshot_with_the_current_device(self):
        from io import BytesIO
        from urllib.error import HTTPError

        config = self.root / "cloud.json"
        def read(token):
            config.write_text(json.dumps(dict(origin="https://example.test", token=token)))
            with closing(review.db_open()) as db:
                cloud.load_bank(db, "example")
                return review.project_lessons(db, self.project)

        tag = '"bank-v1-1-test"'
        def response(text, headers):
            data = BytesIO(json.dumps([dict(text=text)]).encode())
            data.headers = headers
            return data

        with patch.object(cloud, "CONFIG", config), patch.object(cloud, "_bank_snapshot", None), \
                patch("urllib.request.build_opener") as opener:
            send = opener.return_value.open
            send.side_effect = [
                response(self.lesson, {"ETag": tag}),
                HTTPError("", 304, "Unchanged", {"ETag": tag}, None),
                HTTPError("", 403, "Revoked", {}, None),
                response("Other device", {}),
                response("Updated on a legacy Worker", {}),
            ]
            self.assertEqual(read("A"), [self.lesson])
            self.assertEqual(read("A"), [self.lesson])
            self.assertEqual(read("A"), [])
            self.assertEqual(read("B"), ["Other device"])
            self.assertEqual(read("B"), ["Updated on a legacy Worker"])
            self.assertEqual([c.args[0].get_header("If-none-match") for c in send.call_args_list],
                             [None, tag, tag, None, None])

    def test_bank_retirement_offline_then_explicit_restore(self):
        self.db.execute("""INSERT INTO lessons(project,text,basis,origin) VALUES
            (?,?,'synced','original')""", (self.project,self.lesson))
        def visible(response):
            with closing(review.db_open()) as db, patch.object(cloud, "request", side_effect=[response]):
                cloud.load_bank(db, "example")
                return review.project_lessons(db, self.project)
        rule = dict(text=self.lesson)
        self.assertEqual(visible([rule]), [self.lesson])
        self.assertEqual(visible([]), [])
        self.assertEqual(visible(OSError("offline")), [])
        self.db.execute("UPDATE lessons SET retired=CURRENT_TIMESTAMP")
        self.assertEqual(visible([rule]), [])
        self.assertEqual(visible([dict(rule, restored=True)]), [self.lesson])

    def test_bank_rule_reaches_hook_and_both_delegation_paths(self):
        rule = dict(text=self.lesson)
        with patch.object(cloud, "request", return_value=[rule]):
            cloud.load_bank(self.db, "example")
        number = cloud.bank_number(self.lesson)
        task = "Check collector cache invalidation"
        event = dict(session_id="s", hook_event_name="UserPromptSubmit", prompt=task)
        context = review_hooks.handle(self.db, self.project, event)
        self.assertIn(self.lesson, context["hookSpecificOutput"]["additionalContext"])
        spec = dict(role="develop", learning=True, task=task)
        expected = ([self.lesson], [number])
        self.assertEqual(review.active_lessons(self.db, self.project, spec, {}), expected)
        spec.update(lesson_pool=engine.fingerprint([self.lesson]), selected_lesson=engine.fingerprint(self.lesson))
        self.assertEqual(review.active_lessons(self.db, self.project, spec, {}), expected)

    def test_hook_reuses_vectors_only_while_bank_matches(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("Optional NumPy dependency unavailable")
        pool = [dict(text=f"Rule {i:02}") for i in range(16)]
        changed = pool[:-1] + [dict(text="Rule 16")]
        def encode(texts):
            return np.array([[float(t in ("Rule 15", "Rule 16") or t.startswith("Find"))] for t in texts])

        with patch.object(review_hooks, "HOOK_RANKER", review_hooks.LessonRanker()), \
                patch("memory_semantic.embeddings", side_effect=encode) as embed, \
                patch.object(cloud, "request", side_effect=[pool, pool, changed, OSError("offline")]):
            for i, expected in enumerate(("Rule 15", "Rule 15", "Rule 16", None)):
                event = dict(session_id=str(i), hook_event_name="UserPromptSubmit",
                             prompt=f"Find guidance {i}", sync_lessons=True)
                with closing(review.db_open()) as db:
                    result = review_hooks.handle(db, self.project, event)
                if expected:
                    self.assertIn(expected, result["hookSpecificOutput"]["additionalContext"])
                else:
                    self.assertEqual(result, {})
            self.assertEqual(sum("Rule 15" in call.args[0] for call in embed.call_args_list), 1)

    def test_bad_lesson_cannot_activate_or_queue(self):
        fields = dict(when="inputs change", action="invalidate the cache", prevents="stale reads", exception=None)
        for bad in ("Always write good tests.", {}, dict(fields, when=" "), dict(fields, exception=""),
                    dict(fields, prevents="inputs change"), dict(fields, action="x"*600),
                    dict(fields, exception="password=abc"), dict(fields, action=False)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                review.learn(self.db, self.project, bad, "Tests passed.")
        self.assertFalse(review.project_lessons(self.db, self.project))
        self.assertFalse(review.memory_activity(self.db, self.project)["pending"])

    def test_same_decision_reuses_pending_and_verified_rule(self):
        self.lesson = "When inputs change, invalidate the cache to prevent stale reads. Exception: immutable snapshots."
        key = self.propose()["id"]
        fields = dict(when=" inputs change ", action="invalidate the cache", prevents="stale reads.",
                      exception="immutable snapshots")
        result = review.learn(self.db, self.project, fields, "Changed one input.")
        self.assertEqual(result["id"], key)
        self.assertEqual(result["status"], "activated")
        self.assertEqual(review._queue_candidate(self.db, self.project, self.lesson),
                         dict(status="duplicate", lesson=result["lesson"]))
        exception = self.lesson + " Preserve the cache for read-only snapshots."
        self.assertEqual(review._queue_candidate(self.db, self.project, exception)["status"], "proposed")
        self.db.execute("UPDATE lessons SET retired=CURRENT_TIMESTAMP")
        self.assertEqual(review._queue_candidate(self.db, self.project, self.lesson)["status"], "retired")

    def test_bank_rule_added_while_pending_prevents_second_publication(self):
        key = self.propose()["id"]
        rule = dict(text=self.lesson)
        with patch.object(cloud, "request", return_value=[rule]):
            cloud.load_bank(self.db, "example")
        with patch.object(cloud, "request", side_effect=AssertionError):
            result = review.feedback(self.db, self.project, key, "verified", "Changed one input.", publish=True)
        self.assertEqual(result, dict(status="duplicate", lesson=cloud.bank_number(self.lesson)))
        self.assertFalse(review.memory_activity(self.db, self.project)["pending"])

    def test_collection_indexed_after_proposal(self):
        origin = self.propose()["id"]
        case = dict(id="cache", title="Collector inputs", component="Cache", category="inputs",
                    keywords=[], check=self.lesson.replace(" ", "  "))
        review_memory.index_collection(self.db, self.project, "a" * 64, [case])
        number, = self.db.execute("SELECT id FROM lessons WHERE basis='collection'").fetchone()
        result = review.feedback(self.db, self.project, origin, "verified", "Changed one input.")
        self.assertEqual(result, dict(status="duplicate", lesson=number))
        self.assertEqual(review._queue_candidate(self.db, self.project, self.lesson)["lesson"], number)
        self.assertFalse(review.memory_activity(self.db, self.project)["pending"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM lessons").fetchone()[0], 1)

    def test_history_pages_unseen_candidates(self):
        origins = [review._queue_candidate(self.db, self.project, f"Check input {n}.")["id"]
                   for n in range(4)]
        self.db.execute("UPDATE candidates SET expires=datetime('now','+1 day')")
        event = dict(session_id="s", hook_event_name="PostToolUse", tool_name="mcp__example__history")
        for expected in (origins[:3], origins[3:], []):
            response = review_hooks.handle(self.db, self.project, event)
            context = response.get("hookSpecificOutput", {}).get("additionalContext", "")
            self.assertEqual([word for word in context.split() if word in origins], expected)

    def test_missed_requires_lesson_at_lookup_even_in_same_second(self):
        earlier = self.verify()["lesson"]
        receipt = {}
        review.recall(self.db, self.project, "thanks", receipt=receipt)
        self.assertEqual(receipt["lesson_numbers"], [])
        self.lesson = "Check collector cache keys after renaming an input."
        later = self.verify()["lesson"]
        lookup = receipt["lookup"]
        self.db.execute("UPDATE lessons SET created=(SELECT created FROM recall_results WHERE lookup=?)", (lookup,))
        self.assertEqual(review.rate_recall(self.db, self.project, lookup, earlier, "missed")["status"], "missed")
        with self.assertRaises(ValueError):
            review.rate_recall(self.db, self.project, lookup, later, "missed")

    def test_upgrade_preserves_ratings_and_rejects_ambiguous_misses(self):
        number = self.verify()["lesson"]
        self.db.executescript("""
            DROP TABLE recall_results;
            CREATE TABLE recall_results(project TEXT, lookup TEXT, domain TEXT, lesson_id INTEGER,
                outcome TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(project,lookup,lesson_id));
        """)
        self.db.executemany("""INSERT INTO recall_results SELECT project,?,'engineering',?,?,created
                               FROM lessons WHERE id=?""",
                            [("shown", number, "useful", number), ("empty", 0, None, number)])
        with closing(review.db_open()) as db:
            self.assertEqual(review.memory_activity(db, self.project)["week"]["useful"], 1)
            with self.assertRaises(ValueError):
                review.rate_recall(db, self.project, "empty", number, "missed")
            db.execute("UPDATE lessons SET created=datetime(created,'-1 minute')")
            self.assertEqual(review.rate_recall(db, self.project, "empty", number, "missed")["status"], "missed")

    def test_invalid_verification_allows_immediate_retry(self):
        origin = self.propose()["id"]
        with self.assertRaises(ValueError):
            review.feedback(self.db, self.project, origin, "verified", "  ")
        self.assertFalse(self.db.in_transaction)
        result = review.feedback(self.db, self.project, origin, "verified", "Changed one input.")
        self.assertEqual(result["status"], "activated")

    def test_legacy_import_cannot_bypass_cloud_retirement(self):
        self.db.execute("""INSERT INTO lessons(project,shared,origin,text,basis,evidence)
            VALUES('legacy',1,'note:old',?,'reviewed_note','Checked inputs.')""", (self.lesson,))
        spec = dict(role="develop", learning=True, task=self.lesson)
        def selected(project):
            return review.active_lessons(self.db, project, spec, {})[0]
        with closing(review.db_open()) as reopened:
            self.assertEqual(selected("legacy"), [self.lesson])
            note = dict(lessons=[self.lesson], evidence="Checked inputs.")
            for rev in (0, 1, 1, 2):
                with patch.object(cloud, "split_notes", return_value=({"a"*16: (rev, note)}, [])):
                    cloud.sync_lessons(reopened, "example")
                self.assertEqual(selected(self.project), [] if rev == 1 else [self.lesson])
                self.assertEqual(selected("cloud:other"), [])

    def test_prior_guidance_is_not_verification(self):
        self.verify()
        key = review._queue_candidate(self.db, self.project, "Check changed files before reuse.")["id"]
        with patch.object(cloud, "request", side_effect=AssertionError), self.assertRaisesRegex(ValueError, "observation"):
            review.feedback(self.db, self.project, key, "verified", self.lesson.upper().rstrip("."), publish=True)
        self.assertIsNone(self.db.execute("SELECT verification FROM candidates WHERE origin=?", (key,)).fetchone()[0])
        with patch.object(cloud, "request", side_effect=OSError("offline")):
            result = review.feedback(self.db, self.project, key, "verified",
                                     "Replaced one file and observed a cache miss.", publish=True)
        self.assertEqual(result["status"], "pending")
        self.assertEqual(review.project_lessons(self.db, self.project), [self.lesson])

    def test_check_recall_and_learning_require_distinct_evidence(self):
        case = dict(id="price", title="Closing price units", component="Quotes",
                    category="numbers", keywords=[], check="Compare cents against dollars.")
        review_memory.index_collection(self.db, self.project, "a"*64, [case])
        task = "Verify closing price units"
        result = review.recall(self.db, self.project, task)
        self.assertEqual(result, [case["check"]])
        event = dict(hook_event_name="UserPromptSubmit", session_id="prices", prompt=task)
        response = review_hooks.handle(self.db, self.project, event)
        self.assertIn(case["check"], response["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(review_hooks.handle(self.db, self.project, event), {})
        self.assertEqual(review.recall(self.db, self.project, "Change theme color"), [])
        self.assertEqual(review._queue_candidate(self.db, self.project, result[0])["status"], "duplicate")
        self.lesson = "Convert closing price units from cents before displaying dollars."
        origin = self.propose()["id"]
        with self.assertRaisesRegex(ValueError, "observation"):
            review.feedback(self.db, self.project, origin, "verified", self.lesson)
        self.assertEqual(review.feedback(self.db, self.project, origin, "verified",
                                         "125 cents displayed as 1.25 dollars.")["status"], "activated")
        self.assertEqual(review.recall(self.db, self.project, task), [case["check"], self.lesson])
        number = self.db.execute("SELECT id FROM lessons WHERE basis='collection'").fetchone()[0]
        with patch.object(cloud, "notes", return_value=[]), patch.object(
                cloud, "request", side_effect=lambda project, path, body: {"id": path.split("/")[1]}):
            review_memory.change_lesson(self.db, self.project, argparse.Namespace(cmd="retire", number=number))
        self.assertEqual(review.recall(self.db, self.project, task), [self.lesson])

    def test_recall_ratings_expire_and_do_not_store_prompts(self):
        number = self.verify()["lesson"]
        receipt = {}
        review.recall(self.db, self.project, "collector cache private-marker", receipt=receipt)
        lookup = receipt["lookup"]
        self.assertEqual(receipt["lesson_numbers"], [number])
        self.assertEqual(review.memory_activity(self.db, self.project)["week"]["unrated"], 1)
        with self.assertRaises(ValueError):
            review.rate_recall(self.db, self.project, lookup, number, "missed")
        review.rate_recall(self.db, self.project, lookup, number, "ignored")
        report = review.memory_activity(self.db, self.project)
        self.assertEqual(report["active"][0]["ratings"], {"ignored": 1})
        self.assertIn("1 ignored", obsidian.activity_markdown(report))
        self.assertNotIn("private-marker", " ".join(self.db.iterdump()))
        self.db.execute("UPDATE recall_results SET created=datetime('now','-8 days')")
        with closing(review.db_open()) as db:
            self.assertEqual(review.memory_activity(db, self.project)["week"]["ignored"], 0)
            with self.assertRaises(ValueError):
                review.rate_recall(db, self.project, lookup, number, "ignored")

    def test_stop_uses_only_explicit_decisions_in_the_same_session(self):
        number = self.verify()["lesson"]
        prompt = dict(hook_event_name="UserPromptSubmit", session_id="private-session",
                      prompt="collector cache invalidation private-prompt")
        review_hooks.handle(self.db, self.project, prompt)
        stop = dict(hook_event_name="Stop", session_id=prompt["session_id"])
        decision = f"InferTrim #{number} led me to key the cache by input because timestamps can repeat."
        ignored = f"I set aside InferTrim #{number} because this cache is immutable."
        with closing(review.db_open()) as db:
            def send(message, **fields):
                self.assertEqual(review_hooks.handle(db, self.project,
                    dict(stop, last_assistant_message=message, **fields)), {})

            send(decision, session_id="unrelated")
            send(f"InferTrim #{number} matched. All tests passed. " + self.lesson)
            send(f"```text\n{decision}\n```")
            send(f"~~~python\n- {decision}")
            send(f"````\n```\n{decision}\n````")
            send(f"> {decision}\n    {ignored}")
            send(f"- {decision}\n~~~\nexample\n~~~\n1. {ignored}")
            send(decision + "\n" + ignored)
            self.assertEqual(review.memory_activity(db, self.project)["week"]["unrated"], 1)
            send(f"- {decision}\n```text\n{ignored}\n```")
            self.assertEqual(review.memory_activity(db, self.project)["week"]["useful"], 1)
            send(decision)
            send(ignored)
            review_hooks.handle(db, self.project, dict(prompt, session_id="other"))
            send(f"~~~text\n{decision}\n~~~~\n1. {ignored}", session_id="other")
            self.assertEqual(review.memory_activity(db, self.project)["active"][0]["ratings"],
                             {"useful": 1, "ignored": 1})
            dump = "".join(db.iterdump())
            for private in ("private-session", "private-prompt", "timestamps can repeat", "immutable"):
                self.assertNotIn(private, dump)

    def test_matching_guidance_survives_three_archive_checks(self):
        cases = [dict(id=f"input{i}", title="Collector cache", component="Collector",
                      category="cache", keywords=[], check=f"Compare source version {i}.")
                 for i in range(3)]
        review_memory.index_collection(self.db, self.project, "a" * 64, cases)
        task = "Collector cache invalidation"
        checks = [case["check"] for case in cases]
        before = {}
        self.assertEqual(review.recall(self.db, self.project, task, receipt=before), checks)
        number = self.verify()["lesson"]
        receipt = {}
        result = review.recall(self.db, self.project, task, receipt=receipt)
        self.assertEqual(result, [*checks[:2], self.lesson])
        expected_ids = [*before["lesson_numbers"][:2], number]
        self.assertEqual(receipt["lesson_numbers"], expected_ids)
        spec = dict(role="code", learning=True, task=task)
        archive = dict(zip(checks, before["lesson_numbers"], strict=True))
        self.assertEqual(review.active_lessons(self.db, self.project, spec, archive), (result, expected_ids))

    def test_useful_breaks_only_topic_ties_until_expiry(self):
        self.lesson = "Check collector cache inputs."
        number = self.verify()["lesson"]
        self.lesson = "Check collector cache outputs."
        self.verify()
        receipt = {}

        def recall(task):
            return review.recall(self.db, self.project, task, receipt=receipt)

        self.assertEqual(recall("collector cache")[0], self.lesson)
        review.rate_recall(self.db, self.project, receipt["lookup"], number, "useful")
        self.assertEqual(recall("collector cache")[0], "Check collector cache inputs.")
        self.assertEqual(recall("collector cache outputs")[0], self.lesson)
        self.db.execute("UPDATE recall_results SET created=datetime('now','-8 days')")
        self.assertEqual(recall("collector cache")[0], self.lesson)

    def test_recall_drops_lessons_retired_during_ranking(self):
        self.verify()
        self.assertEqual(review.recall(self.db, self.project, "collector cache"), [self.lesson])

        def retire(*args, **kwargs):
            with closing(review.db_open()) as other:
                other.execute("UPDATE lessons SET retired=CURRENT_TIMESTAMP WHERE project=?", (self.project,))
            return [self.lesson]

        receipt = {}
        with patch.object(review, "relevant", side_effect=retire):
            self.assertEqual(review.recall(self.db, self.project, "collector cache", receipt=receipt), [])
        self.assertEqual(receipt["lesson_numbers"], [])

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
            return review._queue_candidate(self.db, self.project, self.lesson)

    def verify(self):
        return review.feedback(self.db, self.project, self.propose()["id"], "verified", "Changed one input.")

    def sync(self, origin, revision):
        note = dict(lessons=[self.lesson], evidence="Changed one input.")
        with patch.object(cloud, "split_notes", return_value=({origin: (revision, note)}, [])), \
                patch.object(cloud, "request", side_effect=AssertionError):
            cloud.sync_lessons(self.db, "example")

    def test_upload_confirms_new_pages_including_concurrent_retirement(self):
        origin = self.propose()["id"]
        rows = []

        def append(note):
            rows.insert(0, dict(cursor=len(rows)+1, note=note, id=engine.fingerprint(note)[:16]))

        for i in range(60):
            append(cloud.feedback_note(f"{i:016x}", 0, f"Rule {i}", "Previous observation"))

        pages = []
        def request(project, path, note=None):
            if note:
                append(note)
                append(cloud.feedback_note(origin, 1, self.lesson, "Independent check"))
                for i in range(25):
                    append(cloud.feedback_note(f"{100+i:016x}", 0, f"Concurrent {i}", "Observed"))
                return {"id": path.split("/")[1]}
            pages.append(path)
            before = int(path.split("=")[1]) if "=" in path else len(rows)+1
            return [row for row in rows if row["cursor"] < before][:25]

        with patch.object(cloud, "request", side_effect=request):
            result = review.feedback(self.db, self.project, origin, "verified", "Independent check", publish=True)
        self.assertEqual(result["status"], "retired")
        active = review.project_lessons(self.db, self.project)
        self.assertEqual(len(active), 85)
        self.assertNotIn(self.lesson, active)
        self.assertEqual(pages, ["notes", "notes?before=36", "notes?before=11", "notes", "notes?before=63"])

    def test_losing_a_publication_race_requires_d1_readback(self):
        other = "b"*16
        key = self.propose()["id"]
        winner = cloud.feedback_note(other, 0, self.lesson, "Original observation.")
        with (
            patch.object(cloud, 'request', return_value={'duplicate': True}),
            patch.object(cloud, 'split_notes', side_effect=[({}, []), ({}, [])]),
            self.assertRaisesRegex(ValueError, 'did not confirm'),
        ):
            review.feedback(self.db, self.project, key, "verified", "Other result.", publish=True)
        self.assertEqual(review.project_lessons(self.db, self.project), [])
        with patch.object(cloud, "request", side_effect=AssertionError), patch.object(
                cloud, "split_notes", side_effect=[({other: (0, winner)}, []), OSError("offline after read")]):
            result = review.feedback(self.db, self.project, key, "verified", "Other result.", publish=True)
        self.assertEqual(result["status"], "duplicate")
        self.assertEqual(self.db.execute("SELECT origin,evidence FROM lessons").fetchall(),
                         [(other, "Original observation.")])
        self.assertEqual(review.memory_activity(self.db, self.project)["pending"], [])

    def test_cache_cannot_publish_or_override_d1(self):
        number = self.verify()["lesson"]
        with patch.object(cloud, "split_notes", return_value=({}, [])), patch.object(
                cloud, "request", side_effect=AssertionError):
            cloud.sync_lessons(self.db, "example")
        self.assertFalse(review.project_lessons(self.db, self.project))
        origin = self.db.execute("SELECT origin FROM lessons WHERE id=?", (number,)).fetchone()[0]
        self.db.execute("INSERT OR REPLACE INTO lesson_versions VALUES(?, 9)", (number,))
        self.sync(origin, 0)
        self.assertEqual(review.project_lessons(self.db, self.project), [self.lesson])

    def test_cloud_verification_waits_for_confirmation(self):
        origin = self.propose()["id"]
        with patch.object(cloud, "split_notes", return_value=({}, [])), patch.object(
                cloud, "request", side_effect=OSError("offline")):
            result = review.feedback(self.db, self.project, origin, "verified", "Changed one input.", publish=True)
        self.assertEqual(result, {"status": "pending", "sync": "pending"})
        self.assertFalse(review.project_lessons(self.db, self.project))
        self.assertEqual(self.db.execute("SELECT origin FROM candidates").fetchone()[0], origin)
        self.sync(origin, 0)
        self.assertEqual(review.project_lessons(self.db, self.project), [self.lesson])
        self.assertFalse(review.memory_activity(self.db, self.project)["pending"])

    def test_verified_queue_survives_restart_and_lost_acknowledgement(self):
        origin = self.propose()["id"]
        remote = {}

        def interrupted(project, path, note):
            remote[origin] = (0, note)
            raise OSError("lost response")

        with patch.object(cloud, "split_notes", return_value=(remote, [])), \
                patch.object(cloud, "request", side_effect=interrupted) as sends:
            result = review.feedback(self.db, self.project, origin, "verified", "Changed one input.", publish=True)
            self.assertEqual(result["sync"], "pending")
            self.assertFalse(review.project_lessons(self.db, self.project))
            self.db.execute("UPDATE candidates SET expires=datetime('now','-1 day')")
            with closing(review.db_open()) as recovered:
                self.assertIsNone(review.memory_activity(recovered, self.project)["pending"][0]["expires"])
                cloud.sync_lessons(recovered, "example")
                cloud.sync_lessons(recovered, "example")
                self.assertEqual(review.project_lessons(recovered, self.project), [self.lesson])
                self.assertFalse(review.memory_activity(recovered, self.project)["pending"])
            self.assertEqual(sends.call_count, 1)

    def test_retirement_requires_current_d1_confirmation(self):
        origin = self.propose()["id"]
        self.sync(origin, 0)
        number = review.memory_activity(self.db, self.project)["active"][0]["number"]
        args = argparse.Namespace(cmd="retire", number=number)
        current = cloud.feedback_note(origin, 0, self.lesson, "Changed one input.")
        with (
            patch.object(cloud, 'split_notes', return_value=({origin: (0, current)}, [])),
            patch.object(cloud, 'request', side_effect=OSError('offline')),
            self.assertRaises(OSError),
        ):
            review_memory.change_lesson(self.db, self.project, args)
        self.assertEqual(review.project_lessons(self.db, self.project), [self.lesson])
        with (
            patch.object(cloud, 'split_notes', return_value=({origin: (2, current)}, [])),
            patch.object(cloud, 'request', side_effect=AssertionError),
            self.assertRaisesRegex(ValueError, 'Sync before editing'),
        ):
            review_memory.change_lesson(self.db, self.project, args)
        self.assertEqual(review.project_lessons(self.db, self.project), [self.lesson])

    def test_enabling_sources_does_not_restore_legacy_retirements(self):
        pin = "a"*64
        case = dict(id="cache", check="Check collector cache inputs.", title="Cache inputs",
                    category="cache", component="Collector", keywords=[])
        review_memory.index_collection(self.db, self.project, pin, [case])
        note = dict(id="b"*16, confirm="b"*64, note=dict(summary="Cache",
                    lessons=[self.lesson, "Compare cache keys."], evidence="Changed inputs."))
        cloud.cache_note(self.db, self.project, note)
        self.db.execute("UPDATE lessons SET retired=CURRENT_TIMESTAMP WHERE text IN (?,?)",
                        (case["check"], self.lesson))
        self.db.execute("DELETE FROM guidance")
        def decision(key, value, revision=1):
            return dict(note=dict(summary=f"infertrim/state/{key}/{revision}", lessons=[],
                                  evidence=json.dumps(value)))

        rows = [note, decision("collections", [pin]), decision("note-"+note["id"], note["confirm"])]
        with patch.object(cloud, "split_notes", return_value=({}, rows)), patch.object(
                review_memory, "load_collection", return_value=(pin, [case])), patch.object(
                cloud, "request", side_effect=AssertionError):
            for _ in range(2):
                cloud.sync_lessons(self.db, "example")
                self.assertEqual(review_memory.guidance(self.db, self.project)[1], [])
                self.assertEqual(review.project_lessons(self.db, self.project), ["Compare cache keys."])
                self.assertEqual(review.recall(self.db, self.project, "compare collector cache inputs"),
                                 ["Compare cache keys."])
            def confirm(project, path, body):
                rows.append(dict(note=body))
                return dict(id=path.split("/")[1])

            number = self.db.execute("SELECT id FROM lessons WHERE basis='collection'").fetchone()[0]
            args = argparse.Namespace(cmd="restore", number=number)
            with patch.object(cloud, "request", side_effect=confirm):
                review_memory.change_lesson(self.db, self.project, args)
            self.assertTrue(rows[-1]["note"]["summary"].endswith("/2"))
            origin = "note:" + note["id"]
            rows.append(decision("lesson-"+cloud.engine.fingerprint([origin, self.lesson]), False, 2))
            cloud.sync_lessons(self.db, "example")
            self.assertEqual([c["check"] for c in review_memory.guidance(self.db, self.project)[1]], [case["check"]])
            self.assertIn(self.lesson, review.project_lessons(self.db, self.project))

    def test_cloud_collection_keeps_source_ids_and_vectors(self):
        source, compact = "a" * 64, "b" * 64
        case = dict(id="total", check="Use the total.", title="Total", category="cash", component="flow")
        review_memory.index_collection(self.db, self.project, source, [dict(case, archive=source, vector="saved")])
        number = review_memory.guidance(self.db, self.project)[1][0]["number"]
        review_memory.index_collection(self.db, self.project, compact, [dict(case, archive=compact, source=source)])
        pin, cases, _ = review_memory.guidance(self.db, self.project)
        self.assertEqual((pin, cases[0]["number"], cases[0]["vector"]), (compact, number, "saved"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM lessons").fetchone()[0], 1)

    def test_retired_first_sync_and_stale_candidate(self):
        origin = self.propose()["id"]
        self.sync(origin, 1)
        self.assertEqual(self.propose()["status"], "retired")
        self.assertFalse(review.memory_activity(self.db, self.project)["pending"])
        self.assertFalse(review.project_lessons(self.db, self.project))
        self.sync(origin, 2)
        self.db.execute("UPDATE lessons SET evidence='stale', retired=CURRENT_TIMESTAMP WHERE origin=?", (origin,))
        self.sync(origin, 2)
        self.assertEqual(review.project_lessons(self.db, self.project), [self.lesson])
        self.assertEqual(self.db.execute("SELECT evidence FROM lessons WHERE origin=?", (origin,)).fetchone()[0],
                         "Changed one input.")
        self.sync(origin, 3)
        number, = self.db.execute("SELECT id FROM lessons").fetchone()
        review_memory.change_lesson(self.db, self.project, argparse.Namespace(
            cmd="forget", number=number, confirm=self.lesson))
        self.db.execute("INSERT INTO candidates(project,origin,lesson) VALUES(?,?,?)",
                        (self.project, origin, self.lesson))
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
        recovered = send("PostToolUse", tool_response={"exit_code": 0}, **args)
        self.assertIn("now passes", recovered)
        self.assertIn("when, action, prevents", recovered)
        self.assertIn("verification", recovered)
        self.assertNotIn("private-code", recovered)
        counts = dict(self.db.execute("SELECT project,count(*) FROM recall_seen GROUP BY project"))
        self.assertEqual(counts, {"other": 512, self.project: 2})
        self.assertEqual(review.memory_activity(self.db, self.project)["week"]["recalls"], 1)
        self.assertNotIn("private-code", " ".join(self.db.iterdump()))

    def test_linked_worktree_uses_only_the_registered_subdirectory(self):
        repo, linked = self.root / "repo", self.root / "linked"
        subprocess.run(["git", "init", str(repo)], capture_output=True, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                        "commit", "--allow-empty", "-m", "Baseline"], cwd=repo, capture_output=True, check=True)
        subprocess.run(["git", "worktree", "add", "--detach", str(linked)], cwd=repo,
                       capture_output=True, check=True)
        for root in (repo, linked):
            (root / "app").mkdir()
        binding = ("example", self.project, self.root, False)
        roots = {(repo / "app").resolve(): binding}
        local = (linked / "app").resolve()
        self.assertEqual(review_hooks._project(roots, local / "src"), (local, binding))
        self.assertEqual(review_hooks._project(roots, linked.resolve() / "other"), (None, None))

    def test_hook_status_keeps_only_the_latest_outcome_per_project_and_event(self):
        roots = {self.root.resolve(): ("example", self.project, self.root, True)}
        event = dict(cwd=str(self.root), session_id="private-session", hook_event_name="UserPromptSubmit",
                     prompt="Check collector cache invalidation")

        def status():
            return review.memory_activity(self.db, self.project)["hooks"]

        with patch.object(cloud, "request", return_value=[dict(text=self.lesson)]):
            self.assertIn(self.lesson, str(review_hooks.dispatch(roots, event)))
            self.assertEqual(status()["UserPromptSubmit"]["lessons"], 1)
            self.assertEqual(review_hooks.dispatch(roots, event), {})
        row = status()["UserPromptSubmit"]
        self.assertEqual(row, dict(last_utc=row["last_utc"], status="ok", lessons=0))
        with patch.object(cloud, "request", side_effect=OSError("private error")):
            review_hooks.dispatch(roots, event)
        self.assertEqual(status()["UserPromptSubmit"]["status"], "offline")
        self.assertEqual(review_hooks.dispatch(roots, dict(event, prompt=None)), {})
        self.assertEqual(status()["UserPromptSubmit"]["status"], "error")
        review_hooks.dispatch(roots, dict(event, hook_event_name="Stop"))
        self.assertEqual(set(status()), {"UserPromptSubmit", "Stop"})
        self.assertEqual(review.memory_activity(self.db, "cloud:other")["hooks"], {})

    def test_independent_review_reminder(self):
        app = self.root / "app"
        app.mkdir()
        roots = {app.resolve(): ("example", self.project, self.root, False)}

        def git(*args):
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                            *args], cwd=app, capture_output=True, check=True)

        def send(tool="Bash", response="12 passed in 0.23s", session="one", command="pytest"):
            return review_hooks.dispatch(roots, dict(cwd=str(app), session_id=session, hook_event_name="PostToolUse",
                                         tool_name=tool, tool_input={"command": command}, tool_response=response))

        git("init")
        git("commit", "--allow-empty", "-m", "Baseline")
        (app / "notes.md").write_text("notes\n" * 50)
        source = app / "private.py"
        source.write_text("small\n")
        git("add", ".")
        self.assertEqual(send(), {})
        source.write_text("changed\n" * 20)
        self.assertEqual(send(response="unknown"), {})
        self.assertEqual(send(response={"exit_code": 1}, session="failed"), {})
        self.assertEqual(send(command="git status", response={"exit_code": 0}), {})
        reminder = send()["hookSpecificOutput"]
        self.assertEqual(reminder["hookEventName"], "PostToolUse")
        self.assertIn("independent review", reminder["additionalContext"])
        self.assertEqual(review.memory_activity(self.db, self.project)["hooks"]["PostToolUse"]["status"], "ok")
        self.assertEqual(send(), {})
        git("restore", "--staged", "private.py")
        self.assertEqual(send(session="docs"), {})
        git("add", "private.py")

        done = {"structuredContent": {"role": "code", "status": "complete"}}
        send("mcp__example__delegate", done, "reviewed")
        self.assertEqual(send(session="reviewed"), {})
        review_hooks.dispatch(roots, dict(cwd=str(app), session_id="reviewed",
                                         hook_event_name="UserPromptSubmit", prompt="Go"))
        self.assertIn("independent review", str(send(session="reviewed")))
        send("mcp__unrelated__delegate", done, "other")
        send("mcp__example__history", done, "other")
        send("mcp__example__delegate", {"role": "develop", "status": "complete"}, "other")
        send("mcp__example__delegate", {"status": "handoff"}, "other")
        self.assertIn("independent review", str(send(session="other")))
        self.assertNotIn("private.py", " ".join(self.db.iterdump()))

    def test_recovery_from_shell_text_is_only_a_reminder(self):
        def send(command, output, session="run"):
            event = dict(hook_event_name="PostToolUse", session_id=session, tool_name="Bash",
                         tool_input={"command": command}, tool_response=output)
            return review_hooks.handle(self.db, self.project, event)

        for command, failed, passed in (
            ("python -m unittest discover", "Ran 1 test in 0.02s\r\n\r\nFAILED (failures=1)\r\n",
             "Ran 1 test in 0.02s\n\nOK\n"),
            ("pytest -q", "1 failed, 2 passed in 0.14s", "3 passed in 0.12s"),
            ("python -m pytest", "=== 1 error in 0.02s ===", "=== 1 passed in 0.01s ==="),
        ):
            self.assertEqual(send(command, passed), {})
            self.assertEqual(send(command, "private-output\n" + failed), {})
            self.assertEqual(send(command, passed, "other"), {})
            self.assertEqual(send(command + " test_other", passed), {})
            for unknown in ("OK", "Ran 0 tests in 0.01s\n\nOK", "2 passed in 1.2s\nincomplete",
                            "Ran 1 test in 0.01s\n\nOK (skipped=1)", "0 passed in 1.2s",
                            {"exit_code": False}, "Process exited with code 0"):
                self.assertEqual(send(command, unknown), {})
            self.assertIn("verify", str(send(command, passed)).lower())
            self.assertEqual(send(command, passed), {})
        self.assertFalse(self.db.execute("SELECT 1 FROM candidates").fetchall())
        self.assertNotIn("private-output", " ".join(self.db.iterdump()))

    def test_trigger_breaks_close_matches_without_removing_other_guidance(self):
        incidental = "When exporting receipts, check duplicate invoice numbers before import."
        direct = "When importing duplicate invoice numbers, retain the original payment and flag conflicts."
        pool = [incidental, direct]
        task = "duplicate invoice numbers"
        self.assertEqual(review.relevant(task, pool), [direct, incidental])
        self.assertEqual(review.relevant("exporting receipts", pool), [incidental])

    def test_only_active_relevant_lessons_are_recalled(self):
        for n in range(5):
            self.lesson = f"Verify collector cache policy version {n} against changed inputs."
            self.verify()
        self.assertEqual(len(review.recall(self.db, self.project, "collector cache")), 3)
        self.assertFalse(review.recall(self.db, self.project, "database rollback"))
        self.assertFalse(review.recall(self.db, self.project, "thanks"))
        self.assertFalse(review.recall(self.db, "elsewhere", "collector cache"))

    def test_no_remote_writes_for_unconfirmed_or_rejected_input(self):
        origin = self.propose()["id"]
        with self.assertRaises(ValueError):
            review.feedback(self.db, self.project, origin, "verified", "Bearer private")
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
        env = dict(os.environ, CODEX_HOME=str(self.root), INFERTRIM_HOME=str(self.root))
        scoped = other / ".codex"
        scoped.mkdir()
        (scoped / "config.toml").write_text(registration("example", other, ["--cloud"]), encoding="utf8")
        cmd = [sys.executable, "-I", "-B", str(script), "--install", "--include-root", str(other)]
        subprocess.check_output(cmd, env=env)
        before = settings.read_bytes(), path.read_bytes()
        subprocess.check_output(cmd, env=env)
        self.assertEqual(before, (settings.read_bytes(), path.read_bytes()))
        hooks = json.loads(path.read_bytes())["hooks"]
        self.assertEqual(hooks["Stop"][0], original)
        self.assertEqual(set(hooks), {"UserPromptSubmit", "Stop", "PostToolUse"})
        number = self.verify()["lesson"]
        origin = review._queue_candidate(self.db, "mcp:books", "Check cache invalidation on changed prices.")["id"]
        server = tomllib.loads(settings.read_text(encoding="utf8"))["mcp_servers"]["infertrim-hooks"]
        nested = other / "separate"
        (nested / ".git").mkdir(parents=True)

        async def exercise():
            params = StdioServerParameters(**server, env=env)
            async with stdio_client(params) as io, ClientSession(*io) as client:
                await client.initialize()
                async def send(name, cwd, **fields):
                    spec = hooks[name][-1]["hooks"][0]
                    self.assertEqual((spec["type"], spec["server"]), ("mcp_tool", "infertrim-hooks"))
                    fields.update(cwd=str(cwd), session_id="abc")
                    event = {k: fields[v[2:-1]] if v.startswith("${") else v
                             for k, v in spec["input"]["event"].items()}
                    result = await asyncio.wait_for(client.call_tool(spec["tool"], {"event": event}), timeout=5)
                    self.assertFalse(result.isError)
                    return json.loads(result.content[0].text)
                for folder in (nested, self.root):
                    self.assertEqual(await send("UserPromptSubmit", folder, prompt="debug cache invalidation"), {})
                for tool in ("example", "books"):
                    msg = await send("PostToolUse", app, tool_name=f"mcp__{tool}__delegate",
                                     tool_input={}, tool_response={})
                    self.assertEqual(origin in str(msg), tool == "books")
                    if tool == "books":
                        self.assertIn("mcp__books__history", str(msg))
                        self.assertIn("mcp__books__feedback", str(msg))
                self.assertEqual(await send("PostToolUse", app, tool_name="Bash",
                                            tool_input={"command": "pytest"}, tool_response="2 passed in 0.1s"), {})
                self.assertEqual(await send("Stop", other, last_assistant_message="Root cause fixed"), {})
                msg = await send("UserPromptSubmit", other, prompt="debug collector cache invalidation")
                self.assertIn("preceding fix", str(msg))
                self.assertIn(self.lesson, str(msg))
                self.assertNotIn(origin, str(msg))
                self.assertEqual(await send("UserPromptSubmit", other, prompt="debug collector cache invalidation"), {})
                decision = f"InferTrim #{number} led me to compare inputs because the cache was stale."
                self.assertEqual(await send("Stop", app, last_assistant_message=decision), {})
                self.assertEqual(review.memory_activity(self.db, self.project)["week"]["unrated"], 1)
                self.assertEqual(await send("Stop", other, last_assistant_message=decision), {})
                self.assertEqual(review.memory_activity(self.db, self.project)["week"]["useful"], 1)
        asyncio.run(exercise())
        self.assertEqual(path.read_bytes(), before[1])
        with settings.open("a", encoding="utf8") as f:
            f.write(registration("conflict", app, []))
        self.assertIsNone(review_hooks.projects(tomllib.loads(settings.read_text(encoding="utf8")))[app.resolve()])
