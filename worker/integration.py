"""Local Miniflare only, using temporary device credentials and simulated OpenAI replies."""
from pathlib import Path
import os, sys, tempfile, json
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import review, cloud
from test_review import ReviewTest

def cli(*args, project="one"):
    with patch("sys.argv",["review.py","--cloud",project,*args]):
        a=review.cli()
    db=review.db_open()
    try:
        return review.operate(db, folder, a, transport=ReviewTest().reply)
    finally:
        db.close()

def run(preview):
    return cli("run",preview["id"],"--approve-usd","1","--confirm",preview["confirm"])

def device(name):
    os.environ["REVIEW_HOME"]=str(folder/name)
    cloud.CONFIG=folder/(name+".json")
    cloud.CONFIG.write_text(json.dumps(dict(origin=os.environ["TEST_ORIGIN"],token=os.environ["TEST_"+name])))

with tempfile.TemporaryDirectory() as tmp:
    folder=Path(tmp).resolve()
    device("A")
    f=folder/"example.py"
    f.write_text("total = 5\n# source-only-marker")
    preview=cli("code","example.py","--task","local-only-task")
    key=preview["id"]
    run(preview)
    device("B")
    assert cli("show",key)["rounds"][0]["result"]["findings"][0]["issue"]=="Incorrect sum"
    cli("respond",key,"1","disputed","Need more context")
    assert next(row for row in cli("report") if row["model"] == "sol")["disputed"] == 1
    device("A")
    cli("respond",key,"1","accepted","Sum corrected")
    f.write_text("total = 6")
    v=cli("verify",key)
    device("B")
    cli("respond",key,"1","accepted","Tests confirmed")
    device("A")
    try:run(v)
    except ValueError as err:assert "conflict" in str(err)
    else:raise AssertionError("stale approval")
    run(cli("verify",key))
    cli("sync",key)
    device("B")
    rec=cli("show",key)
    assert [d["status"] for d in rec["decision_history"]]==["disputed","accepted","accepted","resolved"]
    report = next(row for row in cli("report") if row["model"] == "sol")
    assert report == dict(role="code", model="sol", completed=1, verifications=1, incomplete=0, pending=0,
                          spent_usd=sum(r["actual"] for r in rec["rounds"])/1e8, held_usd=0,
                          findings=1, accepted=0, disputed=0, deferred=0, resolved=1, undecided=0)
    assert all(row["completed"] == 0 for row in cli("report", project="two"))
    out=folder/"export.jsonl"
    cli("export",str(out))
    text=out.read_text()
    assert all(x not in text for x in ("local-only-task","source-only-marker",os.environ["TEST_B"]))
    assert {json.loads(line)["project"] for line in text.splitlines()}=={"one"}
    assert not any(row["id"]==key for row in cli("history",project="two"))
    partial = cli("code","example.py","--task","Prepare a change")
    before = cli("budget")
    reply = ReviewTest.reply
    def truncated(self, payload):
        return dict(reply(self, payload), status="incomplete", id="resp_example", output=[])
    with patch.object(ReviewTest, "reply", truncated):
        try: run(partial)
        except ValueError as err: assert "incomplete" in str(err)
        else: raise AssertionError("Incomplete output accepted")
    after = cli("budget")
    assert after["held_usd"] == before["held_usd"]
    assert round(after["spent_usd"] - before["spent_usd"], 8) == .003
    cli("sync", partial["id"])
    assert cli("budget") == after
    charged, = cli("show", partial["id"])["rounds"]
    assert charged["actual"] == 300000 and charged["result"] is None
    summary = next(row for row in cli("report") if row["model"] == "sol")
    assert summary["incomplete"] == 1 and summary["completed"] == 1 and summary["findings"] == 1
    interrupted = cli("code","example.py","--task","Update the calculation")
    settle = cloud.settle
    def lost_ack(project, record):
        settle(project, record)
        raise OSError("Lost acknowledgement")
    with patch.object(ReviewTest, "reply", truncated), patch.object(cloud, "settle", lost_ack):
        try: run(interrupted)
        except ValueError as err: assert "Retry sync" in str(err)
        else: raise AssertionError("Missing settlement acknowledgement")
    paid = cli("budget")
    assert round(paid["spent_usd"] - after["spent_usd"], 8) == .003
    cli("sync", interrupted["id"])
    assert cli("budget") == paid
    unknown = cli("code","example.py","--task","Check a disconnect")
    with patch.object(ReviewTest, "reply", side_effect=ConnectionError):
        try: run(unknown)
        except ValueError as err: assert "reconcile" in str(err)
        else: raise AssertionError("Missing usage")
    held = cli("budget")
    assert held["held_usd"] > paid["held_usd"] and held["spent_usd"] == paid["spent_usd"]
    try: cli("sync", unknown["id"])
    except ValueError as err: assert "confirmed usage" in str(err)
    else: raise AssertionError("Unknown charge settled")
    assert cli("budget") == held
    proposal = cli("develop","example.py","--action","implement","--task","Fix sum")
    def develop(self, payload):
        response = reply(self, payload)
        response["output"][0]["content"][0]["text"] = json.dumps(dict(
            summary="Local proposal", assumptions=[], limitations="Not run",
            edits=[dict(source="example.py",before="total = 6",after="total = 7")],
            checks=["Assert total equals seven"]))
        return response
    with patch.object(ReviewTest, "reply", develop):
        assert run(proposal)["result"]["edits"][0]["after"] == "total = 7"
    cli("sync",proposal["id"])
    assert cli("show",proposal["id"])["rounds"][0]["result"] == {"action":"implement"}
    dev = next(row for row in cli("report") if row["role"] == "develop")
    assert dev["completed"] == 1 and dev["findings"] == 0 and dev["spent_usd"] == .003
    note = folder / "note.json"
    lesson = "Check the calculation on a second input."
    note.write_text(json.dumps(dict(domain="engineering", summary="Arithmetic check",
                                    evidence="Example 1", lessons=[lesson])))
    before = cli("budget")
    device("A")
    saved = cli("publish-note", str(note))
    assert cli("publish-note", str(note)) == saved
    device("B")
    entry, = cli("notes")
    assert entry["id"] == saved["id"] and entry["note"] == json.loads(note.read_text())
    assert cli("notes", project="two") == [] and cli("budget") == before
    assert cli("lessons") == []
    try: cli("import-note", entry["id"], "--confirm", "stale")
    except ValueError as err: assert "fingerprint" in str(err)
    else: raise AssertionError("accepted stale note")
    args = ("import-note", entry["id"], "--confirm", entry["confirm"])
    assert cli(*args) == {"imported":1} and cli(*args) == {"imported":0}
    assert cli("lessons", project="two") == []
    check = cli("code", "example.py", "--task", "Check total")
    assert lesson in json.dumps(cli("payload", check["id"]))
    assert os.environ["TEST_ORIGIN"].startswith("http://127.0.0.1:")
    import review_memory
    import hashlib
    def memory(*args):
        with patch("sys.argv", ["review.py", "--cloud", "one", "memory", *map(str,args)]):
            return review_memory.run(review.cli())
    source = Path(os.environ.get("LOCAL_CASES", Path(__file__).resolve().parents[1]/"examples/cases.json"))
    preview = memory("upload", source)
    assert preview["requests"] == 0
    receipt = memory("upload", source, "--confirm", preview["confirm"])
    assert receipt == memory("upload", source, "--confirm", preview["confirm"])
    device("B")
    assert any(row["digest"] == receipt["sha256"] for row in memory("collections"))
    restored = folder/"restored.json"
    memory("download", receipt["sha256"], restored)
    if "LOCAL_CASES" in os.environ:
        assert restored.read_bytes() == source.read_bytes()
    assert json.loads(restored.read_bytes()) == json.loads(source.read_bytes())
    assert hashlib.sha256(restored.read_bytes()).hexdigest() == preview["sha256"]
    def local_memory(*args):
        with patch("sys.argv", ["review.py", "--project", str(folder), "memory", *map(str,args)]):
            return review_memory.run(review.cli())
    local_memory("import", restored, "--confirm", preview["sha256"])
    assert local_memory("verify")["verified"] == len(preview["cases"])
    assert local_memory("search", preview["cases"][0]["id"])
    if "LOCAL_CASES" not in os.environ:
        case = json.loads(restored.read_bytes())["cases"][0]
        assert cli("memory", "enable", receipt["sha256"])["enabled"]

        def prompt(*flags, project="one"):
            result = cli("code", "example.py", "--task", case["title"], *flags, project=project)
            return json.dumps(cli("payload", result["id"], project=project))

        guided = prompt()
        assert lesson in guided and case["check"] in guided
        for excluded in (prompt("--blind"), prompt(project="two")):
            assert lesson not in excluded and case["check"] not in excluded
        cli("memory", "disable")
        after = prompt()
        assert lesson in after and case["check"] not in after
    cli("retire", str(cli("lessons")[0]["number"]))
    assert cli(*args) == {"imported":0}
    assert cli("lessons")[0]["retired"]
    print("Shared workflow passed")
    print("Verified local archive", receipt, len(preview["cases"]))
