"""Exercise two checkouts and an unrelated project over real MCP stdio sessions."""
import asyncio
import json
from unittest.mock import patch
from contextlib import asynccontextmanager
import os
from pathlib import Path
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@asynccontextmanager
async def connect(root, project, state, *, allow_development=False):
    params = StdioServerParameters(command=sys.executable,
        args=["-B", str(Path(__file__).with_name("review_mcp.py").resolve()),
              "--root", str(root), "--project-id", project] + (["--allow-development"] if allow_development else []),
        env={**{k: os.environ[k] for k in ("SYSTEMROOT", "PATH", "TEMP", "TMP") if k in os.environ},
             "REVIEW_HOME": str(state)})
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        yield client


async def check_route(root, state):
    import review
    import review_mcp
    with patch.dict(os.environ, REVIEW_HOME=str(state)), patch.object(
            review.e, "typesafe_key", return_value="fake"), patch.object(
            review.router, "classify", return_value={"scope":"bounded", "confidence":0.44}) as classify:
        server = review_mcp.build_server(root, "shared", shared=True)
        args = dict(role="code", files=["example.py"], task="Trace interactions", mode="intelligent",
                    approve_jev=True, review_type="financial")
        import hashlib
        source = Path(__file__).with_name("examples") / "cases.json"
        data = source.read_bytes()
        with patch.object(review.cloud, "request", return_value={"content":data.decode()}):
            with patch("sys.argv", ["review.py", "--cloud", "shared", "memory", "enable",
                                    hashlib.sha256(data).hexdigest()]):
                db = review.db_open()
                try:
                    review.operate(db, root, review.cli())
                finally:
                    db.close()
        await server.call_tool("preview", args)
        classify.assert_called_once_with("Trace interactions", api_key="fake", action=None)
        quote = (await server.call_tool("route", dict(task="Check totals", mode="intelligent",
                                                       approve_jev=True, review_type="financial")))[1]
        assert quote["alias"] == "astra" and quote["routing"]["reason"] == "low_financial_confidence"
        db = review.db_open()
        try:
            row = db.execute("SELECT id FROM reviews WHERE project='cloud:shared'").fetchone()
            with patch("sys.argv", ["review.py", "--cloud", "shared", "payload", row[0]]):
                assert review.operate(db, root, review.cli())["model"] == "gpt-6.3-astra"
        finally:
            db.close()
        classify.return_value = {"scope":"local", "confidence":0.98}
        dev = await server.call_tool("preview", dict(args, role="develop", action="implement",
                                     review_type=None, task="Add one test for trimming whitespace"))
        assert dev[1]["model"] == "terra" and dev[1]["api_requests"] == 1
        classify.assert_called_with("Add one test for trimming whitespace", api_key="fake", action="implement")
        task = dict(role="code", files=["example.py"], task="Verify closing price units")
        guided = await server.call_tool("preview", task)
        assert guided[1]["memory"]["ids"] == ["price"]
        blind = await server.call_tool("preview", dict(task, blind=True))
        assert blind[1]["memory"] is None and blind[1]["lessons"] == 0


