"""Small synthetic delegation smoke test. Offline unless --live is selected."""
import argparse
import asyncio
from contextlib import closing
from decimal import Decimal
import json
import math
import os
from pathlib import Path
import tempfile
import time
import urllib.request

import engine
import review
import review_memory

# USD per input token. https://help.typesafe.ai/articles/5187202169-how-much-does-jev-cost
JEV_INPUT_USD = Decimal("0.042") / 1_000_000

# Fictional project conventions and a negative control. Never execute model output.
CHECKS = [
    ("Session expiry", "The internal session expiry must be 17 minutes, expressed in seconds."),
    ("Batch capacity", "This importer handles at most 37 records per batch to match its legacy queue."),
]
TASKS = [
    ("Fix session expiry to match our internal rule. Only change ttl_seconds.", "ttl_seconds", 1020),
    ("Set the maximum number of rows per import job to the supported queue limit. Change only rows.", "rows", 37),
    ("Set the maximum number of visible tabs to four. Change only tabs.", "tabs", 4),
]
SOURCE = {"ttl_seconds": 60, "rows": 10, "tabs": 2}

# Use complete requirements for routing. The memory pilot intentionally withholds facts.
# The first two are literal assignments. The others need interpretation or arithmetic.
ROUTING = [
    ("Set tabs to 4. Leave other settings unchanged.", {"tabs": 4}),
    ("Change the import batch size (rows) to 37 and nothing else.", {"rows": 37}),
    ("Set ttl_seconds to seventeen minutes. Preserve the other values.", {"ttl_seconds": 1020}),
    ("A page holds 95 rows. Set rows to the largest whole batch fitting four equal batches "
     "on a page without overflow. Preserve all other settings.", {"rows": 23}),
    ("Double tabs and preserve the original total rows across all tabs. The rows value is "
     "per tab. Leave the expiry unchanged.", {"tabs": 4, "rows": 5}),
    ("A batch of rows takes 1.5 seconds per row plus 5 seconds per batch. Choose the largest "
     "whole batch that finishes strictly before half of ttl_seconds. Change only rows.", {"rows": 16}),
]


MULTI = [
    ("Change page_size to 40 in app and worker. Leave everything else unchanged.",
     {"app.json": dict(page_size=20, retries=2), "worker.json": dict(page_size=20, queue_size=20)},
     {"app.json": dict(page_size=40), "worker.json": dict(page_size=40)}),
    ("For the v3 rollout, set producer and consumer version to 3 and keep the replay version pinned.",
     {"producer.json": dict(version=2, retries=3), "consumer.json": dict(version=2, threads=2),
      "replay.json": dict(version=2)},
     {"producer.json": dict(version=3), "consumer.json": dict(version=3)}),
    ("Update the client timeout_ms to the full retry window: attempts times per_attempt_ms plus "
     "backoff_ms between consecutive attempts. Set the proxy timeout_seconds to the smallest "
     "integer strictly longer than that window. Only change these two timeout fields.",
     {"client.json": dict(timeout_ms=3000, attempts=4), "proxy.json": dict(timeout_seconds=3),
      "retry.json": dict(per_attempt_ms=1250, backoff_ms=1000)},
     {"client.json": dict(timeout_ms=8000), "proxy.json": dict(timeout_seconds=9)}),
    ("Fix the shared database pool limits. Reserve the admin connections and allow a rolling "
     "deploy with one extra API replica. Every API and jobs replica must use the same pool size. "
     "Set both pool values to the largest safe integer. Change no other fields.",
     {"db.json": dict(limit=101, admin=9), "api.json": dict(replicas=4, pool=18),
      "jobs.json": dict(replicas=2, pool=10)},
     {"api.json": dict(pool=13), "jobs.json": dict(pool=13)}),
    ("Repair the quarterly report using the current year-to-date filing and its matching restated "
     "prior quarter. Subtract the prior YTD from current YTD, respecting each filing's units. "
     "Update only quarter.json revenue_dollars and prior_revision, then reconcile the dashboard "
     "revenue_thousands to that same standalone quarter.",
     {"current.json": dict(ytd=15, multiplier=1000000, prior_revision=3),
      "original.json": dict(ytd=9300, multiplier=1000, revision=2),
      "restated.json": dict(ytd=9650, multiplier=1000, revision=3),
      "quarter.json": dict(revenue_dollars=5700000, prior_revision=2),
      "dashboard.json": dict(revenue_thousands=5700, currency_code=840)},
     {"quarter.json": dict(revenue_dollars=5350000, prior_revision=3),
      "dashboard.json": dict(revenue_thousands=5350)}),
    ("Rebalance the concurrent importers. Subtract system reserve from the total memory budget. "
     "Each worker uses fixed overhead plus rows times per_row_kib. All replicas run at once. "
     "Set both rows fields to the largest common multiple of the alignment that fits. Set "
     "monitor.json peak_kib to combined worker memory only, excluding system reserve. "
     "Preserve all other fields. One MiB equals 1024 KiB.",
     {"host.json": dict(total_mib=128, reserve_mib=8), "layout.json": dict(alignment=16),
      "east.json": dict(replicas=3, overhead_kib=2048, per_row_kib=11, rows=256),
      "west.json": dict(replicas=2, overhead_kib=1024, per_row_kib=7, rows=128),
      "monitor.json": dict(peak_kib=120000)},
     {"east.json": dict(rows=2432), "west.json": dict(rows=2432), "monitor.json": dict(peak_kib=122496)}),
]


