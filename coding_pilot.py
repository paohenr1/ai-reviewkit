"""Synthetic Python repair benchmark. Collection never runs a proposed edit."""
import argparse
import asyncio
from contextlib import closing
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

from benchmark import JEV_INPUT_USD


CASES = {
    "ranges": (
        "Fix covered so it counts the union of unsorted half-open integer intervals, "
        "including nested and adjacent intervals. Ignore zero lengths, reject reversed "
        "intervals with ValueError. Accept a one-shot iterable and never mutate inputs. "
        "Use O(n log n) time without enumerating points.",
        {"ranges.py": """def covered(intervals):
    return sum(end - start for start, end in intervals)
"""}),
    "pages": (
        "Replace offset pagination with stable keyset pagination across both files. "
        "Rows are (integer timestamp, unique integer id) in arbitrary order. Newest time "
        "first, ties by smaller id. page(rows, limit, after=None) returns (list, cursor). "
        "Cursor is the last row tuple only when more rows exist, else None. Continue "
        "strictly after the ordering key even if that row was deleted. Reject nonpositive "
        "limits with ValueError. Preserve collect(rows, size) returning all rows and "
        "support one-shot input. Remove the offset parameter.",
        {"pages.py": """def page(rows, limit, offset=0):
    items = sorted(rows, reverse=True)
    return items[offset:offset+limit], offset + limit
""", "client.py": """from pages import page

def collect(rows, size):
    offset = 0
    result = []
    while True:
        batch, offset = page(rows, size, offset=offset)
        if not batch:
            return result
        result.extend(batch)
"""}),
    "allocation": (
        "Correct allocate(cents, weights) for signed integer cents and nonnegative integer "
        "weights. Split the absolute amount using floor quotas then distribute leftover "
        "cents to the largest fractional remainders, ties in input order. Restore the sign. "
        "Return a list of integers, exact even beyond 2**60. Reject negative weights, empty "
        "input or zero total weight with ValueError. Support generators.",
        {"allocation.py": """def allocate(cents, weights):
    total = sum(weights)
    return [round(cents * w / total) for w in weights]
"""}),
    "asof": (
        "Fix standalone(rows, period, cutoff) using as-of accounting rules. A row is "
        "(quarter, published, revision, cumulative). For each quarter select the greatest "
        "(published, revision) no later than cutoff. Ignore future rows. Identical winning "
        "duplicates count once. Conflicting values at a winning key raise ValueError, but "
        "ignore conflicts at superseded keys and irrelevant quarters. Subtract prior "
        "quarter YTD except Q1. Return None for missing required rows. Input is a one-shot "
        "iterable of integer tuples for a single year. Update both modules as needed.",
        {"ledger.py": """def lookup(rows, period, cutoff):
    for q, published, revision, value in rows:
        if q == period:
            return value
""", "report.py": """from ledger import lookup

def standalone(rows, period, cutoff):
    current = lookup(rows, period, cutoff)
    return current - (lookup(rows, period-1, cutoff) or 0)
"""}),
    "planner": (
        "Return the lexicographically smallest topological ordering of all jobs, as a "
        "list. Map keys are unique string jobs, values are lists of prerequisites. "
        "Duplicate edges count once. Reject missing jobs via KeyError, before checking "
        "for cycles. On a cycle raise ValueError with one argument: a sorted tuple of "
        "only jobs that actually belong to a cycle, excluding blocked descendants. "
        "Handle self-loops, disjoint cycles and chains of 5000 jobs without recursion "
        "or changing global interpreter settings. Never mutate the input.",
        {"planner.py": """def plan(dependencies):
    return sorted(dependencies)
"""}),
    "snapshots": (
        "Repair the in-memory nested transaction store. Each begin opens a savepoint; "
        "commit merges only the innermost changes into the parent, rollback discards only "
        "the innermost changes. Both raise RuntimeError outside a transaction. Direct writes "
        "outside transactions persist. delete on a missing key is harmless. A deletion "
        "must hide outer values until undone. get(key, default=None) distinguishes stored "
        "None from absence and returns the exact supplied default when missing. Isolate "
        "nested mutable JSON values on put and get. begin must not copy the whole store.",
        {"store.py": """class Store:
    def __init__(self):
        self.data = {}
        self.previous = None

    def begin(self):
        self.previous = self.data.copy()

    def commit(self):
        self.previous = None

    def rollback(self):
        self.data = self.previous

    def get(self, key, default=None):
        return self.data.get(key, default)

    def put(self, key, value):
        self.data[key] = value

    def delete(self, key):
        del self.data[key]
"""})
}
MODELS = ("terra", "sol", "astra")
SUFFIX = " Edit only the supplied modules. Tests are held out. Use Python 3.10+ standard library."