async def check_execution(root, state):
    import review
    import review_mcp
    from mcp.server.fastmcp.exceptions import ToolError
    with patch.dict(os.environ, REVIEW_HOME=str(state)), patch.object(
            review.e, "reviewer_key", return_value="fake"), patch.object(review.e, "send") as send:
        server = review_mcp.build_server(root, "billing", shared=True, allow_development=True)
        args = dict(role="develop", action="implement", files=["example.py"], task="Fix the sum")
        draft = (await server.call_tool("preview", args))[1]
        request = dict(id=draft["id"], confirm=draft["confirm"], approve_usd="1")
        async def reject(params, target=server):
            try:
                await target.call_tool("run_development", params)
            except ToolError:
                return
            raise AssertionError("Unexpected submission")
        await reject(request, review_mcp.build_server(root, "other", shared=True, allow_development=True))
        await reject(request, review_mcp.build_server(root, "billing", allow_development=True))
        await reject(dict(request, approve_usd="NaN"))
        await reject(dict(request, approve_usd="0.01"))
        file = root / "example.py"
        original = file.read_bytes()
        try:
            file.write_text("total = 7")
            await reject(request)
        finally:
            file.write_bytes(original)
        with patch.object(review.cloud, "request", side_effect=ValueError("Insufficient budget")):
            await reject(request)
        await reject(dict(request, confirm="stale"))
        review_draft = (await server.call_tool("preview", dict(args, role="code", action=None)))[1]
        await reject(dict(request, id=review_draft["id"], confirm=review_draft["confirm"]))
        send.assert_not_called()
        proposal = dict(summary="Proposed fix", assumptions=[], limitations="Not run",
                        checks=["Check total"], edits=[dict(source="example.py", before="5", after="6")])
        send.return_value = dict(id="resp_run", status="queued")
        completed = dict(id="resp_run", status="completed", model="gpt-6.2-sol",
            usage=dict(input_tokens=1000, output_tokens=100),
            output=[dict(type="message", content=[dict(type="output_text", text=json.dumps(proposal))])])
        def ledger(project, path, body):
            assert project == "billing"
            if path == "reserve-output/" + draft["id"]:
                assert body["ceiling"] == 100000000 and body["role"] == "develop"
                return {"reserve": round(draft["pending_reserve_usd"] * 1e8)}
            assert path == "settle/" + draft["id"]
            assert body["result"] == {"action":"implement"} and body["actual"] == 300000
            return {"settled":True}
        with patch.object(review.cloud, "request", side_effect=ledger) as remote:
            with patch.object(review.e, "poll", side_effect=[(None, "RemoteDisconnected"), (completed, None)]):
                waiting = (await server.call_tool("run_development", request))[1]
                assert waiting["resume"] == draft["id"] and remote.call_count == 1
                await reject(request)
                restarted = review_mcp.build_server(root, "billing", shared=True, allow_development=True)
                result = (await restarted.call_tool("resume_development", {"id": draft["id"]}))[1]
                again = (await restarted.call_tool("resume_development", {"id": draft["id"]}))[1]
                assert again["result"] == result["result"]
            assert result["result"] == proposal and result["spent_usd"] == .003
            await reject(request)
            assert remote.call_count == 2 and send.call_count == 1
        assert (root / "example.py").read_text() == "total = 5"


