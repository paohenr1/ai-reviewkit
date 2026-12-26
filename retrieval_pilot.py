"""Synthetic retrieval and paired downstream proposals. No production records."""
import argparse
import asyncio
from contextlib import closing
import json
import math
import os
from pathlib import Path
import time
from decimal import Decimal
from statistics import median

from benchmark import vectors, score_files
from review_memory import topic_terms


BACKGROUND = """CSV reports use a semicolon delimiter.
Mobile layouts collapse the navigation below 720 pixels.
Editor previews use a 12 point font.
Public page titles are limited to 54 characters.
Dashboard summaries group counts by calendar month.
Archived exports remain downloadable for 14 days.
Nightly import jobs start at 03:00 UTC.
Invoice numbers must retain leading zeros.
Order history pages show 25 results.
Kiosks refresh the catalog every 90 minutes.
Audit records use UTC timestamps.
Checkout receipts include the discount amount.
Search suggestions are limited to eight items.
Event names use lower case dotted identifiers.
Reports preserve the source currency.
Offline drafts sync when connectivity returns.
Email notifications are batched hourly.
Uploaded thumbnails use a 320 pixel width.
Bulk edits are capped at 61 records.
Dashboard charts use the accessible palette.
Preview builds use sample accounts only.
Shipping addresses require a country code.
Monthly statements exclude cancelled orders.""".splitlines()

# Lessons, two requests with independently specified answers, and an unrelated control.
NEW = {
    "library": (
        ["Library patrons can borrow at most 13 physical books simultaneously.",
         "Digital loans expire after 19 days. This duration applies only to ebooks."],
        [("Set the library book borrowing limit for physical copies.", 13),
         ("How many days may a reader keep an electronic title? Set that duration.", 19),
         ("Set the library book cover preview width to 72 pixels.", 72)]),
    "studio": (
        ["Studio audio exports use a sample rate of 48000 Hz for partner delivery.",
         "The animation delivery contract requires 27 frames per second."],
        [("Set the studio audio sample rate in Hz for partner delivery.", 48000),
         ("Set the required FPS for the animated film handoff.", 27),
         ("Set the audio preview volume to 45 percent.", 45)]),
    "transit": (
        ["A bus transfer ticket stays valid for 83 minutes from validation.",
         "Commuter rail passes cover 16 journeys before renewal."],
        [("Set the bus transfer validity period in minutes.", 83),
         ("Set how many train trips a season card includes.", 16),
         ("Set the bus ticket receipt width to 58 millimeters.", 58)]),
}


def fixtures():
    # Only the five verified development rules and their paired queries are needed.
    yield 'mobile', [
        'For restart recovery, the project requires unsent editor drafts to survive but '
        'intentionally resets search filters. Recovery tests should distinguish these two '
        'behaviors.',
        *BACKGROUND,
    ], ['Diagnose why restarting the editor clears drafts.', 'Should editor search filters accept emoji?']
    yield 'museum', [
        'When choosing a lookup architecture, visitor kiosks need a local lookup path that works '
        'during outages, so live search cannot be their only path. The contract describes staff '
        'dashboards as reliably connected and does not extend the kiosk requirement to them.',
        *BACKGROUND,
    ], ['Plan visitor search for disconnected kiosks.', 'Plan staff dashboard typography.']
    yield 'events', [
        'When reviewing a rename, check whether it changes a published event field name for '
        'existing consumers. Those names are frozen by contract, but internal objects may be '
        'renamed.',
        *BACKGROUND,
    ], ['Review changes to public event field names.', 'Review event field value validation.']
    yield 'audit', [
        'When sharing code between audit exports and screen results, preserve input order for '
        'audit exports so they can be reconciled; screen results still sort alphabetically.',
        *BACKGROUND,
    ], ['Refactor the audit exports pipeline.', 'Should audit exports use compressed files?']
    yield 'shop', [
        'When changing checkout calculation order, apply discounts to eligible merchandise before'
        ' applying store credit. Gift card purchases are excluded from discounts. This order is '
        'required even when reversing it would leave the final total unchanged.',
        *BACKGROUND,
    ], ['Review how checkout combines discounts and store credit.', 'Can a customer refund merchandise?']
    for project, (facts, tasks) in NEW.items():
        yield project, facts + BACKGROUND, [q for q, _ in tasks]


def search(bank, query, matrix):
    words = topic_terms(query)
    overlap = [len(words & topic_terms(t)) for t in bank]
    best = overlap.index(max(overlap))
    keyword = best if overlap[best] >= 2 and overlap.count(overlap[best]) == 1 else None
    picks = dict(keyword=keyword)
    for name, index in matrix.items():
        a = index[query]
        scores = [sum(float(x)*float(y) for x,y in zip(a,index[t])) /
                  (math.hypot(*a)*math.hypot(*index[t])) for t in bank]
        top = scores.index(max(scores))
        picks[name] = top if scores[top] >= .35 else None
        picks["hybrid_"+name] = keyword if keyword is not None else picks[name]
    return picks


