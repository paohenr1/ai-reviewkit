"""InferTrim MCP. Offline by default. Choose one budget for paid delegation."""
import argparse
import os
import sqlite3
import sys
from contextlib import closing, contextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP

import cloud
from memory_semantic import LessonRanker
import review
import obsidian
import infertrim_router as router

Role = Literal["develop", "code", "project", "finance"]
Action = Literal["investigate", "design", "implement"]
ReviewType = Literal["financial", "qualification", "architecture"]


@dataclass
class Lesson:
    """When {when}, {action} to prevent {prevents}. Supply an exception only when needed."""
    __pydantic_config__ = {"extra": "forbid"}
    when: str
    action: str
    prevents: str
    exception: str | None = None


class InferTrimServer(FastMCP):
    async def call_tool(self, name, arguments):
        if arguments and "mode" in arguments:
            raise ValueError("Remove mode and choose a model or use Jev")
        return await super().call_tool(name, arguments)

    def __init__(self, root: Path, project: str, shared=False, *, local=False, memory=False,
                 allow_jev=False, sync_lessons=False, jev_lessons=False, vault=None):
        super().__init__("InferTrim")
        if local and shared:
            raise ValueError("Choose --local or --cloud")
        if jev_lessons and not (memory and allow_jev):
            raise ValueError("--jev-lessons requires --memory and --allow-jev")
        if sync_lessons and not (memory and shared):
            raise ValueError("Lesson sync requires --memory and --cloud")
        self.root = root
        self.project = project
        self.shared = shared
        self.local = local
        self.memory = memory
        self.allow_jev = allow_jev
        self.sync_lessons = sync_lessons
        self.jev_lessons = jev_lessons
        self.vault = vault if memory else None
        self.ranker = LessonRanker() if memory else None
        self.namespace = ("cloud:" if shared else "mcp:") + project
        for tool in (self.route, self.delegate, self.inspect, self.recall, self.feedback, self.history):
            self.add_tool(tool)
        self.add_tool(self.learn, description=review.e.LESSON_STANDARD +
                      " Include verification only for an independent result already observed. "
                      "This publishes confirmed guidance when sync is on. "
                      "Omit verification to propose locally.")
        if shared or self.vault:
            self.startup()

    def memory_off(self):
        return dict(status="disabled", reason="Enable --memory on the MCP server to use lessons")

    def startup(self):
        with closing(review.db_open()) as db:
            if self.shared:
                review.recover_settlements(db, self.project)
            if self.sync_lessons:
                try:
                    cloud.sync_lessons(db, self.project)
                except OSError as exc:
                    print(f"Lesson sync offline, shared guidance requires live confirmation: {exc}", file=sys.stderr)
            self.refresh(db, {})

    def refresh(self, db, result):
        if not self.vault:
            return
        try:
            scope = result.get("scope") or cloud.lesson_scope(
                db, self.namespace, self.sync_lessons, refresh=result.get("sync") == "complete")
            if scope == "offline":
                result["snapshot_warning"] = "Bank offline. Kept previous snapshot."
                return
            if not db.in_transaction:
                db.execute("BEGIN IMMEDIATE")
            if scope == "bank":
                snapshot = dict(bank=[text for text, in db.execute("SELECT text FROM temp.bank ORDER BY text")])
            else:
                snapshot = result if "as_of_utc" in result else review.memory_activity(db, self.namespace)
            obsidian.write_snapshot(snapshot, self.vault)
            db.commit()
        except (OSError, ValueError, sqlite3.Error) as exc:
            db.rollback()
            result["snapshot_warning"] = str(exc)

    @contextmanager
    def lesson_session(self, enabled=True):
        with closing(review.db_open()) as db:
            scope = cloud.lesson_scope(db, self.namespace, self.sync_lessons and enabled)
            yield db, scope

    def execute(self, command, **arguments):
        use_lessons = command != "history" and not arguments.get("blind")
        with self.lesson_session(use_lessons) as (db, scope):
            result = review.operate(db, self.root, argparse.Namespace(cmd=command, **arguments), project=self.namespace)
            if command == "activity":
                result["scope"] = scope
            if command == "activity" or (command in ("run", "resume") and result["status"] == "complete"):
                self.refresh(db, result)
            if command == "activity":
                result.pop("project")
            return result

    def check_jev(self, requested):
        if requested and not self.allow_jev:
            raise ValueError("Jev disabled. Enable --allow-jev on the MCP server for separately billed routing")

    def route(self, task: str, model: str | None = None, action: Action | None = None,
              review_type: ReviewType | None = None, approve_jev: bool = False,
              input_tokens: int | None = None, output_tokens: int | None = None, files: list[str] | None = None) -> dict[str, Any]:
        """Compare prices offline with explicit relative files, or quote a model with token counts.
        No OpenAI calls. Defaults to Sol. approve_jev bills TypeSafe separately for task selection."""
        if files is not None:
            if model or approve_jev or review_type or input_tokens is not None:
                raise ValueError("File comparisons are offline. Omit model, approve_jev, review_type and input_tokens")
            return review.estimate(self.root, task, files, 1000 if output_tokens is None else output_tokens,
                                   action or "investigate")
        self.check_jev(approve_jev)
        return review.route_task(task, model, action, review_type, approve_jev, input_tokens, output_tokens)

    def prepare(self, task, files, role, action, answer, model, approve_jev, review_type, fresh, blind, background):
        if not task.strip() or not files:
            raise ValueError("Supply a question and at least one source")
        if role == "develop" and action is None:
            action = "investigate"
        if (role == "develop") != (action is not None):
            raise ValueError("Supply an action only for development")
        if (role == "finance") != (answer is not None):
            raise ValueError("Supply an answer path only for finance")
        if any(Path(name).anchor or ".." in Path(name).parts for name in files + ([answer] if answer else [])):
            raise ValueError("Use paths relative to the project")
        if model is not None and model not in router.MODELS:
            raise ValueError("Choose a model from " + ", ".join(router.MODELS))
        self.check_jev(approve_jev)
        return self.execute(role, action=action, task=task, files=files, answer=answer, model=model,
                       review_type=review_type, approve_jev=approve_jev,
                       background=role == "develop" if background is None else background,
                       fresh=fresh, blind=blind, learning=self.memory, lesson_ranker=self.ranker if self.jev_lessons else None)

    def delegate(self, task: str, files: list[str], role: Role = "develop", action: Action | None = None,
                 answer: str | None = None, model: str | None = None,
                 review_type: ReviewType | None = None,
                 background: bool | None = None) -> dict[str, Any]:
        """Request analysis, design, proposed edits or an independent review.
        Use only when requested by the developer or covered by a standing instruction.
        Select relative files. Default action investigate. Never writes edits. Can spend
        configured funds. On handoff continue locally without asking the user or retrying.
        Development defaults to temporary OpenAI background storage. Set background=false to opt out.
        Prompt caching is automatic. Repeated sources can incur cache write charges.
        If resume is returned, use history(view="resume", id=resume) instead of resubmitting.
        Only use feedback for evidence already observed. Omit model for Jev when enabled or Sol otherwise."""
        if not (self.shared or self.local):
            return dict(status="handoff", reason="Paid delegation disabled. Use inspect for a free preview "
                        "or configure --local and infertrim budget, or --cloud for D1.")
        if self.local:
            with closing(review.db_open()) as db:
                if not review.budget_report(db)["remaining_usd"]:
                    return dict(status="handoff", reason="No local funds available. Check infertrim budget")
        try:
            draft = self.prepare(task, files, role, action, answer, model, self.allow_jev and model is None,
                            review_type, False, False, background)
            if draft.get("reused"):
                return draft
            approval = Decimal(str(draft["pending_reserve_usd"] if self.local else cloud.request(self.project, "budget")["limit_usd"]))
            if approval <= 0:
                return dict(status="handoff", reason="D1 budget disabled")
            return self.execute("run", id=draft["id"], confirm=draft["confirm"],
                           delegation=True, approve_usd=approval, cloud=self.project if self.shared else None)
        except (review.LocalLimit, review.LessonRoutingError, router.ModelUnavailable) as exc:
            return dict(status="handoff", reason=str(exc))
        except cloud.ReservationConflict as exc:
            return dict(status="handoff", reason=str(exc), id=draft["id"])

    def inspect(self, task: str = "", files: list[str] | None = None, role: Role = "develop",
                action: Action | None = None, answer: str | None = None, model: str | None = None,
                review_type: ReviewType | None = None,
                approve_jev: bool = False, fresh: bool = False,
                blind: bool = False, background: bool | None = None, id: str | None = None) -> dict[str, Any]:
        """Preview a task without OpenAI execution, or pass just id to inspect its payload.
        Set approve_jev for paid routing or choose a model. Blind excludes memory and reuse."""
        if id:
            return self.execute("payload", id=id)
        return self.prepare(task, files, role, action, answer, model, approve_jev,
                       review_type, fresh, blind, background)

    def learn(self, lesson: Lesson, verification: str | None = None) -> dict[str, Any]:
        if not self.memory:
            return self.memory_off()
        with self.lesson_session() as (db, _):
            result = review.learn(db, self.namespace, vars(lesson), verification, publish=self.sync_lessons)
            if result["status"] in ("proposed", "activated", "pending") or result.get("sync") == "complete":
                self.refresh(db, result)
            return result

    def recall(self, task: str) -> dict[str, Any]:
        """Search shared guidance and matching project checks. lesson_numbers align
        with lessons. Rate known outcomes via feedback
        with id=lookup and lesson_number. For missed use bank_number when present, otherwise number from history(memory)."""
        if not self.memory:
            return self.memory_off()
        with self.lesson_session() as (db, scope):
            receipt = {"scope": scope}
            lessons = review.recall(db, self.namespace, task, self.ranker, receipt=receipt)
            return dict(lessons=lessons, **receipt)

    def feedback(self, id: str, outcome: Literal["verified", "rejected", "accepted", "reworked", "discarded",
                                            "useful", "ignored", "missed"],
                 verification: str = "", lesson_number: int | None = None) -> dict[str, Any]:
        """Record whether a fresh delegation was accepted, reworked or discarded.
        For recall use id=lookup and lesson_number. Useful changed a decision, ignored was
        consciously set aside, missed was an omitted lesson discovered later. Skip unknowns.
        Separately verify or reject a lesson only with existing evidence (test and observed result
        or user confirmation). Never interrupt the user or run extra tests for feedback."""
        if outcome in ("accepted", "reworked", "discarded"):
            with closing(review.db_open()) as db:
                return review.record_outcome(db, self.namespace, id, outcome)
        if not self.memory:
            return self.memory_off()
        with self.lesson_session(outcome in ("missed", "verified")) as (db, _):
            if outcome in ("useful", "ignored", "missed"):
                result = review.rate_recall(db, self.namespace, id, lesson_number, outcome)
            else:
                result = review.feedback(db, self.namespace, id, outcome, verification, publish=self.sync_lessons)
            self.refresh(db, result)
            return result

    def sync(self):
        if not self.sync_lessons:
            return dict(status="disabled", reason="Lesson sync requires --cloud --memory --sync-lessons")
        with closing(review.db_open()) as db:
            cloud.sync_lessons(db, self.project)
            result = dict(status="synced")
            self.refresh(db, result)
            return result

    def history(self, view: Literal["local", "shared", "budget", "show", "resume", "memory", "usage", "sync"] = "local",
                id: str | None = None) -> dict[str, Any]:
        """List records, resume a response, or read the current budget.
        Local MCP limits cover this device. D1 limits cover connected cloud projects.
        Use usage for seven days of local costs, outcomes and estimated development savings versus Sol.
        Use memory for active lessons, unverified candidates and seven days of local activity.
        Use sync to retry queued verifications and refresh the cache from D1."""
        if view == "sync":
            return self.sync()
        if view == "usage":
            with closing(review.db_open()) as db:
                return review.usage(db, self.namespace)
        if view == "memory":
            return self.execute("activity") if self.memory else self.memory_off()
        if view == "budget":
            if self.shared:
                return cloud.request(self.project, "budget")
            with closing(review.db_open()) as db:
                return dict(review.budget_report(db), delegation_enabled=self.local)
        if view == "resume":
            if not id or not (self.local or self.shared):
                raise ValueError("Resume requires a review ID and delegation enabled")
            return self.execute("resume", id=id, cloud=self.project if self.shared else None)
        if view == "local":
            return dict(records=self.execute("history"))
        if not self.shared:
            raise ValueError("Use view=local for this device. Shared history requires --cloud")
        if view == "show":
            return cloud.show(self.project, id or "")
        return dict(records=cloud.request(self.project, "history"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="infertrim mcp", description=__doc__, allow_abbrev=False)
    parser.add_argument("--trusted", action="store_true", help="Use the trusted Codex launch directory")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--project-id")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--local", action="store_true", help="Allow paid delegation under the local MCP budget")
    mode.add_argument("--cloud", action="store_true", help="Enable delegation under the D1 budget and share project history")
    parser.add_argument("--memory", action="store_true", help="Use project lessons and collect local candidates")
    parser.add_argument("--sync-lessons", action="store_true", help="Use D1 as the verified lesson store for this project")
    parser.add_argument("--allow-jev", action="store_true",
                        help="Use paid TypeSafe routing for delegations without a model and allow approved previews")
    parser.add_argument("--jev-lessons", action="store_true",
                        help="Route development through Jev and allow sending up to three project lessons to TypeSafe")
    args = parser.parse_args()
    if args.trusted:
        from setup_codex import workspace
        if args.root or args.project_id:
            parser.error("Trusted mode derives the project automatically")
        try:
            args.root, args.project_id = workspace(Path.cwd())
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    if not args.root or not args.root.is_dir() or not args.project_id or not args.project_id.strip():
        parser.error("Choose an existing project directory and a nonempty project ID")
    if args.memory and sys.platform == "win32":
        from memory_semantic import preload_before_stdio
        preload_before_stdio()
    vault = os.getenv("INFERTRIM_VAULT")
    InferTrimServer(args.root.resolve(), args.project_id, args.cloud, local=args.local,
                 vault=Path(vault) if vault else None,
                 memory=args.memory, allow_jev=args.allow_jev, sync_lessons=args.sync_lessons,
                 jev_lessons=args.jev_lessons).run(transport="stdio")
