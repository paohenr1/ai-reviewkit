"""Estimate costs, route coding tasks and manage spending. Paid requests require approval."""
import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from datetime import datetime, timezone
from decimal import Decimal
import uuid

import cloud
import review_memory
import engine as e
import infertrim_router as router
from infertrim_router import UNIT
from engine import review_home


def cli():
    p = argparse.ArgumentParser(prog="infertrim", description=__doc__,
        epilog="Start free: infertrim estimate 'Check totals' app.py. "
               "Use infertrim COMMAND --help for details. Start an MCP server with infertrim mcp --help.")
    p.add_argument("--project", type=Path, default=Path.cwd(), help="Project root, defaults to current directory")
    p.add_argument("--cloud", metavar="PROJECT", help="Use a stable shared project slug")
    p.add_argument("--mcp-project", help="Local MCP project ID for follow-up commands")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="COMMAND")
    estimate_cmd = sub.add_parser("estimate", help="Compare model prices for local files for free")
    estimate_cmd.add_argument("task")
    estimate_cmd.add_argument("files", nargs="+", help="Explicit project-relative files")
    estimate_cmd.add_argument("--output-tokens", type=int, default=1000, help="Assumed output (default 1000)")
    estimate_cmd.add_argument("--action", choices=router.ACTIONS, default="investigate")
    setup = sub.add_parser("setup", allow_abbrev=False, help="Connect this project to Codex (offline by default)")
    setup.add_argument("--project-id")
    setup.add_argument("--memory", action="store_true", help="Enable local lesson memory")
    mode = setup.add_mutually_exclusive_group()
    mode.add_argument("--local", action="store_true", help="Allow paid delegation against the local MCP budget")
    mode.add_argument("--cloud", dest="use_d1", action="store_true", help="Allow paid delegation with the configured D1 budget")
    setup.add_argument("--allow-jev", action="store_true", help="Enable separately billed TypeSafe routing")
    setup.add_argument("--update", action="store_true", help="Replace this setup registration with the supplied options")
    sub.add_parser("usage", help="Seven days of development delegation costs and estimated savings versus Sol")
    sub.add_parser("key", help="Save or replace a provider key in your private InferTrim folder").add_argument(
        "provider", choices=e.KEYS)
    review_memory.commands(sub)
    for role in ("route", *e.ROLES):
        about = "Recommend a model without files or execution" if role == "route" else f"Prepare a local {role} review"
        s = sub.add_parser(role, help=about, allow_abbrev=False)
        s.add_argument("--task", required=True)
        selection = s.add_mutually_exclusive_group()
        selection.add_argument("--model", choices=router.MODELS, help=f"Default: {router.DEFAULT_MODEL}")
        s.add_argument("--review-type", choices=router.REVIEW_TYPES,
                       help="Intelligent routing policy. Finance defaults to financial.")
        selection.add_argument("--approve-jev", action="store_true",
                       help="Authorize one paid TypeSafe classification of the task and optional development action")
        if role == "route":
            s.add_argument("--action", choices=router.ACTIONS)
            s.add_argument("--input-tokens", type=int)
            s.add_argument("--output-tokens", type=int)
            continue
        s.add_argument("files", nargs="+", help="Explicit files relative to the project root")
        s.add_argument("--background", action=argparse.BooleanOptionalAction, default=role == "develop",
                       help="Allow temporary provider storage for resumable requests (default for develop)")
        s.add_argument("--cache", action="store_true", help="Cache the stable source prefix for repeated questions")
        s.add_argument("--blind", action="store_true", help="Omit historical context and bypass review reuse")
        s.add_argument("--fresh", action="store_true", help="Bypass completed first-round results")
        if role == "develop":
            s.add_argument("--action", choices=router.ACTIONS, required=True)
        if role == "finance":
            s.add_argument("--answer", required=True, help="Answer JSON, optionally wrapped in an answer field")
    sub.add_parser("check-jev", help="Check the local TypeSafe key format offline")
    sub.add_parser("history")
    cleanup = sub.add_parser("cleanup", help="Preview local evidence cleanup for one project")
    cleanup.add_argument("--days", type=int, default=7, help="Keep at least seven days")
    mode = cleanup.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Remove eligible local evidence in this project")
    mode.add_argument("--automatic", choices=("on", "off"), help="Configure daily cleanup for this local database")
    sub.add_parser("report", help="Summarize shared costs and finding outcomes by role and model")
    budget = sub.add_parser("budget", allow_abbrev=False, help="Show local MCP spending or set limits in USD")
    budget.add_argument("--monthly-usd", type=Decimal, help="Set local monthly cap. Zero disables spending")
    budget.add_argument("--task-usd", type=Decimal, help="Optional per-task cap. Omit when setting monthly to clear")
    sub.add_parser("connect").add_argument("origin", help="Create a device credential for this Worker")
    sub.add_parser("export").add_argument("path", type=Path)
    sub.add_parser("sync").add_argument("id")
    sub.add_parser("notes", help="Read shared review summaries without activating lessons")
    sub.add_parser("publish-note", help="Publish a curated summary and verified lessons").add_argument("path", type=Path)
    s = sub.add_parser("import-note", help="Activate reviewed lessons locally for this shared project")
    s.add_argument("id")
    s.add_argument("--confirm", required=True, help="Full fingerprint from notes")
    sub.add_parser("lessons")
    s = sub.add_parser("activity", help="Show project memory and seven days of local activity")
    s.add_argument("--markdown", action="store_true", help="Print a Markdown snapshot for a private notebook")
    s.add_argument("--include-d1", action="store_true", help="Read all authorized D1 sources for this cloud project")
    s.add_argument("--vault", type=Path, help="Refresh a generated note in this private directory")
    for name in ("show", "payload", "resume", "run", "respond", "verify", "lesson", "outcomes"):
        s = sub.add_parser(name)
        s.add_argument("id")
        if name == "run":
            s.add_argument("--approve-usd", type=Decimal, required=True, help="Total authorized across both rounds")
            s.add_argument("--confirm", required=True, help="Current preview fingerprint")
        if name == "respond":
            s.add_argument("number", type=int)
            s.add_argument("status", choices=["accepted", "disputed", "deferred"])
            s.add_argument("reason")
        if name == "lesson":
            s.add_argument("action")
            s.add_argument("--when", required=True)
            s.add_argument("--prevents", required=True)
            s.add_argument("--exception")
            s.add_argument("--basis", choices=["test", "independent", "user"], required=True)
            s.add_argument("--evidence", required=True)
            s.add_argument("--shared", action="store_true")
    for name in ("retire", "restore", "supersede", "forget"):
        s = sub.add_parser(name)
        s.add_argument("number", type=int)
        if name == "supersede":
            s.add_argument("replacement", type=int, help="An already verified active lesson number")
        if name == "forget":
            s.add_argument("--confirm", required=True, help="Exact retired lesson text")
    if sys.argv[1:] in ([], ["--help"], ["-h"]):
        print("""InferTrim - Estimate costs and route coding tasks

  infertrim estimate "Check totals" app.py   Compare model costs offline
  infertrim route --task "Check totals"     Show the default or selected model
  infertrim setup                           Connect Codex in this directory
  infertrim key openai                      Save a dedicated key
  infertrim budget                          Show local MCP limits and spending
  infertrim usage                           Compare development spending with Sol

Paid OpenAI delegation and Jev routing are off by default.
Use infertrim COMMAND --help, infertrim mcp --help or infertrim --help-all.""")
        p.exit()
    if sys.argv[1:] == ["--help-all"]:
        p.print_help()
        print("Commands:", ", ".join(sub.choices))
        p.exit()
    return p.parse_args()


def usage(db, project):
    """Count each new submission once, including requests awaiting reconciliation."""
    groups = {}
    development = dict(submitted=0, accepted=0, reworked=0, discarded=0, unknown=0, unpriced=0,
                       units=0, jev_tokens=0, sol_units=0, incomparable=0)
    for role, model, lessons, status, cost, tokens, outcome, usage_json in db.execute("""
        SELECT json_extract(body,'$.spec.role'), json_extract(body,'$.spec.model'),
               json_extract(body,'$.rounds[0].delegation.lessons'),
               json_extract(body,'$.rounds[0].status'), json_extract(body,'$.rounds[0].cost'),
               coalesce(json_extract(body,'$.spec.routing.input_tokens'),0),
               json_extract(body,'$.rounds[0].delegation.outcome'), json_extract(body,'$.rounds[0].usage')
        FROM reviews WHERE (project=?1 OR (?1 IS NULL AND project LIKE 'mcp:%')) AND json_type(body,'$.rounds[0].delegation')='object'
        AND datetime(json_extract(body,'$.rounds[0].started'))>=datetime('now','-7 days')""", (project,)):
        key = role, model, bool(lessons)
        group = groups.setdefault(key, dict(role=role, model=model, lessons_included=bool(lessons), submitted=0,
            completed=0, accepted=0, reworked=0, discarded=0, unknown=0, unpriced=0, units=0, jev_tokens=0))
        for row in (group, development) if role == "develop" else (group,):
            row["submitted"] += 1
            row["units"] += cost or 0
            row["unpriced"] += cost is None
            row["jev_tokens"] += tokens
            if status == "complete":
                row[outcome or "unknown"] += 1
        if status == "complete":
            group["completed"] += 1
        if role == "develop":
            usage = json.loads(usage_json) if usage_json else None
            if not usage or usage["output_tokens"] > router.MODELS["sol"].max_output_tokens:
                development["incomparable"] += 1
            else:
                development["sol_units"] += e.usage_cost("sol", usage, cache=True)
    for group in groups.values():
        group["openai_usd"] = group.pop("units") / router.UNIT
    openai = Decimal(development.pop("units")) / router.UNIT
    jev = development["jev_tokens"] * router.JEV_INPUT_USD
    total = openai + jev
    baseline = Decimal(development.pop("sol_units")) / router.UNIT
    priced = development["submitted"] and not development["unpriced"]
    comparable = priced and not development["incomparable"]
    accepted = development["accepted"]
    development.update(openai_usd=float(openai), estimated_jev_usd=float(jev),
                       estimated_total_usd=float(total) if priced else None,
                       estimated_sol_usd=float(baseline) if comparable else None,
                       estimated_net_savings_usd=float(baseline - total) if comparable else None,
                       estimated_usd_per_accepted=float(total / accepted) if priced and accepted else None)
    return dict(days=7, scope=project or "local_mcp", baseline="Sol at the same recorded token counts",
                development=development, groups=list(groups.values()))


