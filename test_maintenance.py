"""Repository checks run by unittest discovery locally and in CI."""
import ast
from pathlib import Path
import re
import subprocess
import unittest


ROOT = Path(__file__).resolve().parent


def pilot_imports(source):
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module] if node.module else [alias.name for alias in node.names]
        else:
            continue
        for name in names:
            if any(part.endswith("_pilot") for part in name.split(".")):
                yield node.lineno, name


def violations(files):
    active = set(re.findall(r"^- `(\w+_pilot\.py)` — retire when \S.*$",
                            files["PROJECT_PLAN.md"], re.MULTILINE))
    replays = set()
    for name, source in files.items():
        if name.endswith("_pilot.py"):
            pilot = name.removeprefix("test_")
            if pilot not in active or pilot not in files:
                yield f"{name}: remove obsolete pilot files or register the runner and retirement condition in PROJECT_PLAN.md"
        if name.endswith(".py"):
            for line, module in pilot_imports(source):
                if not name.endswith("_pilot.py"):
                    yield f"{name}:{line}: move {module} use into a pilot or its own tests"
                elif module.split(".")[0] + ".py" not in active:
                    yield f"{name}:{line}: remove the stale import of {module}"
        if name.endswith(".md"):
            replays.update(re.findall(r"\bexamples/[\w-]+\.jsonl\b", source))
            for runner in re.findall(r"\b\w+_pilot\.py\b", source):
                if runner not in files:
                    yield f"{name}: remove the stale reference to {runner}"
    saved = {name for name in files if name.startswith("examples/") and name.endswith(".jsonl")}
    for path in sorted(saved - replays):
        yield f"{path}: document the replay or remove the unused output"
    for path in sorted(replays - saved):
        yield f"{path}: fix the missing replay file or remove its reference"


class Maintenance(unittest.TestCase):
    def test_repository(self):
        paths = subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
             "*.py", "*.md", "examples/*.jsonl"],
            cwd=ROOT).decode().split("\0")
        files = {p: "" if p.endswith(".jsonl") else (ROOT / p).read_text(encoding="utf-8-sig")
                 for p in paths if p and (ROOT / p).is_file()}
        failures = list(violations(files))
        if failures:
            self.fail("\n".join(failures))

    def test_retirement_and_import_boundaries(self):
        files = {"PROJECT_PLAN.md": "- `demo_pilot.py` — retire when scoring is calibrated.",
                 "demo_pilot.py": "import engine", "test_demo_pilot.py": "import demo_pilot"}
        self.assertEqual(list(violations(files)), [])
        for name, source in [("engine.py", "import demo_pilot as p"),
                             ("test_learning.py", "from demo_pilot import OLD"),
                             ("new_pilot.py", ""), ("README.md", "Run gone_pilot.py")]:
            with self.subTest(name=name):
                self.assertIn(name, next(violations({**files, name: source})))
        del files["demo_pilot.py"]
        failures = list(violations(files))
        self.assertTrue(any(msg.startswith("PROJECT_PLAN.md:") for msg in failures))
        self.assertTrue(any(msg.startswith("test_demo_pilot.py:") for msg in failures))

    def test_replay_requires_both_file_and_reference(self):
        files = {"PROJECT_PLAN.md": "", "examples/demo.jsonl": ""}
        self.assertIn("unused output", next(violations(files)))
        files["README.md"] = "Replay examples/demo.jsonl"
        self.assertEqual(list(violations(files)), [])
        del files["examples/demo.jsonl"]
        self.assertIn("missing replay", next(violations(files)))
