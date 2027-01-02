"""Exercise two checkouts and an unrelated project over real MCP stdio sessions."""
import asyncio
import json
from unittest.mock import patch
from contextlib import asynccontextmanager, closing
import os
from pathlib import Path
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@asynccontextmanager
async def connect(root, project, state, *options):
    params = StdioServerParameters(command=sys.executable,
        args=["-B", str(Path(__file__).with_name("review_mcp.py").resolve()),
              "--root", str(root), "--project-id", project, *options],
        env={**{k: os.environ[k] for k in ("SYSTEMROOT", "PATH", "TEMP", "TMP") if k in os.environ},
             "INFERTRIM_HOME": str(state)})
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        yield client


async def check_route(root, state):
    import review
    import review_mcp
    with patch.dict(os.environ, INFERTRIM_HOME=str(state)), patch.object(
            review.e, "typesafe_key", return_value="fake"), patch.object(
            review.router, "classify", return_value={"scope":"bounded", "confidence":0.44}) as classify:
        from urllib.error import HTTPError
        config = state / "device.json"
        config.write_text(json.dumps(dict(origin="https://example.invalid", token="fixture")))
        with patch.object(review.cloud, "CONFIG", config), patch("urllib.request.build_opener") as opener:
            opener.return_value.open.side_effect = HTTPError("", 403, "Denied", {}, None)
            offline = review_mcp.InferTrimServer(root, "new", shared=True, memory=True, sync_lessons=True)
            assert offline.route("Check inputs", model="sol")["alias"] == "sol"
            assert offline.recall("Check inputs")["scope"] == "offline"
        server = review_mcp.InferTrimServer(root, "shared", shared=True, memory=True, allow_jev=True)
        args = dict(role="code", files=["example.py"], task="Trace interactions",
                    approve_jev=True, review_type="financial")
        import hashlib
        source = Path(__file__).with_name("examples") / "cases.json"
        case = json.loads(source.read_bytes())["cases"][0]
        del case["evidence"]
        data = json.dumps(dict(version=2, source="a"*64, cases=[case])).encode()
        with (
            patch.object(review.cloud, 'request', return_value={'content': data.decode()}),
            patch.object(review.cloud, 'notes', return_value=[]),
            patch.object(review.cloud, 'publish'),
            patch('sys.argv', ['review.py', '--cloud', 'shared', 'memory', 'enable', hashlib.sha256(data).hexdigest()]),
        ):
            db = review.db_open()
            try:
                review.operate(db, root, review.cli())
            finally:
                db.close()
        review_quote = (await server.call_tool("inspect", args))[1]
        assert review_quote["model"] == "astra" and review_quote["api_requests"] == 1
        assert not classify.call_args.kwargs.get("lessons")
        quote = (await server.call_tool("route", dict(task="Check totals",
                                                       approve_jev=True, review_type="financial")))[1]
        assert quote["alias"] == "astra" and quote["routing"]["reason"] == "low_financial_confidence"
        with patch.dict(os.environ, INFERTRIM_JEV_MODELS="luna,sol"), patch.object(review.e, "send") as send:
            limited = review_mcp.InferTrimServer(root, "limited", allow_jev=True, shared=True)
            blocked = (await limited.call_tool("delegate", dict(role="code", files=["example.py"],
                task="Check totals", review_type="financial")))[1]
            assert blocked["status"] == "handoff" and "astra" in blocked["reason"]
            history = (await limited.call_tool("history", {}))[1]
            attempt, = history["records"]
            assert attempt["status"] == "routing_blocked" and attempt["model"] is None
            send.assert_not_called()
        db = review.db_open()
        try:
            row = db.execute("SELECT id FROM reviews WHERE project='cloud:shared'").fetchone()
            with patch("sys.argv", ["review.py", "--cloud", "shared", "payload", row[0]]):
                assert review.operate(db, root, review.cli())["model"] == "gpt-6.3-astra"
        finally:
            db.close()
        classify.return_value = {"recommendation":"luna", "confidence":0.98}
        dev = await server.call_tool("inspect", dict(args, role="develop", action="implement",
                                     review_type=None, task="Add one test for trimming whitespace"))
        assert dev[1]["model"] == "luna" and dev[1]["api_requests"] == 1
        assert classify.call_args.kwargs["action"] == "implement" and not classify.call_args.kwargs.get("lessons")
        task = dict(role="code", files=["example.py"], task="Verify closing price units")
        guided = await server.call_tool("inspect", task)
        assert guided[1]["memory"]["ids"] == ["price"]
        recalls = (await server.call_tool("recall", dict(task=task["task"])))[1]
        assert recalls["lessons"] == guided[1]["checks"] == [case["check"]]
        preview = (await server.call_tool("inspect", dict(id=guided[1]["id"])))[1]
        assert case["expected"] not in str(preview["input"])
        blind = await server.call_tool("inspect", dict(task, blind=True))
        assert blind[1]["memory"] is None and blind[1]["lessons"] == 0


