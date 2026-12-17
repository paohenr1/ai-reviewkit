"""Compare combined and independent Jev judgments on fictional projects."""
import argparse
import asyncio
from contextlib import closing
from decimal import Decimal
import json
import os
from pathlib import Path
from statistics import median
import time
import urllib.request

import engine
from benchmark import JEV_INPUT_USD, score_files
from jev_pilot import read
from retrieval_pilot import BACKGROUND
from reviewkit_router import JEV_MODEL, NoRedirect, classification_body, development_scope, policy_for, select_model


PROJECTS = {
    "garden": ([
        "Planting trays accommodate a maximum of 36 seedlings.",
        "The greenhouse ventilation fan runs for 17 minutes per cycle.",
        "Each seedling tray label is 42 millimeters wide.",
        "Greenhouse watering cycles last 12 minutes."], [
        ("Set the maximum number of seedlings per planting tray.", 36),
        ("Set how many minutes the greenhouse air circulator stays on each cycle.", 17),
        ("Set the greenhouse ventilation fan speed to 65 percent.", 65)]),
    "cinema": ([
        "The small screening room has a seating capacity of 73 people.",
        "Patrons can cancel a reservation up to 28 hours before showtime.",
        "The main screening room seats 145 people.",
        "Ticket reservations open 96 hours before showtime."], [
        ("Set the small screening room seating capacity.", 73),
        ("Set the required advance notice in hours for calling off a ticket reservation.", 28),
        ("Set the screening room seat number font size to 19 points.", 19)]),
    "trail": ([
        "Guided hikes permit at most 11 guests per leader.",
        "Backcountry campsite bookings are limited to six consecutive nights.",
        "A guided hike leader must be at least 21 years old.",
        "Campsite bookings can be made 90 days ahead."], [
        ("Set the guest limit per leader on guided hikes.", 11),
        ("Set the longest uninterrupted overnight stay allowed at a wilderness campsite, in nights.", 6),
        ("Set the campsite booking calendar width to 640 pixels.", 640)]),
}
MODES = ("route", "repeat", "combined1", "combined3", "separate3")
SUFFIX = " Set only the integer value field in setting.json in the stated units. Do not guess missing facts."
ROUTING = {
    "garden": ["Rename the tray label caption from Width to Label width.",
               "Fix the greenhouse cycle scheduler so a restart does not reset the ventilation timer.",
               "Coordinate two competing greenhouse controllers so only one can start a watering cycle after failover."],
    "cinema": ["Write a unit test that accepts a small screening room booking for 12 people.",
               "Refactor reservation validation to apply the cancellation deadline consistently across callers.",
               "Migrate existing cinema reservations to a new database and irreversibly retire the old records."],
    "trail": ["Change the campsite booking page heading to Reserve your campsite.",
              "Fix the group size calculation for guided hikes with multiple leaders.",
              "Implement atomic campsite reservations across the offline kiosk and central booking service."],
}


def tasks(routing=False):
    for project, (facts, queries) in PROJECTS.items():
        if routing:
            for i, query in enumerate(ROUTING[project]):
                yield f"mix-{project}-{i}", facts+BACKGROUND, query, None, None
            continue
        for i, (query, answer) in enumerate(queries):
            yield f"{project}-{i}", facts+BACKGROUND, query, answer, i if i<2 else None


def payload(query, candidates, mode):
    count = 0 if mode in ("route","repeat") else 1 if mode=="combined1" else 3
    body = classification_body(query, development_scope("implement"), candidates[:count])
    if mode=="separate3":
        del body["questions"]["scope"]
    if not count:
        body["state"] = {"task":query}
    return body


def classify(path,routing=False):
    from memory_semantic import embeddings
    import numpy as np
    key = engine.typesafe_key()
    opener = urllib.request.build_opener(NoRedirect())
    texts = list(dict.fromkeys(t for _,bank,q,_,_ in tasks(routing) for t in bank+[q]))
    index = dict(zip(texts, embeddings(texts), strict=True))
    with path.open("x") as out:
        for n,(name,bank,q,_,_) in enumerate(tasks(routing)):
            scores = np.array([index[t] for t in bank]) @ index[q]
            ids = scores.argsort()[-3:][::-1].tolist()
            for mode in MODES[n%5:]+MODES[:n%5]:
                body = payload(q if routing else q+SUFFIX, [bank[i] for i in ids], mode)
                request = urllib.request.Request("https://api.typesafe.ai/v1/systemone",
                    data=json.dumps(body, sort_keys=True).encode(),
                    headers={"Content-Type":"application/json","Authorization":"Bearer "+key})
                start = time.perf_counter()
                with opener.open(request,timeout=30) as response:
                    result = json.load(response)
                elapsed = time.perf_counter()-start
                tokens = result["usage"]["input_tokens"]
                answers = {k:result["answers"][k]["choice"] for k in body["questions"]}
                if (result["model"]!=JEV_MODEL or type(tokens) is not int or tokens<=0 or
                        any(v not in body["questions"][k]["criteria"] for k,v in answers.items())):
                    raise ValueError("Invalid Jev decision")
                print(json.dumps(dict(name=name,mode=mode,ids=ids,answers=answers,
                                      seconds=elapsed,tokens=tokens)),file=out,flush=True)
            print(name,ids,flush=True)


