"""Offline behavioral checks using private temporary history and synthetic responses."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import review
import obsidian
from engine import encode


class ReviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve(strict=True)
        home = patch.object(review, "review_home", return_value=self.root / "state")
        home.start()
        self.addCleanup(home.stop)
        self.file = self.root / "example.py"
        self.file.write_text("total = 5", encoding="utf8")

    def command(self, *args, transport=None):
        db = review.db_open()
        try:
            with patch("sys.argv", ["review.py", *args]):
                return review.operate(db, self.root, review.cli(), transport)
        finally:
            db.close()

    def test_local_delegation_holds_and_settlement(self):
        self.command("budget", "--monthly-usd", "1", "--task-usd", "0.01")
        def submit(project, task, send):
            import argparse
            from contextlib import closing
            with closing(review.db_open()) as db:
                preview = self.command("--mcp-project", project, "code", "example.py", "--task", task)
                args = argparse.Namespace(cmd="run", id=preview["id"], confirm=preview["confirm"],
                                          delegation=True, approve_usd=review.Decimal("1"))
                return review.operate(db, self.root, args, send, project="mcp:" + project)
        with self.assertRaises(review.LocalLimit):
            submit("a", "Too big", self.reply)
        self.command("budget", "--monthly-usd", "1")
        def check_pending(payload):
            hold = self.command("budget")["reserved_usd"]
            self.assertGreater(hold, 0)
            self.command("budget", "--monthly-usd", str(hold))
            with self.assertRaises(review.LocalLimit):
                submit("b", "Other project", self.reply)
            return self.reply(payload)
        done = submit("a", "First", check_pending)
        actual = self.command("budget")
        self.assertEqual(actual["spent_usd"], done["spent_usd"])
        self.assertEqual(actual["reserved_usd"], 0)
        self.command("budget", "--monthly-usd", "1")
        with self.assertRaisesRegex(ValueError, "reconcile"):
            submit("b", "Unknown", lambda p: 1/0)
        held = self.command("budget")["reserved_usd"]
        self.assertGreater(held, 0)
        from contextlib import closing
        with closing(review.db_open()) as db:
            db.execute("""UPDATE reviews SET body=json_set(body,'$.rounds[0].started','2000-01-01')""")
        renewed = self.command("budget")
        self.assertEqual(renewed["spent_usd"], 0)
        self.assertEqual(renewed["reserved_usd"], held)

    def test_invalid_caps_preserve_prior_budget(self):
        initial = self.command("budget", "--monthly-usd", "3", "--task-usd", "2")
        for args in (["--task-usd", "2"], ["--monthly-usd", "nan"], ["--monthly-usd", "-3"],
                     ["--monthly-usd", "2", "--task-usd", "3"], ["--monthly-usd", "0.000000001"]):
            with self.assertRaises(ValueError):
                self.command("budget", *args)
        self.assertEqual(self.command("budget"), initial)
        self.assertEqual(self.command("budget", "--monthly-usd", "0")["remaining_usd"], 0)

    def test_file_estimate(self):
        quote = review.estimate(self.root, "Fix total", ["example.py"], 100)
        self.assertGreater(quote["input_tokens"], 0)
        self.assertEqual(quote["models"]["sol"], (quote["input_tokens"] + 500)*2/1e6)
        self.assertFalse((self.root / "state").exists())
        for path in ("../example.py", str(self.file), ".env.local"):
            with self.assertRaises((ValueError, FileNotFoundError)):
                review.estimate(self.root, "Fix total", [path])
        self.file.write_text("sk-" + "a"*40)
        with self.assertRaises(ValueError):
            review.estimate(self.root, "Fix total", ["example.py"], 100)

    def preview(self):
        return self.command("code", "example.py", "--task", "Check addition")

    def execute(self, p, limit="1", transport=None):
        return self.command("run", p["id"], "--confirm", p["confirm"], "--approve-usd", limit,
                            transport=transport or self.reply)

    def reply(self, payload):
        second = "prior" in json.loads(payload["input"][-1]["content"])
        finding = dict(severity="high", source="example.py", quote="total = 5",
                       issue="Incorrect sum", impact="Wrong total", correction="Use 6")
        answer = dict(summary="reviewed", limitations="", lesson="Check sums",
                      findings=[] if second else [finding], verified=[1] if second else [])
        return {"status": "completed", "model": payload["model"],
                "usage": {"input_tokens": 1000, "output_tokens": 100},
                "output": [{"type": "message","content": [{"type":"output_text","text":encode(answer)}]}]}

    def enable_cases(self, category="scope", status="corrected", count=1):
        from hashlib import sha256
        path = Path(__file__).with_name("examples") / "cases.json"
        example = json.loads(path.read_bytes())["cases"][0]
        cases = [dict(example, id=f"price-{n}", category=category, status=status,
                      check=f"Compare price units {n}", expected="HIDDEN ANSWER")
                 for n in range(count)]
        source = self.root / "collection.json"
        source.write_text(json.dumps(dict(version=1, cases=cases)))
        pin = sha256(source.read_bytes()).hexdigest()
        return self.command("memory", "enable", pin, "--file", str(source))

    def test_feedback_expiry_rejection_and_project_isolation(self):
        from contextlib import closing
        with closing(review.db_open()) as db:
            db.executemany("INSERT INTO candidates(project,origin,lesson) VALUES('a',?,'Check sum')",
                           [("expires",), ("rejected",), ("valid",)])
            db.execute("UPDATE candidates SET expires='2001-01-01' WHERE origin='expires'")
        with closing(review.db_open()) as db:
            for project, origin in [("b","valid"), ("a","expires")]:
                self.assertEqual(review.feedback(db, project, origin, "verified", "test passed")["status"], "no_candidate")
            self.assertEqual(review.feedback(db, "a", "rejected", "rejected", "")["status"], "discarded")
            with self.assertRaises(ValueError):
                review.feedback(db, "a", "valid", "verified", "")
            db.rollback()
            self.assertEqual(db.execute("SELECT count(*) FROM lessons").fetchone()[0], 0)
            self.assertEqual(review.feedback(db, "a", "valid", "verified", "sum test passed")["status"], "activated")
            self.assertEqual(db.execute("SELECT text FROM lessons").fetchall(), [("Check sum",)])
            self.assertEqual(review.memory_activity(db, "a")["week"]["rejected"], 1)

    def test_task_establishes_topic_before_filename_or_check_text_can_rank_it(self):
        self.enable_cases()
        (self.root / "price.py").write_bytes(self.file.read_bytes())
        for path, task in (("price.py", "Check closing balances"), ("example.py", "Compare closing balances")):
            preview = self.command("code", path, "--task", task)
            self.assertIsNone(preview["memory"])
            self.assertEqual(preview["checks"], [])
        preview = self.command("code", "price.py", "--task", "Check closing price")
        self.assertEqual(preview["checks"], ["Compare price units 0"])

    def test_one_compound_name_does_not_identify_a_topic(self):
        from hashlib import sha256
        path = Path(__file__).with_name("examples") / "cases.json"
        case = json.loads(path.read_bytes())["cases"][0]
        case["title"] = "ExampleCorp closing price"
        source = self.root / "collection.json"
        source.write_text(json.dumps({"version": 1, "cases": [case]}))
        self.command("memory", "enable", sha256(source.read_bytes()).hexdigest(), "--file", str(source))
        args = ["code", "example.py", "--task"]
        self.assertIsNone(self.command(*args, "ExampleCorp operating expenses")["memory"])
        self.assertEqual(self.command(*args, "ExampleCorp price")["checks"], [case["check"]])

    def test_partial_overlap_with_a_full_topic_does_not_escalate(self):
        from hashlib import sha256
        example = json.loads((Path(__file__).parent / "examples/cases.json").read_bytes())["cases"][0]
        cases = [dict(example, id="schedule", title="ExampleCorp debt schedule ownership"),
                 dict(example, id="lease", title="ExampleCorp lease debt", category="scope",
                      check="Include lease obligations")]
        source = self.root / "collection.json"
        source.write_text(json.dumps(dict(version=1, cases=cases)))
        self.command("memory", "enable", sha256(source.read_bytes()).hexdigest(), "--file", str(source))
        args = ["code", "example.py", "--approve-jev", "--task"]
        with patch.object(review.e, "typesafe_key", return_value="fake"), patch.object(
                review.router, "classify", return_value=dict(scope="local", confidence=.9)):
            single = self.command(*args, "Check ExampleCorp debt schedule ownership")
            self.assertEqual((single["model"], single["checks"]), ("sol", [example["check"]]))
            both = self.command(*args, "Check ExampleCorp debt schedule ownership and lease debt")
            self.assertEqual(both["model"], "astra")
            self.assertCountEqual(both["memory"]["ids"], ["schedule", "lease"])

    def test_combined_guidance_fallback_and_failure_isolation(self):
        from hashlib import sha256
        import memory_semantic
        example = json.loads((Path(__file__).with_name("examples") / "cases.json").read_bytes())["cases"][0]
        del example["evidence"]
        def data(key, check):
            return json.dumps(dict(version=2, source="a"*64, cases=[dict(example, id=key, check=check)])).encode()
        files = {sha256(b).hexdigest(): b for b in
                 (data("first", "Check the first edge"), data("second", "Check the second edge"))}
        def fetch(project, path, body=None):
            self.assertEqual(project, "sample")
            if path == "notes":
                return []
            if body:
                self.assertEqual(json.loads(body["evidence"]), sorted(files))
                return {"id": path.split("/")[1]}
            return {"content": files[path.split("/")[1]].decode()}
        cmd = ("--cloud", "sample")
        with patch("cloud.request", side_effect=fetch), patch.object(
                memory_semantic, "encode_cases", return_value=["one", "two"]):
            status = self.command(*cmd, "memory", "enable", *files, "--semantic")
            self.assertEqual(status["eligible"], 2)
            self.assertEqual(status["collections"], sorted(files))
            conflict = data("first", "Incompatible definition")
            files[sha256(conflict).hexdigest()] = conflict
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                self.command(*cmd, "memory", "enable", *files)
            self.assertEqual(self.command(*cmd, "memory", "status"), status)
        args = ("code", "example.py", "--task")
        with patch.object(memory_semantic, "scores", return_value=[0.66, 0.65]):
            self.assertEqual(self.command(*cmd, *args, "Unclear issue")["checks"], [])
        with patch.object(memory_semantic, "scores", return_value=[0.4, 0.01]):
            self.assertEqual(self.command(*cmd, *args, "Unrelated issue")["checks"], [])
        with patch.object(memory_semantic, "scores", return_value=[0.1, 0.75]):
            result = self.command(*cmd, *args, "Indirect issue")
            self.assertEqual(result["checks"], ["Check the second edge"])
            self.assertEqual(result["memory"]["ids"], ["second"])
            with patch.object(review.e, "typesafe_key", return_value="fake"), patch.object(
                    review.router, "classify", return_value={"scope":"lookup","confidence":.95}):
                routed = self.command(*cmd, *args, "Indirect issue", "--approve-jev")
                self.assertEqual(routed["model"], "luna")
            self.assertEqual(self.command("--cloud", "other", *args, "Indirect issue")["checks"], [])
        with patch.object(memory_semantic, "scores", side_effect=AssertionError):
            self.assertEqual(self.command(*cmd, *args, "Indirect issue", "--blind")["checks"], [])
            self.assertEqual(len(self.command(*cmd, *args, "Check closing price")["checks"]), 2)

    def test_activity_distinguishes_guidance_from_regression_checks(self):
        self.enable_cases()
        draft = self.preview()
        self.execute(draft)
        self.command("lesson", draft["id"], "round only after summing", "--when", "computing invoice totals", "--prevents", "rounding drift",
                     "--basis", "test", "--evidence", "Two half cents produced one cent.")
        report = self.command("activity")
        rule, check = report["active"]
        self.assertEqual(rule["kind"], "guidance")
        self.assertEqual(check["kind"], "check")
        self.assertEqual(check["component"], "quotes")
        self.assertEqual(check["title"], "Closing price units")
        rendered = obsidian.activity_markdown(report)
        guidance, checks = rendered.split("## Regression checks (1)")
        self.assertIn("## Project guidance (1)", guidance)
        self.assertIn("Two half cents produced one cent.", guidance)
        self.assertNotIn("Compare price units", guidance)
        self.assertIn("quotes · Closing price units", checks)
        self.assertIn("Compare price units 0", checks)
        self.assertNotIn("HIDDEN ANSWER", rendered)
        self.command("retire", str(check["number"]))
        retired = self.command("activity")
        self.assertEqual(retired["retired"][0]["kind"], "check")
        self.assertNotIn("## Regression checks (1)", obsidian.activity_markdown(retired))

    def test_collection_lifecycle_and_replay(self):
        self.enable_cases()
        args = ("code", "example.py", "--task", "Check closing price units")
        lesson, = self.command("activity")["active"]
        self.assertEqual(lesson["text"], "Compare price units 0")
        number = str(lesson["number"])
        self.execute(self.command(*args))
        self.assertEqual(self.command("activity")["active"][0]["inclusions"], 1)
        with self.assertRaises(ValueError):
            self.command("--mcp-project", "other", "retire", number)
        self.command("retire", number)
        self.command("memory", "disable")
        self.enable_cases()
        self.assertEqual(self.command(*args)["checks"], [])
        self.assertEqual(self.command("activity")["retired"][0]["text"], lesson["text"])
        self.command("restore", number)
        self.assertEqual(self.command(*args, "--fresh")["checks"], [lesson["text"]])
        with self.assertRaises(ValueError):
            self.command("forget", number, "--confirm", lesson["text"])
        self.command("retire", number)
        self.command("forget", number, "--confirm", lesson["text"])
        self.enable_cases()
        self.assertEqual(self.command("lessons"), [])
        self.assertEqual(self.command(*args)["checks"], [])

    def test_inline_collection_upgrade_keeps_search_and_ids(self):
        from contextlib import closing
        import review_memory
        case = dict(id="old", archive="a"*64, title="Closing price", keywords=[], component="ledger",
                    category="scope", check="Compare prior quotes")
        with closing(review.db_open()) as db:
            review_memory.save_index(db, str(self.root), "a"*64, [case])
        first, = self.command("lessons")
        self.assertEqual(first["text"], case["check"])
        self.assertEqual(self.command("lessons"), [first])
        self.assertEqual(self.command("code", "example.py", "--task", "Closing price")["checks"], [case["check"]])
        with closing(review.db_open()) as db:
            self.assertNotIn(case["check"], db.execute("SELECT body FROM guidance").fetchone()[0])

    def test_supersede_and_restore(self):
        self.enable_cases(count=2)
        new, old = self.command("lessons")
        before = self.command("activity")
        with self.assertRaises(ValueError):
            self.command("supersede", str(old["number"]), str(old["number"]))
        self.command("supersede", str(old["number"]), str(new["number"]))
        report = self.command("activity")
        self.assertEqual(report["retired"][0]["replacement"], new["number"])
        self.assertEqual([x["text"] for x in report["active"]], [new["text"]])
        self.command("restore", str(old["number"]))
        self.assertEqual(self.command("activity")["active"], before["active"])

    def test_history_guidance_and_blind_isolation(self):
        self.enable_cases(count=5)
        args = ["code", "example.py", "--task", "Check closing price units"]
        p = self.command(*args)
        self.assertEqual(len(p["memory"]["ids"]), 3)
        payload = encode(self.command("payload", p["id"]))
        self.assertIn("Compare price units 0", payload)
        self.assertNotIn("HIDDEN ANSWER", payload)
        self.assertNotIn("The feed returns", payload)
        self.execute(p)
        self.assertTrue(self.command(*args)["reused"])
        self.command("lesson", p["id"], "private lesson", "--when", "checking totals", "--prevents", "errors", "--basis", "test", "--evidence", "verified")
        blind = self.command(*args, "--blind")
        self.assertTrue(blind["blind"])
        content = encode(self.command("payload", blind["id"]))
        self.assertNotIn("private lesson", content)
        self.assertNotIn("Compare price", content)
        self.execute(blind)
        with self.assertRaisesRegex(ValueError, "Blind"):
            self.command("lesson", blind["id"], "No", "--when", "checking totals", "--prevents", "errors", "--basis", "test", "--evidence", "No")
        with self.assertRaisesRegex(ValueError, "Blind"):
            self.command("verify", blind["id"])
        self.assertEqual(self.command(*args, "--blind")["status"], "pending")
        self.command("retire", str(self.command("lessons")[0]["number"]))
        self.assertEqual(self.command(*args)["id"], p["id"])
        self.assertEqual(self.preview()["lessons"], 0)

    def test_risk_routing_and_changed_archive(self):
        self.enable_cases()
        task = "Review closing price units"
        args = ["code", "example.py", "--task", task, "--approve-jev"]
        with patch.object(review.e, "typesafe_key", return_value="fake"), patch.object(
                review.router, "classify", return_value={"scope":"lookup","confidence":.95}) as route:
            p = self.command(*args)
            self.assertEqual(p["model"], "astra")
            self.assertEqual(p["routing"]["reason"], "historical_scope")
            self.execute(p, "5")
            self.assertTrue(self.command(*args)["reused"])
            route.assert_called_once_with(task, api_key="fake", action=None, lessons=[])
            pending = self.command(*args, "--fresh")
            self.enable_cases("numeric")
            with self.assertRaisesRegex(ValueError, "memory"):
                self.execute(pending, transport=lambda _:self.fail("stale"))
            self.assertEqual(self.command(*args)["model"], "sol")
            self.assertEqual(self.command(*args, "--review-type", "architecture")["model"], "astra")
            self.assertEqual(self.command(*args, "--blind")["model"], "luna")
            self.enable_cases(status="superseded")
            self.assertEqual(self.command(*args)["model"], "luna")

    def test_outcome_record(self):
        self.enable_cases()
        p = self.command("code", "example.py", "--task", "Check closing price")
        self.execute(p)
        self.command("respond", p["id"], "1", "accepted", "confirmed in test")
        self.file.write_text("total = 6")
        self.execute(self.command("verify", p["id"]))
        outcome = self.command("outcomes", p["id"])
        self.assertEqual(outcome["memory"]["ids"], ["price-0"])
        self.assertEqual(outcome["decisions"]["1"]["status"], "resolved")
        self.assertEqual(outcome["history"][0]["reason"], "confirmed in test")
        self.assertNotIn("total = 5", encode(outcome))
        self.command("lesson", p["id"], "Recheck totals", "--when", "updating prices", "--prevents", "drift", "--basis", "test", "--evidence", "sum rerun")
        self.assertEqual(self.command("outcomes", p["id"])["lessons"][0]["basis"], "test")
        preview = self.command("code", "example.py", "--task", "Recheck totals after updating prices")
        self.assertIn("Recheck totals", encode(self.command("payload", preview["id"])))
        self.command("memory", "disable")
        self.assertEqual(self.command("memory", "status")["enabled"], False)

    def test_named_function_matches_only_local_keywords(self):
        from hashlib import sha256
        path = Path(__file__).with_name("examples") / "cases.json"
        sample = json.loads(path.read_bytes())["cases"][0]
        sample.update(title="Amount decoding", id="decode", expected="Preserve equipment purchases",
                      finding="Printed digits differ", check="Compare the encoded value")
        source = self.root / "records.json"
        sample2 = dict(sample, title="Reported totals", id="totals", finding="A reader error",
                       expected="Keep reported losses", check="Irrelevant advice")
        source.write_text(json.dumps(dict(version=1, cases=[sample, sample2])))
        pin = sha256(source.read_bytes()).hexdigest()
        self.command("memory", "enable", pin, "--file", str(source))
        self.file.rename(self.root / "reader.py")
        args = ["code", "reader.py", "--task", "Check equipment_note against the printed reported value"]
        self.assertEqual(self.command(*args)["checks"], ["Compare the encoded value"])
        with self.assertRaisesRegex(ValueError, "mismatch"):
            self.command("memory", "enable", "0"*64, "--file", str(source))
        self.assertEqual(self.command("memory", "status")["sha256"], pin)
        db = review.db_open()
        try:
            db.execute("UPDATE guidance SET body='[]'")
        finally:
            db.close()
        with self.assertRaisesRegex(ValueError, "Damaged"):
            self.command(*args)
        self.assertEqual(self.command(*args, "--blind")["checks"], [])

    def test_shared_outcomes_without_local_preview(self):
        remote = dict(id="abcd", rounds=[dict(model="sol", result=dict(findings=[{}]))],
                      decision_history=[dict(finding=1, status="disputed", reason="counterexample")])
        with patch.object(review.cloud, "show", return_value=remote):
            report = self.command("--cloud", "one", "outcomes", "abcd")
        self.assertEqual(report["decisions"]["1"]["status"], "disputed")
        self.assertIsNone(report["memory"])
        self.assertEqual(report["lessons"], [])

    def test_default_and_manual_model(self):
        for args, target in [([], "gpt-6.2-sol"), (["--model", "luna"], "gpt-6-luna"),
                             (["--model", "terra"], "gpt-6.1-terra"), (["--model", "astra"], "gpt-6.3-astra")]:
            preview = self.command("project", "example.py", "--task", "Check scope", *args)
            self.assertEqual(self.command("payload",preview["id"])["model"], target)
            self.assertEqual(preview["api_requests"], 0)

    def test_routing(self):
        args = ["code","example.py","--task","Check addition"]
        with patch.object(review.e, "typesafe_key", return_value="fake"), patch("urllib.request.build_opener") as op:
            sender = op.return_value.open
            for scope, model in [("lookup","luna"), ("local","sol"), ("bounded","sol"), ("deep","astra")]:
                response = {"model":"jev-1.14.0","answers":{"scope":{"choice":scope,"confidence":0.85}},
                            "usage":{"input_tokens":400}}
                sender.return_value.__enter__.return_value.read.return_value = json.dumps(response)
                pr = self.command(*args, "--approve-jev")
                request = sender.call_args.args[0]
                self.assertEqual(request.full_url, "https://api.typesafe.ai/v1/systemone")
                data = json.loads(request.data)
                self.assertEqual(data["state"],"Check addition")
                self.assertNotIn("total = 5", encode(data))
                self.assertEqual((pr["model"],pr["api_requests"]),(model,1))
                self.assertEqual(pr["routing"]["scope"],scope)
                self.execute(pr, "5")
                self.command("respond", pr["id"], "1", "accepted", "Fixed")
                second = self.command("verify", pr["id"])
                self.assertEqual((second["model"],second["api_requests"]),(model,0))
            self.assertEqual(sender.call_count,4)
            sender.return_value.__enter__.return_value.read.return_value = "{}"
            with self.assertRaisesRegex(ValueError, "Incomplete TypeSafe"):
                self.command(*args, "--approve-jev")

    def test_routing_policy(self):
        args = ["code", "example.py", "--task", "Check evidence", "--approve-jev"]
        with patch.object(review.e, "typesafe_key", return_value="fake"), patch.object(
                review.router, "classify") as route:
            route.return_value = dict(scope="bounded", confidence=0.44)
            routine = self.command(*args)
            self.assertEqual(routine["model"], "sol")
            self.execute(routine)
            for category, confidence, expected in (
                ("financial", .27, "astra"), ("financial", .32, "astra"),
                ("financial", .44, "astra"), ("financial", .48, "astra"),
                ("financial", .50, "sol"), ("qualification", .99, "astra"),
                ("architecture", .99, "astra")):
                route.return_value = dict(scope="bounded", confidence=confidence)
                preview = self.command(*args, "--review-type", category)
                self.assertEqual(preview["model"], expected)
                self.assertEqual(preview["status"], "pending")
                self.assertEqual(preview["routing"]["scope"], "bounded")
                self.assertEqual(preview["routing"]["review_type"], category)
            route.return_value = dict(scope="lookup", confidence=.94)
            self.assertEqual(self.command(*args, "--review-type", "financial")["model"], "luna")
            self.assertEqual(self.command(*args, "--review-type", "qualification")["model"], "astra")
            self.assertTrue(self.command(*args)["reused"])

    def test_finance_routing_default(self):
        (self.root / "answer.json").write_text(json.dumps({"answer_text":"Total is five"}))
        args = ["finance", "example.py", "--answer", "answer.json", "--task", "Check total"]
        with patch.object(review.e, "typesafe_key", return_value="fake"), patch.object(
                review.router, "classify", return_value=dict(scope="local", confidence=.49)):
            preview = self.command(*args, "--approve-jev")
            self.assertEqual(preview["model"], "astra")
            self.assertEqual(preview["routing"]["reason"], "low_financial_confidence")
        with self.assertRaisesRegex(ValueError, "approve-jev"):
            self.command(*args, "--review-type", "qualification")

    def test_typesafe_comments(self):
        path = self.root / ".env.typesafe.local"
        with patch.dict(os.environ, {"INFERTRIM_HOME": str(self.root)}, clear=True):
            line = "TYPESAFE_API_KEY=example-only"
            path.write_text("  # label\n\n" + line + "\n# reviewer\n", encoding="utf-8-sig")
            self.assertEqual(review.e.typesafe_key(), "example-only")
            for invalid in ["# " + line, line + "\n" + line, line + "\nlabel",
                            "TYPESAFE_API_KEY=", "OPENAI_API_KEY=example-only"]:
                path.write_text(invalid, encoding="utf8")
                with self.assertRaises(ValueError) as error:
                    review.e.typesafe_key()
                self.assertNotIn("example-only", str(error.exception))

    def test_dedicated_key_only(self):
        local = self.root / ".env.local"
        with patch.dict(os.environ, {"INFERTRIM_HOME": str(self.root), "OPENAI_API_KEY": "unrelated"}, clear=True):
            for text in ["", "OPENAI_API_KEY="]:
                local.write_text(text, encoding="utf8")
                with self.assertRaises(ValueError):
                    review.e.reviewer_key()
            sample = "sk-" + "x" * 40
            local.write_text("OPENAI_API_KEY=" + sample + "\n", encoding="utf-8-sig")
            self.assertEqual(review.e.reviewer_key(), sample)
            line = "OPENAI_API_KEY=" + sample
            local.write_text("# label\n" + line + "\n  # reviewer\n", encoding="utf8")
            self.assertEqual(review.e.reviewer_key(), sample)
            for invalid in [line + "\n" + line, "TYPESAFE_API_KEY=" + sample, line + "\nlabel"]:
                local.write_text(invalid, encoding="utf8")
                with self.assertRaises(ValueError):
                    review.e.reviewer_key()

    def test_key_survives_install_and_dedicated_override(self):
        with patch.dict(os.environ, {"INFERTRIM_HOME": str(self.root)}, clear=True), patch(
                "sys.stdin.isatty", return_value=True), patch("getpass.getpass", return_value="synthetic"):
            review.e.store_key("typesafe")
            self.assertEqual(review.e.typesafe_key(), "synthetic")
            os.environ["INFERTRIM_TYPESAFE_API_KEY"] = "override"
            self.assertEqual(review.e.typesafe_key(), "override")

    def test_decision_trail(self):
        preview = self.preview()
        key = preview["id"]
        self.execute(preview)
        for status, reason in [("disputed", "Review evidence"), ("deferred", "Wait for data"),
                               ("accepted", "Fixed"), ("accepted", "Fixed with test")]:
            self.command("respond", key, "1", status, reason)
        self.command("respond", key, "1", "accepted", "Fixed with test")
        self.file.write_text("total = 6")
        v = self.command("verify", key)
        before = self.command("payload", key)
        self.assertNotIn("Wait for data", encode(before))
        self.assertIn("Fixed with test", encode(before))
        self.execute(v)
        record = self.command("show", key)
        self.assertEqual(record["responses"]["1"]["status"], "resolved")
        self.assertEqual(record["rounds"][0]["result"]["findings"][0]["issue"], "Incorrect sum")
        trail = record["decision_history"]
        self.assertEqual([x["status"] for x in trail],
                         ["disputed", "deferred", "accepted", "accepted", "resolved"])
        self.assertEqual([x["reason"] for x in trail[:4]],
                         ["Review evidence", "Wait for data", "Fixed", "Fixed with test"])
        self.assertTrue(all(x["finding"] == 1 and x["at"].endswith("+00:00") for x in trail))
        self.assertEqual(self.command("payload", key), before)

    def test_change_decision_before_submission(self):
        p = self.preview()
        self.execute(p)
        key = p["id"]
        self.command("respond", key, "1", "accepted", "First check")
        old = self.command("verify", key)
        self.command("respond", key, "1", "accepted", "First check")
        self.assertEqual(self.command("history")[0]["round"], 2)
        self.command("respond", key, "1", "disputed", "Wrong scope")
        with self.assertRaisesRegex(ValueError, "Escalate"):
            self.command("verify", key)
        self.command("respond", key, "1", "accepted", "Rechecked scope")
        fresh = self.command("verify", key)
        self.assertNotEqual(fresh["confirm"], old["confirm"])
        with self.assertRaisesRegex(ValueError, "matching confirmation"):
            self.execute(old)
        self.execute(fresh)
        with self.assertRaises(ValueError):
            self.command("respond", key, "1", "deferred", "Too late")

    def test_legacy_decisions(self):
        preview = self.preview()
        key = preview["id"]
        self.execute(preview)
        self.command("respond", key, "1", "accepted", "Original rationale")
        self.file.write_text("total = 6")
        v = self.command("verify", key)
        original = self.command("payload", key)
        self.execute(v)
        record = self.command("show", key)
        record.pop("decision_history", None)
        record["responses"] = {"1": {"status": "resolved", "reason": "Original rationale"}}
        db = review.db_open()
        try:
            db.execute("UPDATE reviews SET body=? WHERE id=?", (encode(record), key))
        finally:
            db.close()
        history = self.command("show", key)["decision_history"]
        self.assertEqual([x["status"] for x in history], ["accepted", "resolved"])
        self.assertTrue(all(x["at"] is None for x in history))
        self.assertEqual(self.command("payload", key), original)

    def test_replace_only_unsent_verification(self):
        p = self.preview()
        self.execute(p)
        key = p["id"]
        self.command("respond", key, "1", "accepted", "Corrected")
        old = self.command("verify", key)
        self.file.write_text("total = 6")
        fresh = self.command("verify", key)
        self.assertNotEqual(old["confirm"], fresh["confirm"])
        self.assertEqual(fresh["round"], 2)
        self.assertEqual(fresh["limit_usd"], 1)
        with self.assertRaisesRegex(ValueError, "matching confirmation"):
            self.execute(old)
        with self.assertRaisesRegex(ValueError, "reconcile"):
            self.execute(fresh, transport=lambda _: {})
        with self.assertRaises(ValueError):
            self.command("verify", key)
        h = self.command("history")[0]
        self.assertEqual(h["uncertain_usd"], fresh["pending_reserve_usd"])
        self.assertEqual(h["spent_usd"], .003)

    def test_failed_routing_visible(self):
        with (
            patch.object(review.e, 'typesafe_key', return_value='fake'),
            patch.object(review.router, 'classify', side_effect=TimeoutError('private detail')),
            self.assertRaises(TimeoutError),
        ):
            self.command("code", "example.py", "--task", "Check addition",
                         "--approve-jev")
        record, = self.command("history")
        self.assertEqual((record["round"], record["status"]), (0, "routing_uncertain"))
        self.assertNotIn("private detail", encode(self.command("show", record["id"])))
        with self.assertRaises(ValueError):
            self.command("payload", record["id"])

    def test_two_rounds(self):
        p = self.preview()
        first = self.execute(p)
        self.assertEqual(first["spent_usd"], .003)
        self.assertEqual(self.file.read_text(), "total = 5")
        with self.assertRaises(ValueError):
            self.execute(p)
        self.command("respond", p["id"], "1", "accepted", "Fixed sum")
        self.file.write_text("total = 6")
        second = self.execute(self.command("verify", p["id"]))
        self.assertEqual(second["responses"]["1"]["status"], "resolved")
        self.assertEqual(second["spent_usd"], .006)
        with self.assertRaises(ValueError):
            self.command("verify", p["id"])

    def test_background_development_resumes_without_resubmission(self):
        from http.client import RemoteDisconnected

        p = self.command("develop", "example.py", "--action", "implement", "--task", "Fix sum")
        payload = self.command("payload", p["id"])
        proposal = dict(summary="Fix sum", assumptions=[], limitations="", checks=["Sum"],
                        edits=[dict(source="example.py", before="total = 5", after="total = 6")])
        done = self.reply(payload) | {"id": "resp_test"}
        done["output"][0]["content"][0]["text"] = encode(proposal)
        queued = dict(id="resp_test", status="queued")
        with patch.object(review.e, "reviewer_key", return_value="fake"), patch(
                "urllib.request.build_opener") as opener, patch("time.sleep"):
            sender = opener.return_value.open
            sender.return_value.__enter__.return_value.read.side_effect = [
                encode(queued), RemoteDisconnected(), RemoteDisconnected(), RemoteDisconnected(),
                encode(queued), RemoteDisconnected(), encode(done)]
            waiting = self.command("run", p["id"], "--confirm", p["confirm"], "--approve-usd", "5")
            self.assertTrue(payload["background"])
            self.assertFalse(payload["store"])
            self.assertEqual(waiting["status"], "in_flight")
            self.assertEqual(waiting["response_id"], "resp_test")
            self.assertEqual(waiting["error"], "RemoteDisconnected")
            original = self.file.read_bytes()
            self.file.write_text("changed")
            with self.assertRaisesRegex(ValueError, "original sources"):
                self.command("resume", p["id"])
            self.file.write_bytes(original)
            with patch.object(review.e, "prepare", side_effect=AssertionError("rebuilt queued request")):
                result = self.command("resume", p["id"])
            self.assertEqual(result["result"], proposal)
            self.assertGreater(result["spent_usd"], 0)
            self.assertEqual(self.command("resume", p["id"])["result"], proposal)
            requests = [call.args[0] for call in sender.call_args_list]
            self.assertEqual([r.get_method() for r in requests], ["POST"] + ["GET"] * 6)
            self.assertTrue(all(r.full_url.endswith("/responses/resp_test") for r in requests[1:]))

    def test_disconnect_before_id_blocks_another_submission_even_in_foreground(self):
        from http.client import RemoteDisconnected

        args = ("develop", "example.py", "--task", "Fix sum", "--action", "implement")
        preview = self.command(*args)
        with patch.object(review.e, "reviewer_key", return_value="fake"), patch(
                "urllib.request.build_opener") as opener:
            send = opener.return_value.open
            send.side_effect = RemoteDisconnected()
            with self.assertRaisesRegex(ValueError, "RemoteDisconnected"):
                self.command("run", preview["id"], "--confirm", preview["confirm"], "--approve-usd", "5")
            with self.assertRaisesRegex(ValueError, "No pending response"):
                self.command("resume", preview["id"])
            record, = self.command("history")
            self.assertEqual(record["status"], "needs_reconciliation")
            self.assertEqual(send.call_args.args[0].get_header("X-client-request-id"), record["client_request_id"])
            self.assertTrue(record["client_request_id"])
            self.assertEqual(record["uncertain_usd"], preview["pending_reserve_usd"])
            other = self.command(*args, "--no-background")
            self.assertNotIn("background", self.command("payload", other["id"]))
            with self.assertRaisesRegex(ValueError, "unresolved"):
                self.execute(other, limit="5")
            self.assertEqual(send.call_count, 1)

    def test_background_wrong_response_is_never_charged_or_accepted(self):
        p = self.command("code", "example.py", "--task", "Check", "--background")
        with patch.object(review.e, "reviewer_key", return_value="fake"), patch(
                "urllib.request.build_opener") as opener:
            send = opener.return_value.open
            send.return_value.__enter__.return_value.read.side_effect = [
                encode(dict(id="resp_first", status="in_progress")),
                encode(self.reply(self.command("payload", p["id"])) | {"id": "resp_other"})]
            result = self.command("run", p["id"], "--confirm", p["confirm"], "--approve-usd", "5")
            self.assertEqual(result["response_id"], "resp_first")
            self.assertEqual(result["error"], "ResponseIdMismatch")
            self.assertEqual(result["spent_usd"], 0)
            self.assertNotIn("result", result)

    def test_expired_response_preserves_unsettled_usage(self):
        from urllib.error import HTTPError

        p = self.command("code", "example.py", "--task", "Check", "--background")
        with patch.object(review.e, "reviewer_key", return_value="fake"), patch(
                "urllib.request.build_opener") as opener:
            send = opener.return_value.open
            send.return_value.__enter__.return_value.read.side_effect = [
                encode(dict(id="resp_expired", status="queued")), HTTPError("", 404, "Expired", {}, None)]
            result = self.command("run", p["id"], "--confirm", p["confirm"], "--approve-usd", "5")
            self.assertEqual(result["status"], "needs_reconciliation")
            self.assertEqual(result["error"], "HTTP 404")
            self.assertGreater(result["uncertain_usd"], 0)
            self.assertNotIn("resume", result)

    def test_failed_request_blocks_resend(self):
        self.file.write_text("total = 5\n" * 600)
        p = self.preview()
        with self.assertRaisesRegex(ValueError, "reconcile"):
            self.execute(p, transport=lambda _: {})
        with self.assertRaisesRegex(ValueError, "pending"):
            self.execute(p)

        self.execute(self.command("code", "example.py", "--task", "Check totals"))
        retry = self.preview()
        self.assertTrue(retry["cache"])
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.execute(retry)

    def test_verification_uses_remaining_budget(self):
        p = self.preview()
        limit = str(p["pending_reserve_usd"])
        self.execute(p, limit)
        self.command("respond", p["id"], "1", "accepted", "Fix")
        second = self.command("verify", p["id"])
        with self.assertRaisesRegex(ValueError, "approved total"):
            self.execute(second, limit)

    def test_mismatched_quote_is_not_a_completed_review(self):
        def wrong(payload):
            result = self.reply(payload)
            part = result["output"][0]["content"][0]
            part["text"] = part["text"].replace("total = 5", "missing")
            return result
        p = self.preview()
        with self.assertRaisesRegex(ValueError, "reconcile"):
            self.execute(p, transport=wrong)
        row = self.command("history")[0]
        self.assertEqual(row["spent_usd"], .003)
        self.assertEqual(row["uncertain_usd"], 0)

    def test_output_budgets_and_charges(self):
        for model, limit, rate in (("luna", 16384, 10), ("terra", 16384, 100),
                                   ("sol", 24576, 200), ("astra", 32768, 800)):
            p = self.command("code", "example.py", "--model", model, "--task", "Prepare changes")
            payload = self.command("payload", p["id"])
            self.assertEqual(payload["max_output_tokens"], limit)
            expected = rate * (2 * (len(encode(payload).encode()) + 16384) + 10 * limit)
            self.assertEqual(p["pending_reserve_usd"], expected / 1e8)
            with self.assertRaisesRegex(ValueError, "approved total"):
                self.execute(p, str((expected - 1) / 1e8), lambda _: self.fail("sent"))
            response = self.reply(payload)
            response["usage"]["output_tokens"] = limit
            result = self.execute(p, "10", lambda _, response=response: response)
            self.assertEqual(result["spent_usd"], rate * (1000 + 5 * limit) / 1e8)
            response["usage"]["output_tokens"] += 1
            with self.assertRaises(ValueError):
                review.e.charge(model, response)

    def test_budget_and_change(self):
        p = self.preview()
        with self.assertRaisesRegex(ValueError, "approved total"):
            self.execute(p, ".01")
        self.file.write_text("changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.execute(p)

    def test_dispute(self):
        p = self.preview()
        self.execute(p)
        self.command("respond", p["id"], "1", "disputed", "Source says otherwise")
        with self.assertRaisesRegex(ValueError, "Escalate"):
            self.command("verify", p["id"])

    def test_finance_does_not_leak_run_identity(self):
        (self.root / "private-name.json").write_text(json.dumps({
            "model":"hidden-model", "answer":{"answer_text":"Test amount", "grading":"hidden-rubric"}}))
        p = self.command("finance", "example.py", "--answer", "private-name.json", "--task", "What amount?")
        text = encode(self.command("payload",p["id"]))
        self.assertIn("Test amount", text)
        self.assertNotIn("hidden-", text)
        self.assertNotIn("private-name", text)

    def test_activity_counts_completed_inclusions_only(self):
        p = self.preview()
        self.execute(p)
        number = self.command("lesson", p["id"], "Check addition [[totals]]", "--when", "summing", "--prevents", "drift", "--basis", "test",
                              "--evidence", "Fixture passed")["lesson"]
        args = ("code", "example.py", "--task", "Compare addition totals")
        second = self.command(*args)
        self.assertEqual(self.command("activity")["week"]["inclusions"], 0)
        self.execute(second)
        self.assertTrue(self.command(*args)["reused"])
        report = self.command("activity")
        self.assertEqual(report["week"]["inclusions"], 1)
        self.assertEqual(report["active"][0]["inclusions"], 1)
        self.assertEqual(report["active"][0]["origin"], p["id"])
        self.assertNotIn("[[totals]]", obsidian.activity_markdown(report))
        self.assertEqual(self.command("--mcp-project", "other", "activity")["active"], [])
        from contextlib import closing
        with closing(review.db_open()) as db:
            db.execute("UPDATE memory_events SET created=datetime('now','-8 days')")
        self.assertEqual(self.command("activity")["week"]["inclusions"], 0)
        self.command("retire", str(number))
        self.assertEqual(self.command("activity")["active"], [])

    def test_scoped_lessons(self):
        p = self.preview()
        self.execute(p)
        for text, flags in [("local lesson on addition totals", []), ("shared lesson on addition totals", ["--shared"])]:
            self.command("lesson", p["id"], text, "--when", "summing", "--prevents", "drift", "--basis", "test", "--evidence", "check passed", *flags)
        unrelated = self.command("code", "example.py", "--task", "Rename the dashboard heading")
        self.assertEqual(unrelated["lessons"], 0)
        args = ("code", "example.py", "--task", "Compare addition totals")
        self.assertIn("local lesson", encode(self.command("payload", self.command(*args)["id"])))
        self.root = self.root / "other"
        self.root.mkdir()
        (self.root / "example.py").write_text("other")
        value = encode(self.command("payload", self.command(*args)["id"]))
        self.assertNotIn("local lesson", value)
        self.assertIn("shared lesson", value)
        with self.assertRaises(ValueError):
            self.command("show",p["id"])

    def test_review_filter_source_without_allowing_key_headers(self):
        self.file.write_text(Path(review.e.__file__).read_text(encoding="utf8"), encoding="utf8")
        self.assertEqual(self.preview()["api_requests"], 0)
        with patch.object(review.router, "classify") as route:
            for label in ("PRIVATE KEY", "RSA PRIVATE KEY", "OPENSSH PRIVATE KEY"):
                self.file.write_text("-"*5 + "BEGIN " + label + "-"*5)
                with self.assertRaisesRegex(ValueError, "sensitive"):
                    self.command("code", "example.py", "--task", "Check", "--approve-jev")
            route.assert_not_called()

    def test_reuse_and_fresh(self):
        first = self.preview()
        pending = self.preview()
        self.execute(first)
        for result in (self.preview(), self.execute(pending, transport=lambda _: self.fail("duplicate"))):
            self.assertTrue(result["reused"])
            self.assertEqual(result["api_requests"], 0)
            self.assertEqual(result["id"], first["id"])
            self.assertEqual(result["result"]["findings"][0]["issue"], "Incorrect sum")
        for flags in (["--fresh"], ["--model", "terra"]):
            p = self.command("code", "example.py", "--task", "Check addition", *flags)
            self.assertEqual(p["status"], "pending")
        self.file.write_text("total = 7")
        self.assertEqual(self.preview()["status"], "pending")

    def test_reuse_skips_jev(self):
        args = ["code", "example.py", "--task", "Lookup", "--approve-jev"]
        with patch.object(review.e, "typesafe_key", return_value="fake"), patch.object(
                review.router, "classify", return_value={"scope":"lookup","confidence":.9}) as route:
            first = self.command(*args)
            self.execute(first)
            self.assertEqual(self.command(*args)["api_requests"], 0)
            route.assert_called_once()
            self.assertEqual(self.command(*args, "--fresh")["api_requests"], 1)
            self.assertEqual(route.call_count, 2)

    def test_cached_lessons_follow_sources(self):
        args = ("code", "example.py", "--task", "Compare both totals")
        self.file.write_text("total = 5\n" * 600)
        self.execute(self.preview())
        first = self.command(*args)
        initial = self.command("payload", first["id"])
        self.execute(first)
        self.command("lesson", first["id"], "Compare both totals", "--when", "summing", "--prevents", "drift", "--basis", "test", "--evidence", "matched")
        changed = self.command(*args)
        second = self.command("payload", changed["id"])
        self.assertEqual(initial["input"][:-1], second["input"][:-1])
        self.assertEqual(json.loads(second["input"][-1]["content"])["lessons"], ["When summing, Compare both totals to prevent drift."])
        self.assertNotEqual(first["confirm"], changed["confirm"])
        self.file.write_text("total = 6")
        third = self.command("payload", self.command(*args)["id"])
        self.assertNotEqual(second["input"][1], third["input"][1])

    def test_saved_cache_layout(self):
        args = ("code", "example.py", "--task", "Check addition")
        p = self.command(*args)
        db = review.db_open()
        try:
            record = json.loads(db.execute("SELECT body FROM reviews WHERE id=?", (p["id"],)).fetchone()[0])
            record["spec"]["cache"] = True
            inputs = review.e.read_inputs(self.root, record["spec"])
            payload, reserve = review.e.prepare(inputs, record["spec"], [])
            self.assertEqual(json.loads(payload["input"][1]["content"][0]["text"]),
                             {"lessons": [], "sources": {"example.py": "total = 5"}})
            p["confirm"] = review.e.fingerprint(payload)
            record["rounds"][0].update(digest=p["confirm"], reserve=reserve)
            db.execute("UPDATE reviews SET body=? WHERE id=?", (encode(record), p["id"]))
            db.commit()
        finally:
            db.close()
        self.assertEqual(self.command("payload", p["id"]), payload)
        self.execute(p)
        self.assertTrue(self.command(*args)["reused"])

    def test_development_routing(self):
        args = ("develop", "example.py", "--task", "Check addition", "--action", "implement")
        with patch.object(review.e, "typesafe_key", return_value="fake"), patch.object(
                review.router, "classify", return_value={"recommendation":"luna","confidence":.95}) as route:
            self.assertEqual(self.command(*args, "--model", "astra")["model"], "astra")
            self.assertEqual(self.command(*args)["model"], "sol")
            route.assert_not_called()
            intelligent = (*args, "--approve-jev")
            p = self.command(*intelligent)
            self.assertEqual(p["model"], "luna")
            route.assert_called_once_with("Check addition", api_key="fake", action="implement", lessons=[])
            response = self.reply(self.command("payload", p["id"]))
            response["output"][0]["content"][0]["text"] = encode(dict(
                summary="Already correct", assumptions=[], limitations="No changes needed",
                edits=[], checks=["Check sum"]))
            self.execute(p, transport=lambda _, response=response: response)
            self.assertTrue(self.command(*intelligent)["reused"])
            self.assertEqual(route.call_count, 1)
            with patch.dict(os.environ, INFERTRIM_JEV_MODELS="terra,sol"):
                changed = self.command(*intelligent)
                self.assertEqual(changed["model"], "terra")
                self.assertEqual(changed["routing"]["availability_upgrade_from"], "luna")
                self.assertEqual(self.command(*args, "--model", "astra")["model"], "astra")
            route.return_value = dict(recommendation="sol", confidence=.95)
            luna = review.router.MODELS["luna"]
            updated = luna._replace(capability=luna.capability._replace(terminal_bench=99.9))
            with patch.dict(review.router.MODELS, luna=updated):
                rerouted = self.command(*intelligent)
                self.assertEqual(rerouted["model"], "sol")
                self.assertEqual(route.call_count, 3)
            self.assertEqual(self.command(*intelligent, "--review-type", "qualification")["model"], "astra")
            self.assertEqual(self.command(*intelligent, "--review-type", "architecture")["model"], "astra")
            route.return_value = dict(scope="local", confidence=.9)
            self.assertEqual(self.command("code", "example.py", "--task", "Check addition", "--approve-jev")["model"], "sol")

    def test_cleanup_preserves_accounting_open_work_and_unconfirmed_settlements(self):
        args = ["develop", "example.py", "--task", "Private detail", "--action", "design"]
        preview = self.command(*args)
        unused = self.preview()
        reply = self.reply(self.command("payload", preview["id"]))
        reply["output"][0]["content"][0]["text"] = encode(dict(summary="Private proposal", edits=[],
            assumptions=[], limitations="Not run", checks=["Check sum"]))
        result = self.execute(preview, transport=lambda _: reply)
        db = review.db_open()
        self.addCleanup(db.close)
        key = preview["id"]
        self.assertEqual(self.command("cleanup")["proposals"], 0)
        db.execute("""UPDATE reviews SET created='2000-01-01'""")
        self.assertEqual(self.command("cleanup")["proposals"], 0)
        db.execute("""UPDATE reviews SET body=json_set(body,'$.rounds[0].started','2000-01-01',
                      '$.rounds[0].completed_at','2000-01-02') WHERE id=?""", (key,))
        db.execute("INSERT INTO candidates(project,origin,lesson) VALUES(?,?,?)",
                   (str(self.root),key,"Check the sum"))
        self.assertEqual(self.command("cleanup")["proposals"], 0)
        db.execute("DELETE FROM candidates WHERE origin=?", (key,))
        db.execute("UPDATE reviews SET project='cloud:books' WHERE id=?", (key,))
        self.assertEqual(self.command("--cloud","books","cleanup","--apply")["proposals"], 0)
        with patch.object(review.cloud,"request",return_value={"settled": True}):
            self.command("--cloud","books","sync",key)
        dry = self.command("--cloud","books","cleanup")
        self.assertEqual((dry["proposals"],dry["previews"]), (1,0))
        self.assertIn("Private proposal",db.execute("SELECT body FROM reviews WHERE id=?", (key,)).fetchone()[0])
        applied = self.command("--cloud","books","cleanup","--apply")
        self.assertEqual(applied, dict(dry, applied=True))
        saved = db.execute("SELECT body FROM reviews WHERE id=?", (key,)).fetchone()[0]
        self.assertNotIn("Private", saved)
        self.assertEqual(review.summary(json.loads(saved))["spent_usd"], result["spent_usd"])
        self.assertEqual(self.command("--cloud","books","cleanup","--apply")["bytes_removed"], 0)
        self.assertEqual(self.command("show",unused["id"])["id"], unused["id"])
        self.assertEqual(self.command("cleanup","--apply")["previews"], 1)
        self.assertEqual(self.command("history"), [])
        with self.assertRaises(ValueError):
            self.command("cleanup","--days","1","--apply")

    def test_automatic_cleanup_stays_local_and_preserves_unresolved_work(self):
        key = self.preview()["id"]
        db = review.db_open()
        self.addCleanup(db.close)
        db.execute("UPDATE reviews SET created='2000-01-01'")
        for status in ("needs_reconciliation","in_flight","incomplete"):
            db.execute("""INSERT INTO reviews SELECT ?,project,json_set(body,'$.rounds[0].status',?),created
                          FROM reviews WHERE id=?""", (status,status,key))
        self.assertEqual(len(self.command("history")), 4)
        db.execute("UPDATE retention SET last_run='2000-01-01'")
        review.db_open(maintain=False).close()
        self.assertEqual(db.execute("SELECT count(*) FROM reviews").fetchone(), (4,))
        self.assertEqual(len(self.command("history")), 3)
        self.assertEqual({x[0] for x in db.execute("SELECT id FROM reviews")},
                         {"needs_reconciliation","in_flight","incomplete"})
        self.assertEqual(db.execute("SELECT last_run=date('now') FROM retention").fetchone(), (1,))
        self.command("cleanup","--automatic","off")
        key = self.preview()["id"]
        db.execute("UPDATE reviews SET created='2000-01-01'")
        self.assertEqual(self.command("show", key)["id"], key)
        self.command("cleanup","--automatic","on","--days","30")
        self.assertEqual(len(self.command("history")), 3)
        self.assertEqual(db.execute("SELECT days FROM retention").fetchone(), (30,))

    def test_development_proposals(self):
        args = ["develop", "example.py", "--task", "Correct the sum", "--action"]
        prefixes = []
        for action in ("investigate", "design", "implement"):
            p = self.command(*args, action)
            payload = self.command("payload", p["id"])
            prefixes.append(payload["input"][:-1])
            self.assertEqual(json.loads(payload["input"][-1]["content"])["action"], action)
            edit = dict(source="example.py", before="total = 5", after="total = 6")
            proposal = dict(summary="Use the correct sum", assumptions=[], limitations="No execution",
                            edits=[edit] if action == "implement" else [], checks=["Expect six"])
            response = self.reply(payload)
            response["output"][0]["content"][0]["text"] = encode(proposal)
            result = self.execute(p, transport=lambda _, response=response: response)
            self.assertEqual(result["result"], proposal)
            self.assertEqual(self.file.read_text(), "total = 5")
            self.assertTrue(self.command(*args, action)["reused"])
            for command in ("verify", "outcomes"):
                with self.assertRaisesRegex(ValueError, "development"):
                    self.command(command, p["id"])
        self.assertEqual(prefixes[0], prefixes[1])
        self.assertEqual(prefixes[1], prefixes[2])
        self.assertNotIn("reused", self.command("code", "example.py", "--task", "Correct the sum"))
        for edits in ([dict(edit, source="../other.py")], [dict(edit, before="missing")],
                      [edit, edit], [dict(edit, after=edit["before"])]):
            response["output"][0]["content"][0]["text"] = encode(dict(proposal, edits=edits))
            with self.assertRaises(ValueError):
                review.e.parse(response, {"example.py":"total = 5"}, set(), "implement")

    def test_prefix_accounting(self):
        def send(payload):
            response = self.reply(payload)
            response["usage"].update(input_tokens=3000, input_tokens_details=details)
            return response

        self.file.write_text("total = 5\n" * 600)
        cold = self.preview()
        self.assertFalse(cold["cache"])
        self.assertFalse(self.preview()["cache"])
        self.execute(cold)
        self.assertTrue(self.preview()["reused"])
        prefixes = []
        for task, reads, writes, cost, difference in [
                ("First", 0, 2000, .008, -.001), ("Other", 2000, 0, .0032, .0038)]:
            details = dict(cached_tokens=reads, cache_write_tokens=writes)
            preview = self.command("code", "example.py", "--task", task)
            data = self.command("payload", preview["id"])
            prefixes.append(data["input"][:-1])
            self.assertEqual(prefixes[-1][1]["content"][0]["prompt_cache_breakpoint"], {"mode":"explicit"})
            result = self.execute(preview, transport=send)
            self.assertEqual(result["spent_usd"], cost)
            self.assertEqual(result["usage"]["cache_savings_usd"], difference)
            self.assertEqual(result["usage"]["cached_tokens"], reads)
        self.assertEqual(prefixes[0], prefixes[1])
        args = ("code", "example.py", "--task", "Another")
        self.assertFalse(self.command(*args, "--blind")["cache"])
        self.assertFalse(self.command(*args, "--model", "astra")["cache"])
        self.file.write_text("total = 5\n" * 601)
        self.assertFalse(self.command(*args)["cache"])

    def test_cache_loss_pauses_new_writes(self):
        self.file.write_text("total = 5\n" * 600)
        self.execute(self.preview())
        args = ("code", "example.py", "--task")
        write = self.command(*args, "Trace")
        def miss(payload):
            response = self.reply(payload)
            response["usage"].update(input_tokens=3000, input_tokens_details=dict(cache_write_tokens=2000))
            return response
        self.execute(write, transport=miss)
        self.assertTrue(self.command(*args, "Same sources")["cache"])
        self.file.write_text("total = 5\n" * 601)
        self.execute(self.preview())
        self.assertFalse(self.command(*args, "New sources")["cache"])
        db = review.db_open()
        try:
            db.execute("""UPDATE reviews SET body=json_set(body,'$.rounds[0].started',datetime('now','-2 days'))
                          WHERE id=?""", (write["id"],))
            db.commit()
        finally:
            db.close()
        self.assertTrue(self.command(*args, "New sources")["cache"])

    def test_cache_metadata(self):
        details = dict(cached_tokens=1000, cache_write_tokens=1000)
        response = dict(usage=dict(input_tokens=3000, input_tokens_details=details, output_tokens=0))
        for alias, charge in [("luna",23500), ("terra",230000), ("sol",460000), ("astra",1840000)]:
            response["model"] = review.router.MODELS[alias].name
            self.assertEqual(review.e.charge(alias, response, cache=True), charge)
        with self.assertRaises(ValueError):
            review.e.charge("astra", response)
        for invalid in (dict(cached_tokens=2001), dict(cache_write_tokens=-1), dict(cached_tokens=True),
                        dict(cache_write_tokens_details={"ttl_12h_tokens":1000,"ttl_30m_tokens":0})):
            response["usage"]["input_tokens_details"] = dict(details, **invalid)
            with self.assertRaises(ValueError):
                review.e.charge("astra", response, cache=True)

    def test_private_paths(self):
        nested = self.root / "nested"
        nested.mkdir()
        (nested / "file.py").write_text("value = 1")
        self.command("code", "nested/file.py", "--task", "example")
        (nested / ".git").mkdir()
        with self.assertRaises(ValueError):
            self.command("code", "nested/file.py", "--task", "example")
        (self.root / ".env").write_text("test")
        with self.assertRaises(ValueError):
            self.command("code", ".env", "--task","example")


if __name__ == "__main__":
    unittest.main()
