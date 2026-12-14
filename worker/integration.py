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
    out=folder/"export.jsonl"
    cli("export",str(out))
    text=out.read_text()
    assert all(x not in text for x in ("local-only-task","source-only-marker",os.environ["TEST_B"]))
    assert {json.loads(line)["project"] for line in text.splitlines()}=={"one"}
    assert not any(row["id"]==key for row in cli("history",project="two"))
    print("Shared workflow passed")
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
    print("Verified local archive", receipt, len(preview["cases"]))