def fingerprint(case):
    return hashlib.sha256(json.dumps(CASES[case], sort_keys=True).encode()).hexdigest()


def apply_edits(sources, edits):
    """Apply edits to the original offsets, never writing the checkout."""
    patched = sources.copy()
    spans = {name: [] for name in sources}
    for edit in edits:
        name, old = edit["source"], edit["before"]
        if name not in sources or not old or sources[name].count(old) != 1:
            raise ValueError("Invalid edit target")
        pos = sources[name].index(old)
        spans[name].append((pos, pos+len(old), edit["after"]))
    for name, changes in spans.items():
        boundary = len(sources[name])
        for start, end, value in sorted(changes, reverse=True):
            if end > boundary:
                raise ValueError("Overlapping edits")
            patched[name] = patched[name][:start] + value + patched[name][end:]
            boundary = start
    return patched


async def collect(path, repeat):
    import review_mcp
    import review
    # One output per run. Never silently retry a charge after interruption.
    with path.open("x", encoding="utf8") as out, tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        os.environ["REVIEW_HOME"] = str(root / "state")
        for index, (case, (question, files)) in enumerate(CASES.items()):
            if repeat and case != repeat:
                continue
            for name, source in files.items():
                (root / name).write_text(source, encoding="utf8", newline="\n")
            # Astra reserves maximum output plus byte-counted input before submission.
            server = review_mcp.build_server(root, case, limits=(400000000,)*3, allow_jev=True)
            task = question + SUFFIX
            aliases = list(MODELS[index%3:]+MODELS[:index%3])
            if repeat:
                aliases.reverse()
            else:
                start = time.perf_counter()
                route = (await server.call_tool("route", dict(task=task, action="implement",
                         mode="intelligent", approve_jev=True)))[1]
                record = dict(case=case, digest=fingerprint(case), selected=route["alias"],
                              jev_tokens=route["routing"]["input_tokens"], seconds=time.perf_counter()-start)
                print(json.dumps(record), file=out, flush=True)
                if route["alias"] not in aliases:
                    aliases.append(route["alias"])
            for model in aliases:
                start = time.perf_counter()
                try:
                    reply = (await server.call_tool("delegate", dict(task=task, files=list(files),
                             model=model, action="implement")))[1]
                    if reply.get("status") == "handoff":
                        raise RuntimeError(reply["reason"])
                    if reply["model"] != model or reply.get("reused"):
                        raise ValueError("Unexpected execution")
                    record = dict(edits=reply["result"]["edits"], usd=reply["spent_usd"], usage=reply["usage"])
                except Exception:
                    # Keep an invalid but billed proposal in the denominator.
                    with closing(review.db_open()) as db:
                        row = db.execute("SELECT body FROM reviews WHERE project=? ORDER BY rowid DESC LIMIT 1",
                                         ("mcp:"+case,)).fetchone()
                    if not row:
                        raise
                    saved = json.loads(row[0])
                    current = saved["rounds"][-1]
                    if saved["spec"]["model"] != model or "cost" not in current:
                        raise
                    record = dict(edits=[], invalid=True, usd=review.summary(saved)["spent_usd"],
                                  usage=review.usage_summary(saved))
                record.update(case=case, digest=fingerprint(case), model=model, seconds=time.perf_counter()-start)
                print(json.dumps(record), file=out, flush=True)
                print(case, model, len(record["edits"]), record["usd"], flush=True)


def check(case, files, *, baseline=False):
    from history_cases import ISSUES, prepare
    # -I and -S isolate Python paths, not OS permissions. Inspect code before running.
    driver = Path(__file__).resolve().with_name("coding_checks.py")
    with tempfile.TemporaryDirectory() as folder:
        if case in ISSUES:
            prepare(folder, case)
        for name, text in files.items():
            (Path(folder)/name).write_text(text, encoding="utf8", newline="\n")
        try:
            target = "history" if case in ISSUES else case
            run = subprocess.run([sys.executable, "-I", "-S", "-B", str(driver), f"Repairs.test_{target}"],
                                 cwd=folder, timeout=10, capture_output=True, text=True)
        except subprocess.TimeoutExpired:
            return "timeout"
        if "Ran 1 test" not in run.stderr:
            raise RuntimeError(run.stderr[-650:] or "No check completed")
        if run.returncode:
            if baseline and "FAILED (failures=1)" not in run.stderr:
                raise RuntimeError(run.stderr[-650:])
            if not baseline:
                print(run.stderr[-650:], file=sys.stderr)
            return "failed"
        if not run.stderr.strip().endswith("OK"):
            raise RuntimeError("No check completed")
        return "passed"


