"""One Codex connection for trusted workspaces."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


def read_config(home):
    if sys.version_info >= (3, 11):
        import tomllib
    else:
        import tomli as tomllib
    return tomllib.loads((home / "config.toml").read_text(encoding="utf-8-sig"))


def workspace(path, home=None, config=None):
    """Bind to a trusted directory without accepting another root from tool arguments."""
    home = home or Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    if config is None:
        config = read_config(home)
    trust = {Path(p): info.get("trust_level") for p, info in config.get("projects", {}).items()}
    path = path.resolve(strict=True)
    if not path.is_dir() or path in (path.parent, Path.home().resolve()):
        raise ValueError("Choose a trusted workspace.")
    repo = next((p for p in (path, *path.parents) if (p / ".git").exists()), None)
    main = repo
    if repo and (repo / ".git").is_file():
        listing = subprocess.check_output(["git", "worktree", "list", "--porcelain", "-z"],
                                          cwd=repo, stdin=subprocess.DEVNULL, timeout=2)
        trees = [Path(os.fsdecode(line[9:])).resolve() for line in listing.split(b"\0")
                 if line.startswith(b"worktree ")]
        if repo not in trees:
            raise ValueError("Unrecognized worktree.")
        main = trees[0]
    aliases = home / "infertrim-history.json"
    previous = {Path(k): v for k, v in json.loads(aliases.read_text(encoding="utf8")).items()} if aliases.exists() else {}
    for folder in (path, *path.parents):
        original = main / folder.relative_to(repo) if repo else folder
        level = trust.get(folder, trust.get(original))
        if level is not None or folder == repo:
            if level != "trusted" or folder in (folder.parent, Path.home().resolve()):
                break
            key = os.path.normcase(str(original))
            project = previous.get(original) or "ws-" + hashlib.sha256(key.encode()).hexdigest()[:24]
            return folder, project
    raise ValueError("Open this folder as a trusted Codex project first.")


def connect(memory, *, local=False, cloud=False, allow_jev=False, jev_lessons=False, update=False):
    if local and cloud:
        raise ValueError("Choose either local or Cloudflare spending")
    memory = memory or jev_lessons
    codex = shutil.which("codex")
    if not codex:
        raise ValueError("Install the Codex CLI first.")
    script = Path(__file__).resolve().with_name("review_mcp.py")
    identity = ["-B", str(script), "--trusted"]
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
    name = "infertrim"
    current = next((s for s in servers if s["name"] == name), None)
    if not needs_registration(current, name, identity, flags, options, update):
        print(f"{name} is already registered.")
        return
    if subprocess.run([codex, "mcp", "add", name, "--", sys.executable, *args]).returncode:
        raise ValueError("Codex registration failed. Check codex mcp list.")
    print(f"Registered {name} for trusted Codex workspaces. Start a new Codex session to use it.")
    print("OpenAI delegation:", "D1 budget" if cloud else "local MCP budget (check infertrim budget)" if local else "off")
    print("Routing:", "paid Jev when no model is specified" if "--allow-jev" in options else "Sol by default or manual")
    print("Memory:", "D1 shared lessons" if cloud and memory else "local" if memory else "off")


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