def db_open(home=None, *, maintain=True):
    home = home or review_home()
    home.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(home / "history.sqlite3", isolation_level=None)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS local_budget(
          id INTEGER PRIMARY KEY CHECK(id=1), monthly INTEGER NOT NULL, task INTEGER);
        INSERT OR IGNORE INTO local_budget(id,monthly) VALUES(1,0);
        CREATE TABLE IF NOT EXISTS reviews(
          id TEXT PRIMARY KEY, project TEXT, body TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS guidance(
          project TEXT PRIMARY KEY, pin TEXT NOT NULL, body TEXT NOT NULL, checksum TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS candidates(
          project TEXT, origin TEXT PRIMARY KEY, lesson TEXT,
          expires TEXT DEFAULT (datetime('now','+7 days')));
        CREATE TABLE IF NOT EXISTS lessons(
          id INTEGER PRIMARY KEY, project TEXT, shared INTEGER, origin TEXT,
          text TEXT, basis TEXT, evidence TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP, retired TEXT);
        CREATE TABLE IF NOT EXISTS replacements(
          original INTEGER PRIMARY KEY, replacement INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS lesson_versions(
          lesson_id INTEGER PRIMARY KEY, revision INTEGER NOT NULL);
        CREATE VIEW IF NOT EXISTS project_lessons AS
          SELECT * FROM lessons l WHERE basis!='deleted' AND (basis!='collection' OR EXISTS (
            SELECT 1 FROM guidance g, json_each(g.body) item
            WHERE g.project=l.project AND json_extract(item.value,'$.number')=l.id));
        CREATE TEMP VIEW available_lessons AS
          SELECT id,project,text,retired,shared FROM project_lessons WHERE basis!='collection';
        CREATE TABLE IF NOT EXISTS recall_seen(
          token TEXT PRIMARY KEY, project TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS memory_events(
          project TEXT, kind TEXT, lesson_id INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP);
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS recall_results(
          project TEXT, lookup TEXT, lesson_id INTEGER, outcome TEXT,
          created TEXT DEFAULT CURRENT_TIMESTAMP, max_lesson_id INTEGER, session_hash TEXT,
          PRIMARY KEY(project,lookup,lesson_id));
        DELETE FROM recall_results WHERE created < datetime('now','-7 days');
        DELETE FROM memory_events WHERE created < datetime('now','-7 days');
    """)
    with db:
        for table in ("lessons", "candidates", "recall_results"):
            if db.execute(f"SELECT 1 FROM pragma_table_info('{table}') WHERE name='domain'").fetchone():
                db.execute(f"ALTER TABLE {table} DROP COLUMN domain")
        # Seed only once. An existing empty table can mean an explicit opt-out.
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='retention'").fetchone():
            db.execute("""CREATE TABLE retention(
                id INTEGER PRIMARY KEY CHECK(id=1), days INTEGER NOT NULL CHECK(days>=7), last_run TEXT)""")
            db.execute("INSERT INTO retention(id,days) VALUES(1,7)")
        if not db.execute("SELECT 1 FROM pragma_table_info('candidates') WHERE name='verification'").fetchone():
            db.execute("ALTER TABLE candidates ADD COLUMN verification TEXT")
        if not db.execute("SELECT 1 FROM pragma_table_info('recall_results') WHERE name='max_lesson_id'").fetchone():
            db.execute("ALTER TABLE recall_results ADD COLUMN max_lesson_id INTEGER")
        if not db.execute("SELECT 1 FROM pragma_table_info('recall_results') WHERE name='session_hash'").fetchone():
            db.execute("ALTER TABLE recall_results ADD COLUMN session_hash TEXT")
        if not db.execute("SELECT 1 FROM pragma_table_info('recall_results') WHERE name='pool_digest'").fetchone():
            db.execute("ALTER TABLE recall_results ADD COLUMN pool_digest TEXT")
        if not db.execute("SELECT 1 FROM pragma_table_info('recall_seen') WHERE name='project'").fetchone():
            db.execute("ALTER TABLE recall_seen ADD COLUMN project TEXT NOT NULL DEFAULT ''")
    db.execute("DELETE FROM recall_seen WHERE created < datetime('now','-7 days')")
    review_memory.migrate_inline(db)
    # Old note imports were globally visible outside their project's sync lifecycle.
    db.execute("UPDATE lessons SET shared=0 WHERE basis='reviewed_note' AND shared=1")
    db.execute("UPDATE candidates SET expires=datetime('now','+7 days') WHERE expires>datetime('now','+7 days')")
    db.execute("DELETE FROM candidates WHERE expires<=CURRENT_TIMESTAMP AND verification IS NULL")
    if maintain and db.execute("SELECT 1 FROM retention WHERE last_run IS NOT date('now')").fetchone():
        cleanup(db, None, None, apply=True)
    return db


def decision(finding, status, reason, at):
    return dict(finding=finding, status=status, reason=reason, at=at)


def decision_history(r):
    if "decision_history" in r:
        return r["decision_history"]
    # Older records kept only the final status and the last human explanation.
    events = []
    for number, item in r.pop("responses", {}).items():
        if item["status"] == "resolved":
            events.append(decision(int(number), "accepted", item["reason"], None))
        events.append(decision(int(number), item["status"], item["reason"], None))
    r["decision_history"] = events
    return events


def latest(events, *, include_resolution=True):
    return {str(event["finding"]): dict(status=event["status"], reason=event["reason"])
            for event in events if include_resolution or event["status"] != "resolved"}


def usage_summary(r):
    tokens = dict(input_tokens=0, output_tokens=0, cached_tokens=0, cache_write_tokens=0)
    savings = 0
    for item in r["rounds"]:
        if "usage" not in item or "cost" not in item:
            continue
        usage = item["usage"]
        details = usage.get("input_tokens_details") or {}
        for field in tokens:
            tokens[field] += (usage if field in ("input_tokens", "output_tokens") else details).get(field, 0)
        if item.get("cache_accounted"):
            baseline = router.MODELS[r["spec"]["model"]].cost_units(usage["input_tokens"], usage["output_tokens"])
            savings += baseline - item["cost"]
    return dict(**tokens, cache_savings_usd=savings / UNIT)


def private_note(text):
    return e.sensitive(text) or re.search(
        r"\b(?:bearer\s+\S+|(?:api[_-]?key|password|secret|token)\s*[:=]\s*\S+|gh[pousr]_[A-Za-z0-9]{20,})",
        text, re.I)


def check_observation(db, project, lesson, evidence):
    def normalized(value):
        return " ".join(value.split()).casefold().rstrip(".!?")

    if len(evidence) > 600 or private_note(evidence):
        raise ValueError("Supply a short verification summary without private data")
    observed = normalized(evidence)
    prior = db.execute("""SELECT text FROM lessons WHERE text IS NOT NULL
                          AND (project=? OR (shared=1 AND retired IS NULL))
                          UNION SELECT text FROM available_lessons WHERE project=? AND retired IS NULL""", (project, project))
    if not observed or observed == normalized(lesson) or any(observed == normalized(t) for t, in prior):
        raise ValueError("Describe an independent observation instead of repeating a lesson")


def existing_rule(db, project, text):
    for number, check in db.execute("""SELECT id,text FROM project_lessons
            WHERE project=? AND basis='collection'""", (project,)):
        if text == " ".join(check.split()):
            return dict(status="duplicate", lesson=number)
    banked = db.execute("""SELECT max(id) FROM available_lessons WHERE project=? AND text=?
                          AND id>=4503599627370496""", (project, text)).fetchone()[0]
    if banked:
        return dict(status="duplicate", lesson=banked)
    # Forgotten pre-upgrade rules retain only the original hash.
    origins = [e.fingerprint(["ordinary", project, label, text])[:16] for label in ("engineering", "finance")]
    saved = db.execute("""SELECT id,retired,basis FROM lessons
        WHERE project=? AND (text=? OR (basis='deleted' AND origin IN (?,?,?)))
        ORDER BY retired IS NULL DESC, id DESC LIMIT 1""",
        (project, text, e.fingerprint(["ordinary", project, text])[:16], *origins)).fetchone()
    if saved:
        return dict(status="retired" if saved[1] or saved[2] == "deleted" else "duplicate", lesson=saved[0])
    return None


def propose(db, project, text, origin=None):
    text = " ".join(text.split())
    if not text or len(text) > 600 or private_note(text):
        raise ValueError("Supply a short lesson without private data")
    existing = existing_rule(db, project, text)
    if existing:
        return existing
    pending = db.execute("SELECT origin FROM candidates WHERE project=? AND lesson=? ORDER BY rowid LIMIT 1",
                         (project, text)).fetchone()
    if pending:
        return dict(status="pending", id=pending[0])
    key = origin or e.fingerprint(["ordinary", project, text])[:16]
    db.execute("""INSERT INTO candidates(project,origin,lesson,expires)
                  VALUES(?,?,?,datetime('now','+7 days'))""", (project, key, text))
    db.execute("INSERT INTO memory_events(project,kind) VALUES(?,'proposed')", (project,))
    return dict(status="proposed", id=key)


def lesson_text(fields):
    if not isinstance(fields, dict) or fields.keys() != e.LESSON["properties"].keys():
        raise ValueError("Supply when, action, prevents and exception (null if absent)")
    parts = {}
    for key, value in fields.items():
        if key == "exception" and value is None:
            continue
        part = " ".join(value.split()).rstrip("., ") if isinstance(value, str) else ""
        if not any(c.isalnum() for c in part):
            raise ValueError(f"Supply a nonempty {key} for the lesson")
        parts[key] = part
    if len({part.casefold() for part in parts.values()}) != len(parts):
        raise ValueError("Give distinct lesson fields")
    text = f"When {parts['when']}, {parts['action']} to prevent {parts['prevents']}."
    if "exception" in parts:
        text += f" Exception: {parts['exception']}."
    if len(text) > 600 or private_note(text):
        raise ValueError("Supply a lesson of at most 600 characters without private data")
    return text


def learn(db, project, lesson, verification, *, publish=False):
    """Save an observed rule and its proof together, or leave an unverified proposal."""
    text = lesson_text(lesson)
    db.execute("BEGIN IMMEDIATE")
    with db:
        result = propose(db, project, text)
        origin = result.get("id") if verification is not None else None
        if origin:
            result = _apply_feedback(db, project, origin, "verified", verification, publish)
    if origin:
        return dict(finish_feedback(db, project, origin, result), id=origin)
    if result["status"] == "proposed":
        result["related"] = recall(db, project, text, track=False)
    return result


def feedback(db, project, origin, outcome, verification, *, publish=False):
    if publish and not project.startswith("cloud:"):
        raise ValueError("Expected a cloud project")
    db.execute("BEGIN IMMEDIATE")
    with db:
        result = _apply_feedback(db, project, origin, outcome, verification, publish)
    return finish_feedback(db, project, origin, result)


def finish_feedback(db, project, origin, result):
    if result["status"] != "pending":
        return result
    try:
        duplicates = cloud.sync_lessons(db, project.removeprefix("cloud:"))
    except OSError:
        return result
    if origin in duplicates and duplicates[origin] is None:
        return dict(status="duplicate", sync="complete")
    row = db.execute("SELECT id,retired FROM lessons WHERE project=? AND origin=?",
                     (project, duplicates.get(origin, origin))).fetchone()
    if not row:
        return result
    status = "duplicate" if origin in duplicates else "activated"
    return dict(status="retired" if row[1] else status, lesson=row[0], sync="complete")


def _apply_feedback(db, project, origin, outcome, verification, publish):
    prior = db.execute("""SELECT id, retired FROM lessons WHERE project=? AND origin=?
                          AND basis IN ('feedback','synced','deleted')""", (project, origin)).fetchone()
    if prior:
        db.execute("DELETE FROM candidates WHERE project=? AND origin=?", (project, origin))
        return dict(status="retired" if prior[1] else "unchanged", lesson=prior[0])
    row = db.execute("""SELECT lesson,verification FROM candidates
                     WHERE project=? AND origin=? AND (expires>CURRENT_TIMESTAMP OR verification IS NOT NULL)""",
                     (project,origin)).fetchone()
    if not row:
        return dict(status="no_candidate")
    result = dict(status="discarded")
    if outcome == "verified":
        lesson, queued = row
        check_observation(db, project, lesson, verification)
        existing = existing_rule(db, project, lesson)
        if existing:
            result = existing
        elif publish or queued:
            db.execute("UPDATE candidates SET verification=coalesce(verification,?) WHERE project=? AND origin=?",
                       (verification, project, origin))
            return dict(status="pending", sync="pending")
        else:
            number = db.execute("""INSERT INTO lessons(project,shared,origin,text,basis,evidence)
                VALUES(?,0,?,?,'feedback',?)""",(project,origin,lesson,verification)).lastrowid
            result = dict(status="activated", lesson=number)
    else:
        db.execute("INSERT INTO memory_events(project,kind) VALUES(?,'rejected')", (project,))
    db.execute("DELETE FROM candidates WHERE project=? AND origin=?", (project,origin))
    return result


def memory_activity(db, project):
    _, cases, _ = review_memory.guidance(db, project)
    components = {case["number"]: case["component"] for case in cases}
    now, since = db.execute("SELECT CURRENT_TIMESTAMP, datetime('now','-7 days')").fetchone()
    proposed, rejected, recalls = db.execute("""SELECT count(*) FILTER(WHERE kind='proposed'),
        count(*) FILTER(WHERE kind='rejected'), count(*) FILTER(WHERE kind='recall') FROM memory_events
        WHERE project=? AND created>=?""", (project, since)).fetchone()
    uses = dict(db.execute("""SELECT lesson_id,count(*) FROM memory_events
        WHERE project=? AND created>=? AND kind='included' GROUP BY lesson_id""", (project, since)))
    verified, retired = db.execute("""SELECT count(*) FILTER(WHERE basis='feedback' AND created>=?),
        count(*) FILTER(WHERE retired>=?) FROM lessons WHERE project=?""", (since, since, project)).fetchone()
    totals = dict(useful=0, ignored=0, missed=0, unrated=0)
    ratings = {}
    for number, outcome, count in db.execute("""SELECT lesson_id,coalesce(outcome,'unrated'),count(*)
            FROM recall_results WHERE project=? AND created>=? AND lesson_id>0 GROUP BY 1,2""", (project, since)):
        ratings.setdefault(number, {})[outcome] = count
        totals[outcome] += count
    active, inactive = [], []
    for num, text, basis, origin, evidence, created, stamp, replacement in db.execute("""
            SELECT id,text,basis,origin,evidence,created,retired,replacement FROM project_lessons
            LEFT JOIN replacements ON original=id WHERE project=? ORDER BY id DESC""", (project,)):
        item = dict(number=num, text=text, basis=basis, origin=origin, evidence=evidence,
                    created=created, inclusions=uses.get(num, 0), ratings=ratings.get(num, {}), kind="guidance")
        if basis == "collection":
            item.update(kind="check", title=evidence, component=components.get(num))
        if stamp:
            inactive.append(dict(item, retired=stamp, replacement=replacement))
        else:
            active.append(item)
    pending = [dict(origin=origin, text=text, expires=expires) for origin, text, expires in db.execute(
        """SELECT origin,lesson,CASE WHEN verification IS NULL THEN expires END
           FROM candidates WHERE project=? AND (expires>? OR verification IS NOT NULL) ORDER BY expires""",
        (project, now))]
    if db.execute("SELECT 1 FROM sqlite_temp_master WHERE name='bank'").fetchone():
        # A bank lookup uses a stable number, while edits still use the source's local number.
        indexed = {item["text"]: item for item in active if item["kind"] == "guidance"}
        visible = set()
        for number, text in db.execute("""SELECT id,text FROM available_lessons
                WHERE project=? AND id>=4503599627370496 ORDER BY text""", (project,)):
            visible.add(text)
            item = indexed.get(text)
            if item is None:
                item = dict(number=number, text=text, basis="bank", origin="", evidence="",
                            created="", inclusions=0, ratings={}, kind="guidance")
                active.append(item)
            item["bank_number"] = number
            item["inclusions"] += uses.get(number, 0)
            for outcome, count in ratings.get(number, {}).items():
                item["ratings"][outcome] = item["ratings"].get(outcome, 0) + count
        active = [item for item in active if item["basis"] not in ("synced","feedback","reviewed_note")
                  or item["text"] in visible]
    useful_rules = sum(1 for item in active + inactive
                       if item["basis"] in ("feedback", "synced", "bank", "reviewed_note") and item["ratings"].get("useful"))
    completed = dict(db.execute("""SELECT json_extract(body,'$.spec.role'),
        count(DISTINCT coalesce(json_extract(body,'$.rounds[0].response_id'), id))
        FROM reviews WHERE project=? AND json_extract(body,'$.rounds[0].status')='complete'
        AND datetime(json_extract(body,'$.rounds[0].started'))>=? GROUP BY 1""", (project, since)))
    return dict(project=project, as_of_utc=now, active=active, retired=inactive, pending=pending,
                completed_by_role=completed,
                week=dict(proposed=proposed, verified=verified, rejected=rejected, recalls=recalls,
                          retired=retired, inclusions=sum(uses.values()), useful_learned_rules=useful_rules, **totals),
                note="Local recall feedback over seven days. " + ", ".join(f"{n} {k}" for k,n in totals.items())
                + f". Distinct learned rules rated useful: {useful_rules}. Unrated means no feedback. Counts start at upgrade.")


def activity_markdown(report, wording=None):
    def plain(value):
        # Render model and user text literally, including Obsidian links and embeds.
        return "".join(c if c.isalnum() or c in " .,:;()-_/'" else f"&#{ord(c)};" for c in " ".join((value or "").split()))

    wording = wording or {}
    project = report["project"].removeprefix("cloud:").removeprefix("mcp:")
    title = " ".join(w.capitalize() for w in project.split("-")).replace("Marketdata", "Market Data").replace("Infertrim", "InferTrim")
    lines = [f"# {plain(title)}", ""]
    stamp = f"Updated {report['as_of_utc']} UTC"
    if "catalog" in report:
        groups = {}
        for item in report["catalog"]:
            groups.setdefault(item["status"], []).append(item)
        lines.extend([f"{len(report['catalog'])} checks · {stamp}", ""])
        refs = ["> [!info]- Sources and original wording"]
        for state, items in sorted(groups.items()):
            label = plain(state.capitalize())
            lines.extend([f"## {label} ({len(items)})", ""])
            for n, item in enumerate(sorted(items, key=lambda x: x["title"].casefold()), 1):
                text = item["text"]
                name = plain(item["title"])
                lines.extend([f"{n}. **{name}**  ", f"    {plain(wording.get(text, text))}", ""])
                refs.append(f"> - **{label} {n}** · {name} · {plain(item['origin'])}")
                if text in wording:
                    refs.append(f">   - {plain(text)}")
        return "\n".join(lines + refs)

    lines.extend([stamp, ""])
    groups = {"guidance": [], "check": []}
    for item in report["active"]:
        groups[item["kind"]].append(item)
    for kind, items in groups.items():
        check = kind == "check"
        label = "Regression checks" if check else "Project guidance"
        if not check and any("bank_number" in item for item in items):
            label = "Shared guidance"
        lines.append(f"## {label} ({len(items)})")
        for index, item in enumerate(items, 1):
            text = item["text"]
            if item["basis"] == "bank":
                lines.extend(["", f"{index}. {plain(wording.get(text, text))}"])
                if item["ratings"]:
                    lines.append("    " + ", ".join(f"{n} {k}" for k,n in item["ratings"].items()))
                continue
            name = f"{plain(item['component'])} · {plain(item['title'])} · " if check else ""
            lines.extend(["", f"**{name}Lesson {item['number']}**", "", plain(wording.get(text, text)), "",
                          "> [!example]- Source" if check else "> [!example]- Evidence and source"])
            if text in wording:
                lines.extend([f"> **Original wording** · {plain(text)}", ">"])
            if item.get("ratings"):
                lines.append("> Recall feedback · " + ", ".join(f"{n} {k}" for k,n in item["ratings"].items()))
            if not check:
                lines.extend([f"> {plain(item['evidence'])}", ">"])
            lines.extend([f"> {item['created']} UTC · {plain(item['basis'])} · {plain(item['origin'])}",
                          f"> Included in {item['inclusions']} completed requests in the last seven days."])
        lines.append("")
    for key, label in (("pending", "Unverified candidates"), ("retired", "Retired lessons")):
        if report[key]:
            lines.extend(["", f"## {label} ({len(report[key])})", ""])
        for item in report[key]:
            if key == "pending":
                state = f"expires {item['expires']} UTC" if item["expires"] else "waiting for D1"
                lines.append(f"- {plain(item['text'])} ({state})")
            else:
                successor = f" → lesson {item['replacement']}" if item["replacement"] else ""
                lines.append(f"- Lesson {item['number']}{successor} · {plain(item['text'])}")
    lines.extend(["", "> [!info]- Activity over the last seven days", ">",
                  "> | Activity | Count |", "> | --- | ---: |"])
    for role, count in report.get("completed_by_role", {}).items():
        lines.append(f"> | Completed {plain(role)} | {count} |")
    for key, value in report["week"].items():
        lines.append(f"> | {key.replace('_', ' ').capitalize()} | {value} |")
    lines.extend([">", "> " + report["note"]])
    return "\n".join(lines)


def write_snapshot(report, vault):
    project = report["project"]
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", project).strip("-")[:64]
    kind = "catalog" if "catalog" in report else "memory"
    vault.mkdir(parents=True, exist_ok=True)
    target = vault / f"InferTrim-{slug}-{kind}.md"
    prefix = f"<!-- InferTrim {e.fingerprint(project)} "
    if target.exists():
        previous = target.read_text(encoding="utf8")
        if previous.startswith(prefix):
            marker, _, saved = previous.partition("\n")
        else:
            saved, _, marker = previous.removesuffix("\n").rpartition("\n")
        if marker != prefix + e.fingerprint(saved) + " -->":
            raise ValueError("Snapshot was edited. Move the existing note before refreshing.")
    edits = vault / ".infertrim-wording.json"
    wording = json.loads(edits.read_text(encoding="utf8")) if edits.exists() else {}
    if not isinstance(wording, dict) or not all(isinstance(v, str) and v.strip() for v in wording.values()):
        raise ValueError("Expected a mapping of original text to display text")
    body = activity_markdown(report, wording) + "\n"
    temporary = target.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(body + "\n" + prefix + e.fingerprint(body) + " -->\n", encoding="utf8", newline="\n")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return str(target)


class LessonRoutingError(Exception):
    pass


def lesson_ids(db, project):
    rows = db.execute("""SELECT text,max(id) FROM available_lessons
                         WHERE project=? AND retired IS NULL
                         AND length(text) BETWEEN 1 AND 600
                         GROUP BY text ORDER BY text""", (project,))
    return {text: number for text, number in rows if text.strip() and not e.sensitive(text)}


def project_lessons(db, project):
    return list(lesson_ids(db, project))


def first_notice(db, project, session, value):
    token = e.fingerprint([project, session, value])
    if not db.execute("INSERT OR IGNORE INTO recall_seen(token,project) VALUES(?,?)", (token, project)).rowcount:
        return False
    db.execute("""DELETE FROM recall_seen WHERE rowid IN
                  (SELECT rowid FROM recall_seen WHERE project=? ORDER BY rowid DESC LIMIT -1 OFFSET 512)""",
               (project,))
    return True


def relevant(task, pool, ranker=None, *, useful=()):
    def words(text):
        return {word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith("ss")
                else word for word in review_memory.terms(text)}

    query = words(task) - {"please", "can", "you", "fix", "implement", "continue", "thank", "okay", "now", "just", "help"}
    if len(query) < 2 or not pool:
        return []

    def overlap(text):
        terms = words(text)
        matches = len(query & terms)
        return matches / (len(query) * len(terms)) ** .5 if matches >= 2 else 0

    ranked = sorted(((overlap(text), text in useful, text) for text in pool), reverse=True)
    chosen = [text for score, _, text in ranked if score >= .20][:3]
    if chosen:
        return chosen
    if ranker is None:
        from memory_semantic import LessonRanker
        ranker = LessonRanker()
    return ranker.shortlist(task, pool, e.fingerprint(pool), min_score=.45)[0]


def recall(db, project, task, ranker=None, session=None, *, track=True, receipt=None):
    task = task.strip()[:4000]
    ids = lesson_ids(db, project)
    pool = list(ids)
    useful = {text for text, in db.execute("""SELECT l.text FROM recall_results r
        JOIN available_lessons l ON l.project=r.project AND l.id=r.lesson_id
        WHERE r.project=? AND l.retired IS NULL AND r.outcome='useful'
        AND r.created>=datetime('now','-7 days')""", (project,))}
    chosen = relevant(task, pool, ranker, useful=useful)
    _, checks = review_memory.select(db, project, dict(task=task, files=[]))
    if not checks and not chosen and (session or receipt is None):
        return []
    db.execute("BEGIN IMMEDIATE")
    with db:
        active = lesson_ids(db, project)
        if checks:
            _, cases, _ = review_memory.guidance(db, project)
            current = {case["number"] for case in cases}
            checks = {text: num for text, num in checks.items() if num in current}
        matches = combine_lessons(checks, [text for text in chosen if text in active])
        selected = [text for text in matches
                    if not session or first_notice(db, project, session, text)]
        if receipt is not None and (selected or not session):
            lookup = uuid.uuid4().hex[:16]
            numbers = [checks.get(text) or active[text] for text in selected]
            max_id, = db.execute("SELECT coalesce(max(id),0) FROM lessons").fetchone()
            session_hash = e.fingerprint([project, session]) if session else None
            pool_digest = e.fingerprint(ids)
            db.executemany("""INSERT INTO recall_results(project,lookup,lesson_id,max_lesson_id,session_hash,pool_digest)
                              VALUES(?,?,?,?,?,?)""", [(project,lookup,n,max_id,session_hash,pool_digest)
                                                        for n in numbers or [0]])
            receipt.update(lookup=lookup, lesson_numbers=numbers)
        if selected and track:
            db.execute("INSERT INTO memory_events(project,kind) VALUES(?,'recall')", (project,))
        return selected


def rate_recall(db, project, lookup, number, outcome):
    if outcome not in ("useful", "ignored", "missed") or not number or number < 1:
        raise ValueError("Supply the lookup ID and a positive lesson_number")
    db.execute("BEGIN IMMEDIATE")
    with db:
        rows = db.execute("""SELECT lesson_id,outcome,created,max_lesson_id,pool_digest FROM recall_results
            WHERE project=? AND lookup=? AND created>=datetime('now','-7 days')""", (project, lookup)).fetchall()
        if not rows:
            raise ValueError("Unknown or expired lookup in this project")
        _, _, created, max_id, digest = rows[0]
        shown = {n: verdict for n,verdict,_,_,_ in rows}
        if number in shown and shown[number] == outcome:
            return dict(status=outcome)
        if outcome == "missed":
            ids = lesson_ids(db, project)
            if number >= 2**52:
                eligible = number in ids.values() and digest == e.fingerprint(ids)
            else:
                eligible = db.execute("""SELECT 1 FROM project_lessons WHERE project=? AND id=?
                    AND retired IS NULL AND created<=? AND (id<=? OR (? IS NULL AND created<?))
                    AND (? OR basis='collection')""",
                    (project, number, created, max_id, max_id, created, number in ids.values())).fetchone()
            if number in shown or not eligible:
                raise ValueError("Choose an omitted active lesson from this lookup's scope")
            db.execute("""INSERT INTO recall_results(project,lookup,lesson_id,outcome,created,max_lesson_id)
                          VALUES(?,?,?,?,?,?)""", (project,lookup,number,outcome,created,max_id))
        elif number not in shown or shown[number] is not None:
            raise ValueError("Choose an unrated lesson returned by this lookup")
        else:
            db.execute("UPDATE recall_results SET outcome=? WHERE project=? AND lookup=? AND lesson_id=?",
                       (outcome,project,lookup,number))
    return dict(status=outcome)


def combine_lessons(checks, guidance):
    ranked = list(checks)
    return list(dict.fromkeys([*ranked[:2], *guidance, *ranked[2:]]))[:3]


def source_digest(payload, sources):
    answer = json.loads(payload["input"][-1]["content"]).get("answer")
    return e.fingerprint([sources, answer])


def matching_review(db, project, root, spec, checks):
    rows = db.execute("SELECT body FROM reviews WHERE project=? ORDER BY rowid DESC", (project,))
    for body, in rows:
        old = json.loads(body)
        if old.get("compacted") or len(old["rounds"]) != 1 or old["rounds"][0]["status"] != "complete":
            continue
        saved = old["spec"]
        if any(saved.get(k) != spec.get(k) for k in ("role", "policy", "files", "answer", "task", "action", "lesson_prompt")):
            continue
        if saved.get("blind") or saved.get("memory") != spec.get("memory") or saved.get("learning") != spec.get("learning"):
            continue
        if bool(saved.get("cache")) != spec["cache"]:
            continue
        if "policy" not in spec and spec["model"] != saved["model"]:
            continue
        if saved.get("routing", {}).get("retrieval") == "unavailable":
            continue
        context, _ = active_lessons(db, project, saved, checks)
        payload, _, _ = e.prepare(root, saved, context)
        item = old["rounds"][0]
        if item["digest"] == e.fingerprint(payload):
            pending = db.execute("SELECT lesson FROM candidates WHERE project=? AND origin=?",
                                 (project, old["id"])).fetchone()
            return dict(summary(old), reused=True, api_requests=0, new_cost_usd=0, candidate=pending[0] if pending else None,
                        result=item["result"], responses=latest(decision_history(old)))
    return None


def active_lessons(db, project, spec, checks):
    if spec.get("blind") or spec.get("learning") is False:
        return [], []
    if "lesson_pool" in spec:
        ids = lesson_ids(db, project)
        pool = list(ids)
        if e.fingerprint(pool) != spec["lesson_pool"]:
            raise LessonRoutingError("Project lessons changed. Prepare a new request.")
        selected = spec.get("selected_lesson")
        choice = next((text for text in pool if e.fingerprint(text) == selected), None) if selected else None
        chosen = {choice: ids[choice]} if choice else {}
        chosen.update(checks)
        return list(chosen), [num for num in chosen.values() if num is not None]

    rows = db.execute("""SELECT CASE WHEN project=? THEN id END,text FROM available_lessons
        WHERE retired IS NULL AND (shared=1 OR project=?)
        ORDER BY id DESC""", (project, project))
    ids = {}
    for num, text in rows:
        ids.setdefault(text, num)
    pool = sorted(text for text in ids if text.strip() and len(text) <= 600 and not e.sensitive(text))
    texts = combine_lessons(checks, relevant(spec["task"][:4000], pool))
    ids.update(checks)
    return texts, [ids[text] for text in texts if ids[text] is not None]


def summary(r):
    pending = r["rounds"][-1] if r["rounds"] else r["routing_attempt"]
    spec = r["spec"]
    return dict(background=spec.get("background", False), response_id=pending.get("response_id"),
                error=pending.get("error"), client_request_id=pending.get("client_request_id"),
                action=spec.get("action"), max_output_tokens=spec.get("max_output_tokens", 4096), memory=spec.get("memory"), blind=spec.get("blind", False), usage=usage_summary(r), cache=spec.get("cache", False), id=r["id"], routing=spec.get("routing"),
                role=spec["role"], model=spec["model"],
                round=len(r["rounds"]), status=pending["status"], compacted=r.get("compacted", False),
                spent_usd=sum(x.get("cost", 0) for x in r["rounds"]) / UNIT,
                pending_reserve_usd=pending["reserve"]/UNIT if pending["status"] in ("pending", "in_flight") else 0,
                uncertain_usd=(pending["reserve"]/UNIT if pending["status"] == "needs_reconciliation"
                               and "cost" not in pending else 0),
                limit_usd=r.get("limit", 0)/UNIT)


def outcome_report(db, project, record):
    rounds = record["rounds"]
    if record.get("spec", {}).get("role") == "develop" or (rounds and rounds[0].get("role") == "develop"):
        raise ValueError("No review outcomes for development proposals")
    if not rounds or not rounds[0].get("result"):
        raise ValueError("A completed review is required")
    events = decision_history(record)
    promoted = db.execute("SELECT id,basis,retired FROM lessons WHERE project=? AND origin=? ORDER BY id",
                          (project, record["id"]))
    spec = record.get("spec", {})
    return dict(id=record["id"], model=rounds[0]["model"], memory=spec.get("memory"),
                blind=spec.get("blind", False) if spec else None, routing=spec.get("routing"),
                findings=len(rounds[0]["result"]["findings"]), decisions=latest(events), history=events,
                lessons=[dict(id=n, basis=basis, retired=retired) for n, basis, retired in promoted])


def cleanup(db, project, days, *, apply=False):
    """Keep the accounting record. Never infer settlement from age or a local result."""
    db.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
    with db:
        if project is None:
            policy = db.execute("SELECT days FROM retention WHERE last_run IS NOT date('now')").fetchone()
            if not policy:
                return None
            days, = policy
            db.execute("UPDATE retention SET last_run=date('now')")
        if days < 7:
            raise ValueError("Keep at least seven days for activity reporting")
        report = dict(days=days, applied=apply, previews=0, proposals=0, bytes_removed=0)
        rows = db.execute("""
            SELECT id,project,body FROM reviews r WHERE (?1 IS NULL OR project=?1) AND created<datetime('now',?2)
            AND json_array_length(body,'$.rounds')=1
            AND NOT EXISTS (SELECT 1 FROM candidates WHERE project=r.project AND origin=r.id)
            AND (json_extract(body,'$.rounds[0].status')='pending' OR (
                json_extract(body,'$.spec.role')='develop'
                AND json_extract(body,'$.rounds[0].status')='complete'
                AND json_type(body,'$.rounds[0].result')='object'
                AND datetime(json_extract(body,'$.rounds[0].started'))<datetime('now',?2)
                AND datetime(json_extract(body,'$.rounds[0].completed_at'))<datetime('now',?2)))
        """, (project, f"-{days} days")).fetchall()
        for key, owner, body in rows:
            record = json.loads(body)
            item, = record["rounds"]
            if item["status"] == "pending":
                if set(item) != {"status","digest","reserve"} or "routing_attempt" in record:
                    continue
                report["previews"] += 1
                if apply:
                    db.execute("DELETE FROM reviews WHERE project=? AND id=?", (owner, key))
                shorter = ""
            else:
                if not (item.get("cost") and item.get("usage") and item.get("cache_accounted")):
                    continue
                if owner.startswith("cloud:") and not item.get("settled"):
                    continue
                del item["result"]
                for field in ("task", "files", "answer", "memory"):
                    record["spec"].pop(field, None)
                record["compacted"] = True
                shorter = e.encode(record)
                report["proposals"] += 1
                if apply:
                    db.execute("UPDATE reviews SET body=? WHERE project=? AND id=?", (shorter, owner, key))
            report["bytes_removed"] += len(body.encode()) - len(shorter.encode())
    return report


def mark_settled(db, project, record):
    # Patch only the acknowledged round. Feedback may have arrived during the network call.
    current = record["rounds"][-1]
    status = "complete" if current["status"] == "complete" else "incomplete"
    db.execute("""UPDATE reviews SET body=json_set(body,'$.rounds[#-1].settled',1,'$.rounds[#-1].status',?)
                  WHERE project=? AND id=? AND json_array_length(body,'$.rounds')=?
                  AND json_extract(body,'$.rounds[#-1].digest')=?
                  AND json_extract(body,'$.rounds[#-1].status')=?""",
               (status, "cloud:" + project, record["id"], len(record["rounds"]), current["digest"], current["status"]))


def settle_review(db, project, record):
    result = cloud.settle(project, record)
    if result.get("settled") is not True:
        raise ValueError("Missing settlement confirmation")
    mark_settled(db, project, record)
    return result


def recover_round(db, project, row):
    saved = db.execute("""SELECT body FROM reviews WHERE project=? AND id=?
        AND json_array_length(body,'$.rounds')=? AND NOT coalesce(json_extract(body,'$.rounds[#-1].settled'),0)""",
        ("cloud:" + project, row["id"], row["round"])).fetchone()
    if not saved:
        return
    record = json.loads(saved[0])
    current = record["rounds"][-1]
    if current["status"] not in ("complete", "needs_reconciliation"):
        return
    if (record["id"] != row["id"] or current["reserve"] != row["reserve"]
            or any(record["spec"][k] != row[k] for k in ("role", "model"))):
        raise ValueError("Mismatched reservation")
    cost = cloud.confirmed_cost(record)
    if row["actual"] is None:
        settle_review(db, project, record)
    elif row["actual"] == cost:
        mark_settled(db, project, record)
    else:
        raise ValueError("Mismatched charge")


def recover_settlements(db, project):
    # Older reviews lack local acknowledgements even when D1 received the charge.
    pending = {(key, n) for key, n in db.execute("""
        SELECT id,json_array_length(body,'$.rounds') FROM reviews
        WHERE project=? AND json_extract(body,'$.rounds[#-1].status') IN ('complete','needs_reconciliation')
        AND NOT coalesce(json_extract(body,'$.rounds[#-1].settled'),0)
        AND json_extract(body,'$.rounds[#-1].response_id') IS NOT NULL
        AND json_extract(body,'$.rounds[#-1].cost')>0
        AND json_extract(body,'$.rounds[#-1].cache_accounted')=1""", ("cloud:" + project,))}
    if not pending:
        return
    try:
        for row in cloud.history(project):
            key = row["id"], row["round"]
            if key not in pending:
                continue
            pending.remove(key)
            try:
                recover_round(db, project, row)
            except (ValueError, KeyError, TypeError, AttributeError):
                print(f"Check saved usage and reservation for {row['id']}", file=sys.stderr)
            if not pending:
                break
    except (OSError, ValueError) as exc:
        print(f"Settlement recovery deferred: {exc}", file=sys.stderr)


def configure_retention(db, a):
    if getattr(a, "cloud", None) or getattr(a, "mcp_project", None):
        raise ValueError("Automatic cleanup applies to this database. Omit the project ID.")
    if a.automatic == "off":
        db.execute("DELETE FROM retention")
        return dict(automatic=False)
    if a.days < 7:
        raise ValueError("Keep at least seven days for activity reporting")
    db.execute("""INSERT INTO retention(id,days) VALUES(1,?)
                  ON CONFLICT(id) DO UPDATE SET days=excluded.days,last_run=NULL
                  WHERE days!=excluded.days""", (a.days,))
    return dict(automatic=True, days=a.days, scope="local database")


def cloud_command(db, project, shared, a):
    if a.cmd == "publish-note":
        note = json.loads(a.path.read_text(encoding="utf-8-sig"))
        if not isinstance(note, dict) or set(note) != {"summary","evidence","lessons"}:
            raise ValueError("Expected a curated note with summary, evidence and lessons")
        if not isinstance(note["lessons"], list) or not 1 <= len(note["lessons"]) <= 10 or not all(
                isinstance(v, str) and v.strip() and len(v) <= 1200 and not private_note(v)
                for v in [note["summary"],note["evidence"]]):
            raise ValueError("Invalid note text")
        note["lessons"] = [lesson_text(fields) for fields in note["lessons"]]
        for lesson in note["lessons"]:
            check_observation(db, project, lesson, note["evidence"])
        return cloud.request(shared, "notes/" + e.fingerprint(note)[:16], note)
    if a.cmd in ("notes", "import-note"):
        notes = cloud.notes(shared)
        if a.cmd == "notes":
            return notes
        item = next((row for row in notes if row["id"] == a.id and row["confirm"] == a.confirm), None)
        if not item:
            raise ValueError("Inspect notes and confirm the full fingerprint")
        note = item["note"]
        if cloud.sync_tag(note) or not note["lessons"]:
            raise ValueError("Use lesson sync for internal records")
        cloud.record(shared, "note-" + a.id, a.confirm, cloud.decisions(notes))
        db.execute("BEGIN IMMEDIATE")
        count = cloud.cache_note(db, project, item)
        db.commit()
        return dict(imported=count)
    if a.cmd in ("history", "budget", "report"):
        return cloud.request(shared, a.cmd)
    if a.cmd == "export":
        return cloud.export(shared, a.path)
    rec = cloud.show(shared, a.id)
    if a.cmd == "outcomes":
        local = db.execute("SELECT body FROM reviews WHERE project=? AND id=?", (project, a.id)).fetchone()
        if local:
            rec["spec"] = json.loads(local[0])["spec"]
        return outcome_report(db, project, rec)
    trail = rec["decision_history"]
    if a.cmd == "show":
        return dict(rec, responses=latest(trail))
    if len(rec["rounds"]) != 1:
        raise ValueError("Verification already submitted")
    if latest(trail).get(str(a.number)) != dict(status=a.status, reason=a.reason):
        trail.append(cloud.request(shared, "respond/" + a.id, dict(
            version=len(trail), finding=a.number, status=a.status, reason=a.reason)))
    return latest(trail)


def save_review(db, project, r):
    db.execute("INSERT INTO reviews(id,project,body) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",
               (r["id"], project, e.encode(r)))
    db.commit()


def record_lesson(db, project, shared, a, r):
    if r["rounds"][-1]["status"] != "complete" or not a.evidence.strip():
        raise ValueError("Record verification evidence for a completed review")
    text = lesson_text({key: vars(a)[key] for key in e.LESSON["properties"]})
    if project.casefold() in text.casefold() or "sk-proj-" in text:
        raise ValueError("Remove private details")
    if shared:
        if a.shared:
            raise ValueError("Cloud lessons belong to one project. Omit --shared.")
        candidate = propose(db, project, text)
        if "id" not in candidate:
            return candidate
        db.commit()
        return feedback(db, project, candidate["id"], "verified", a.evidence, publish=True)
    check_observation(db, project, text, a.evidence)
    number = db.execute("""INSERT INTO lessons(project,shared,origin,text,basis,evidence)
                         VALUES(?,?,?,?,?,?)""",
                        (project,a.shared,r["id"],text,a.basis,a.evidence)).lastrowid
    db.commit()
    return {"lesson": number, "shared": a.shared, "basis": a.basis}


def review_spec(a):
    if not a.task.strip():
        raise ValueError("Provide a review question")
    if a.model is not None and a.approve_jev:
        raise ValueError("Choose a model or Jev, not both")
    review_type = getattr(a, "review_type", None)
    if review_type and not a.approve_jev:
        raise ValueError("--review-type requires --approve-jev")
    spec = dict(role=a.cmd, model=a.model or router.DEFAULT_MODEL,
                task=a.task, files=a.files, answer=getattr(a, "answer", None))
    if a.cmd == "develop":
        if a.action not in router.ACTIONS:
            raise ValueError("Choose a development action")
        spec["action"] = a.action
    spec["background"] = getattr(a, "background", False)
    spec["cache"] = getattr(a, "cache", False)
    if spec["cache"]:
        spec["source_prefix"] = True
    spec["blind"] = getattr(a, "blind", False)
    if hasattr(a, "learning"):
        spec["learning"] = a.learning and not spec["blind"]
        # Reconstruct pre-upgrade payloads unchanged when resuming paid requests.
        if spec["learning"]:
            spec["lesson_prompt"] = e.LESSON_VERSION
    return spec, review_type


def save_preview(db, project, root, r, checks, lessons, prior=None):
    spec = r["spec"]
    payload, _, reserve = e.prepare(root, spec, lessons, prior)
    digest = e.fingerprint(payload)
    r["rounds"].append(dict(status="pending", digest=digest, reserve=reserve))
    save_review(db, project, r)
    return dict(summary(r), reservation_note="No OpenAI charge or hold yet. Submission checks this upper bound.",
                checks=list(checks), files=spec["files"], answer=spec["answer"], lessons=len(lessons),
                confirm=digest, api_requests=int(prior is None and "routing" in spec))


def current_checks(db, project, spec):
    memory, checks = review_memory.select(db, project, spec)
    if spec.get("memory") != memory:
        raise ValueError("Review memory changed. Prepare a new review.")
    return checks


def create_preview(db, project, root, a):
    spec, review_type = review_spec(a)
    spec["memory"], checks = review_memory.select(db, project, spec)
    combined = (getattr(a, "lesson_ranker", None) is not None and a.cmd == "develop"
                and a.approve_jev and spec.get("learning"))
    candidates = []
    if combined:
        pool = project_lessons(db, project)
        spec["lesson_pool"] = e.fingerprint(pool)
        lessons = list(checks)
    else:
        lessons, _ = active_lessons(db, project, spec, checks)
    fresh = spec["blind"] or getattr(a, "fresh", False)
    if a.approve_jev:
        if a.cmd == "finance" and not review_type:
            review_type = "financial"
        action = spec.get("action")
        question = router.development_question(action) if action else router.SCOPE
        rules = [router.JEV_MODEL, question, vars(router.DEFAULT_POLICY), review_type]
        allowed = jev_models()
        if allowed is not None:
            rules.append(allowed)
        if combined:
            rules.extend(["minilm-top3-v1", router.LESSON_MATCH, spec["lesson_pool"]])
        spec["policy"] = e.fingerprint(rules)
    if not fresh:
        match = matching_review(db, project, root, spec, checks)
        if match:
            db.commit()
            return match
    r = dict(id=uuid.uuid4().hex[:16], spec=spec, rounds=[], decision_history=[],
             fresh=fresh)
    if a.approve_jev:
        e.prepare(root, spec, lessons)
        if combined:
            db.commit()
            candidates, method = a.lesson_ranker.shortlist(a.task, pool, spec["lesson_pool"])
            db.execute("BEGIN IMMEDIATE")
            if project_lessons(db, project) != pool:
                raise LessonRoutingError("Project lessons changed during selection.")
        try:
            jev_key = e.typesafe_key()
        except (OSError, ValueError) as exc:
            if combined:
                raise LessonRoutingError("TypeSafe is unavailable. Continue locally.") from exc
            raise
        r["routing_attempt"] = dict(status="routing_in_flight", at=datetime.now(timezone.utc).isoformat())
        save_review(db, project, r)  # Commit the attempt before releasing the DB lock for the network call.
        try:
            options = {"lessons": candidates} if candidates else {}
            decision_data = router.classify(a.task, api_key=jev_key, action=action, **options)
            if combined:
                index = decision_data.get("lesson_index")
                decision_data.update(retrieval=method, candidates=len(candidates))
                if index is not None:
                    spec["selected_lesson"] = e.fingerprint(candidates[index])
            memory = spec["memory"] or {}
            risks = () if memory.get("method") == "semantic" else memory.get("categories", ())
            route = router.review_route(decision_data, review_type, action=action, history=risks,
                                        allowed_models=allowed)
        except router.ModelUnavailable as exc:
            r["spec"] = dict(role=a.cmd, action=action, model=None, routing=decision_data)
            r["routing_attempt"].update(status="routing_blocked", error=str(exc))
            save_review(db, project, r)
            raise
        except Exception as exc:
            r["routing_attempt"].update(status="routing_uncertain", error=type(exc).__name__)
            save_review(db, project, r)
            if combined:
                raise LessonRoutingError("Classification failed. Check TypeSafe usage before retrying.") from exc
            raise
        spec["routing"] = route
        spec["model"] = route["reviewer"]
        r["routing_attempt"]["status"] = "routed"
        save_review(db, project, r)
        db.execute("BEGIN IMMEDIATE")
        checks = current_checks(db, project, spec)
        lessons, _ = active_lessons(db, project, spec, checks)
    spec["max_output_tokens"] = router.MODELS[spec["model"]].max_output_tokens
    return save_preview(db, project, root, r, checks, lessons)


class LocalLimit(ValueError):
    pass


def local_budget(db):
    monthly, task = db.execute("SELECT monthly, task FROM local_budget").fetchone()
    spent, reserved = db.execute("""
        SELECT coalesce(sum(CASE WHEN json_extract(r.value,'$.started') >= date('now','start of month')
            THEN json_extract(r.value,'$.cost') END),0),
            coalesce(sum(CASE WHEN json_extract(r.value,'$.cost') IS NULL
            AND json_extract(r.value,'$.status') IN ('in_flight','needs_reconciliation')
            THEN json_extract(r.value,'$.reserve') END),0)
        FROM reviews, json_each(body,'$.rounds') r
        WHERE project LIKE 'mcp:%' AND json_type(r.value,'$.delegation')='object'
    """).fetchone()
    return monthly, task, spent, reserved


def budget_report(db, monthly=None, task=None):
    if monthly is not None:
        for cap in (monthly, task):
            if cap is not None and (not cap.is_finite() or not 0 <= cap <= 1_000_000
                                    or cap.as_tuple().exponent < -8):
                raise ValueError("Use 0 to 1000000 USD with up to eight decimal places")
        if task is not None and not 0 < task <= monthly:
            raise ValueError("Set a positive task cap within the monthly budget")
        db.execute("UPDATE local_budget SET monthly=?,task=?",
                   (int(monthly * UNIT), None if task is None else int(task * UNIT)))
        db.commit()
    elif task is not None:
        raise ValueError("Specify --monthly-usd with --task-usd")
    cap, per_task, spent, held = local_budget(db)
    return dict(scope="local_mcp_openai", month_utc=datetime.now(timezone.utc).strftime("%Y-%m"),
                monthly_usd=cap / UNIT,
                task_usd=per_task / UNIT if per_task else None,
                spent_usd=spent / UNIT, reserved_usd=held / UNIT,
                remaining_usd=max(0, cap - spent - held) / UNIT)


def operate(db, root, a, transport=None, *, project=None):
    project = project or str(root)
    shared = getattr(a, "cloud", None)
    if getattr(a, "mcp_project", None):
        if shared:
            raise ValueError("Use --cloud alone for shared MCP projects")
        project = "mcp:" + a.mcp_project
    if shared:
        project = "cloud:" + shared
    if a.cmd == "usage":
        report = usage(db, project if shared or a.mcp_project else None)
        return dict(days=report["days"], scope=report["scope"], baseline=report["baseline"], **report["development"])
    if a.cmd == "cleanup":
        if a.automatic:
            return configure_retention(db, a)
        return cleanup(db, project, a.days, apply=a.apply)
    if a.cmd == "memory":
        return review_memory.activation(db, project, a)
    if a.cmd == "activity" and getattr(a, "include_d1", False):
        if not shared:
            raise ValueError("Use --cloud PROJECT to read D1")
        catalog = cloud.catalog(shared)
        db.execute("BEGIN IMMEDIATE")
        return dict(memory_activity(db, project), catalog=catalog)
    if a.cmd == "budget":
        if not shared:
            return budget_report(db, a.monthly_usd, a.task_usd)
        if a.monthly_usd is not None or a.task_usd is not None:
            raise ValueError("Configure the shared budget in D1")
    cloud_only = ("export", "budget", "report", "notes", "publish-note", "import-note")
    if not shared and a.cmd in (*cloud_only, "sync"):
        raise ValueError("Use --cloud PROJECT for this operation")
    if shared and a.cmd in (*cloud_only, "history", "show", "respond", "outcomes"):
        return cloud_command(db, project, shared, a)
    db.execute("BEGIN IMMEDIATE")

    if a.cmd == "activity":
        return memory_activity(db, project)
    if a.cmd == "history":
        return [dict(summary(json.loads(body)), created=stamp) for body, stamp in db.execute(
            "SELECT body,created FROM reviews WHERE project=? ORDER BY rowid DESC", (project,))]
    if a.cmd == "lessons":
        review_memory.guidance(db, project)
        return [dict(number=num, shared=bool(shared), text=text, basis=basis,
                     created=created, retired=retired) for num, shared, text, basis, created, retired
                in db.execute("SELECT id,shared,text,basis,created,retired FROM project_lessons "
                              "WHERE project=? OR (shared=1 AND retired IS NULL) ORDER BY id DESC", (project,))]
    if a.cmd in ("retire", "restore", "supersede", "forget"):
        result = review_memory.change_lesson(db, project, a)
        db.commit()
        return result

    if a.cmd in e.ROLES:
        return create_preview(db, project, root, a)
    return saved_review(db, project, root, a, transport)


def saved_review(db, project, root, a, transport):
    shared = getattr(a, "cloud", None)
    row = db.execute("SELECT body FROM reviews WHERE id=? AND project=?", (a.id, project)).fetchone()
    if not row:
        raise ValueError("Unknown review for this project")
    r = json.loads(row[0])
    spec = r["spec"]
    if a.cmd == "sync":
        db.commit()
        return settle_review(db, shared, r)
    if spec["role"] == "develop" and a.cmd in ("verify", "respond", "lesson"):
        raise ValueError("Review decisions do not apply to development proposals")
    if shared and a.cmd == "verify":
        r["decision_history"] = cloud.show(shared, a.id)["decision_history"]
    events = decision_history(r)
    if a.cmd == "show":
        return dict(r, responses=latest(events))
    if r.get("compacted") and a.cmd in ("resume", "payload", "run"):
        raise ValueError("Proposal expired. Accounting history is still available.")
    if not r["rounds"]:
        raise ValueError("Routing attempt has no review preview. Check TypeSafe usage before retrying.")
    if a.cmd == "resume" and r["rounds"][-1]["status"] == "complete":
        return dict(summary(r), result=r["rounds"][-1]["result"], responses=latest(events))
    if a.cmd == "outcomes":
        return outcome_report(db, project, r)
    if spec.get("blind") and a.cmd in ("lesson", "verify"):
        raise ValueError("Blind reviews cannot teach lessons or receive verification feedback")
    if a.cmd == "lesson":
        return record_lesson(db, project, shared, a, r)
    if a.cmd not in ("respond", "verify"):
        return execute_review(db, project, root, a, r, transport)
    responses = latest(events, include_resolution=False)
    # Changes are allowed until verification is submitted. Only save a replacement
    # after validation, so a failed change leaves the previous preview intact.
    if len(r["rounds"]) == 2 and r["rounds"][1]["status"] == "pending":
        r["rounds"].pop()
    if a.cmd == "respond":
        if len(r["rounds"]) != 1 or r["rounds"][0]["status"] != "complete":
            raise ValueError("Responses belong to the completed first round")
        if not 1 <= a.number <= len(r["rounds"][0]["result"]["findings"]) or not a.reason.strip():
            raise ValueError("Provide a valid finding and reason")
        if responses.get(str(a.number)) != dict(status=a.status, reason=a.reason):
            events.append(decision(a.number, a.status, a.reason, datetime.now(timezone.utc).isoformat()))
            save_review(db, project, r)
        else:
            db.commit()
        return latest(events)
    if len(r["rounds"]) != 1 or r["rounds"][0]["status"] != "complete":
        raise ValueError("Only one verification round is permitted")
    count = len(r["rounds"][0]["result"]["findings"])
    if not count or len(responses) != count:
        raise ValueError("Respond to all initial findings before verification")
    if any(x["status"] == "disputed" for x in responses.values()):
        raise ValueError("Escalate disputes to the user before verification")
    if not any(x["status"] == "accepted" for x in responses.values()):
        raise ValueError("No accepted fixes to verify")
    checks = current_checks(db, project, spec)
    lessons, _ = active_lessons(db, project, spec, checks)
    return save_preview(db, project, root, r, checks, lessons, verification_input(r, responses))


def verification_input(r, responses):
    return {"findings_numbered_from_one": r["rounds"][0]["result"]["findings"],
            "developer_responses": responses}


def reserve_request(db, project, a, r, payload, lesson_count):
    current = r["rounds"][-1]
    spec = r["spec"]
    shared = getattr(a, "cloud", None)
    reserve = current["reserve"]
    request_digest = e.fingerprint({k: v for k, v in payload.items() if k != "background"})
    current["request_digest"] = request_digest
    for previous_id, body in db.execute("SELECT id,body FROM reviews WHERE project=? AND id<>?", (project, r["id"])):
        if any(old.get("request_digest", old["digest"]) == request_digest and old["status"] in ("in_flight", "needs_reconciliation")
               for old in json.loads(body)["rounds"]):
            raise ValueError("Reconcile identical unresolved request " + previous_id)
    if getattr(a, "delegation", False) and not shared:
        monthly, task, spent, held = local_budget(db)
        if task and reserve > task:
            raise LocalLimit("Reservation exceeds the local per-task cap")
        if spent + held + reserve > monthly:
            raise LocalLimit("Insufficient local MCP budget. Check infertrim budget")
    if shared:
        endpoint = "reserve-output/" if "max_output_tokens" in spec else "reserve/"
        hold = cloud.request(shared, endpoint + r["id"], dict(
            max_output_tokens=payload["max_output_tokens"], expected_reserve=reserve,
            round=len(r["rounds"]), digest=current["digest"], ceiling=r["limit"], role=spec["role"], model=spec["model"],
            bytes=len(e.encode(payload).encode()), version=len(r["decision_history"])))
        if hold["reserve"] != reserve:
            raise ValueError("Cloud pricing changed. Review the reservation before continuing.")
    current.update(status="in_flight", client_request_id=uuid.uuid4().hex,
                   started=datetime.now(timezone.utc).isoformat())
    if getattr(a, "delegation", False):
        current["delegation"] = {"lessons": lesson_count}
    save_review(db, project, r)


def suggest_lesson(db, project, record, fields):
    if fields is None or len(record["rounds"]) != 1:
        return None
    try:
        text = lesson_text(fields)
    except ValueError:
        return None
    return text if propose(db, project, text, record["id"])["status"] == "proposed" else None


def complete_round(db, project, r, response, sources, lesson_ids, responses):
    current = r["rounds"][-1]
    spec = r["spec"]
    current.pop("resume_input", None)
    cost = e.charge(spec["model"], response, cache=spec.get("cache", False))
    current["cache_accounted"] = True
    current.update(cost=cost, usage=response["usage"], model=response["model"], response_id=response.get("id"))
    if cost > current["reserve"]:
        raise ValueError("Reconcile charge above reservation")
    accepted = {int(k) for k, v in responses.items() if v["status"] == "accepted"}
    result = e.parse(response, sources, accepted, spec.get("action"), learning=spec.get("learning"))
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    candidate = suggest_lesson(db, project, r, result.pop("lesson", None)) if spec.get("learning") else None
    for n in dict.fromkeys(result.get("verified", [])):
        r["decision_history"].append(decision(n, "resolved", responses[str(n)]["reason"],
                               datetime.now(timezone.utc).isoformat()))
    for number in lesson_ids:
        db.execute("INSERT INTO memory_events(project,kind,lesson_id) VALUES(?,'included',?)", (project, number))
    current.update(status="complete", result=result)
    if spec["role"] == "develop":
        current["completed_at"] = datetime.now(timezone.utc).isoformat()
    return result, candidate


def execute_review(db, project, root, a, r, transport):
    shared = getattr(a, "cloud", None)
    spec = r["spec"]
    events = r["decision_history"]
    responses = latest(events, include_resolution=False)
    prior = verification_input(r, responses) if len(r["rounds"]) == 2 else None
    current = r["rounds"][-1]
    saved_input = current.get("resume_input") if a.cmd == "resume" else None
    if saved_input:
        # Poll the existing job even when guidance has changed. Never reselect or resubmit.
        payload, sources, _ = e.prepare(root, spec, [], prior)
        if source_digest(payload, sources) != saved_input["sources"]:
            raise ValueError("Restore the original sources to resume. Do not submit a new request.")
        lesson_ids = saved_input["lesson_ids"]
        digest, reserve = current["digest"], current["reserve"]
    else:
        checks = current_checks(db, project, spec)
        if a.cmd == "resume" and "lesson_pool" in spec:
            # Older submissions still have to match the exact original payload below.
            spec = dict(spec, lesson_pool=e.fingerprint(project_lessons(db, project)))
        lessons, lesson_ids = active_lessons(db, project, spec, checks)
        payload, sources, reserve = e.prepare(root, spec, lessons, prior)
        digest = e.fingerprint(payload)
    if current["digest"] != digest or current["reserve"] != reserve:
        if len(r["rounds"]) == 2 and current["status"] == "pending":
            raise ValueError("Inputs or rates changed. Run verify again and inspect the new preview.")
        if a.cmd == "resume":
            raise ValueError("Restore the original inputs and rates to resume. Do not submit a new request.")
        raise ValueError("Inputs or rates changed. Prepare a fresh review.")
    if a.cmd == "payload":
        return payload
    if a.cmd == "resume":
        if current["status"] != "in_flight" or not current.get("response_id"):
            raise ValueError("No pending response ID to retrieve. Check usage before resubmitting.")
        key = e.reviewer_key()
        db.commit()
    else:
        if current["status"] != "pending" or a.confirm != digest:
            raise ValueError("Only an unchanged, pending request with matching confirmation can run")
        if not a.approve_usd.is_finite() or a.approve_usd <= 0:
            raise ValueError("Invalid approval")
        limit = int(a.approve_usd * UNIT)
        if limit != r.setdefault("limit", limit) or sum(x.get("cost", 0) for x in r["rounds"]) + reserve > limit:
            raise ValueError("Exceeds or changes the approved total for this review")
        if len(r["rounds"]) == 1 and not r.get("fresh"):
            match = matching_review(db, project, root, spec, checks)
            if match:
                db.commit()
                return match
        key = e.reviewer_key() if transport is None else None
        reserve_request(db, project, a, r, payload, len(lessons))
    try:
        if a.cmd != "resume":
            response = transport(payload) if transport is not None else e.send(payload, key, current["client_request_id"])
            if response.get("status") in ("queued", "in_progress"):
                if not spec.get("background") or not response.get("id"):
                    raise ValueError("Missing background response ID")
                current["response_id"] = response["id"]
                current["resume_input"] = dict(sources=source_digest(payload, sources), lesson_ids=lesson_ids)
                save_review(db, project, r)
        if current.get("response_id"):
            response, error = e.poll(current["response_id"], key)
            db.execute("BEGIN IMMEDIATE")
            saved = json.loads(db.execute("SELECT body FROM reviews WHERE id=?", (r["id"],)).fetchone()[0])
            last = saved["rounds"][-1]
            if last["status"] != "in_flight" or last["digest"] != digest:
                db.commit()
                return dict(summary(saved), result=last.get("result"))
            current.pop("error", None)
            if response is None:
                if error:
                    current["error"] = error
                if error in ("HTTP 404", "HTTP 410"):
                    current["status"] = "needs_reconciliation"
                save_review(db, project, r)
                return summary(r) if current["status"] == "needs_reconciliation" else dict(summary(r), resume=r["id"])
        result, candidate = complete_round(db, project, r, response, sources, lesson_ids, responses)
    except Exception as exc:
        current.update(status="needs_reconciliation", error=type(exc).__name__)
        save_review(db, project, r)
        if shared and current.get("response_id") and 0 < current.get("cost", 0) <= reserve:
            try:
                settle_review(db, shared, r)
            except (OSError, ValueError) as err:
                raise ValueError(f"Output incomplete. Retry sync {r['id']} to settle saved usage.") from err
            raise ValueError("Output incomplete. Usage settled. No result accepted.") from None
        raise ValueError(f"Review {r['id']} stopped ({current['error']}). "
                         "Inspect the record and reconcile usage before any new request.") from None
    save_review(db, project, r)
    if shared:
        try:
            settle_review(db, shared, r)
        except (OSError, ValueError) as err:
            raise ValueError(f"Review completed locally. Retry sync {r['id']} without resending to OpenAI.") from err
    return dict(summary(r), result=result, responses=latest(events), candidate=candidate)


def jev_models():
    value = os.environ.get("INFERTRIM_JEV_MODELS")
    if value is None:
        return None
    aliases = {name.strip() for name in value.split(",")}
    if not aliases.issubset(router.MODELS):
        raise ValueError("Set INFERTRIM_JEV_MODELS to a comma-separated list of " + ", ".join(router.MODELS))
    return sorted(aliases)


def estimate(root, task, files, output_tokens=1000, action="investigate"):
    if not task.strip() or not files or action not in router.ACTIONS:
        raise ValueError("Provide a task, development action and explicit project files")
    maximum = min(m.max_output_tokens for m in router.MODELS.values())
    if not 1 <= output_tokens <= maximum:
        raise ValueError(f"Choose 1 to {maximum} output tokens to compare all models")
    if any(Path(name).anchor or ".." in Path(name).parts for name in files):
        raise ValueError("Use paths relative to the project")
    spec = dict(role="develop", files=files, task=task, action=action, model=router.DEFAULT_MODEL,
                max_output_tokens=output_tokens, background=True, learning=False)
    payload, _, _ = e.prepare(root, spec, [])
    inputs = (len(e.encode(payload).encode()) + 3) // 4
    return dict(input_tokens=inputs, output_tokens=output_tokens,
                assumptions="Approximate uncached development prompt at 4 UTF-8 bytes per token. "
                            "Output is assumed. Excludes memory and Jev. Not a reservation.",
                models={alias: model.cost_units(inputs, output_tokens) / UNIT
                        for alias, model in router.MODELS.items()}, currency="USD",
                default_model=router.DEFAULT_MODEL, spent_usd=0, api_requests=0)


def route_task(task, model, action, review_type, approve_jev, input_tokens, output_tokens):
    tokens = None if input_tokens is None and output_tokens is None else (input_tokens, output_tokens)

    def jev(question):
        return router.classify(question, api_key=e.typesafe_key(), action=action)

    return router.route(task, model=model, action=action, review_type=review_type,
                        tokens=tokens, classifier=jev if approve_jev else None,
                        allowed_models=jev_models() if approve_jev else None)


def main():
    a = cli()
    if a.cmd == "key":
        e.store_key(a.provider)
        return
    if a.cmd == "setup":
        from setup_codex import connect
        if a.cloud or a.mcp_project:
            raise ValueError("Use infertrim setup --project-id NAME and add --cloud only for D1")
        connect(a.project.resolve(strict=True), a.project_id, a.memory, local=a.local,
                cloud=a.use_d1, allow_jev=a.allow_jev, update=a.update)
        return
    if a.cmd == "estimate":
        print(json.dumps(estimate(a.project.resolve(strict=True), a.task, a.files, a.output_tokens, a.action), indent=2))
        return
    if a.cmd == "route":
        print(json.dumps(route_task(a.task, a.model, a.action, a.review_type, a.approve_jev,
                                    a.input_tokens, a.output_tokens), indent=2))
        return
    if a.cmd == "memory" and a.action not in ("enable", "disable", "status", "list"):
        print(json.dumps(review_memory.run(a), indent=2))
        return
    if a.cmd == "connect":
        print(json.dumps({"device_hash": cloud.provision(a.origin)}))
        return
    if a.cmd == "check-jev":
        e.typesafe_key()
        print(json.dumps({"format": "ok", "api_requests": 0}))
        return
    db = db_open(maintain=a.cmd != "cleanup")
    try:
        if a.cloud and a.cmd == "run":
            recover_settlements(db, a.cloud)
        result = operate(db, a.project.resolve(strict=True), a)
        if a.cmd == "activity" and a.vault:
            print(json.dumps({"snapshot": write_snapshot(result, a.vault)}))
            return
        if a.cmd == "activity" and a.markdown:
            sys.stdout.reconfigure(encoding="utf-8")
            print(activity_markdown(result))
        else:
            print(json.dumps(result, ensure_ascii=not sys.stdout.isatty(), indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
        sys.exit(f"Stopped: {exc}")
