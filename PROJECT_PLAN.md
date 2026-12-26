# ReviewKit project plan

Updated December 19, 2026

## Goal

Reduce the premium agent capacity and API spend needed to finish equivalent
work at acceptable quality. Report these outcomes separately. A subscription
token saved is only a financial saving when it changes the developer's bill.

## Current handoff

Read the [two-computer workflow](CONTRIBUTING.md#working-from-two-computers)
before starting a branch. Check [open pull requests](https://github.com/paohenr1/ai-reviewkit/pulls)
for live status. A pushed branch can contain work that main lacks.

GitHub Actions [deploys Worker changes](worker/README.md#production-releases)
after checks pass on main. Check the deploy job before relying on new server
behavior from either computer.

[PR #16](https://github.com/paohenr1/ai-reviewkit/pull/16) established the
capture comparison. [PR #17](https://github.com/paohenr1/ai-reviewkit/pull/17)
merged D1 confirmation and preserved earlier retirements. With sync enabled,
verified candidates wait for confirmation. A refresh cannot publish cached
lessons or restore an item simply because its source was approved.

[PR #18](https://github.com/paohenr1/ai-reviewkit/pull/18) merged independent
evidence checks, import isolation, maintenance checks and activity reporting.
The next change covers identical feedback queued under different task IDs.
Test the Worker and client together before rollout. A merge does not update clients.

## Shared bank rollout

Use one monthly budget with a per-task cap. Align the Worker's UTC reset
with the provider renewal and check `next_reset_utc` after deployment.
Check that a new MCP process
retrieves a rule from another project, preserves its rating and suppresses
retired guidance when offline. Verify both devices after updating the clients.
The three user hooks still need host trust on each machine. A successful
handler test alone cannot confirm host delivery.

Reconcile outstanding holds on the originating device against saved provider
usage. Never release a hold based on age. Poll interrupted jobs by their
existing response ID. Preserve the source fingerprint and selected numbers
until completion so that unrelated bank edits cannot block recovery.

## Ordinary work and retention

After a test recovers, prompt the agent once to capture a reusable decision
and an independent observation in one call. Unverified suggestions stay
local. The hook never turns a test exit code into a verified rule.

Local evidence cleanup defaults to seven days per database. Keep accounting and unresolved
work. Remove expired unused previews and compact settled development proposals.
Leave old records without trustworthy completion or settlement data alone.
Production D1 retention remains separate from this local policy.

## Priorities

1. **Keep retired guidance out of prompts.** Test a previously offline client
   reconnecting after retirement, then an explicit restore. Exercise collection
   checks, reviewed notes and verified feedback. Verify evidence isolation on
   both computers. Use source identities across devices.
2. **Reduce stale evidence.** Keep the trigger, action, exceptions and one
   independent observation. Review similar rules for different scopes before
   merging. Before purging text, prove an older client cannot upload it again.
   Check remaining readers of legacy collection metadata before removal.
3. **Measure savings.** Compare matched repairs with routing alone and with
   memory. Include retries, verification, rework, latency and agent usage.
   Require lower cost per accepted repair without reducing quality.
4. **Measure pooled retrieval.** Hold out entire projects. Compare project-only
   and pooled retrieval on both relevant and unrelated tasks.
   Test keyword matching, local MiniLM and direct embeddings before adding
   hosted indexing. Any unauthorized disclosure blocks rollout.

## Active experiments

- `retrieval_pilot.py` — retire when the held-out retrieval comparison no longer uses its development fixtures, scoring and downstream runner.
- `threshold_pilot.py` — retire when the held-out comparison selects a retrieval policy and its abstention thresholds.

## Product decisions

- Support developers working through coding assistants. General delegation
  is the entry point. Independent review is one use case.
- Keep the router usable alone. Use OpenAI first. Explicit model choice takes
  precedence. Optimize for quality unless the developer requests another policy.
- Agents select files, own the plan, apply proposals and run tests. ReviewKit
  owns preparation, model choice, spending controls, optional memory and reuse.
- Approve spending during configuration. Hand work back to the caller when
  limits block execution. A host may suggest delegation proactively. MCP
  cannot force the host to delegate or read unrelated sessions.
- Learning is optional. Use existing outcomes for feedback. Avoid extra tests,
  user prompts and a second model call for routine lesson production.
- Use one private D1 bank across projects. Rank verified guidance across
  engineering and finance. Keep raw work, evidence, proposals and checks at the source.
  Give devices access once. New projects need no bank membership.
- Capture one decision per lesson. Keep the trigger, action, failure and
  necessary exceptions. Consolidate new identical feedback across categories.
  Review changed wording against the original evidence before replacing a rule.

## Delivery status

The local [Codex plugin](PLUGIN.md) supports existing registrations and
new local projects. The standalone build binds the checkout and Python
runtime on the target computer. Marketplace publication and transferring
an installed runtime between computers remain outside this build.

| Area | State |
| --- | --- |
| Router | Published in commit `1a4dc59`. Fixed choices run offline. Jev requires opt-in. |
| Agent interface | MCP exposes `delegate`, `inspect`, `route`, `feedback`, `history`, `learn` and `recall`. Historical preparation stays in the CLI. |
| Spending | Cloud projects share one D1 monthly budget and optional task cap. MCP startup and CLI cloud runs retry settlement from confirmed usage. Holds aged 24 hours appear separately and still count against the budget. Local MCP connections allow previews only for OpenAI work. TypeSafe usage is separate. |
| Memory | Local SQLite by default when enabled. Unverified candidates expire after seven days. With D1 sync enabled, verified candidates remain queued until confirmed. |
| Memory reporting | PR #9 added activity and Markdown export. Local follow-up adds retired lessons, opt-in automatic project notes and read-only D1 catalogs for Obsidian. Inclusion counts measure exposure only. |
| Lesson lifecycle | D1 records project collection selections, note approvals and individual retirement or restore decisions. Local numbers, replacement links and recall ratings stay on each device. Approving a source preserves legacy retirements until an explicit restore. |
| Storage migration | Completed. Verified 64 compact regression checks across two isolated projects. Rechecked retrieval after retiring R2 without a backup. Raw source evidence was not copied into D1. |
| Retrieval | Ordinary MCP requests, CLI reviews, prompt hooks and local recall prioritize the first two matching project checks and include relevant guidance from either category, up to three items. Direct embeddings remain experimental. |

## Evaluation and publication

The [research record](RESEARCH.md) preserves earlier results, sources,
methods and limitations. The [capture study](RESEARCH.md#december-19-lesson-capture-trials) covers
prompt comparisons and hook delivery. Use the [seven-day activity report](worker/README.md#seven-day-activity-across-devices)
for observed usage. An inclusion count cannot establish usefulness.

Record the task set, code revision, model versions, budgets and scoring
rules for each comparison. Report success counts, rework, elapsed time,
premium agent usage and API spend. Include capture, retrieval, sync and
retry costs. Show one useful transfer and one irrelevant or missed lesson
where observed, with private details removed. Explain which design we kept
and why, including any cases where memory increased cost. Keep published
benchmarks separate from ReviewKit measurements.

## Options to evaluate later

### Evaluate CheaperInference as an optional provider

Keep direct OpenAI access as the default. Before adding [CheaperInference](https://www.cheaperinference.com/),
check its data retention terms and support for structured outputs and prompt caching.
Compare both providers on the same public or synthetic reviews using the same model.
Measure cost per completed review, including cache writes and retries, alongside
latency and finding quality. Treat advertised discounts as estimates until verified.

### Separate companion project (deferred)

Keep PR coverage, cross-revision finding tracking and patch previews in an
optional companion. Revisit it if repeated reviews regularly miss changed
files or require manual tracking. ReviewKit must work independently.

### Other open decisions

- **Community lessons.** Defer public sharing. Reading and contributing
  require separate choices. Keep project data private by default.

- **Fine-tuning.** Revisit only if evaluations show recurring errors that
  prompts and retrieval cannot address. Confirm data rights and compare
  training and operating costs against the existing workflow.
