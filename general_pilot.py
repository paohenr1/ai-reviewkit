"""Synthetic cross-project capture and offline retrieval checks."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import time
from decimal import Decimal
from statistics import median

from review_memory import topic_terms


GUIDE = ("Suggest at most one fact from this task that could change a future decision in "
         "this project. Say when it applies, what was established and why it matters if known. "
         "Preserve important exceptions. Use only supplied evidence. Return null for guesses, "
         "generic advice, transient state or a restatement of an existing lesson.")

# Each pair of later requests should retrieve the lesson only for the first.
CASES = {
    "mobile": ("debugging", "The editor loses unsent drafts on restart.",
        "Recovery tests require editor drafts to survive a restart. Search filters reset intentionally.",
        "Diagnose why restarting the editor clears drafts.", "Should editor search filters accept emoji?"),
    "museum": ("architecture", "The kiosk plan depends on a live search API.",
        "Visitor kiosks must support local lookup during outages. Staff dashboards have reliable connectivity.",
        "Plan visitor search for disconnected kiosks.", "Plan staff dashboard typography."),
    "events": ("review", "A proposed change renames a published event field.",
        "Published event field names are frozen for existing consumers. Internal objects may be renamed.",
        "Review changes to public event field names.", "Review event field value validation."),
    "audit": ("refactoring", "A shared sort helper now runs during export.",
        "Audit exports preserve input order for reconciliation. Screen results sort alphabetically.",
        "Refactor the audit exports pipeline.", "Should audit exports use compressed files?"),
    "metrics": ("investigation", "The two dashboards disagree about job counts.",
        "The legacy dashboard counts completed jobs only. The replacement includes pending jobs.",
        "Explain the legacy dashboard total.", "How many jobs are in the unrelated billing queue?"),
    "shop": ("business logic", "A checkout rewrite applies store credit first.",
        "For merchandise, apply discounts before store credit. Gift card purchases are excluded from discounts.",
        "Review how checkout combines discounts and store credit.", "Can a customer refund merchandise?"),
    "themes": ("frontend", "The embedded view now forces light mode.",
        "Embedded views inherit the host theme. Standalone views use the user's saved theme.",
        "What controls colors in embedded views?", "How should the host handle keyboard focus?"),
    "docs": ("documentation", "Public examples now use preview syntax.",
        "Public examples must target the stable release. Preview guides track the next version.",
        "Update public examples after a beta ships.", "How should we alphabetize the glossary?"),
}


async def collect(path):
    import review_mcp
    root = path.resolve().with_suffix(".private")
    root.mkdir()
    os.environ["REVIEW_HOME"] = str(root / "state")
    with path.open("x", encoding="utf8") as out:
        for i, (project, (area, issue, fact, *_)) in enumerate(CASES.items()):
            (root/"contract.md").write_text(fact, encoding="utf8")
            for guided in ((False, True) if i%2 == 0 else (True, False)):
                server = review_mcp.build_server(root, f"{project}-{int(guided)}", memory=True,
                                                 limits=(250000000,)*3)
                task = f"Assess this {area} issue against the project contract. {issue} Give a short recommendation."
                if guided:
                    task += " " + GUIDE
                start = time.perf_counter()
                result = (await server.call_tool("delegate", dict(task=task, action="investigate",
                               files=["contract.md"], model="sol")))[1]
                if result.get("model") != "sol" or result.get("reused"):
                    raise RuntimeError("Expected a fresh Sol attempt")
                row = dict(project=project, guided=guided, lesson=result.get("candidate"),
                           seconds=time.perf_counter()-start, usd=result["spent_usd"], usage=result["usage"])
                print(json.dumps(row), file=out, flush=True)
                print(project, guided, row["lesson"], flush=True)


def report(rows):
    expected = {(project, guided) for project in CASES for guided in (True, False)}
    if len(rows) != len(expected) or {(r["project"], r["guided"]) for r in rows} != expected:
        raise ValueError("Missing or duplicate trials")
    for guided in (False, True):
        group = [r for r in rows if r["guided"] == guided]
        eligible = []
        for row in group:
            if row["lesson"] is None:
                continue
            if row.get("verified") not in (True, False):
                raise ValueError("Review each candidate against its project contract first")
            if row["verified"]:
                eligible.append(row)
        for minimum in (0, 2):
            hits, unrelated, missed = [], [], []
            for r in eligible:
                project = r["project"]
                relevant, control = CASES[project][-2:]
                terms = topic_terms(r["lesson"])
                (hits if len(terms & topic_terms(relevant)) >= minimum else missed).append(project)
                if len(terms & topic_terms(control)) >= minimum:
                    unrelated.append(project)
            yield dict(guided=guided, minimum_terms=minimum, verified=len(eligible),
                       candidates=sum(bool(r["lesson"]) for r in group), hits=len(hits),
                       missed_after_capture=missed, unrelated=unrelated,
                       usd=str(sum(Decimal(str(r["usd"])) for r in group)),
                       median_seconds=round(median(r["seconds"] for r in group), 2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--collect", type=Path)
    modes.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.collect:
        asyncio.run(collect(args.collect))
    else:
        for result in report([json.loads(line) for line in args.report.read_bytes().splitlines()]):
            print(json.dumps(result))
