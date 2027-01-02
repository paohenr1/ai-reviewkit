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
        self.servers[name] = dict(name=name, enabled=True, transport=dict(command=python, args=args))
        return subprocess.CompletedProcess(command, 0)

    def test_offline_setup_is_repeatable(self):
        for _ in range(2):
            setup_codex.connect(self.root, None, False)
        transport = self.servers["infertrim-sample-app"]["transport"]
        self.assertEqual(transport["command"], sys.executable)
        self.assertEqual(transport["args"], [
            "-B", str(Path(__file__).resolve().with_name("review_mcp.py")),
            "--root", str(self.root), "--project-id", "sample-app",
        ])

    def test_preserve_existing_options_and_prevent_duplicate_roots(self):
        setup_codex.connect(self.root, "demo", True)
        original = json.dumps(self.servers)
        self.assertIn("--memory", self.servers["infertrim-demo"]["transport"]["args"])
        for project in ("demo", "other"):
            with self.assertRaises(ValueError):
                setup_codex.connect(self.root, project, False)
        self.assertEqual(json.dumps(self.servers), original)

    def test_update_existing_setup(self):
        setup_codex.connect(self.root, None, False)
        setup_codex.connect(self.root, None, True, update=True, local=True, allow_jev=True)
        args = self.servers["infertrim-sample-app"]["transport"]["args"]
        self.assertTrue({"--memory", "--local", "--allow-jev"}.issubset(args))
        with self.assertRaises(ValueError):
            setup_codex.connect(self.root, None, False, local=True, cloud=True)

    def test_cloud_memory_sync_requires_both_options(self):
        for memory, cloud in ((True, False), (False, True), (True, True)):
            setup_codex.connect(self.root, "infertrim", memory, cloud=cloud, update=bool(self.servers))
            args = self.servers["infertrim"]["transport"]["args"]
            self.assertEqual("--sync-lessons" in args, memory and cloud)

    def test_windows_registration_keeps_name_and_requires_explicit_sync_update(self):
        setup_codex.connect(self.root, "demo", True, cloud=True)
        server = self.servers.pop("infertrim-demo")
        server["name"] = "demo"
        self.servers["demo"] = server
        server["transport"]["args"].remove("--sync-lessons")
        with self.assertRaisesRegex(ValueError, "--update"):
            setup_codex.connect(self.root, "demo", True, cloud=True)
        setup_codex.connect(self.root, "demo", False, cloud=True, jev_lessons=True, update=True)
        self.assertEqual(list(self.servers), ["demo"])
        args = self.servers["demo"]["transport"]["args"]
        self.assertTrue({"--memory", "--sync-lessons", "--allow-jev", "--jev-lessons"} <= set(args))

    def test_update_preserves_custom_registration(self):
        setup_codex.connect(self.root, None, False)
        server = self.servers["infertrim-sample-app"]
        server["transport"]["env"] = {"INFERTRIM_HOME": "other"}
        with self.assertRaisesRegex(ValueError, "Preserving custom"):
            setup_codex.connect(self.root, None, True, update=True)
        self.assertEqual(self.servers["infertrim-sample-app"], server)

    def test_default_name_cannot_replace_an_unrelated_server(self):
        self.servers["infertrim"] = dict(name="infertrim", transport=dict(command="other"))
        with self.assertRaisesRegex(ValueError, "another registration"):
            setup_codex.connect(self.root, "infertrim", False, update=True)
        self.assertEqual(self.servers["infertrim"]["transport"]["command"], "other")

    def test_reject_unsafe_project(self):
        for root, project in ((Path.home(), "demo"), (self.root, "../other")):
            with self.assertRaises(ValueError):
                setup_codex.connect(root, project, False)
        self.assertFalse(self.servers)