def development_ledger(project, path, body=None):
    if path == "budget":
        return {"limit_usd": 100}
    if path.startswith("reserve-output/"):
        return {"reserve": body["expected_reserve"]}
    assert path.startswith("settle/") and body["actual"] == 300000
    return {"settled": True}


async def check_jev_lessons(root, state):
    import io
    from contextlib import closing
    import review
    import review_mcp

    with patch.dict(os.environ, INFERTRIM_HOME=str(state)), patch.object(
            review.e, "typesafe_key", return_value="fake"), patch.object(
            review.e, "reviewer_key", return_value="fake"), patch.object(
            review.e, "send") as send, patch("urllib.request.build_opener") as opener, patch.object(
            review.cloud, "request", side_effect=development_ledger):
        server = review_mcp.InferTrimServer(root, "selection", memory=True, allow_jev=True,
                                        jev_lessons=True, shared=True)
        args = dict(task="Fix the sum", files=["example.py"], action="implement")
        assert (await server.call_tool("inspect", args))[1]["model"] == "sol"
        assert (await server.call_tool("inspect", dict(args, model="terra")))[1]["model"] == "terra"
        assert not opener.return_value.open.called
        proposal = dict(summary="Sum", assumptions=[], limitations="", checks=["Check total"], edits=[], lesson=None)
        send.return_value = dict(status="completed", model="gpt-6.2-sol",
            usage=dict(input_tokens=1000, output_tokens=100),
            output=[dict(type="message", content=[dict(type="output_text", text=json.dumps(proposal))])])
        with closing(review.db_open()) as db:
            for project,text,retired in [("selection","A",None), ("selection","B",None), ("selection","C",None),
                                         ("other","other project",None), ("selection","obsolete","today"),
                                         ("selection","sk-proj-"+"x"*28,None)]:
                db.execute("""INSERT INTO lessons(project,shared,origin,text,basis,evidence,retired)
                              VALUES(?,0,'fixture',?,'test','example',?)""",
                           ("cloud:"+project,text,retired))

        def respond(*answers):
            data = {"recommendation":{"choice":"sol","confidence":.9}}
            data.update({f"lesson_{i}":{"choice":v} for i,v in enumerate(answers)})
            return io.BytesIO(json.dumps(dict(model=review.router.JEV_MODEL, answers=data,
                                              usage=dict(input_tokens=600))).encode())

        post = opener.return_value.open
        post.side_effect = [respond("unrelated","answers","answers"), respond(), OSError("offline")]
        assert (await server.call_tool("inspect", dict(args, blind=True)))[1]["lessons"] == 0
        assert not post.called
        with patch.object(review_mcp.LessonRanker,"shortlist",return_value=(["C","A","B"],"minilm")) as rank:
            result = (await server.call_tool("delegate",args))[1]
            rank.assert_called_once_with("Fix the sum",["A","B","C"],review.e.fingerprint(["A","B","C"]))
            body = json.loads(post.call_args.args[0].data)
            assert body["state"] == dict(task="Fix the sum",lesson_0="C",lesson_1="A",lesson_2="B")
            assert result["routing"]["lesson_index"] == 1
            schema = send.call_args.args[0]["text"]["format"]["schema"]
            lesson, empty = schema["properties"]["lesson"]["anyOf"]
            assert set(lesson["required"]) == {"when", "action", "prevents", "exception"}
            assert empty == {"type": "null"}
            assert json.loads(send.call_args.args[0]["input"][1]["content"])["lessons"] == ["A"]
            assert (await server.call_tool("delegate",args))[1]["reused"]
            await server.call_tool("feedback", dict(id=result["id"], outcome="accepted"))
            report = (await server.call_tool("history", {"view":"usage"}))[1]
            measured, = report["groups"]
            costs = report["development"]
            assert costs["estimated_sol_usd"] == .003 and costs["estimated_net_savings_usd"] == -.0000252
            assert costs["estimated_usd_per_accepted"] == costs["estimated_total_usd"] == .0030252
            assert measured["lessons_included"] and measured["jev_tokens"] == 600
            assert measured["model"] == result["model"] and measured["submitted"] == 1
            assert post.call_count == send.call_count == rank.call_count == 1
        with closing(review.db_open()) as db:
            db.execute("UPDATE lessons SET retired='today' WHERE project='cloud:selection' AND text='A'")
        with patch("memory_semantic.embeddings",side_effect=FileNotFoundError):
            result = (await server.call_tool("delegate",args))[1]
            assert result["routing"]["retrieval"] == "unavailable"
            assert json.loads(post.call_args.args[0].data)["state"] == "Fix the sum"
            assert json.loads(send.call_args.args[0]["input"][1]["content"])["lessons"] == []
            assert (await server.call_tool("delegate",args))[1]["status"] == "handoff"
            assert post.call_count == 3 and send.call_count == 2
            await server.call_tool("feedback", dict(id=result["id"], outcome="reworked"))
            costs = (await server.call_tool("history", {"view":"usage"}))[1]["development"]
            assert costs["accepted"] == costs["reworked"] == 1
            assert costs["estimated_usd_per_accepted"] == .0060504


