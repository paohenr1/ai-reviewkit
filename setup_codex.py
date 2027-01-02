"""Register or explicitly update one InferTrim connection in Codex."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys


def connect(root, project, memory, *, local=False, cloud=False, allow_jev=False, jev_lessons=False, update=False):
    if local and cloud:
        raise ValueError("Choose either local or Cloudflare spending")
    if not root.is_dir() or root in (root.parent, Path.home().resolve()):
        raise ValueError("Run setup inside a trusted project folder.")
    if project is None:
        project = re.sub("[^a-z0-9]+", "-", root.name.lower()).strip("-")
    if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,47}", project):
        raise ValueError("Choose --project-id with 1 to 48 lowercase letters, digits, underscores or hyphens. Start with a letter or digit.")
    memory = memory or jev_lessons
    codex = shutil.which("codex")
    if not codex:
        raise ValueError("Install the Codex CLI first.")
    script = Path(__file__).resolve().with_name("review_mcp.py")
    identity = ["-B", str(script), "--root", str(root), "--project-id", project]
    flags = {"--memory": memory, "--local": local, "--cloud": cloud, "--sync-lessons": cloud and memory,
             "--allow-jev": allow_jev or jev_lessons, "--jev-lessons": jev_lessons}
    options = {flag for flag, enabled in flags.items() if enabled}
    args = identity + sorted(options)
    if Path(codex).suffix.lower() in (".cmd", ".bat") and re.search(r'[&|<>^%!\r\n]', codex + sys.executable + "".join(args)):
        raise ValueError("Use a native Codex executable or paths without shell metacharacters.")
    result = subprocess.run([codex, "mcp", "list", "--json"], capture_output=True)
    if result.returncode:
        raise ValueError("Could not read Codex settings. Check codex mcp list.")
    servers = json.loads(result.stdout)
    name, current = find_registration(servers, project, identity)
    if not needs_registration(current, name, identity, flags, options, update):
        print(f"{name} is already registered.")
        return
    if subprocess.run([codex, "mcp", "add", name, "--", sys.executable, *args]).returncode:
        raise ValueError("Codex registration failed. Check codex mcp list.")
    print(f"Registered {name} for {root}. Start a new Codex session to use it.")
    print("OpenAI delegation:", "D1 budget" if cloud else "local MCP budget (check infertrim budget)" if local else "off")
    print("Routing:", "paid Jev when no model is specified" if "--allow-jev" in options else "Sol by default or manual")
    print("Memory:", "D1 shared lessons" if cloud and memory else "local" if memory else "off")


def find_registration(servers, project, identity):
    name = project if project == "infertrim" else f"infertrim-{project}"
    script = Path(identity[1]).name
    root = Path(identity[3])
    current = None
    for server in servers:
        args = server["transport"].get("args") or []
        if server["name"] == name or (server["name"] == project and args[:len(identity)] == identity):
            if current:
                raise ValueError("Multiple registrations for this project. Inspect codex mcp list.")
            current = server
        elif "--root" in args and any(Path(arg).name == script for arg in args):
            index = args.index("--root") + 1
            if index < len(args) and Path(args[index]) == root:
                raise ValueError(f"InferTrim already serves this folder as {server['name']}. Check codex mcp list.")
    return (current["name"] if current else name), current


def needs_registration(current, name, identity, flags, options, update):
    if current is None:
        if update:
            raise ValueError(f"No existing {name}. Omit --update for a new registration.")
        return True

    transport = current["transport"]
    args = transport.get("args") or []
    if transport.get("command") != sys.executable or args[:len(identity)] != identity:
        raise ValueError(f"{name} belongs to another registration. Inspect codex mcp get {name}.")
    previous = set(args[len(identity):])
    if current["enabled"] and previous == options:
        return False
    if not update:
        raise ValueError(f"{name} exists. Use infertrim setup --update with all desired flags.")
    custom = any(transport.get(k) for k in ("env", "env_vars", "cwd"))
    timeouts = any(current.get(k) for k in ("startup_timeout_sec", "tool_timeout_sec"))
    if any((not current["enabled"], previous - flags.keys(), custom, timeouts)):
        raise ValueError(f"Preserving custom settings. Inspect codex mcp get {name}.")
    return True