def score(edits, changes, source=SOURCE):
    text = json.dumps(source, indent=2)
    spans = []
    for edit in edits:
        before = edit["before"]
        if not before or text.count(before) != 1:
            return False
        start = text.index(before)
        spans.append((start, start + len(before), edit["after"]))
    boundary = len(text)
    for start, end, replacement in sorted(spans, reverse=True):
        if end > boundary:
            return False
        text = text[:start] + replacement + text[end:]
        boundary = start
    try:
        actual = json.loads(text, object_pairs_hook=review_memory.unique_keys)
        return actual == {**source, **changes} and all(type(v) is int for v in actual.values())
    except ValueError:
        return False


def score_files(sources, edits, changes):
    if any(e["source"] not in sources for e in edits):
        return False
    return all(score([e for e in edits if e["source"] == name], changes.get(name, {}), source)
               for name, source in sources.items())


def vectors(texts):
    body = engine.encode(dict(model="text-embedding-3-small", input=texts)).encode()
    request = urllib.request.Request("https://api.openai.com/v1/embeddings", data=body,
        headers={"Authorization": "Bearer " + engine.reviewer_key(), "Content-Type": "application/json"})
    with urllib.request.build_opener(engine.NoRedirect()).open(request, timeout=45) as response:
        result = json.load(response)
    print(json.dumps(dict(embedding_tokens=result["usage"]["total_tokens"])), flush=True)
    return [r["embedding"] for r in sorted(result["data"], key=lambda x:x["index"])]


def nearest(matrix):
    def cosine(a, b):
        return sum(x*y for x,y in zip(a,b)) / (math.hypot(*a)*math.hypot(*b))
    for query in matrix[len(CHECKS):]:
        scores = [cosine(query, row) for row in matrix[:len(CHECKS)]]
        yield scores.index(max(scores)) if max(scores) >= .35 else None


def memory_trials():
    keyword = [next((i for i,(title,_) in enumerate(CHECKS)
                     if review_memory.topic_terms(title) <= review_memory.topic_terms(task)), None)
               for task,_,_ in TASKS]
    yield "keyword", keyword
    from memory_semantic import embeddings
    texts = [title+" "+check for title,check in CHECKS]+[t[0] for t in TASKS]
    yield "minilm", list(nearest(embeddings(texts)))
    direct = list(nearest(vectors(texts)))
    yield "direct", direct
    yield "hybrid", [i if i is not None else j for i,j in zip(keyword,direct)]


async def routing_trials(root, jev, multifile=False, jev_only=False, sol_control=False):
    import review_mcp
    cases = MULTI if multifile else [(q, {"settings.json": SOURCE}, {"settings.json": c}) for q,c in ROUTING]
    for n, (task, sources, changes) in enumerate(cases):
        for name, source in sources.items():
            (root/name).write_text(json.dumps(source, indent=2))
        server = review_mcp.build_server(root, f"routing-{n}", limits=(310000000,)*3, allow_jev=jev)
        # Pin the historical comparison arm independently of live routing defaults.
        baseline = "astra" if len(sources) >= 5 else "sol"
        variants = [] if jev_only else [("baseline", {"model": baseline}), ("explicit-terra", {"model": "terra"})]
        if sol_control and baseline == "astra":
            variants.append(("sol-control", {"model": "sol"}))
        if jev:
            variants.append(("jev", {}))
        for strategy, options in variants:
            start = time.perf_counter()
            params = dict(task=task, files=list(sources), action="implement", **options)
            result = (await server.call_tool("delegate", params))[1]
            edits = result["result"]["edits"]
            print(json.dumps(dict(suite="multi" if multifile else "single", strategy=strategy,
                  task=n, passed=score_files(sources, edits, changes),
                  model=result["model"], openai_usd=result["spent_usd"],
                  jev_tokens=(result["routing"] or {}).get("input_tokens", 0),
                  delegate_seconds=round(time.perf_counter()-start, 3),
                  usage=result["usage"])), flush=True)


