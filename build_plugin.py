"""Build a private Codex marketplace. Project bindings stay on this computer."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys

import review_hooks

ROOT = Path(__file__).resolve().parent


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")


def build(output, projects):
    servers = {}
    roots = {}
    for name, folder in projects:
        root = Path(folder).resolve(strict=True)
        if not root.is_dir() or not re.fullmatch("[a-z][a-z0-9-]{0,63}", name):
            raise ValueError("Use a lowercase project name and an existing folder")
        if name in servers or name == review_hooks.SERVER or root in roots:
            raise ValueError("Use distinct project names and folders")
        roots[root] = name
        servers[name] = dict(type="stdio", command=sys.executable, args=[
            "-B", str(ROOT / "review_mcp.py"), "--root", str(root), "--project-id", name, "--memory"])
    if servers:
        import mcp  # Fail before writing if this interpreter lacks the server dependencies.
        home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
        if (home / "config.toml").exists():
            registered = review_hooks.read_config(home).get("mcp_servers", {})
            if (set(servers) | {review_hooks.SERVER}) & registered.keys():
                raise ValueError("Existing server or listener. Omit --project to reuse your registrations.")
    plugin = output / "infertrim"
    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose a new or empty marketplace folder")
    source = ROOT / "plugin/infertrim"
    manifest = json.loads((source / "plugin.json").read_bytes())
    interface = manifest["extensions"]["com.openai"]["interface"]
    overlay = dict(manifest, interface=interface, skills="./skills/")
    del overlay["extensions"], overlay["$schema"]
    for skill in ("get-started", "infertrim-delegate"):
        target = plugin / "skills" / skill
        target.mkdir(parents=True)
        folder = ROOT / "examples/delegate" if skill == "infertrim-delegate" else source / "skills" / skill
        shutil.copyfile(folder / "SKILL.md", target / "SKILL.md")
    if servers:
        args = ["-I", "-B", str(ROOT / "review_hooks.py"), "--serve"]
        for root, name in roots.items():
            args.extend(["--project", name, str(root)])
        servers[review_hooks.SERVER] = dict(type="stdio", command=sys.executable, args=args)
        # Codex filters inherited variables when starting plugin servers.
        if os.environ.get("INFERTRIM_HOME"):
            for server in servers.values():
                server["env"] = {"INFERTRIM_HOME": str(Path(os.environ["INFERTRIM_HOME"]).resolve())}
        write(plugin / "mcp.json", {"$schema":"https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
                                     "mcpServers": servers})
        write(plugin / "hooks/hooks.json", {"hooks": {k:[v] for k,v in review_hooks.hooks().items()}})
        overlay["mcpServers"] = "./mcp.json"
        overlay["hooks"] = "./hooks/hooks.json"
    # Codex 0.162 ignores the MCP and hook overlay when both manifests ship.
    write(plugin / ".codex-plugin/plugin.json", overlay)
    write(output / ".agents/plugins/marketplace.json", dict(name="infertrim-local", plugins=[
        dict(name="infertrim", source=dict(source="local", path="./infertrim"),
             policy=dict(installation="AVAILABLE", authentication="ON_INSTALL"), category="Productivity")]))
    return plugin


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--project", nargs=2, action="append", default=[], metavar=("ID", "FOLDER"),
                        help="Bundle local servers for new projects. Omit to reuse existing registrations.")
    args = parser.parse_args()
    print(build(args.output.resolve(), args.project))
