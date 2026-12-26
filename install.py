# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Install ReviewKit as a persistent uv tool and connect this folder to Codex."""
from pathlib import Path
import shutil
import subprocess
import sys


def install(source, args):
    if not shutil.which("codex"):
        sys.exit("Install the Codex CLI first, or use uv tool install for CLI-only use.")
    subprocess.run(["uv", "tool", "install", source], check=True)
    folder = subprocess.check_output(["uv", "tool", "dir", "--bin"], text=True).strip()
    cli = Path(folder) / ("ai-reviewkit.exe" if sys.platform == "win32" else "ai-reviewkit")
    subprocess.run([str(cli), "setup", *args], check=True)


if __name__ == "__main__":
    try:
        install("git+https://github.com/paohenr1/ai-reviewkit.git", sys.argv[1:])
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