async def check_execution(root, state):
    import review
    import review_mcp
    with patch.dict(os.environ, INFERTRIM_HOME=str(state)), patch.object(
            review.e, "reviewer_key", return_value="fake"), patch.object(review.e, "send") as send, patch.object(
            review.cloud, "request", side_effect=development_ledger):
        server = review_mcp.InferTrimServer(root, "development", shared=True, memory=True)
        args = dict(role="develop", action="implement", files=["example.py"], task="Fix the sum")
        proposal = dict(summary="Proposed fix", assumptions=[], limitations="Not run",
                        checks=["Check total"], edits=[dict(source="example.py", before="5", after="6")])
        proposal["lesson"] = dict(when="checking the sum", action="use a known fixture",
                                  prevents="circular validation", exception=None)
        rule = "When checking the sum, use a known fixture to prevent circular validation."
        send.return_value = dict(id="resp_run", status="queued")
        completed = dict(id="resp_run", status="completed", model="gpt-6.2-sol",
            usage=dict(input_tokens=1000, output_tokens=100),
            output=[dict(type="message", content=[dict(type="output_text", text=json.dumps(proposal))])])
        with patch.object(review.e, "poll", side_effect=[(None, "RemoteDisconnected"), (completed, None)]):
            waiting = (await server.call_tool("delegate", dict(args, model="sol")))[1]
            schema = send.call_args.args[0]["text"]["format"]["schema"]
            rule_schema, absent = schema["properties"]["lesson"]["anyOf"]
            assert absent == {"type": "null"} and not rule_schema["additionalProperties"]
            assert set(rule_schema["required"]) == {"when", "action", "prevents", "exception"}
            pending = (await server.call_tool("history", {"view":"usage"}))[1]["development"]
            assert pending["unpriced"] == 1 and pending["estimated_net_savings_usd"] is None
            assert waiting["background"] and waiting["resume"] == waiting["id"]
            vault = state / "vault"
            server = review_mcp.InferTrimServer(root, "development", shared=True, memory=True, vault=vault)
            note = vault / "InferTrim-cloud-development-memory.md"
            assert "Unverified candidates" not in note.read_text(encoding="utf8")
            request = dict(view="resume", id=waiting["resume"])
            result = (await server.call_tool("history", request))[1]
            assert "Unverified candidates (1)" in note.read_text(encoding="utf8")
            assert (await server.call_tool("history", request))[1]["result"] == result["result"]
        send.return_value = completed
        assert result["spent_usd"] == .003 and result["candidate"] == rule
        assert "lesson" not in result["result"]
        again = (await server.call_tool("delegate", dict(args, model="sol")))[1]
        assert again["reused"] and send.call_count == 1
        async def usage(server):
            return (await server.call_tool("history", {"view": "usage"}))[1]
        group, = (await usage(server))["groups"]
        assert group["role"] == "develop" and group["unknown"] == 1 and group["submitted"] == group["completed"] == 1
        assert group["openai_usd"] == .003 and not group["lessons_included"]
        assert not (await usage(review_mcp.InferTrimServer(root, "other-project")))["groups"]
        for _ in range(2):
            recorded = await server.call_tool("feedback", dict(id=result["id"], outcome="reworked"))
            assert recorded[1]["status"] == "reworked"
        report = await usage(server)
        group, = report["groups"]
        costs = report["development"]
        assert costs["estimated_usd_per_accepted"] is None and costs["estimated_net_savings_usd"] == 0
        assert group["reworked"] == 1 and group["unknown"] == 0
        async def activity():
            return (await server.call_tool("history", {"view": "memory"}))[1]
        before = await activity()
        assert before["completed_by_role"] == {"develop": 1}
        assert before["week"]["proposed"] == 1 and before["pending"][0]["text"] == rule
        evidence = dict(id=result["id"], outcome="verified", verification="test_sum passed with expected 6")
        feedback = (await server.call_tool("feedback", evidence))[1]
        assert feedback["status"] == "activated"
        assert (await server.call_tool("feedback", evidence))[1] == dict(feedback, status="unchanged")
        after = await activity()
        assert after["week"]["verified"] == 1 and not after["pending"]
        assert after["active"][0]["evidence"] == evidence["verification"]
        assert evidence["verification"] in note.read_text(encoding="utf8")
        note.write_text("My notes", encoding="utf8")
        assert "snapshot_warning" in await activity()
        assert note.read_text(encoding="utf8") == "My notes"
        check = (await server.call_tool("inspect", dict(args, task="Review sum against a known fixture")))[1]
        assert check["lessons"] == 1
        unrelated = (await server.call_tool("inspect", dict(args, task="Rename the color picker")))[1]
        assert unrelated["lessons"] == 0
        plain = review_mcp.InferTrimServer(root, "billing")
        assert (await plain.call_tool("history", {"view": "memory"}))[1]["status"] == "disabled"
        assert (await plain.call_tool("inspect", args))[1]["lessons"] == 0
        assert (await plain.call_tool("delegate", args))[1]["status"] == "handoff"
        assert send.call_count == 1
        local = review_mcp.InferTrimServer(root, "local-demo", local=True, memory=True)
        assert (await local.call_tool("delegate", args))[1]["status"] == "handoff"
        with closing(review.db_open()) as db:
            review.budget_report(db, review.Decimal("2"))
        malformed = dict(completed, output=[dict(type="message", content=[
            dict(type="output_text", text=json.dumps(dict(proposal, lesson={"action":"Test"})))])])
        with patch.object(review.cloud, "request", side_effect=AssertionError("Unexpected cloud call")), patch.object(
                review.e, "send", return_value=malformed) as local_send:
            local_result = (await local.call_tool("delegate", args))[1]
            assert not local_result["cache"]
            assert local_result["spent_usd"] == .003
            assert local_result["candidate"] is None and local_result["result"]["edits"] == proposal["edits"]
            assert not (await local.call_tool("history", dict(view="memory")))[1]["pending"]
            budget = (await local.call_tool("history", {"view":"budget"}))[1]
            assert budget["remaining_usd"] == 1.997 and not budget["reserved_usd"]
            assert (await local.call_tool("delegate", args))[1]["reused"]
            assert local_send.call_count == 1
        shared = review_mcp.InferTrimServer(root, "billing", shared=True)
        with patch.object(review.cloud, "request", return_value={"limit_usd": 0}) as remote:
            assert (await shared.call_tool("delegate", args))[1]["status"] == "handoff"
            remote.assert_called_once_with("billing", "budget")
        with patch.object(review.cloud, "request", side_effect=[{"limit_usd": 100}, review.cloud.ReservationConflict("Hold")]):
            assert (await shared.call_tool("delegate", args))[1]["reason"] == "Hold"
            assert send.call_count == 1
        def ledger(project, path, body=None):
            assert project == "billing"
            if path == "budget":
                return {"limit_usd":100}
            if path.startswith("reserve-output/"):
                assert body["ceiling"] == 10000000000 and body["role"] == "code"
                assert body["expected_reserve"] == 200*((body["bytes"]+16384)*2+10*24576)
                return {"reserve": body["expected_reserve"]}
            assert path.startswith("settle/")
            assert body["actual"] == 300000 and body["result"] == dict(findings=[], verified=[])
            return {"settled":True}
        clean = dict(summary="No issues found", limitations="", findings=[], verified=[])
        send.return_value["output"][0]["content"][0]["text"] = json.dumps(clean)
        with patch.object(review.cloud, "request", side_effect=ledger) as remote:
            result = (await shared.call_tool("delegate", dict(role="code", files=["example.py"],task="Check sum")))[1]
            assert result["result"] == clean and result["candidate"] is None
            assert remote.call_count == 3 and send.call_count == 2
        code, = (await usage(shared))["groups"]
        assert code["role"] == "code" and code["completed"] == 1
        send.return_value["id"] = "resp_recovery"
        holds = {}
        def disconnect(project, path, body=None):
            if path.startswith("reserve-output/"):
                reservation.update(ledger(project, path, body))
                return reservation
            if path.startswith("settle/"):
                holds[path.split("/")[1]] = body
                raise OSError("offline")
            return ledger(project, path, body)
        reservation = {}
        with patch.object(review.cloud, "request", side_effect=disconnect):
            try:
                await shared.call_tool("delegate", dict(role="code", files=["example.py"], task="Review rounding"))
            except Exception as exc:
                assert "Retry sync" in str(exc)
            else:
                raise AssertionError("Lost settlement was not reported")
        key, = holds
        sent = send.call_count
        with patch.object(review.cloud, "request", side_effect=OSError("offline")):
            review_mcp.InferTrimServer(root, "billing", shared=True)
        def reconnect(project, path, body=None):
            if path == "history":
                return [dict(id=key, round=1, role="code", model="sol", actual=None, cursor=1, **reservation)]
            assert path == "settle/" + key and body == holds[key]
            return ledger(project, path, body)
        with patch.object(review.cloud, "request", side_effect=reconnect):
            review_mcp.InferTrimServer(root, "billing", shared=True)
        with closing(review.db_open()) as db:
            saved, = db.execute("SELECT body FROM reviews WHERE id=?", (key,)).fetchone()
            assert json.loads(saved)["rounds"][0]["settled"]
        with patch.object(review.cloud, "request", side_effect=AssertionError("Already settled")):
            review_mcp.InferTrimServer(root, "billing", shared=True)
        assert send.call_count == sent
        assert (root / "example.py").read_text() == "total = 5"


