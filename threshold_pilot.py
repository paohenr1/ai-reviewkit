"""Calibrate on the earlier retrieval pilot, then evaluate independent projects."""
import argparse
import asyncio
from decimal import Decimal
import json
from pathlib import Path

from benchmark import vectors
from retrieval_pilot import BACKGROUND, downstream, fixtures


UNITS = " The value field stores the requested integer in the stated units."
WORK = {
    "orchard": (["Fruit crates hold a maximum of 32 pears.",
                 "Cold storage inspection is mandatory every 11 days."],
                [("Set the maximum number of pears per fruit crate.", 32),
                 ("Set the number of days between refrigerator checks.", 11),
                 ("Set the fruit crate label width to 48 pixels.", 48)]),
    "audio": (["Podcast trailers are limited to 47 seconds.",
               "A season of the weekly show contains 18 episodes."],
              [("Set the podcast trailer duration limit in seconds.", 47),
               ("Set how many installments make up one series of our weekly program.", 18),
               ("Set the podcast trailer title font to 16 points.", 16)]),
    "arena": (["Tournament rosters allow up to 14 players per team.",
               "The intermission between matches lasts 23 minutes."],
              [("Set the maximum roster size for a tournament team.", 14),
               ("Set the length of the break between games in minutes.", 23),
               ("Set the tournament roster card height to 96 pixels.", 96)]),
}
PROSE = {
    "gallery": (["Exhibition captions must credit the artist before the lender.",
                 "Reproductions require written approval from the curator."],
                ["Whose name comes first on exhibition captions?",
                 "Who must sign off before we copy a painting?",
                 "How big should exhibition captions be?",
                 "Which image format should we use for reproductions?"]),
    "warehouse": (["Returns with broken seals require supervisor inspection.",
                   "Pick lists follow aisle order to reduce walking."],
                  ["Who inspects returns with broken seals?",
                   "How do we sequence items for collection to shorten the route?",
                   "How long should we retain records of returns?",
                   "Which printer handles pick lists?"]),
    "translation": (["Untranslated menu labels fall back to French.",
                     "Product names retain original spelling across languages."],
                    ["Which language replaces untranslated menu labels?",
                     "Can translators localize the brand's product names?",
                     "Should menu labels use sentence case?",
                     "How should we sort translated categories?"]),
}


def datasets(short=False):
    for p, bank, queries in fixtures():
        yield "dev", p, bank, queries, len(queries)-1
    for p, (facts, tasks) in WORK.items():
        yield "test", p, facts+BACKGROUND, [q if short else q+UNITS for q,_ in tasks], 2
    for p, (facts, queries) in PROSE.items():
        yield "test", p, facts+BACKGROUND, queries, 2


def measure(path, short):
    from memory_semantic import embeddings
    import numpy as np
    texts = list(dict.fromkeys(t for _,_,bank,queries,_ in datasets(short) for t in bank+queries))
    with path.open("x") as out:
        for model, fn in (("local", embeddings), ("openai", vectors)):
            matrix = np.asarray(fn(texts), dtype=float)
            index = dict(zip(texts, matrix/np.linalg.norm(matrix, axis=1, keepdims=True), strict=True))
            for split, p, bank, queries, positives in datasets(short):
                for i, query in enumerate(queries):
                    scores = np.array([index[t] for t in bank]) @ index[query]
                    second, best = scores.argsort()[-2:]
                    print(json.dumps(dict(split=split, model=model, project=p, task=i,
                        expected=i if i<positives else None, best=int(best), score=float(scores[best]),
                        gap=float(scores[best]-scores[second]))), file=out)


def pick(row, rule):
    cutoff, margin = rule
    return row["best"] if row["score"] >= cutoff and row["gap"] >= margin else None


def tune(dev, margin):
    if not dev or any(r["split"] != "dev" for r in dev):
        raise ValueError("Only development rows can select a rule")
    def rank(rule):
        correct = [r for r in dev if pick(r,rule) == r["expected"]]
        return len(correct), sum(r["expected"] is not None for r in correct), -rule[1], -rule[0]
    return max(((c/100,g/100) for c in range(35,81,5)
                for g in range(0,21 if margin else 1,5)), key=rank)


def evaluate(rows):
    expected = {(m,s,p,i,i if i<n else None) for m in ("local","openai")
                for s,p,_,qs,n in datasets() for i in range(len(qs))}
    if len(rows)!=len(expected) or {(r["model"],r["split"],r["project"],r["task"],r["expected"]) for r in rows}!=expected:
        raise ValueError("Missing or duplicate trials")
    trials = {}
    for model in ("local","openai"):
        dev = [r for r in rows if r["model"]==model and r["split"]=="dev"]
        test = [r for r in rows if r["model"]==model and r["split"]=="test"]
        for name, rule in [("base",(.35,0)),("cutoff",tune(dev,False)),("margin",tune(dev,True))]:
            policy = model+"_"+name
            hits = noise = wrong = 0
            for r in test:
                p,i = r["project"],r["task"]
                hit = pick(r,rule)
                hits += hit is not None and hit == r["expected"]
                noise += hit is not None and r["expected"] is None
                wrong += hit is not None and r["expected"] is not None and hit != r["expected"]
                if p in WORK:
                    trials.setdefault((p,i),dict(project=p,task=i,picks={}))["picks"][policy]=hit
            print(policy,rule,"hits",hits,"unrelated",noise,"wrong",wrong)
    return list(trials.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scores",type=Path)
    parser.add_argument("--measure",action="store_true")
    parser.add_argument("--short",action="store_true",help="Omit units boilerplate from search only")
    parser.add_argument("--collect",type=Path)
    parser.add_argument("--report",type=Path)
    args = parser.parse_args()
    if args.measure:
        measure(args.scores,args.short)
    trials = evaluate(list(map(json.loads,args.scores.read_bytes().splitlines())))
    if args.collect:
        projects = {p:(facts,[(q+UNITS,v)
                              for q,v in tasks]) for p,(facts,tasks) in WORK.items()}
        asyncio.run(downstream(trials,args.collect,projects=projects))
    if args.report:
        records = list(map(json.loads,args.report.read_bytes().splitlines()))
        work = {(r["project"],r["task"],r["hit"]):r for r in records}
        if len(work) != len(records):
            raise ValueError("Duplicate downstream attempt")
        for policy in ["empty",*trials[0]["picks"]]:
            arm = [work[r["project"],r["task"],r["picks"].get(policy)] for r in trials]
            print(policy, sum(r["passed"] for r in arm),sum(Decimal(str(r["usd"])) for r in arm))