async def check(base):
    a, b, state = base / "one", base / "two", base / "state"
    for folder in (a, b):
        folder.mkdir()
        (folder / "example.py").write_text("total = 5")
    await check_route(a, state)
    await check_execution(a, state)
    async with connect(a, "sample", state) as first:
        assert {t.name for t in (await first.list_tools()).tools} == {"route", "preview", "history", "payload", "memory_import", "memory_curate"}
        quote = await first.call_tool("route", {"task": "Estimate", "mode": "economy",
                                                "input_tokens": 1000, "output_tokens": 100})
        assert quote.structuredContent["estimated_usd"] == .0015
        assert quote.structuredContent["alias"] == "terra"
        assert (await first.call_tool("route", {"task": "Estimate", "mode": "intelligent"})).isError
        (a / "journal.md").write_text("## Crash\nP2. Missing row\n## Race\nP1. Stale value")
        plan = await first.call_tool("memory_import", {"file": "journal.md", "limit": 1})
        assert not plan.isError and plan.structuredContent["counts"] == {"candidate": 2}
        assert plan.structuredContent["next_offset"] == 1
        item = dict(id="missing", title="Missing row", component="reader", category="scope",
                    problem="Missing row", cause="Skipped row", fix="Check every row",
                    check="Omit a row", expected="Reject",
                    sources=[dict(file="journal.md", line=2, quote="P2. Missing row in the table")])
        rejected = await first.call_tool("memory_curate", {"lessons": [item]})
        assert rejected.isError
        (a / "source.md").write_text("P2. Missing row in the table")
        item["sources"][0].update(file="source.md", line=1)
        curated = await first.call_tool("memory_curate", {"lessons": [item]})
        assert curated.structuredContent["changes"] == {"lesson-missing": "add"}
        assert not (state / "memory.sqlite3").exists()
        drafts = await first.call_tool("memory_import", {"file": "journal.md", "distill": True})
        assert drafts.structuredContent["items"][0]["references"][0]["line"] == 1
        assert drafts.structuredContent["items"][1]["status"] == "unresolved"
        (a / "follow.md").write_text("## April 1 parser field order validation\nP2. Wrong value\n"
                                    "## April 2 parser field order validation retry\nP1. Missing value")
        related = await first.call_tool("memory_import", {"file": "follow.md", "consolidate": True})
        assert related.structuredContent["items"][0]["offsets"] == [0, 1]
        if (Path.home() / ".cache/reviewkit/minilm/model_quint8_avx2.onnx").exists():
            (a / "similar.md").write_text(
                "## EPS\nFinding: Diluted earnings per share incorrectly uses the basic share count\n"
                "## Shares\nFinding: Basic share count incorrectly used for diluted earnings per share\n"
                "## Archive\nFinding: The storage receipt is missing")
            pair = await asyncio.wait_for(first.call_tool(
                "memory_import", {"file": "similar.md", "semantic": True}), 15)
            assert pair.structuredContent["total"] == 1
            assert pair.structuredContent["items"][0]["offsets"] == [0, 1]
        for path in ("../one/journal.md", str(a / "journal.md"), ".env"):
            refused = await first.call_tool("memory_import", {"file": path})
            assert refused.isError
        result = await first.call_tool("preview", {"role": "code", "task": "Check the sum",
                                                   "files": ["example.py"]})
        assert not result.isError, result
        record = result.structuredContent
        assert record["api_requests"] == 0 and record["status"] == "pending"
        key = {"id": record["id"]}
        luna = await first.call_tool("preview", {"role": "project", "task": "Review the sum",
                                                 "files": ["example.py"], "model": "luna"})
        assert luna.structuredContent["model"] == "luna" and luna.structuredContent["api_requests"] == 0
        for mode, model in [("economy", "terra"), ("standard", "sol"), ("deep", "astra")]:
            args = {"role": "project", "task": "Review the sum", "files": ["example.py"], "mode": mode}
            preview = await first.call_tool("preview", args)
            assert preview.structuredContent["model"] == model
            assert preview.structuredContent["api_requests"] == 0
        denied = await first.call_tool("preview", {**args, "mode": "intelligent"})
        assert denied.isError
        dev = dict(role="develop", task="Fix the sum", files=["example.py"], cache=True)
        assert (await first.call_tool("preview", dev)).isError
        for action in ("investigate", "design", "implement"):
            draft = await first.call_tool("preview", {**dev, "action": action})
            assert draft.structuredContent["api_requests"] == 0
            request = await first.call_tool("payload", {"id":draft.structuredContent["id"]})
            assert request.structuredContent["text"]["format"]["name"] == "proposal"
            assert json.loads(request.structuredContent["input"][-1]["content"])["action"] == action
        cached = await first.call_tool("preview", {**args, "cache": True})
        body = await first.call_tool("payload", {"id":cached.structuredContent["id"]})
        assert body.structuredContent["input"][1]["content"][0]["prompt_cache_breakpoint"]["mode"] == "explicit"
    async with connect(b, "sample", state) as second:
        history = await second.call_tool("history", {})
        assert record["id"] in str(history.content)
        payload = await second.call_tool("payload", key)
        assert not payload.isError and "total = 5" in str(payload.content)
        (b / "example.py").write_text("total = 6")
        stale = await second.call_tool("payload", key)
        assert stale.isError and "Inputs or rates changed" in str(stale.content)
    async with connect(a, "other", state) as other:
        history = await other.call_tool("history", {})
        assert not history.isError and record["id"] not in str(history.content)
        denied = await other.call_tool("payload", key)
        assert denied.isError and "Unknown review" in str(denied.content)
    example = Path(__file__).resolve().parent / "examples"
    async with connect(example, "earnings-demo", state) as demo:
        args = {"role": "finance", "task": "Does the reported revenue support the growth claim?",
                "files": ["earnings.txt"], "answer": "answer.json"}
        preview = await demo.call_tool("preview", args)
        assert not preview.isError and preview.structuredContent["api_requests"] == 0
        request = await demo.call_tool("payload", {"id": preview.structuredContent["id"]})
        inputs = request.structuredContent["input"]
        assert "110 million" in json.loads(inputs[1]["content"])["sources"]["source-1"]
        assert "20%" in json.loads(inputs[2]["content"])["answer"]["answer_text"]
    print("Passed: development submissions, finance example, shared history, matching payload, changed input, project isolation, cache prefix, simulated Jev and CLI handoff")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(check(Path(tmp).resolve()))
