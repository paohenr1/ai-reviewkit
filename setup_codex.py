"""Register an offline server without replacing existing Codex settings."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys


def connect(root, project, memory):
    if not root.is_dir() or root in (root.parent, Path.home().resolve()):
        raise ValueError("Run setup inside a trusted project folder.")
    if project is None:
        project = re.sub("[^a-z0-9]+", "-", root.name.lower()).strip("-")
    if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,47}", project):
        raise ValueError("Choose --project-id with 1–48 lowercase letters, digits, underscores or hyphens. Start with a letter or digit.")
    name = f"ai-reviewkit-{project}"
    codex = shutil.which("codex")
    if not codex:
        raise ValueError("Install the Codex CLI first.")
    script = Path(__file__).resolve().with_name("review_mcp.py")
    args = ["-B", str(script), "--root", str(root), "--project-id", project]
    if memory:
        args.append("--memory")
    if Path(codex).suffix.lower() in (".cmd", ".bat") and re.search(r'[&|<>^%!\r\n]', codex + sys.executable + "".join(args)):
        raise ValueError("Use a native Codex executable or paths without shell metacharacters.")
    result = subprocess.run([codex, "mcp", "list", "--json"], capture_output=True)
    if result.returncode:
        raise ValueError("Could not read Codex settings. Check codex mcp list.")
    for server in json.loads(result.stdout):
        transport = server["transport"]
        existing = transport.get("args") or []
        if server["name"] == name:
            if server["enabled"] and transport.get("command") == sys.executable and existing == args:
                print(f"{name} is already registered.")
                return
            raise ValueError(f"{name} already exists. Inspect it with codex mcp get {name} or choose another --project-id.")
        if "--root" in existing and any(Path(arg).name == script.name for arg in existing):
            index = existing.index("--root") + 1
            if index < len(existing) and Path(existing[index]) == root:
                raise ValueError(f"ReviewKit already serves this folder as {server['name']}. Check codex mcp list.")
    if subprocess.run([codex, "mcp", "add", name, "--", sys.executable, *args]).returncode:
        raise ValueError("Codex registration failed. Check codex mcp list.")
    print(f"Registered {name} for {root}. Start a new Codex session to use it.")
