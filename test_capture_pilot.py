from contextlib import redirect_stdout
from importlib.util import find_spec
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import capture_pilot as pilot
import engine


class PromptContract(unittest.TestCase):
    def test_pre_upgrade_and_review_payloads_keep_original_instruction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "source.md").write_text("Example", encoding="utf8")
            spec = dict(role="develop", action="investigate", model="sol", task="Assess the change",
                        files=["source.md"], learning=True)
            def prompt(**overrides):
                payload, _, _ = engine.prepare(root, dict(spec, **overrides), [])
                return payload["input"][0]["content"]

            self.assertIn(pilot.OLD, prompt())
            self.assertIn(pilot.OLD, prompt(role="code"))
            self.assertNotIn("Prior lessons alone", prompt())
            self.assertNotIn("Prior lessons alone", prompt(role="code"))
            self.assertIn("Prior lessons alone", prompt(lesson_prompt="constraint-v1"))
            self.assertIn(pilot.CONCRETE, prompt(lesson_prompt="constraint-v1"))
            self.assertNotIn(pilot.CONCRETE, prompt(lesson_prompt="constraint-v1", learning=False))


@unittest.skipUnless(find_spec("mcp"), "requires the optional MCP package")
class CapturePilot(unittest.TestCase):
    def test_paired_requests_and_masked_report(self):
        payloads = []

        def answer(payload, key, request_id):
            payloads.append(payload)
            lesson = "Use branch and book ID." if len(payloads) == 2 else None
            proposal = dict(summary="Check the key.", assumptions=[], edits=[], limitations="",
                            checks=["Compare records from two branches."], lesson=lesson)
            return dict(status="completed", model=payload["model"], id="resp_test",
                        usage=dict(input_tokens=500, output_tokens=100),
                        output=[dict(type="message", content=[dict(type="output_text", text=json.dumps(proposal))])])

        before = os.environ.get("REVIEW_HOME")
        case = dict(library=pilot.FRESH["library"])
        with (tempfile.TemporaryDirectory() as temp, patch.object(pilot, "FRESH", case),
              patch.object(engine, "reviewer_key", return_value="fake"), patch.object(engine, "send", answer)):
            folder = Path(temp).resolve() / "trial"
            with redirect_stdout(StringIO()):
                pilot.collect(folder, pilot.CONCRETE)
            self.assertEqual(os.environ.get("REVIEW_HOME"), before)
            old, new = payloads
            self.assertEqual(old["input"][1:], new["input"][1:])
            self.assertIn(pilot.OLD, old["input"][0]["content"])
            self.assertIn(pilot.CONCRETE, new["input"][0]["content"])
            with redirect_stdout(StringIO()) as masked:
                pilot.report(folder, False)
            self.assertIn("Use branch and book ID.", masked.getvalue())
            self.assertNotIn("new", masked.getvalue())
            with redirect_stdout(StringIO()) as revealed:
                pilot.report(folder, True)
            self.assertIn("'new': '0.002'", revealed.getvalue())
            with self.assertRaises(FileExistsError):
                pilot.collect(folder, pilot.CONCRETE)
