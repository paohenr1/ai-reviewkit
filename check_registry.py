"""Launch the installed package using the arguments advertised in server.json."""
import asyncio
from importlib.metadata import version
import json
from pathlib import Path
import shutil
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check(root):
    listing = json.loads(Path(__file__).with_name("server.json").read_text(encoding="utf8"))
    package, = listing["packages"]
    name = package["identifier"]
    assert version(name) == package["version"] == listing["version"]
    project = root / "Sample Project"
    project.mkdir()
    values = {"--root": str(project), "--project-id": "sample"}
    args = []
    for arg in package["packageArguments"]:
        if arg["type"] == "positional":
            args.append(arg["value"])
        else:
            args.extend([arg["name"], values[arg["name"]]])
    params = StdioServerParameters(command=shutil.which(name), args=args, cwd=root,
                                   env={"INFERTRIM_HOME": str(root / "state")})
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        result = await client.call_tool("route", {"task": "Estimate a refactor",
                                                "input_tokens": 1000, "output_tokens": 100})
        assert result.structuredContent["estimated_usd"] == 0.003
        assert result.structuredContent["selection"] == "default"
        (project / "sample.py").write_text("total = 5")
        estimate = await client.call_tool("route", {"task": "Check totals", "files": ["sample.py"]})
        assert estimate.structuredContent["spent_usd"] == 0
        assert estimate.structuredContent["models"]["sol"] < estimate.structuredContent["models"]["astra"]
        assert not (root / "state" / "history.sqlite3").exists()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(check(Path(folder)))
