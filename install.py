# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Install InferTrim as a persistent uv tool and connect trusted Codex workspaces."""
from pathlib import Path
import shutil
import subprocess
import sys


def install(source, args):
    if not shutil.which("codex"):
        sys.exit("Install the Codex CLI first, or use uv tool install for CLI-only use.")
    subprocess.run(["uv", "tool", "install", source], check=True)
    folder = subprocess.check_output(["uv", "tool", "dir", "--bin"], text=True).strip()
    cli = Path(folder) / ("infertrim.exe" if sys.platform == "win32" else "infertrim")
    subprocess.run([str(cli), "setup", *args], check=True)


if __name__ == "__main__":
    try:
        install("infertrim", sys.argv[1:])
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
