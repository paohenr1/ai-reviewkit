"""Local capture and reuse experiment. Only the collect command makes paid calls."""
import argparse
import asyncio
import json
import os
import re
from pathlib import Path
import time
import sqlite3
from contextlib import closing
from review_memory import topic_terms

from benchmark import score
from convention_pilot import RULES, SOURCE


INCIDENTS = {
    "page_size": ("Catalog sync started dropping items after we raised page_size to 80. "
                  "We verified the service rejects larger pages instead of truncating them. "
                  + RULES[0], 43),
    "rows": ("The import worker loses batches after the increase to 80 rows. "
             "We confirmed the queue rejects oversized batches in full. " + RULES[1], 37),
}
REQUESTS = {
    "page_size": ("Configure the mobile catalog client to request the largest supported page_size.", 43),
    "rows": ("Configure the new nightly importer to submit the maximum supported rows per queue batch.", 37),
    "tabs": ("Set tabs to four.", 4),
}


def correct(filename, source, edits, key, value):
    return all(e["source"] == filename for e in edits) and score(edits, {key:value}, source)


def supported(key, candidate):
    words = ("catalog", "page") if key == "page_size" else ("queue", "batch")
    return (set(re.findall(r"\d+", candidate)) == {str(INCIDENTS[key][1])}
            and all(word in candidate.lower() for word in words))


async def collect(path, guided):
    import review_mcp
    root = path.resolve().with_suffix(".private")
    root.mkdir()
    os.environ["REVIEW_HOME"] = str(root / "state")
    with path.open("x", encoding="utf8") as out:
        for phase, tasks in (("capture", INCIDENTS), ("reuse", REQUESTS)):
            for key, (task, value) in tasks.items():
                capture = phase == "capture"
                filename = f"{phase}-{key}.json"
                source = dict(SOURCE)
                if capture:
                    source[key] = 80
                    task += f" Correct {key} to the maximum accepted value."
                (root / filename).write_text(json.dumps(source, indent=2))
                task += " Change only this setting. Do not guess missing requirements."
                for memory in ([False, True] if key == "page_size" else [True, False]):
                    if guided and not memory:
                        continue
                    server = review_mcp.build_server(root, "learning", memory=memory, limits=(250000000,)*3)
                    guidance = (" If the incident establishes a durable project constraint that would "
                                "prevent recurrence, preserve the component, units and exact verified "
                                "limit in the lesson field. Omit transient values and guesses.")
                    params = dict(task=task + (guidance if guided and capture else ""),
                                  files=[filename], action="implement", model="sol")
                    start = time.perf_counter()
                    result = (await server.call_tool("delegate", params))[1]
                    if result.get("model") != "sol" or result.get("reused"):
                        raise RuntimeError("Expected an independent Sol attempt")
                    passed = correct(filename, source, result["result"]["edits"], key, value)
                    candidate = result.get("candidate")
                    status = "none"
                    if capture and memory and candidate:
                        # Fixture-only gate. An edit alone cannot verify a lesson.
                        print(key, candidate, flush=True)
                        verified = passed and supported(key, candidate)
                        feedback = dict(id=result["id"], outcome="verified" if verified else "rejected",
                                        verification=f"Fixture confirms {key} limit {value}. Exact JSON edit passed."
                                        if verified else "")
                        status = (await server.call_tool("feedback", feedback))[1]["status"]
                    row = dict(phase=phase, key=key, memory=memory, passed=passed,
                               candidate=bool(candidate), feedback=status, usd=result["spent_usd"],
                               seconds=time.perf_counter()-start, usage=result["usage"])
                    print(json.dumps(row), file=out, flush=True)
                    print(phase, key, memory, passed, status, flush=True)


async def selective(path, ledger):
    """Replay only the two inspected synthetic lessons, using isolated projects."""
    import review_mcp
    import review
    with closing(sqlite3.connect(ledger.as_uri()+"?mode=ro", uri=True)) as db:
        lessons = [text for text, in db.execute("SELECT text FROM lessons ORDER BY id")]
    if len(lessons) != 2 or not all(supported(k, t) for k,t in zip(INCIDENTS, lessons)):
        raise ValueError("Expected both inspected synthetic lessons")
    root = path.resolve().with_suffix(".private")
    root.mkdir()
    os.environ["REVIEW_HOME"] = str(root / "state")
    with path.open("x", encoding="utf8") as out:
        for name, (task, value) in {**REQUESTS, "explicit": (
            "Configure the new nightly importer to submit the maximum supported rows per legacy queue batch.", 37),
            "explicit_field": ("Set the nightly importer's rows setting to the maximum supported batch size of the legacy queue.", 37)}.items():
            key = "rows" if name.startswith("explicit") else name
            filename = f"reuse-{key}.json"
            (root / filename).write_text(json.dumps(SOURCE, indent=2))
            selected = [t for t in lessons if len(topic_terms(task) & topic_terms(t)) >= 2]
            with closing(review.db_open()) as db:
                db.executemany("""INSERT INTO lessons(project,domain,shared,origin,text,basis,evidence)
                    VALUES(?,'engineering',0,?,?,'test','Synthetic replay')""",
                    [("mcp:"+name,str(n),t) for n,t in enumerate(selected)])
            server = review_mcp.build_server(root,name,memory=True,limits=(250000000,)*3)
            question = task + " Change only this setting. Do not guess missing requirements."
            result = (await server.call_tool("delegate",dict(task=question, files=[filename],
                                                             action="implement", model="sol")))[1]
            passed = correct(filename,SOURCE,result["result"]["edits"],key,value)
            print(json.dumps(dict(key=name, included=len(selected), passed=passed,
                                  usd=result["spent_usd"], usage=result["usage"])), file=out, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", required=True, type=Path)
    parser.add_argument("--guided", action="store_true")
    parser.add_argument("--select-from", type=Path)
    args = parser.parse_args()
    if args.select_from:
        asyncio.run(selective(args.collect, args.select_from.resolve()))
    else:
        asyncio.run(collect(args.collect, args.guided))
