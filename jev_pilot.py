"""Compare routing alone, task-only gating and evidence-aware routing on fictional requests."""
import argparse
from decimal import Decimal
import json
from pathlib import Path
from statistics import median
import time
import urllib.request

import engine
from benchmark import JEV_INPUT_USD
from reviewkit_router import JEV_MODEL, NoRedirect, development_scope, policy_for, select_model
from retrieval_pilot import search
from threshold_pilot import WORK, datasets


NEED = dict(type="choice", instructions="Does the task require an unstated project fact?",
            criteria=dict(missing="A specific rule, value or convention must come from outside the request.",
                          supplied="The request already establishes the desired outcome."))
FOCUS = dict(type="choice", instructions="Which text describes the subject to look up?",
             criteria=dict(main="The first sentence identifies the subject. Later text only describes formatting.",
                           full="Later sentences add project details needed to identify the subject."))
MATCH = dict(type="choice", instructions="What does the candidate establish for the requested task?",
             criteria=dict(answers="It supplies a missing fact needed for this exact decision.",
                           unrelated="It concerns a different decision or adds nothing needed."))
MODES = ("scope", "intent", "candidate")


def read(path):
    return [json.loads(line) for line in Path(path).read_bytes().splitlines()]


def cases():
    scores = [{(r["project"],r["task"]): r for r in read(path)
               if r["split"] == "test" and r["model"] == "local"}
              for path in ("examples/threshold.jsonl", "examples/threshold-short.jsonl")]
    for split, project, bank, tasks, count in datasets():
        if split != "test":
            continue
        for i, task in enumerate(tasks):
            full, short = [s[project,i] for s in scores]
            yield project, i, task, bank, full, short, i if i<count else None


def payload(project, task, candidate, mode):
    questions = {"scope":development_scope("implement" if project in WORK else "investigate")}
    state = {"task":task}
    if mode == "intent":
        questions["need"] = NEED
        if project in WORK:
            questions["focus"] = FOCUS
    if mode == "candidate":
        state["candidate"] = candidate
        questions["match"] = MATCH
    return dict(model=JEV_MODEL, state=state, questions=questions)


def collect(path):
    key = engine.typesafe_key()
    opener = urllib.request.build_opener(NoRedirect())
    cost = Decimal(0)
    with path.open("x", encoding="utf8") as out:
        for n,(project,i,task,bank,full,short,expected) in enumerate(cases()):
            for mode in MODES[n%3:]+MODES[:n%3]:
                body = payload(project,task,bank[full["best"]],mode)
                data = json.dumps(body,sort_keys=True).encode()
                if cost + (len(data)+4096)*JEV_INPUT_USD > Decimal("0.10"):
                    raise ValueError("Pilot budget reached")
                req = urllib.request.Request("https://api.typesafe.ai/v1/systemone",data=data,
                          headers={"Content-Type":"application/json","Authorization":"Bearer "+key})
                start = time.perf_counter()
                with opener.open(req,timeout=30) as response:
                    result = json.load(response)
                seconds = time.perf_counter()-start
                tokens = result["usage"]["input_tokens"]
                answers = {q:result["answers"][q]["choice"] for q in body["questions"]}
                if (result["model"] != JEV_MODEL or type(tokens) is not int or tokens<=0 or
                        any(v not in body["questions"][q]["criteria"] for q,v in answers.items())):
                    raise ValueError("Invalid classification")
                cost += tokens*JEV_INPUT_USD
                print(json.dumps(dict(project=project,task=i,mode=mode,answers=answers,
                                      tokens=tokens,seconds=seconds)),file=out,flush=True)
            print(project,i,answers,flush=True)


def report(rows):
    data = list(cases())
    index = {(r["project"],r["task"],r["mode"]):r for r in rows}
    if len(index)!=len(rows) or set(index)!={(p,i,m) for p,i,*_ in data for m in MODES}:
        raise ValueError("Missing or duplicate classifications")
    work = {(r["project"],r["task"],r["hit"]):r for r in read("examples/threshold-work.jsonl")}
    for method in ("keyword","local","intent","candidate"):
        mode = method if method in MODES else "scope"
        calls, edits, misses, noise, changed = [], [], [], [], []
        for p,i,task,bank,full,short,expected in data:
            row = index[p,i,mode]
            calls.append(row)
            answer = row["answers"]
            def alias(scope):
                return select_model("intelligent",scope=scope,policy=policy_for("implement" if p in WORK else "investigate"))
            if alias(answer["scope"]) != alias(index[p,i,"scope"]["answers"]["scope"]):
                changed.append((p,i))
            hit = full["best"] if full["score"]>=.35 else None
            if method=="keyword":
                hit = search(bank,task,{})["keyword"]
            elif method=="intent":
                query = short if answer.get("focus")=="main" else full
                hit = query["best"] if answer["need"]=="missing" and query["score"]>=.35 else None
            elif method=="candidate" and answer["match"]!="answers":
                hit = None
            if hit!=expected:
                (noise if expected is None else misses).append((p,i))
            if p in WORK:
                edits.append(work[p,i,hit])
        yield dict(method=method,misses=misses,noise=noise,route_changes=changed,
                   passed=sum(e["passed"] for e in edits),sol_usd=str(sum(Decimal(str(e["usd"])) for e in edits)),
                   jev_usd=str(sum(r["tokens"] for r in calls)*JEV_INPUT_USD),
                   median_ms=round(1000*median(r["seconds"] for r in calls)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--collect", type=Path)
    mode.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.collect:
        collect(args.collect)
    else:
        for summary in report(read(args.report)):
            print(json.dumps(summary))
