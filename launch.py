"""Run the same scripts in a private package directory or a source checkout."""
from pathlib import Path
import runpy
import sys


def _run(script):
    folder = Path(__file__).resolve().parent
    sys.path.insert(0, str(folder))
    runpy.run_path(str(folder / script), run_name="__main__")


def cli():
    if sys.argv[1:2] == ["mcp"]:
        del sys.argv[1]
        return mcp()
    return _run("review.py")


def mcp():
    _run("review_mcp.py")