async def check_sync(root, state):
    import review_mcp

    fields = dict(when="checking fiscal dates", action="read the printed quarterly heading", prevents="period mixups")
    text = "When checking fiscal dates, read the printed quarterly heading to prevent period mixups."
    remote = {}
    with patch.dict(os.environ, INFERTRIM_HOME=str(state)), patch("cloud.split_notes", return_value=(remote, [])), \
            patch("cloud.request", side_effect=OSError("offline")) as send:
        server = review_mcp.InferTrimServer(root, "publish", shared=True, memory=True, sync_lessons=True,
                                         vault=state / "vault")
        proposal = (await server.call_tool("learn", dict(lesson=fields)))[1]
        assert all(len(c.args) == 2 for c in send.call_args_list)
        proof = dict(id=proposal["id"], outcome="verified", verification="Crossed quarter was withheld.")
        result = (await server.call_tool("feedback", proof))[1]
        assert result["sync"] == "pending"
        assert result["status"] == "pending"
        assert not (await server.call_tool("history", dict(view="memory")))[1]["active"]
        assert sum(len(c.args) == 3 for c in send.call_args_list) == 1
        send.reset_mock()

        def confirm(project, path, note=None):
            if path == "bank?state=1":
                return [dict(text="Check unit rounding."),
                        *(dict(text=n["lessons"][0]) for _, n in remote.values())]
            remote[note["summary"].split("/")[2]] = (0, note)
            return {"id": path.split("/")[1]}

        send.side_effect = confirm
        assert (await server.call_tool("history", dict(view="sync")))[1]["status"] == "synced"
        assert send.call_count == 2
        assert send.call_args_list[0].args[2] == dict(lessons=[text], evidence=proof["verification"],
                                              summary="infertrim/verified/" + proposal["id"])
        note = state / "vault" / "InferTrim Lessons.md"
        shared_note = note.read_text(encoding="utf8")
        assert text in shared_note and proof["verification"] not in shared_note
        with patch("memory_semantic.embeddings", side_effect=FileNotFoundError):
            shared = (await server.call_tool("recall", dict(task="unit rounding")))[1]
            assert shared["scope"] == "bank" and shared["lessons"] == ["Check unit rounding."]
            number, = shared["lesson_numbers"]
            await server.call_tool("feedback", dict(id=shared["lookup"], lesson_number=number, outcome="useful"))
            report = (await server.call_tool("history", dict(view="memory")))[1]
            assert report["week"]["useful_learned_rules"] == 1
            assert any(x["number"] == number and x["ratings"] == {"useful":1} for x in report["active"])
            assert (await server.call_tool("learn", dict(lesson=fields)))[1]["status"] == "duplicate"
            assert "project" not in report and "Check unit rounding." in shared_note
            review_mcp.InferTrimServer(root, "another", shared=True, memory=True, sync_lessons=True,
                                       vault=note.parent)
            assert note.read_text(encoding="utf8") == shared_note
            assert not (note.parent / "InferTrim-cloud-another-memory.md").exists()
            args = dict(task="quarterly heading fiscal dates")
            found = (await server.call_tool("recall", args))[1]
            assert found["lessons"] == [text]
            omitted = (await server.call_tool("recall", dict(task="thanks")))[1]
            assert not omitted["lessons"]
            missed = dict(id=omitted["lookup"], lesson_number=found["lesson_numbers"][0], outcome="missed")
            assert (await server.call_tool("feedback", missed))[1]["status"] == "missed"
        observed = dict(lesson=dict(when="switching database paths", action="reopen the connection", prevents="stale reads"),
                        verification="The original handle returned the previous row. Reopening returned the replacement.")
        result = (await server.call_tool("learn", observed))[1]
        assert result["sync"] == "complete" and result["status"] == "activated"
        assert remote[result["id"]][1]["evidence"] == observed["verification"]
        assert "When switching database paths, reopen the connection to prevent stale reads." in note.read_text(encoding="utf8")
        assert (await server.call_tool("learn", observed))[1]["status"] == "duplicate"
        assert len(remote) == 2


