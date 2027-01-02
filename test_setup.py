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
            setup_codex.connect(False)
        transport = self.servers["infertrim"]["transport"]
        self.assertEqual(transport["command"], sys.executable)
        self.assertEqual(transport["args"], [
            "-B", str(Path(__file__).resolve().with_name("review_mcp.py")),
            "--trusted",
        ])

    def test_update_existing_setup(self):
        setup_codex.connect(False)
        setup_codex.connect(True, update=True, local=True, allow_jev=True)
        args = self.servers["infertrim"]["transport"]["args"]
        self.assertTrue({"--memory", "--local", "--allow-jev"}.issubset(args))
        with self.assertRaises(ValueError):
            setup_codex.connect(False, local=True, cloud=True)

    def test_cloud_memory_sync_requires_both_options(self):
        for memory, cloud in ((True, False), (False, True), (True, True)):
            setup_codex.connect(memory, cloud=cloud, update=bool(self.servers))
            args = self.servers["infertrim"]["transport"]["args"]
            self.assertEqual("--sync-lessons" in args, memory and cloud)

    def test_update_preserves_custom_registration(self):
        setup_codex.connect(False)
        server = self.servers["infertrim"]
        server["transport"]["env"] = {"INFERTRIM_HOME": "other"}
        with self.assertRaisesRegex(ValueError, "Preserving custom"):
            setup_codex.connect(True, update=True)
        self.assertEqual(self.servers["infertrim"], server)

    def test_default_name_cannot_replace_an_unrelated_server(self):
        self.servers["infertrim"] = dict(name="infertrim", transport=dict(command="other"))
        with self.assertRaisesRegex(ValueError, "another registration"):
            setup_codex.connect(False, update=True)
        self.assertEqual(self.servers["infertrim"]["transport"]["command"], "other")

    def test_workspace_is_automatic_and_bounded(self):
        other = self.root.parent / "other"
        other.mkdir()
        for root in (self.root, other):
            (root / ".git").mkdir()
        settings = self.root.parent / "config.toml"
        settings.write_text(f"[projects.'{self.root}']\ntrust_level='trusted'\n")
        with self.assertRaises(ValueError):
            setup_codex.workspace(other, settings.parent)
        settings.write_text(settings.read_text() + f"[projects.'{other}']\ntrust_level='trusted'\n")
        self.assertNotEqual(setup_codex.workspace(other, settings.parent)[1],
                            setup_codex.workspace(self.root, settings.parent)[1])