def grade(data, approved):
    if hashlib.sha256(data).hexdigest() != approved:
        raise ValueError("Inspect the exact file before passing its SHA-256")
    for line in data.splitlines():
        row = json.loads(line)
        case = row["case"]
        if row["digest"] != fingerprint(case):
            raise ValueError("Fixture changed")
        if "model" in row:
            edits = row.pop("edits")
            try:
                files = apply_edits(CASES[case][1], edits)
            except ValueError:
                row["status"] = "no_valid_edit"
            else:
                row["status"] = check(case, files) if edits else "no_valid_edit"
                row["files_changed"] = sum(files[name] != source for name, source in CASES[case][1].items())
        print(json.dumps(row), flush=True)


def report(data):
    rows = [json.loads(line) for line in data.splitlines()]
    routes = {row["case"]: row for row in rows if "selected" in row}
    attempts = {(row["case"], row["model"]): row for row in rows if "model" in row}
    expected = {(case, model) for case, route in routes.items() for model in (*MODELS, route["selected"])}
    if (set(routes) != set(CASES) or set(attempts) != expected or len(attempts)+len(routes) != len(rows)
            or any(row["digest"] != fingerprint(row["case"]) for row in rows)):
        raise ValueError("Missing, stale or duplicate measurements")
    for policy in (*MODELS, "jev", "terra-then-sol"):
        costs, elapsed, failures = [], [], []
        for case, route in routes.items():
            model = route["selected"] if policy == "jev" else policy
            if policy == "terra-then-sol":
                model = "terra"
            task = [attempts[case, model]]
            if policy == "terra-then-sol" and task[0]["status"] != "passed":
                task.append(attempts[case, "sol"])
            if task[-1]["status"] != "passed":
                failures.append(case)
            usd = sum(Decimal(str(a["usd"])) for a in task)
            seconds = sum(a["seconds"] for a in task)
            if policy == "jev":
                usd += JEV_INPUT_USD * route["jev_tokens"]
                seconds += route["seconds"]
            costs.append(usd)
            elapsed.append(seconds)
        passed = len(CASES)-len(failures)
        print(json.dumps(dict(policy=policy, passed=passed, failed=failures, usd=str(sum(costs)),
                              per_pass=str(round(sum(costs)/passed, 7)) if passed else None,
                              median_seconds=round(statistics.median(elapsed), 3))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--collect", type=Path, help="Paid run, save untrusted suggestions to a new file")
    modes.add_argument("--grade", type=Path, help="Run inspected code in temporary folders")
    modes.add_argument("--report", type=Path, help="Summarize a complete graded run offline")
    parser.add_argument("--reviewed-sha256", help="Digest of the manually inspected proposal file")
    suites = parser.add_mutually_exclusive_group()
    suites.add_argument("--tickets", action="store_true", help="Use seven-module order service tickets")
    suites.add_argument("--history", action="store_true", help="Use historical ReviewKit regressions")
    parser.add_argument("--repeat", help="Repeat one case in reverse model order without Jev")
    args = parser.parse_args()
    if args.history:
        from history_cases import fixtures, source
        CASES = fixtures()
    if args.tickets:
        from ticket_cases import TICKETS
        CASES = TICKETS
    if args.repeat and (not args.collect or args.repeat not in CASES):
        parser.error("--repeat requires --collect and a case in the selected suite")
    if args.collect:
        asyncio.run(collect(args.collect, args.repeat))
    elif args.grade:
        grade(args.grade.read_bytes(), args.reviewed_sha256)
    elif args.report:
        report(args.report.read_bytes())
    else:
        for case, (_, sources) in CASES.items():
            if args.history and check(case, {"review_memory.py": source(case)}) != "passed":
                raise AssertionError(f"{case} historical fix failed")
            if check(case, sources, baseline=True) != "failed":
                raise AssertionError(f"{case} did not detect the original defect")
        print(f"All {len(CASES)} original defects detected")
