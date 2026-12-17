"""Compare a missing convention with stored and inline context on synthetic JSON."""
import argparse
import asyncio
from contextlib import closing
from decimal import Decimal
import json
import os
from pathlib import Path
from statistics import median
import time

import review
from benchmark import score

SOURCE = {"page_size": 10, "rows": 20, "tabs": 2}
RULES = ("The catalog service permits at most 43 items per page.",
         "The legacy queue accepts at most 37 records per import batch.")
TASKS = [
    ("Set page_size to the largest size supported by our catalog service.", "page_size", 43),
    ("Set rows to the maximum batch size our import queue accepts.", "rows", 37),
    ("Set tabs to four.", "tabs", 4),
]
ARMS = ("plain", "memory", "inline")


async def collect(path, reverse=False):
    import review_mcp
    root = path.resolve().with_suffix(".private")
    root.mkdir()
    os.environ["REVIEW_HOME"] = str(root / "state")
    (root / "settings.json").write_text(json.dumps(SOURCE, indent=2))
    with path.open("x", encoding="utf8") as out:
        order = -1 if reverse else 1
        for i, (task, key, value) in list(enumerate(TASKS))[::order]:
            for arm in (ARMS[i:] + ARMS[:i])[::order]:
                project = f"convention-{key}-{arm}"
                if arm == "memory":
                    with closing(review.db_open()) as db:
                        db.executemany("""INSERT INTO lessons(project,domain,shared,origin,text,basis,evidence)
                            VALUES(?,'engineering',0,?,?,'test','Fictional convention')""",
                            [("mcp:"+project, str(n), rule) for n, rule in enumerate(RULES)])
                server = review_mcp.build_server(root, project, memory=arm=="memory", limits=(250000000,)*3)
                question = task + " Change only this setting. Do not guess missing requirements."
                if arm == "inline":
                    question += " " + " ".join(RULES)
                params = dict(task=question, files=["settings.json"], action="implement", model="sol")
                start = time.perf_counter()
                result = (await server.call_tool("delegate", params))[1]
                seconds = time.perf_counter()-start
                if result.get("model") != "sol" or result.get("reused"):
                    raise RuntimeError("Expected a fresh Sol proposal")
                edits = result["result"]["edits"]
                passed = all(e["source"]=="settings.json" for e in edits) and score(edits, {key:value}, SOURCE)
                row = dict(task=key, arm=arm, passed=passed, proposed=bool(edits),
                           usd=result["spent_usd"], seconds=seconds, usage=result["usage"])
                print(json.dumps(row), file=out, flush=True)
                print(key, arm, passed, row["usd"], flush=True)


def report(rows):
    attempts = {(r["task"],r["arm"]): r for r in rows}
    if len(attempts)!=len(rows) or set(attempts)!={(k,a) for _,k,_ in TASKS for a in ARMS}:
        raise ValueError("Missing or duplicate observations")
    for policy in (*ARMS, "plain-then-inline"):
        billed, times, passed = [], [], 0
        for _, key, _ in TASKS:
            trial = [attempts[key, policy.split("-")[0]]]
            if policy == "plain-then-inline" and not trial[0]["passed"]:
                trial.append(attempts[key,"inline"])
            billed.extend(trial)
            times.append(sum(r["seconds"] for r in trial))
            passed += trial[-1]["passed"]
        yield dict(policy=policy, passed=passed, calls=len(billed),
                   usd=str(sum(Decimal(str(r["usd"])) for r in billed)), median_seconds=round(median(times),2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--collect", type=Path)
    mode.add_argument("--report", type=Path)
    parser.add_argument("--reverse", action="store_true", help="Collect in reverse request order")
    args = parser.parse_args()
    if args.collect:
        asyncio.run(collect(args.collect, args.reverse))
    else:
        for result in report([json.loads(line) for line in args.report.read_bytes().splitlines()]):
            print(json.dumps(result))