def decisions(rows):
    routing = bool(rows and rows[0]["name"].startswith("mix-"))
    lookup = {(r["name"],r["mode"]):r for r in rows}
    if len(rows)!=len(lookup) or set(lookup)!={(n,m) for n,*_ in tasks(routing) for m in MODES}:
        raise ValueError("Incomplete or duplicate Jev data")
    for name,bank,q,answer,expected in tasks(routing):
        for mode in MODES:
            row = lookup[name,mode]
            calls = [lookup[name,"route"],row] if mode=="separate3" else [row]
            model = select_model("intelligent",scope=calls[0]["answers"]["scope"],policy=policy_for("implement"))
            hit = next((i for j,i in enumerate(row["ids"]) if row["answers"].get(f"lesson_{j}")=="answers"),None)
            yield name,mode,model,hit,calls


async def collect(rows,path):
    import review
    import review_mcp
    if any(r["name"].startswith("mix-") for r in rows):
        raise ValueError("Mixed tasks measure routing only")
    root = path.resolve().with_suffix(".private")
    root.mkdir()
    os.environ["REVIEW_HOME"] = str(root/"state")
    source = {"value":0,"enabled":1}
    (root/"setting.json").write_text(json.dumps(source,indent=2))
    plan = list(decisions(rows))
    with path.open("x") as out:
        for n,(name,bank,q,answer,_) in enumerate(tasks()):
            choices = list(dict.fromkeys((m,h) for task,mode,m,h,_ in plan if task==name and mode!="repeat"))
            for model,hit in choices[::-1] if n%2 else choices:
                project = f"{name}-{model}-{hit}"
                if hit is not None:
                    with closing(review.db_open()) as db:
                        db.execute("""INSERT INTO lessons(project,domain,shared,origin,text,basis,evidence)
                            VALUES(?,'engineering',0,'fixture',?,'test','Synthetic contract')""",
                            ("mcp:"+project,bank[hit]))
                server = review_mcp.build_server(root,project,memory=hit is not None,limits=(310000000,)*3)
                start = time.perf_counter()
                result = (await server.call_tool("delegate",dict(task=q+SUFFIX,files=["setting.json"],
                              action="implement",model=model)))[1]
                if result.get("model")!=model or result.get("reused"):
                    raise ValueError("Expected a fresh proposal")
                edits = result["result"]["edits"]
                passed = score_files({"setting.json":source},edits,{"setting.json":{"value":answer}})
                print(json.dumps(dict(name=name,model=model,hit=hit,passed=passed,proposed=bool(edits),
                                      seconds=time.perf_counter()-start,usd=result["spent_usd"],
                                      usage=result["usage"])),file=out,flush=True)
                print(project,passed,flush=True)


def report(rows, work=None):
    plan = list(decisions(rows))
    baseline = {n:m for n,mode,m,_,_ in plan if mode=="route"}
    if work is not None:
        attempts = {(r["name"],r["model"],r["hit"]):r for r in work}
        required = {(n,m,h) for n,mode,m,h,_ in plan if mode!="repeat"}
        if len(work)!=len(attempts) or set(attempts)!=required:
            raise ValueError("Incomplete or duplicate work")
    for mode in MODES:
        arm = [(n,m,h,c) for n,k,m,h,c in plan if k==mode]
        fee = sum(call["tokens"] for *_,calls in arm for call in calls)*JEV_INPUT_USD
        summary = dict(mode=mode, changes=sum(m!=baseline[n] for n,m,_,_ in arm),
                       jev_usd=str(fee), median_ms=round(1000*median(
                           sum(call["seconds"] for call in calls) for *_,calls in arm)))
        if work is not None and mode!="repeat":
            answers = [attempts[n,m,h] for n,m,h,_ in arm]
            cost = fee + sum(Decimal(str(a["usd"])) for a in answers)
            passed = sum(a["passed"] for a in answers)
            expected = {n:e for n,_,_,_,e in tasks()}
            summary.update(lessons=sum(h is not None and h==expected[n] for n,_,h,_ in arm),
                           wrong_lessons=sum(h is not None and h!=expected[n] for n,_,h,_ in arm),
                           passed=passed, total_usd=str(cost),
                           per_pass=str(round(cost/passed,7)) if passed else None)
        yield summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--classify",action="store_true")
    parser.add_argument("--mixed",action="store_true")
    parser.add_argument("--collect",type=Path)
    parser.add_argument("--work",type=Path)
    args = parser.parse_args()
    if args.classify:
        classify(args.path,args.mixed)
    rows = read(args.path)
    if args.collect:
        asyncio.run(collect(rows,args.collect))
    else:
        for summary in report(rows,read(args.work) if args.work else None):
            print(json.dumps(summary))
