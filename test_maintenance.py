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
            if name.split(".")[0] == "benchmark" or any(part.endswith("_pilot") for part in name.split(".")):
                yield node.lineno, name


def violations(files):
    for name, source in files.items():
        if name.endswith("_pilot.py") or name in {"benchmark.py", "test_benchmark.py"}:
            yield f"{name}: keep one-off comparisons outside the checkout"
        elif name.startswith("examples/") and name.endswith(".jsonl"):
            yield f"{name}: remove saved comparison output"
        elif name.endswith(".py"):
            for line, module in pilot_imports(source):
                yield f"{name}:{line}: remove the stale import of {module}"
        elif name.endswith(".md"):
            for ref in re.findall(r"\b(?:\w+_pilot\.py|benchmark\.py|examples/[\w-]+\.jsonl)\b", source):
                yield f"{name}: remove the stale reference to {ref}"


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

    def test_retired_experiments(self):
        self.assertEqual(list(violations({"test_router.py": "import engine"})), [])
        for name, source in [("demo_pilot.py", ""), ("test_demo_pilot.py", ""),
                             ("test_benchmark.py", ""), ("examples/demo.jsonl", ""),
                             ("engine.py", "import demo_pilot as p"),
                             ("test_learning.py", "from demo_pilot import OLD"),
                             ("README.md", "Run gone_pilot.py")]:
            with self.subTest(name=name):
                self.assertIn(name, next(violations({name: source})))