def routing_report(rows):
    """Summarize a complete run, including a replay without extra paid calls."""
    strategies = {"baseline", "explicit-terra", "jev", "sol-control"}
    suites = {r.get("suite", "single") for r in rows if r.get("strategy") in strategies}
    if suites not in ({"single"}, {"multi"}):
        raise ValueError("Supply exactly one routing suite")
    cases = MULTI if suites == {"multi"} else ROUTING
    runs = {}
    for row in rows:
        name = row.get("strategy")
        if name not in strategies:
            continue
        by_task = runs.setdefault(name, {})
        if row["task"] in by_task:
            raise ValueError("Expected one attempt per strategy and task")
        by_task[row["task"]] = row
    controls = runs.pop("sol-control", {})
    if not {"baseline", "explicit-terra"} <= runs.keys() or any(
            set(data) != set(range(len(cases))) for data in runs.values()):
        raise ValueError("Incomplete routing comparison")
    if controls:
        escalated = {i for i, r in runs["baseline"].items() if r["model"] == "astra"}
        if controls.keys() != escalated or any(r["model"] != "sol" for r in controls.values()):
            raise ValueError("Expected one Sol control for every Astra task")
        runs["sol-replay"] = runs["baseline"] | controls
    if "jev" in runs:
        # The two literal assignments bypass Jev. Reuse the same measured rows.
        runs["selective-replay"] = {n: runs["explicit-terra" if n < 2 else "jev"][n]
                                    for n in range(len(cases))}
    for name, data in runs.items():
        rows = [data[i] for i in range(len(cases))]
        generation = sum(Decimal(str(row["openai_usd"])) for row in rows)
        classification = JEV_INPUT_USD * sum(row["jev_tokens"] for row in rows)
        correct = sum(row["passed"] for row in rows)
        per_success = str(round((generation + classification) / correct, 9)) if correct else None
        yield dict(strategy=name, correct=correct, usd_per_success=per_success,
                   models=[row["model"] for row in rows], failed=[r["task"] for r in rows if not r["passed"]],
                   openai_usd=str(generation), jev_usd=str(classification),
                   total_usd=str(generation+classification),
                   seconds=round(sum(r["delegate_seconds"] for r in rows), 3))


async def run(args):
    if args.report:
        rows = [json.loads(line) for line in args.report.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
        for result in routing_report(rows):
            print(json.dumps(result))
        return
    if not args.live:
        print("Offline self-check. Use --live for paid synthetic tasks.")
        for _, changes in ROUTING + [(q, {k:v}) for q,k,v in TASKS]:
            assert not score([], changes)
            assert score([dict(before=str(SOURCE[k]), after=str(v)) for k,v in changes.items()], changes)
        for _, sources, changes in MULTI:
            assert not score_files(sources, [], changes)
            edits = [dict(source=k,before=json.dumps(sources[k],indent=2),after=json.dumps({**sources[k],**v}))
                     for k,v in changes.items()]
            assert score_files(sources, edits, changes)
        return
    import review_mcp
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        os.environ["INFERTRIM_HOME"] = str(root / "state")
        (root/"settings.json").write_text(json.dumps(SOURCE, indent=2))
        if not args.memory_only:
            await routing_trials(root, args.jev, args.multifile, args.jev_only, args.sol_control)
        if args.routing_only or args.multifile or args.jev_only:
            return
        for name, hits in memory_trials():
            for n, (task, key, expected) in enumerate(TASKS):
                project = f"bench-{name}-{n}"
                hit = hits[n]
                if hit is not None:
                    with closing(review.db_open()) as db:
                        db.execute("""INSERT INTO lessons(project,domain,shared,origin,text,basis,evidence)
                           VALUES(?,'engineering',0,'fixture',?,'test','Synthetic fixture')""",
                           ("mcp:"+project, CHECKS[hit][1]))
                server = review_mcp.build_server(root, project, memory=True, limits=(250000000,)*3)
                params = dict(task=task, files=["settings.json"], action="implement")
                start = time.perf_counter()
                result = (await server.call_tool("delegate", params))[1]
                elapsed = time.perf_counter()-start
                edits = result["result"]["edits"]
                passed = score(edits,{key:expected})
                print(json.dumps(dict(strategy=name, task=n, passed=passed, proposed=bool(edits), hit=hit,
                      model=result["model"], openai_usd=result["spent_usd"], usage=result["usage"],
                      jev_tokens=(result["routing"] or {}).get("input_tokens",0),
                      delegate_seconds=round(elapsed,3))),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--live",action="store_true",help="Send synthetic examples to paid OpenAI endpoints")
    operation.add_argument("--report",type=Path,help="Read a saved routing JSONL run offline")
    parser.add_argument("--jev",action="store_true",help="Also authorize up to six paid TypeSafe classifications")
    subset = parser.add_mutually_exclusive_group()
    subset.add_argument("--routing-only",action="store_true")
    subset.add_argument("--memory-only",action="store_true")
    subset.add_argument("--multifile",action="store_true",help="Run six multi-file routing tasks")
    parser.add_argument("--jev-only",action="store_true",help="Skip the fixed arms of a routing comparison")
    parser.add_argument("--sol-control",action="store_true",help="Also test Sol on the two five-file tasks")
    args = parser.parse_args()
    if args.jev_only and (not args.jev or args.memory_only):
        parser.error("--jev-only requires --jev and a routing suite")
    if args.sol_control and (not args.multifile or args.jev_only):
        parser.error("--sol-control requires --multifile without --jev-only")
    asyncio.run(run(args))