async def check_ordinary(a, b, state):
    text = "When testing cache invalidation, vary inputs to prevent false passes."
    async with connect(a, "ordinary", state, "--memory") as client:
        async def propose():
            fields = dict(when="testing cache invalidation", action="vary inputs", prevents="false passes")
            return (await client.call_tool("learn", {"lesson": fields})).structuredContent

        item = await propose()
        assert item["status"] == "proposed"
        assert (await propose())["id"] == item["id"]
        task = {"task": "Debug cache invalidation with changed inputs"}
        assert not (await client.call_tool("recall", task)).structuredContent["lessons"]
        proof = {"id": item["id"], "outcome": "verified", "verification": "Only changed inputs refreshed."}
        assert (await client.call_tool("feedback", proof)).structuredContent["status"] == "activated"
        assert (await propose())["status"] == "duplicate"
    async with connect(a, "ordinary", state, "--memory") as client:
        hit = (await client.call_tool("recall", task)).structuredContent
        assert hit["lessons"] == [text]
        number, = hit["lesson_numbers"]
        rating = dict(id=hit["lookup"], lesson_number=number, outcome="useful")
        for _ in range(2):
            assert (await client.call_tool("feedback", rating)).structuredContent["status"] == "useful"
        assert (await client.call_tool("feedback", dict(rating, outcome="ignored"))).isError
        empty = (await client.call_tool("recall", {"task":"Rename dashboard buttons"})).structuredContent
        assert not empty["lessons"]
        missed = dict(rating, id=empty["lookup"], outcome="missed")
        assert (await client.call_tool("feedback", missed)).structuredContent["status"] == "missed"
        report = (await client.call_tool("history", {"view":"memory"})).structuredContent
        assert report["active"][0]["ratings"] == {"useful":1,"missed":1}
        assert report["week"]["useful"] == 1 and report["week"]["unrated"] == 0
        second = (await client.call_tool("recall", task)).structuredContent
        assert not (await client.call_tool("feedback", dict(rating, id=second["lookup"]))).isError
        week = (await client.call_tool("history", {"view":"memory"})).structuredContent["week"]
        assert week["useful"] == 2 and week["useful_learned_rules"] == 1
        assert (await client.call_tool("history", {"view": "usage"})).structuredContent["groups"] == []
        observed = dict(lesson=dict(when="importing a ledger", action="keep decimal units", prevents="rounding drift"),
                        verification="Two half-cent entries summed to one cent before rounding.")
        ledger = "When importing a ledger, keep decimal units to prevent rounding drift."
        invalid = dict(observed, verification=ledger)
        assert (await client.call_tool("learn", dict(lesson="Always write good tests.", verification="Tests passed."))).isError
        assert (await client.call_tool("learn", dict(lesson={"action":"Test"}))).isError
        assert (await client.call_tool("learn", invalid)).isError
        assert not (await client.call_tool("history", {"view":"memory"})).structuredContent["pending"]
        assert (await client.call_tool("learn", observed)).structuredContent["status"] == "activated"
        assert (await client.call_tool("learn", observed)).structuredContent["status"] == "duplicate"
        found = await client.call_tool("recall", dict(task="ledger decimal rounding"))
        assert found.structuredContent["lessons"] == [ledger]
    async with connect(b, "elsewhere", state, "--memory") as client:
        assert (await client.call_tool("feedback", rating)).isError
        assert not (await client.call_tool("recall", task)).structuredContent["lessons"]
        assert (await client.call_tool("feedback", proof)).structuredContent["status"] == "no_candidate"


