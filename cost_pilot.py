"""Compare direct Astra with three MCP paths on synthetic edits. Paid only with --live."""
import argparse
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
from statistics import median
import time
from unittest.mock import patch
import uuid

import engine
import review
from benchmark import JEV_INPUT_USD, MULTI, score_files


ARMS = ("direct", "router", "jev", "memory")
RULE = "For the gallery kiosk, rotate the display every 43 seconds. Staff displays rotate every 90 seconds."
CASES = {
    "explicit": ("Set the gallery kiosk rotation to 28 seconds for a demo. Leave staff unchanged.",
                 {"display.json": {"kiosk_seconds": 15, "staff_seconds": 90}}, {"display.json": {"kiosk_seconds": 28}}),
    "convention": ("Restore the gallery kiosk rotation interval to the project standard. Leave staff unchanged.",
                   {"display.json": {"kiosk_seconds": 15, "staff_seconds": 90}}, {"display.json": {"kiosk_seconds": 43}}),
    "timeout": MULTI[2],
    "quarter": MULTI[4],
}


def direct(root, task, files):
    spec = dict(role="develop", action="implement", task=task, files=files, learning=False,
                model="astra", max_output_tokens=engine.OUTPUT["astra"])
    payload, sources, _ = engine.prepare(root, spec, [])
    response = engine.send(payload, engine.reviewer_key(), uuid.uuid4().hex)
    return dict(model="astra", usage=response["usage"], spent_usd=engine.charge("astra", response)/review.UNIT,
                result=engine.parse(response, sources, set(), "implement", learning=False))


async def measure(root, name, arm, repeat):
    import review_mcp
    task, sources, target = CASES[name]
    for filename, content in sources.items():
        (root/filename).write_text(json.dumps(content, indent=2), encoding="utf8")
    project = f"{name}-{arm}-{repeat}"
    memory = arm == "memory"
    if memory:
        with closing(review.db_open()) as db:
            for text in (RULE, "The gallery thumbnail width is 320 pixels.", "Print jobs use 12 sheets per batch."):
                db.execute("""INSERT INTO lessons(project,domain,text,shared,basis)
                              VALUES(?,'engineering',?,0,'fixture')""", ("mcp:"+project, text))
    server = review_mcp.build_server(root, project, limits=(310000000,)*3, memory=memory,
                                     allow_jev=arm in ("jev", "memory"), jev_lessons=memory)
    files = list(sources)
    start = time.perf_counter()
    if arm == "direct":
        result = direct(root, task, files)
    else:
        args = dict(action="implement", task=task, files=files, background=False)
        if arm == "jev":
            args["mode"] = "intelligent"
        result = (await server.call_tool("delegate", args))[1]
        if result.get("reused") or "result" not in result:
            raise ValueError("Expected a fresh completed delegation")
    attempts = []
    for attempt in range(2):
        route = result.get("routing") or {}
        passed = score_files(sources, result["result"]["edits"], target)
        attempts.append(dict(model=result["model"], passed=passed, openai_usd=result["spent_usd"],
                             inputs=result["usage"]["input_tokens"], outputs=result["usage"]["output_tokens"],
                             jev_tokens=route.get("input_tokens", 0), selected=route.get("lesson_index"),
                             elapsed=round(time.perf_counter()-start, 3)))
        if passed or attempt:
            break
        clarification = RULE if name == "convention" else "Recheck all constraints and unchanged fields."
        result = direct(root, task+" The previous proposal failed validation. "+clarification, files)
    return dict(case=name, arm=arm, repeat=repeat, attempts=attempts)


async def collect(path):
    root = path.with_suffix(".private").resolve()
    root.mkdir()
    with path.open("x", encoding="utf8") as out, patch.dict(os.environ, REVIEW_HOME=str(root)):
        for repeat in range(2):
            for i, name in enumerate(CASES):
                offset = (i + repeat*2) % len(ARMS)
                for arm in ARMS[offset:] + ARMS[:offset]:
                    row = await measure(root, name, arm, repeat)
                    print(json.dumps(row), file=out, flush=True)
                    print(name, arm, row["attempts"][-1]["passed"], flush=True)


def summarize(runs):
    calls = [a for run in runs for a in run]
    jev = sum(a["jev_tokens"] for a in calls)
    usd = sum(a["openai_usd"] for a in calls) + float(jev * JEV_INPUT_USD)
    return dict(first=sum(run[0]["passed"] for run in runs), final=sum(run[-1]["passed"] for run in runs),
                rework=len(calls)-len(runs), usd=round(usd, 8), jev_tokens=jev,
                inputs=sum(a["inputs"] for a in calls), outputs=sum(a["outputs"] for a in calls),
                median_seconds=round(median(run[-1]["elapsed"] for run in runs), 3))


def report(rows):
    expected = {(case, arm, n) for case in CASES for arm in ARMS for n in range(2)}
    if len(rows) != len(expected) or {(r["case"], r["arm"], r["repeat"]) for r in rows} != expected:
        raise ValueError("Incomplete or duplicate measurements")
    for row in rows:
        attempts = row["attempts"]
        if len(attempts) not in (1, 2) or attempts[0]["passed"] != (len(attempts) == 1):
            raise ValueError("Expected one correction for each failed first attempt")
        if (row["arm"] in ("jev", "memory")) != bool(attempts[0]["jev_tokens"]):
            raise ValueError("Unexpected classifier accounting")
    result = {}
    for arm in ARMS:
        group = [r for r in rows if r["arm"] == arm]
        totals = summarize([r["attempts"] for r in group])
        totals["self_contained_usd"] = summarize([r["attempts"] for r in group if r["case"] != "convention"])["usd"]
        totals["by_repeat_usd"] = [summarize([r["attempts"] for r in group if r["repeat"] == n])["usd"]
                                   for n in range(2)]
        result[arm] = totals
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.live:
        asyncio.run(collect(args.path))
    print(json.dumps(report([json.loads(line) for line in args.path.read_bytes().splitlines()]), indent=2))
