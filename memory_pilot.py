"""Paired historical repairs. Keep raw edits private for manual review."""
import argparse
import asyncio
from contextlib import closing
from decimal import Decimal
import json
import os
from pathlib import Path
import time
from statistics import median

import coding_pilot as pilot
from history_cases import fixtures


LESSONS = {
    "99c1402": "For topic eligibility, normalize compound names as whole words before deduplication. "
               "Repeating a name must not create extra evidence.",
    "9c05876": "Determine independent topic support from the question alone. A file path or "
               "check description can affect rank but cannot rescue a suppressed partial match.",
}
ARMS = (("terra", False), ("sol", False), ("terra", True))


async def collect(path):
    import review
    import review_mcp
    with path.open("x", encoding="utf8") as out:
        root = path.resolve().with_suffix(".private")
        root.mkdir()
        os.environ["REVIEW_HOME"] = str(root / "state")
        for index, (case, (question, files)) in enumerate(pilot.CASES.items()):
            for name, source in files.items():
                (root / name).write_text(source, encoding="utf8", newline="\n")
            for model, memory in reversed(ARMS) if index else ARMS:
                project = f"{case}-{model}-{int(memory)}"
                print("Starting", project, flush=True)
                if memory:
                    with closing(review.db_open()) as db:
                        db.execute("""INSERT INTO lessons(project,domain,shared,origin,text,basis,evidence)
                            VALUES(?,'engineering',0,'fixture',?,'test','Historical pilot')""",
                            ("mcp:"+project, LESSONS[case]))
                server = review_mcp.build_server(root, project, memory=memory, limits=(310000000,)*3)
                params = dict(task=question+pilot.SUFFIX, files=list(files), model=model, action="implement")
                start = time.perf_counter()
                reply = (await server.call_tool("delegate", params))[1]
                elapsed = time.perf_counter()-start
                if reply.get("model") != model or reply.get("reused"):
                    raise RuntimeError(reply.get("reason", "Unexpected execution"))
                row = dict(case=case, digest=pilot.fingerprint(case), model=model, memory=memory,
                           edits=reply["result"]["edits"], usage=reply["usage"], usd=reply["spent_usd"],
                           seconds=elapsed)
                print(json.dumps(row), file=out, flush=True)
                print(project, row["usd"], flush=True)


def report(rows):
    trials = {(r["case"], r["model"], r["memory"]): r for r in rows}
    expected = {(case, *arm) for case in LESSONS for arm in ARMS}
    if len(rows) != len(expected) or set(trials) != expected:
        raise ValueError("Incomplete or duplicate trials")
    for model, memory in ARMS:
        for retry in ([False, True] if model == "terra" else [False]):
            costs, times, failed = [], [], []
            for case in LESSONS:
                attempts = [trials[case, model, memory]]
                if retry and attempts[0]["status"] != "passed":
                    attempts.append(trials[case, "sol", False])
                if attempts[-1]["status"] != "passed":
                    failed.append(case)
                costs.extend(Decimal(str(a["usd"])) for a in attempts)
                times.append(sum(a["seconds"] for a in attempts))
            yield dict(model=model, memory=memory, retry=retry, failed=failed,
                       usd=str(sum(costs)), median_seconds=round(median(times), 3))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--collect", type=Path)
    mode.add_argument("--grade", type=Path)
    mode.add_argument("--report", type=Path)
    parser.add_argument("--reviewed-sha256")
    args = parser.parse_args()
    if args.report:
        rows = [json.loads(line) for line in args.report.read_bytes().splitlines()]
        for result in report(rows):
            print(json.dumps(result))
        raise SystemExit
    pilot.CASES = fixtures()
    if args.collect:
        asyncio.run(collect(args.collect))
    else:
        pilot.grade(args.grade.read_bytes(), args.reviewed_sha256)