async def check(base):
    a, b, state = base / "one", base / "two", base / "state"
    for folder in (a, b):
        folder.mkdir()
        (folder / "example.py").write_text("total = 5")
    await check_sync(a, state)
    await check_ordinary(a, b, state)
    await check_route(a, state)
    await check_execution(a, state)
    await check_jev_lessons(a, state)
    async with connect(a, "sample", state) as first:
        tools = {t.name: set(t.inputSchema["properties"]) for t in (await first.list_tools()).tools}
        assert tools["learn"] == {"lesson", "verification"}
        assert tools["recall"] == {"task"}
        assert set(tools) == {"delegate", "inspect", "history", "route", "feedback", "learn", "recall"}
        quote = await first.call_tool("route", {"task":"Estimate", "model":"terra",
                                                 "input_tokens":1000,"output_tokens":100})
        assert quote.structuredContent["estimated_usd"] == .0015
        assert quote.structuredContent["alias"] == "terra"
        args = dict(task="Find a bug", files=["example.py"])
        estimate = (await first.call_tool("route", args)).structuredContent
        assert estimate["models"]["sol"] > estimate["models"]["luna"] and estimate["api_requests"] == 0
        refused = await first.call_tool("delegate", args)
        assert refused.structuredContent["status"] == "handoff"
        assert (await first.call_tool("inspect", dict(args, files=["../bad.py"]))).isError
        result = await first.call_tool("inspect", {"role": "code", "task": "Check the sum",
                                                   "files": ["example.py"]})
        assert not result.isError, result
        record = result.structuredContent
        assert record["api_requests"] == 0 and record["status"] == "pending"
        key = {"id": record["id"]}
        luna = await first.call_tool("inspect", {"role": "project", "task": "Review the sum",
                                                 "files": ["example.py"], "model": "luna"})
        assert luna.structuredContent["model"] == "luna" and luna.structuredContent["api_requests"] == 0
        assert (await first.call_tool("inspect", {**args, "approve_jev": True})).isError
        assert (await first.call_tool("delegate", {**args, "mode": "economy"})).isError
        dev = dict(role="develop", task="Fix the sum", files=["example.py"])
        assert (await first.call_tool("inspect", dev)).structuredContent["action"] == "investigate"
        for action in ("investigate", "design", "implement"):
            draft = await first.call_tool("inspect", {**dev, "action": action})
            assert draft.structuredContent["api_requests"] == 0
            request = await first.call_tool("inspect", {"id":draft.structuredContent["id"]})
            assert request.structuredContent["text"]["format"]["name"] == "proposal"
            assert json.loads(request.structuredContent["input"][-1]["content"])["action"] == action
        for tool in (await first.list_tools()).tools:
            assert "cache" not in tool.inputSchema["properties"]
    async with connect(b, "sample", state) as second:
        history = await second.call_tool("history", {})
        assert record["id"] in str(history.content)
        payload = await second.call_tool("inspect", key)
        assert not payload.isError and "total = 5" in str(payload.content)
        (b / "example.py").write_text("total = 6")
        stale = await second.call_tool("inspect", key)
        assert stale.isError and "Inputs or rates changed" in str(stale.content)
    async with connect(a, "other", state) as other:
        history = await other.call_tool("history", {})
        assert not history.isError and record["id"] not in str(history.content)
        denied = await other.call_tool("inspect", key)
        assert denied.isError and "Unknown review" in str(denied.content)
    example = Path(__file__).resolve().parent / "examples"
    async with connect(example, "earnings-demo", state) as demo:
        args = {"role": "finance", "task": "Does the reported revenue support the growth claim?",
                "files": ["earnings.txt"], "answer": "answer.json"}
        preview = await demo.call_tool("inspect", args)
        assert not preview.isError and preview.structuredContent["api_requests"] == 0
        request = await demo.call_tool("inspect", {"id": preview.structuredContent["id"]})
        inputs = request.structuredContent["input"]
        assert "110 million" in json.loads(inputs[1]["content"])["sources"]["source-1"]
        assert "20%" in json.loads(inputs[2]["content"])["answer"]["answer_text"]
    print("Passed: delegation, feedback, budget handoff, finance example, shared history, matching payload, changed input, project isolation, simulated Jev and CLI handoff")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(check(Path(tmp).resolve()))
