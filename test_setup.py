"""Exercise registration against a temporary Codex configuration."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import setup_codex


class SetupTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "Sample App"
        self.root.mkdir()
        self.servers = {}
        self.enter_patch(patch("setup_codex.shutil.which", return_value="codex"))
        self.enter_patch(patch("setup_codex.subprocess.run", self.codex))

    def enter_patch(self, mock):
        mock.start()
        self.addCleanup(mock.stop)

    def codex(self, command, **kwargs):
        if command[2] == "list":
            return subprocess.CompletedProcess(command, 0, json.dumps(list(self.servers.values())))
        _, _, action, name, separator, python, *args = command
        self.assertEqual((action, separator), ("add", "--"))
        self.assertNotIn(name, self.servers)
        self.servers[name] = dict(name=name, enabled=True, transport=dict(command=python, args=args))
        return subprocess.CompletedProcess(command, 0)

    def test_offline_setup_is_repeatable(self):
        for _ in range(2):
            setup_codex.connect(self.root, None, False)
        transport = self.servers["ai-reviewkit-sample-app"]["transport"]
        self.assertEqual(transport["command"], sys.executable)
        self.assertEqual(transport["args"], [
            "-B", str(Path(__file__).resolve().with_name("review_mcp.py")),
            "--root", str(self.root), "--project-id", "sample-app",
        ])

    def test_preserve_existing_options_and_prevent_duplicate_roots(self):
        setup_codex.connect(self.root, "demo", True)
        original = json.dumps(self.servers)
        self.assertIn("--memory", self.servers["ai-reviewkit-demo"]["transport"]["args"])
        for project in ("demo", "other"):
            with self.assertRaises(ValueError):
                setup_codex.connect(self.root, project, False)
        self.assertEqual(json.dumps(self.servers), original)

    def test_reject_unsafe_project(self):
        for root, project in ((Path.home(), "demo"), (self.root, "../other")):
            with self.assertRaises(ValueError):
                setup_codex.connect(root, project, False)
        self.assertFalse(self.servers)
