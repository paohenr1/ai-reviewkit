"""Build a private Codex marketplace. Reuse the global InferTrim connection."""
import argparse
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")


def build(output):
    plugin = output / "infertrim"
    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose a new or empty marketplace folder")
    source = ROOT / "plugin/infertrim"
    overlay = json.loads((source / "plugin.json").read_bytes())
    overlay["interface"] = overlay.pop("extensions")["com.openai"]["interface"]
    overlay["skills"] = "./skills/"
    del overlay["$schema"]
    for skill in ("get-started", "infertrim-delegate"):
        target = plugin / "skills" / skill
        target.mkdir(parents=True)
        folder = ROOT / "examples/delegate" if skill == "infertrim-delegate" else source / "skills" / skill
        shutil.copyfile(folder / "SKILL.md", target / "SKILL.md")
    # shortcut: Codex 0.162 ignores dual manifests, drop the overlay when native plugin discovery passes.
    write(plugin / ".codex-plugin/plugin.json", overlay)
    write(output / ".agents/plugins/marketplace.json", dict(name="infertrim-local", plugins=[
        dict(name="infertrim", source=dict(source="local", path="./infertrim"),
             policy=dict(installation="AVAILABLE", authentication="ON_INSTALL"), category="Productivity")]))
    return plugin


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(build(args.output.resolve()))
