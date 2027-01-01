"""Local Miniflare only, using temporary device credentials and simulated OpenAI replies."""
from pathlib import Path
from contextlib import closing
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
    os.environ["INFERTRIM_HOME"]=str(folder/name)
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
    with closing(review.db_open()) as db, patch.object(cloud, "settle", side_effect=AssertionError):
        review.recover_settlements(db, "one")
        saved, = db.execute("SELECT body FROM reviews WHERE id=?", (interrupted["id"],)).fetchone()
        assert json.loads(saved)["rounds"][0]["status"] == "incomplete"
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
    retry = cli("code","example.py","--task","Review missing output")
    with patch.object(ReviewTest, "reply", truncated), patch.object(cloud, "settle", side_effect=OSError):
        try: run(retry)
        except ValueError as err: assert "Retry sync" in str(err)
        else: raise AssertionError("Unreported offline settlement")
    reserved = cli("budget")
    assert reserved["held_usd"] > held["held_usd"]
    with closing(review.db_open()) as db:
        db.execute("UPDATE reviews SET body=json_set(body,'$.rounds[0].cost',1) WHERE id=?", (retry["id"],))
        review.recover_settlements(db, "one")
        assert cli("budget") == reserved
        db.execute("UPDATE reviews SET body=json_set(body,'$.rounds[0].cost',300000) WHERE id=?", (retry["id"],))
        review.recover_settlements(db, "one")
        review.recover_settlements(db, "one")
    recovered = cli("budget")
    assert recovered["held_usd"] == held["held_usd"]
    assert round(recovered["spent_usd"] - held["spent_usd"], 8) == .003
    assert cli("show", unknown["id"])["rounds"][0]["actual"] is None
    assert cli("show", retry["id"])["rounds"][0]["result"] is None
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
    fields = dict(when="testing a calculation", action="use a second input", prevents="constant results", exception=None)
    lesson = "When testing a calculation, use a second input to prevent constant results."
    note.write_text(json.dumps(dict(summary="Arithmetic check",
                                    evidence="The second input exposed a constant output.", lessons=[fields])))
    before = cli("budget")
    device("A")
    saved = cli("publish-note", str(note))
    assert cli("publish-note", str(note)) == saved
    device("B")
    entry, = cli("notes")
    assert entry["id"] == saved["id"] and entry["note"] == dict(json.loads(note.read_text()), lessons=[lesson])
    assert cli("notes", project="two") == [] and cli("budget") == before
    assert cli("lessons") == []
    assert cloud.request("two", "bank") == []
    try: cli("import-note", entry["id"], "--confirm", "stale")
    except ValueError as err: assert "fingerprint" in str(err)
    else: raise AssertionError("accepted stale note")
    args = ("import-note", entry["id"], "--confirm", entry["confirm"])
    assert cli(*args) == {"imported":1} and cli(*args) == {"imported":0}
    assert cli("lessons", project="two") == []
    assert cloud.request("two", "bank") == [dict(text=lesson)]
    def bank_text():
        with closing(review.db_open()) as db:
            assert cloud.load_bank(db, "two")
            return review.project_lessons(db, "cloud:two")
    assert bank_text() == [lesson]
    assert bank_text() == [lesson]
    check = cli("code", "example.py", "--task", "Verify the calculation on a second input")
    assert lesson in json.dumps(cli("payload", check["id"]))
    assert os.environ["TEST_ORIGIN"].startswith("http://127.0.0.1:")
    sets = cli("memory", "list")
    assert len(sets) == 1 and not cli("memory", "list", project="two")
    case = json.loads((Path(__file__).resolve().parents[1]/"examples/cases.json").read_bytes())["cases"][0]
    inventory = cli("activity", "--include-d1")
    assert {lesson, case["check"]} <= {r["text"] for r in inventory["catalog"]}
    assert [x["text"] for x in inventory["active"]] == [lesson]
    assert cli("activity", "--include-d1", project="two")["catalog"] == []
    assert cli("memory", "enable", sets[0]["digest"])["enabled"]

    def prompt(*flags, project="one"):
        task = case["title"] + ". Verify unit rounding and the calculation on a second input."
        result = cli("code", "example.py", "--task", task, *flags, project=project)
        return json.dumps(cli("payload", result["id"], project=project))

    guided = prompt()
    assert lesson in guided and case["check"] in guided
    imported = next(x for x in cli("activity")["active"] if x["text"] == case["check"])
    device("A")
    with closing(review.db_open()) as db:
        cloud.sync_lessons(db, "one")
    assert {x["text"] for x in cli("activity")["active"]} >= {case["check"], lesson}
    device("B")
    cli("retire", str(imported["number"]))
    assert case["check"] not in prompt()
    device("A")
    with closing(review.db_open()) as db:
        cloud.sync_lessons(db, "one")
    assert case["check"] in {x["text"] for x in cli("activity")["retired"]}
    device("B")
    cli("restore", str(imported["number"]))
    assert case["check"] in prompt()
    device("A")
    with closing(review.db_open()) as db:
        cloud.sync_lessons(db, "one")
    assert case["check"] in prompt()
    device("B")
    for excluded in (prompt("--blind"), prompt(project="two")):
        assert lesson not in excluded and case["check"] not in excluded
    cli("memory", "disable")
    after = prompt()
    assert lesson in after and case["check"] not in after
    cli("retire", str(cli("lessons")[0]["number"]))
    assert bank_text() == []
    assert cli(*args) == {"imported":0}
    assert cli("lessons")[0]["retired"]
    with closing(review.db_open()) as db:
        review._queue_candidate(db, "cloud:one", "Check unit rounding", "b"*16)
        with patch.object(cloud, "request", side_effect=OSError("offline")):
            queued = review.feedback(db, "cloud:one", "b"*16, "verified", "Second rounding test passed", publish=True)
        assert queued["status"] == "pending"
    device("A")
    with closing(review.db_open()) as db:
        cloud.sync_lessons(db, "one")
        assert not review.review_memory.guidance(db, "cloud:one")[0]
        assert lesson in {x["text"] for x in review.memory_activity(db, "cloud:one")["retired"]}
        assert lesson not in prompt()
        db.execute("INSERT INTO candidates(project,origin,lesson) VALUES(?,?,?)",
                   ("cloud:one", "a"*16, "Check unit rounding"))
        review.feedback(db, "cloud:one", "a"*16, "verified", "Rounding test passed", publish=True)
        cloud.sync_lessons(db, "one")
        cloud.sync_lessons(db, "one")
    assert cloud.request("one", "bank") == [dict(text="Check unit rounding")]
    first = next(x for x in cli("lessons") if x["text"] == "Check unit rounding")
    cli("retire", str(first["number"]))
    retired_note = next(x for x in cli("lessons") if x["text"] == lesson)
    cli("restore", str(retired_note["number"]))
    device("B")
    assert cloud.request("two", "bank") == [dict(text=lesson)]
    with closing(review.db_open()) as db:
        cloud.sync_lessons(db, "one")
        cloud.sync_lessons(db, "one")
        assert not review.memory_activity(db, "cloud:one")["pending"]
        assert "Check unit rounding" not in review.project_lessons(db, "cloud:one")
    records, _ = cloud.split_notes("one")
    assert "b"*16 not in records
    assert records["a"*16][0] == 1
    refreshed = prompt()
    assert lesson in refreshed and "Check unit rounding" not in refreshed
    synced = [x for x in cli("lessons") if x["text"] == "Check unit rounding"]
    assert len(synced) == 1 and synced[0]["retired"]
    assert cli("lessons", project="two") == []
    assert cloud.request("two", "bank") == [dict(text=lesson)]
    cli("restore", str(synced[0]["number"]))
    assert "Check unit rounding" in prompt()
    with closing(review.db_open()) as db:
        cloud.sync_lessons(db, "one")
    device("A")
    with closing(review.db_open()) as db:
        cloud.sync_lessons(db, "one")
        assert "Check unit rounding" in review.project_lessons(db, "cloud:one")
    cli("retire", str(first["number"]))
    assert all(x["retired"] for x in cli("lessons") if x["text"] == "Check unit rounding")
    def reconcile(name):
        device(name)
        with closing(review.db_open()) as db:
            cloud.sync_lessons(db, "one")
        return next(x for x in cli("lessons") if x["text"] == "Check unit rounding")
    cli("restore", str(reconcile("A")["number"]))
    assert not reconcile("A")["retired"] and not reconcile("B")["retired"]
    cli("retire", str(synced[0]["number"]))
    assert reconcile("B")["retired"] and reconcile("A")["retired"]
    device("B")
    with closing(review.db_open()) as db:
        key = review._queue_candidate(db, "cloud:two", "Check unit rounding")["id"]
        duplicate = review.feedback(db, "cloud:two", key, "verified", "Decimal fixture passed.", publish=True)
        assert duplicate == dict(status="duplicate", sync="complete")
        assert not review.memory_activity(db, "cloud:two")["pending"]
        assert cloud.load_bank(db, "two")
        assert "Check unit rounding" not in review.project_lessons(db, "cloud:two")
        assert lesson in review.project_lessons(db, "cloud:two")
        assert not cli("notes", project="two")
    copies = [x for x in cli("activity", "--include-d1")["catalog"] if x["text"] == "Check unit rounding"]
    assert len(copies) == 1 and copies[0]["status"] == "retired"
    from infertrim_router import MODELS
    before = cli("budget")
    for alias, model in MODELS.items():
        output = model.max_output_tokens
        reserve = model.cost_units(16384 + 1000, output, long_context=True)
        path = "reserve-output/" + review.e.fingerprint(alias)[:16]
        body = dict(round=1, digest=review.e.fingerprint(alias), version=0, model=alias,
                    role="develop", ceiling=500000000, max_output_tokens=output, bytes=1000)
        try:
            cloud.request("one", path, dict(body, expected_reserve=reserve + 1))
        except cloud.ReservationConflict as exc:
            assert "pricing changed" in str(exc)
        else:
            raise AssertionError(f"Accepted mismatched {alias} pricing")
        assert cli("budget")["held_usd"] == before["held_usd"]
        assert cloud.request("one", path, dict(body, expected_reserve=reserve)) == {"reserve": reserve}
        before = cli("budget")
    print("Shared workflow passed")
    print("Verified D1 memory")
