"""InferTrim MCP. Offline by default. Choose one budget for paid delegation."""
import argparse
import os
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP

import cloud
from memory_semantic import LessonRanker
import review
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
        # FastMCP ignores extra fields. A stale preset must never start a paid default call.
        if arguments and "mode" in arguments:
            raise ValueError("Remove mode and choose a model or use Jev")
        return await super().call_tool(name, arguments)


def build_server(root: Path, project: str, shared=False, *, local=False, memory=False, allow_jev=False,
                 sync_lessons=False, jev_lessons=False, vault=None):
    if local and shared:
        raise ValueError("Choose --local or --cloud")
    if jev_lessons and not (memory and allow_jev):
        raise ValueError("--jev-lessons requires --memory and --allow-jev")

    def memory_off():
        return dict(status="disabled", reason="Enable --memory on the MCP server to use lessons")

    server = InferTrimServer("InferTrim")
    ranker = LessonRanker() if memory else None
    namespace = ("cloud:" if shared else "mcp:") + project

    if sync_lessons and not (memory and shared):
        raise ValueError("Lesson sync requires --memory and --cloud")
    if shared:
        with closing(review.db_open()) as db:
            review.recover_settlements(db, project)
            if sync_lessons:
                try:
                    cloud.sync_lessons(db, project)
                except OSError as exc:
                    print(f"Lesson sync offline, shared guidance requires live confirmation: {exc}", file=sys.stderr)

    def refresh(db, result):
        if memory and vault:
            try:
                if sync_lessons and (result.get("scope") == "offline" or
                                     not cloud.load_bank(db, project, refresh=result.get("sync") == "complete")):
                    result["snapshot_warning"] = "Bank offline. Kept previous snapshot."
                    return
                if not db.in_transaction:
                    db.execute("BEGIN IMMEDIATE")
                snapshot = result if "as_of_utc" in result else review.memory_activity(db, namespace)
                review.write_snapshot(snapshot, vault)
                db.commit()
            except (OSError, ValueError, sqlite3.Error) as exc:
                # A note conflict must never turn a completed paid request into a retry.
                db.rollback()
                result["snapshot_warning"] = str(exc)

    if memory and vault:
        with closing(review.db_open()) as db:
            refresh(db, {})

    def execute(command, **arguments):
        with closing(review.db_open()) as db:
            pooled = None
            if sync_lessons and command in (*review.e.ROLES, "run", "payload", "resume", "activity") and not arguments.get("blind"):
                pooled = cloud.load_bank(db, project)
            result = review.operate(db, root, argparse.Namespace(cmd=command, **arguments), project=namespace)
            if command == "activity" and pooled is not None:
                result["scope"] = "bank" if pooled else "offline"
            if command == "activity" or (command in ("run", "resume") and result["status"] == "complete"):
                refresh(db, result)
            return result

    @server.tool()
    def route(task: str, model: str | None = None, action: Action | None = None,
              review_type: ReviewType | None = None, approve_jev: bool = False,
              input_tokens: int | None = None, output_tokens: int | None = None, files: list[str] | None = None) -> dict[str, Any]:
        """Compare prices offline with explicit relative files, or quote a model with token counts.
        No OpenAI calls. Defaults to Sol. approve_jev bills TypeSafe separately for task selection."""
        if files is not None:
            if model or approve_jev or review_type or input_tokens is not None:
                raise ValueError("File comparisons are offline. Omit model, approve_jev, review_type and input_tokens")
            return review.estimate(root, task, files, 1000 if output_tokens is None else output_tokens,
                                   action or "investigate")
        if approve_jev and not allow_jev:
            raise ValueError("Jev disabled. Enable --allow-jev on the MCP server for separately billed routing")
        return review.route_task(task, model, action, review_type, approve_jev, input_tokens, output_tokens)

    def prepare(task, files, role, action, answer, model, approve_jev, review_type, cache, fresh, blind, background):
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
        if approve_jev and not allow_jev:
            raise ValueError("Jev disabled. Enable --allow-jev on the MCP server for separately billed routing")
        return execute(role, action=action, task=task, files=files, answer=answer, model=model,
                       review_type=review_type, approve_jev=approve_jev, cache=cache,
                       background=role == "develop" if background is None else background,
                       fresh=fresh, blind=blind, learning=memory, lesson_ranker=ranker if jev_lessons else None)

    @server.tool()
    def delegate(task: str, files: list[str], role: Role = "develop", action: Action | None = None,
                 answer: str | None = None, model: str | None = None,
                 review_type: ReviewType | None = None, cache: bool = False,
                 background: bool | None = None) -> dict[str, Any]:
        """Request analysis, design, proposed edits or an independent review.
        Use only when requested by the developer or covered by a standing instruction.
        Select relative files. Default action investigate. Never writes edits. Can spend
        configured funds. On handoff continue locally without asking the user or retrying.
        Development defaults to temporary OpenAI background storage. Set background=false to opt out.
        If resume is returned, use history(view="resume", id=resume) instead of resubmitting.
        Only use feedback for evidence already observed. Omit model for Jev when enabled or Sol otherwise."""
        if not (shared or local):
            return dict(status="handoff", reason="Paid delegation disabled. Use inspect for a free preview "
                        "or configure --local and infertrim budget, or --cloud for D1.")
        if local:
            with closing(review.db_open()) as db:
                if not review.budget_report(db)["remaining_usd"]:
                    return dict(status="handoff", reason="No local funds available. Check infertrim budget")
        try:
            draft = prepare(task, files, role, action, answer, model, allow_jev and model is None,
                            review_type, cache, False, False, background)
            if draft.get("reused"):
                return draft
            approval = Decimal(str(draft["pending_reserve_usd"] if local else cloud.request(project, "budget")["limit_usd"]))
            if approval <= 0:
                return dict(status="handoff", reason="D1 budget disabled")
            return execute("run", id=draft["id"], confirm=draft["confirm"],
                           delegation=True, approve_usd=approval, cloud=project if shared else None)
        except (review.LocalLimit, review.LessonRoutingError, router.ModelUnavailable) as exc:
            return dict(status="handoff", reason=str(exc))
        except cloud.ReservationConflict as exc:
            return dict(status="handoff", reason=str(exc), id=draft["id"])

    @server.tool()
    def inspect(task: str = "", files: list[str] | None = None, role: Role = "develop",
                action: Action | None = None, answer: str | None = None, model: str | None = None,
                review_type: ReviewType | None = None,
                approve_jev: bool = False, cache: bool = False, fresh: bool = False,
                blind: bool = False, background: bool | None = None, id: str | None = None) -> dict[str, Any]:
        """Preview a task without OpenAI execution, or pass just id to inspect its payload.
        Set approve_jev for paid routing or choose a model. Blind excludes memory and reuse."""
        if id:
            return execute("payload", id=id)
        return prepare(task, files, role, action, answer, model, approve_jev,
                       review_type, cache, fresh, blind, background)

    @server.tool(description=review.e.LESSON_STANDARD + " Include verification only for an independent "
                 "result already observed. This publishes confirmed guidance when sync is on. "
                 "Omit verification to propose locally. Skip guesses, private details and routine work.")
    def learn(lesson: Lesson, verification: str | None = None) -> dict[str, Any]:
        if not memory:
            return memory_off()
        with closing(review.db_open()) as db:
            if sync_lessons:
                cloud.load_bank(db, project)
            result = review.learn(db, namespace, vars(lesson), verification, publish=sync_lessons)
            if result["status"] in ("proposed", "activated", "pending") or result.get("sync") == "complete":
                refresh(db, result)
            return result

    @server.tool()
    def recall(task: str) -> dict[str, Any]:
        """Search shared guidance and matching project checks. lesson_numbers align
        with lessons. Rate known outcomes via feedback
        with id=lookup and lesson_number. For missed use bank_number when present, otherwise number from history(memory)."""
        if not memory:
            return memory_off()
        with closing(review.db_open()) as db:
            pooled = sync_lessons and cloud.load_bank(db, project)
            receipt = {"scope": "bank" if pooled else "offline" if sync_lessons else "local"}
            lessons = review.recall(db, namespace, task, ranker, receipt=receipt)
            return dict(lessons=lessons, **receipt)

    @server.tool()
    def feedback(id: str, outcome: Literal["verified", "rejected", "accepted", "reworked", "discarded",
                                            "useful", "ignored", "missed"],
                 verification: str = "", lesson_number: int | None = None) -> dict[str, Any]:
        """Record whether a fresh delegation was accepted, reworked or discarded.
        For recall use id=lookup and lesson_number. Useful changed a decision, ignored was
        consciously set aside, missed was an omitted lesson discovered later. Skip unknowns.
        Separately verify or reject a lesson only with existing evidence (test and observed result
        or user confirmation). Never interrupt the user or run extra tests for feedback."""
        if outcome in ("accepted", "reworked", "discarded"):
            with closing(review.db_open()) as db:
                saved = db.execute("""UPDATE reviews SET body=json_set(body,'$.rounds[0].delegation.outcome',?)
                    WHERE project=? AND id=? AND json_type(body,'$.rounds[0].delegation')='object'
                    AND json_extract(body,'$.rounds[0].status')='complete'
                    AND coalesce(json_extract(body,'$.rounds[0].delegation.outcome'),?)=?""",
                    (outcome, namespace, id, outcome, outcome))
                if not saved.rowcount:
                    raise ValueError("No completed delegation in this project or outcome already recorded")
                return dict(status=outcome)
        if not memory:
            return memory_off()
        with closing(review.db_open()) as db:
            if outcome in ("useful", "ignored", "missed"):
                if outcome == "missed" and sync_lessons:
                    cloud.load_bank(db, project)
                result = review.rate_recall(db, namespace, id, lesson_number, outcome)
                refresh(db, result)
                return result
            if sync_lessons and outcome == "verified":
                cloud.load_bank(db, project)
            result = review.feedback(db, namespace, id, outcome, verification, publish=sync_lessons)
            refresh(db, result)
            return result

    @server.tool()
    def history(view: Literal["local", "shared", "budget", "show", "resume", "memory", "usage", "sync"] = "local",
                id: str | None = None) -> dict[str, Any]:
        """List records, resume a response, or read the current budget.
        Local MCP limits cover this device. D1 limits cover connected cloud projects.
        Use usage for seven days of local costs, outcomes and estimated development savings versus Sol.
        Use memory for active lessons, unverified candidates and seven days of local activity.
        Use sync to retry queued verifications and refresh the cache from D1."""
        if view == "sync":
            if not sync_lessons:
                return dict(status="disabled", reason="Lesson sync requires --cloud --memory --sync-lessons")
            with closing(review.db_open()) as db:
                cloud.sync_lessons(db, project)
                result = dict(status="synced")
                refresh(db, result)
                return result
        if view == "usage":
            with closing(review.db_open()) as db:
                return review.usage(db, namespace)
        if view == "memory":
            return execute("activity") if memory else memory_off()
        if view == "budget" and not shared:
            with closing(review.db_open()) as db:
                return dict(review.budget_report(db), delegation_enabled=local)
        if view == "resume":
            if not id or not (local or shared):
                raise ValueError("Resume requires a review ID and delegation enabled")
            return execute("resume", id=id, cloud=project if shared else None)
        if view == "local":
            return dict(records=execute("history"))
        if not shared:
            raise ValueError("Use view=local for this device. Shared history requires --cloud")
        if view == "show":
            return cloud.show(project, id or "")
        if view == "budget":
            return cloud.request(project, "budget")
        return dict(records=cloud.request(project, "history"))

    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="infertrim mcp", description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--project-id", required=True)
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
    if not args.root.is_dir() or not args.project_id.strip():
        parser.error("Choose an existing project directory and a nonempty project ID")
    if args.memory and sys.platform == "win32":
        from memory_semantic import preload_before_stdio
        preload_before_stdio()
    vault = os.getenv("INFERTRIM_VAULT")
    build_server(args.root.resolve(), args.project_id, args.cloud, local=args.local,
                 vault=Path(vault) if vault else None,
                 memory=args.memory, allow_jev=args.allow_jev, sync_lessons=args.sync_lessons,
                 jev_lessons=args.jev_lessons).run(transport="stdio")