def retrieve(path):
    from memory_semantic import embeddings
    from random import Random
    data = list(fixtures())
    facts = list(dict.fromkeys(t for _,bank,_ in data for t in bank))
    queries = [q for _,_,tasks in data for q in tasks]
    texts = facts + queries
    matrices = {}
    with path.open("x") as out:
        for name, fn in (("local", embeddings), ("openai", vectors)):
            start = time.perf_counter()
            values = fn(texts)
            matrices[name] = dict(zip(texts, values, strict=True))
            print(name, len(facts), len(queries), time.perf_counter()-start)
        for project, bank, tasks in data:
            shuffled = bank.copy()
            Random(project).shuffle(shuffled)
            for i, query in enumerate(tasks):
                hits = search(shuffled, query, matrices)
                picks = {k:bank.index(shuffled[v]) if v is not None else None for k,v in hits.items()}
                print(json.dumps(dict(project=project, task=i, expected=i if i<len(tasks)-1 else None,
                                      picks=picks)), file=out)


async def downstream(rows, path, controls=False, projects=NEW):
    import review
    import review_mcp
    root = path.resolve().with_suffix(".private")
    root.mkdir()
    os.environ["INFERTRIM_HOME"] = str(root/"state")
    source = {"value": 0, "enabled": 1}
    (root/"setting.json").write_text(json.dumps(source, indent=2))
    with path.open("x") as out:
        for n,r in enumerate(rows):
            project, i = r["project"], r["task"]
            if project not in projects or (controls and i != 2):
                continue
            facts, tasks = projects[project]
            query, answer = tasks[i]
            choices = list(dict.fromkeys([None, *r["picks"].values()]))
            for hit in choices[::-1] if bool(n%2) != controls else choices:
                name = f"{project}-{i}-{hit}"
                if hit is not None:
                    with closing(review.db_open()) as db:
                        db.execute("""INSERT INTO lessons(project,domain,shared,origin,text,basis,evidence)
                            VALUES(?,'engineering',0,'fixture',?,'test','Synthetic contract')""",
                            ("mcp:"+name, (facts+BACKGROUND)[hit]))
                server = review_mcp.build_server(root,name,memory=True,limits=(250000000,)*3)
                task = query + " Change only the value field in setting.json. Do not guess missing facts."
                if controls:
                    task += " The value field stores the requested setting as an integer in the exact units stated."
                start = time.perf_counter()
                result = (await server.call_tool("delegate", dict(task=task, files=["setting.json"],
                               action="implement", model="sol")))[1]
                edits = result["result"]["edits"]
                passed = score_files({"setting.json":source}, edits, {"setting.json":{"value":answer}})
                print(json.dumps(dict(project=project, task=i, hit=hit, passed=passed, proposed=bool(edits),
                                      usd=result["spent_usd"], seconds=time.perf_counter()-start,
                                      usage=result["usage"])), file=out, flush=True)
                print(name, passed, flush=True)


def report(rows, work):
    expected = {(p,i) for p,_,tasks in fixtures() for i in range(len(tasks))}
    if len(rows) != len(expected) or {(r["project"],r["task"]) for r in rows} != expected:
        raise ValueError("Incomplete or duplicate retrieval data")
    attempts = {(w["project"],w["task"],w["hit"]):w for w in work}
    required = {(r["project"],r["task"],h) for r in rows if r["project"] in NEW
                for h in (None,*r["picks"].values())}
    if len(attempts) != len(work) or set(attempts) != required:
        raise ValueError("Incomplete or duplicate downstream data")
    for policy in ("empty", *rows[0]["picks"]):
        hits = unrelated = 0
        trials = []
        for r in rows:
            selected = None if policy == "empty" else r["picks"][policy]
            if selected is not None:
                hits += selected == r["expected"]
                unrelated += r["expected"] is None
            if r["project"] in NEW:
                trials.append(attempts[r["project"],r["task"],selected])
        cost = sum(Decimal(str(t["usd"])) for t in trials)
        passed = sum(t["passed"] for t in trials)
        yield dict(policy=policy, hits=hits, unrelated=unrelated, passed=passed,
                   incorrect=sum(t["proposed"] and not t["passed"] for t in trials),
                   usd=str(cost), per_pass=str(round(cost/passed,6)) if passed else None,
                   median_seconds=round(median(t["seconds"] for t in trials),2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrieve", type=Path)
    parser.add_argument("--picks", type=Path)
    parser.add_argument("--collect", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--controls", action="store_true", help="Repeat only explicit settings with units clarified")
    args = parser.parse_args()
    if args.retrieve:
        retrieve(args.retrieve)
    elif args.picks and args.collect:
        asyncio.run(downstream(list(map(json.loads,args.picks.read_bytes().splitlines())),args.collect,args.controls))
    elif args.picks and args.report:
        for item in report(list(map(json.loads,args.picks.read_bytes().splitlines())),
                           list(map(json.loads,args.report.read_bytes().splitlines()))):
            print(json.dumps(item))
    else:
        parser.error("Supply --retrieve or --picks with --collect or --report")
