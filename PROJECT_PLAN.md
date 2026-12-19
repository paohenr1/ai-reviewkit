# ReviewKit project plan

Updated December 17, 2026

## Goal

Reduce the premium agent capacity and API spend needed to finish equivalent
work at acceptable quality. Report these outcomes separately. A subscription
token saved is only a financial saving when it changes the developer's bill.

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

## Delivery status

The local [Codex plugin](PLUGIN.md) supports existing registrations and
new local projects. The standalone build binds the checkout and Python
runtime on the target computer. Marketplace publication and transferring
an installed runtime between computers remain outside this build.

| Area | State |
| --- | --- |
| Router | Published in commit `1a4dc59`. Fixed choices run offline. Jev requires opt-in. |
| Agent interface | PR #8 merged `delegate`, `inspect`, `route`, `feedback`, `history`. Historical preparation stays in the CLI. |
| Spending | Local per-task, daily and monthly checks plus an optional shared Worker cap. TypeSafe usage is separate. |
| Memory | Local SQLite by default when enabled. Candidates expire after seven days. Verified feedback activates in the same project. D1 synchronization is opt-in. |
| Memory reporting | PR #9 added activity and Markdown export. Local follow-up adds retired lessons, opt-in automatic project notes and read-only D1 catalogs for Obsidian. Inclusion counts measure exposure only. |
| Lesson lifecycle | Activated collections, notes and feedback use local lesson numbers and shared retirement, restore, replacement and local removal controls. Topic indexes reference the lesson text. D1 retains verified source bundles and append-only notes with different access grants. Only opted-in feedback synchronizes status across devices. |
| Storage migration | Completed. Verified 64 compact lessons across two isolated projects. Rechecked retrieval after retiring R2 without a backup. Raw source evidence was not copied into D1. |
| Retrieval | Ordinary MCP requests, prompt hooks and local recall prioritize the first two matching checks and include relevant guidance when available, up to three items. CLI reviews retain recent lessons. Direct embeddings remain experimental. |

## General-purpose learning design

The goal is to avoid repeated investigation,
clarifications and corrections when earlier work established a fact that
changes a later decision. Router-only operation stays independent. Nexus is
one evaluation project. Its conventions and reviewer workflow belong there.

### What a lesson contains

| Design | Benefit | Cost |
| --- | --- | --- |
| Free-form note | Easy to capture | Often leaves the scope implicit |
| Fixed component, setting, units and limit | Easy to check for configuration changes | Poor fit for design decisions, workflows and exceptions |
| Short statement of context, lesson and reason | Explains when a fact applies across kinds of work | Requires judgment about relevance and supporting evidence |

Use the third design inside the existing optional lesson string. Keep the
600-character limit. Context, lesson and reason are writing guidance.
Omit an unknown reason. Include identifiers, units, versions or exceptions
only when they change the decision. Keep project, origin, verification
and retirement in existing metadata. Existing lessons remain readable.

The activity report distinguishes project guidance from regression checks
using the existing collection origin. Keep a principle and its application
in one scoped statement so they share verification, retirement and project
permissions. Separate linked records would require coordinating those
decisions. Relabeling every check as guidance would promote test instructions
without an observed result. Neither approach is needed for reporting.

For an existing check, consult its source and verify the actual outcome
before proposing a scoped rule. Keep the original check and its source ID.
The title identifies the topic and cannot serve as proof. This distinction
does not change retrieval, sharing, stored records or request fingerprints.

Suggested instruction for the memory-enabled model

> Suggest at most one fact from this task that could change a future
> decision in this project. Say when it applies, what was established
> and why it matters if known. Preserve important exceptions. Use only
> supplied evidence. Return null for guesses, generic advice, transient
> state or a restatement of an existing lesson.

### How it works

1. **Capture.** The delegated model may propose a candidate in its normal
   response. A candidate alone cannot influence subsequent work.
2. **Verify.** The host agent uses evidence already observed during the task.
   A passing edit test supports only the behavior it exercised. For example,
   a successful batch of 37 does not establish that 38 must fail. A confirmed
   service contract could establish that limit. Send verified feedback only
   when the evidence supports the lesson itself. Reject contradicted claims.
   Leave uncertain ones pending to expire without prompting the developer.
   MCP depends on the host to report outcomes. Current feedback records the
   host's assertion and cannot independently establish its truth.
3. **Store.** Keep verified lessons in the project's local SQLite store,
   with optional D1 sync. No new database, raw archive, training step or
   mandatory provider. Lessons stay private unless explicitly shared.
4. **Retrieve.** Apply existing project and sharing permissions, domain,
   retirement and blind-mode rules first. Compare recent lessons against
   ranking eligible text by task terms and identifiers within the same
   context budget. Allow zero results. A similar phrase alone cannot
   establish that two systems share a rule. Treat relevant lessons as
   evidence and favor current, authoritative project information. Skip
   conflicting advice when the scope cannot be established.
5. **Correct.** Use the existing retirement workflow for obsolete lessons.
   Test that retirement removes the lesson from subsequent requests and that
   a changed payload cannot reuse an answer based on the old constraint.

### Evaluation before implementation

Use independent fictional projects. Give each an initial task with
evidence, a later paraphrased task, and a similar task where the rule
would be wrong. Keep expected outcomes out of subsequent requests.

| Work | Example fact to learn | Boundary to test |
| --- | --- | --- |
| Debugging a mobile app | Drafts must survive a restart | Temporary search filters reset |
| Architecture planning | Offline kiosks need local lookup | Staff dashboards can query live data |
| Code review | Published events must retain old field names | Internal objects can be renamed |
| Refactoring | Exports must preserve input order for reconciliation | On-screen results are sorted |
| Investigation | A legacy dashboard reports completed jobs only | A new dashboard includes pending jobs |
| Business logic | Discounts apply before store credit | Gift-card purchases exclude discounts |
| Frontend work | Embedded views inherit the host theme | Standalone views own the theme |
| Documentation | Public examples use the stable release | Preview guides target the next version |

Include no-lesson tasks, stale facts and two projects with identical terms
but conflicting rules. Reserve an unseen project for the final comparison.
Use tests for observable behavior and a prewritten scoring rubric for plans
and prose. Score appropriate abstentions separately from wrong answers.

Compare router only, current memory, guided capture with recent lessons,
and guided capture with selective retrieval. Include an inline-facts control
to distinguish missing knowledge from difficulty using it. Hold model,
files and budget constant, vary trial order and repeat across projects.
Count missing candidates, unsupported promotions, relevant lessons missed,
irrelevant context, correct reuse and rework. Include capture and verification
overhead in cost per completed task. Report host usage and elapsed time
separately. Distinguish measured retries from simulated ones.

Keep the design experimental until unseen work shows lower total cost at
comparable quality. Any unintended cross-project disclosure or use of a
retired lesson blocks rollout. Test more expensive retrieval only after
identifying misses that justify the additional cost.

## Synthetic pilot, December 16

Three JSON configuration tasks include two internal conventions and a
control with an explicit value. A proposed edit passes only if the resulting
JSON matches the complete expected object. The first run exposed an ambiguous
instruction about using verified context. These are the original no-memory
baselines and the memory rerun after clarifying that instruction.

| Strategy | Correct edits | Estimated OpenAI generation USD |
| --- | ---: | ---: |
| Default Sol, no memory | 1/3 | 0.006006 |
| Explicit Terra, no memory | 1/3 | 0.004793 |
| Keyword | 2/3 | 0.007206 |
| MiniLM | 3/3 | 0.008018 |
| Direct embeddings | 3/3 | 0.007478 |
| Hybrid | 3/3 | 0.008048 |

The benchmark supplied selected lessons from synthetic fixtures. The
experiment isolates a specific benefit of memory when the requested rule
is missing from the file. A model declining to invent a value counts as
an incomplete task. These are single trials and exclude embedding cost,
retrieval setup, agent work and retries. They do not establish savings,
a best strategy or general coding quality. No model-generated code ran.

## Routing pilot, December 16

All six settings tasks specified enough information to solve them without
project memory. The scorer checks the entire edited JSON object against the
expected values and rejects duplicate keys, unrelated changes and overlapping
edits. [Replay the 18 measured attempts](examples/routing-pilot.jsonl) using
`python -B benchmark.py --report examples/routing-pilot.jsonl`.

| Policy | Correct | Estimated USD for six tasks | Total seconds |
| --- | ---: | ---: | ---: |
| Default policy (Sol throughout) | 6/6 | 0.014600 | 20.719 |
| Explicit Terra | 6/6 | 0.007890 | 31.134 |
| Jev for every task | 6/6 | 0.007536 | 20.609 |
| Selective replay | 6/6 | 0.009280 | 26.611 |

Jev chose Luna three times, Sol twice and Terra once. The estimate includes
2,758 classifier input tokens at [TypeSafe's published rate](https://help.typesafe.ai/articles/5187202169-how-much-does-jev-cost).
Selective replay substitutes the explicit Terra attempts for the first two
literal assignments. It is a calculation from the other rows, not another
paid run. The small advantage over fixed Terra could disappear with different
output lengths. Keep the default unchanged pending mixed-complexity trials.

## Multi-file routing pilot

Six synthetic changes spanned two to five JSON files. The tasks covered
coordinated page sizes, schema rollout, retry timeouts, connection pools,
quarterly restatements and memory allocation. The scorer checked every
field in every supplied file. [Saved measurements](examples/routing-multifile.jsonl)
include 20 paid attempts. Replay with
`python -B benchmark.py --report examples/routing-multifile.jsonl`.

| Policy | Correct | Estimated USD for six tasks | Total seconds |
| --- | ---: | ---: | ---: |
| Explicit Terra | 6/6 | 0.014447 | 50.768 |
| Sol replay | 6/6 | 0.023914 | 30.452 |
| Default (four Sol, two Astra) | 6/6 | 0.061366 | 34.574 |
| Selective replay | 6/6 | 0.072261 | 44.538 |
| Jev (three Sol, three Astra) | 6/6 | 0.074706 | 39.625 |

Sol replay uses the four default Sol attempts and two additional Sol
controls on the five-file tasks. Selective replay uses Terra for the two
literal edits and Jev for the rest. Both reuse measured attempts. The
Jev arm includes 2,911 classification tokens costing about $0.000122.

The two automatic Astra calls accounted for 79% of default cost. Jev also
escalated the connection-pool task to Astra. Sol and Terra solved all three.
File count and routing labels alone have yet to demonstrate a quality gain.
Keep routing unchanged pending tasks where incorrect proposals, retries
and agent effort can distinguish the policies. These measurements cover
one pass on configuration changes and exclude host subscription usage.

## Python repair pilot, December 16

Six synthetic tasks covered interval unions, cursor pagination across two
modules, signed allocation, as-of accounting, dependency ordering and
nested transactions. Each original failed its held-out regression test.
All 18 independently generated proposals passed after manual inspection
and local testing. [Replay the measurements](examples/routing-code.jsonl)
with `python -B coding_pilot.py --report examples/routing-code.jsonl`.

| Policy | Passed | Estimated USD | Median seconds |
|---|---:|---:|---:|
| Terra | 6/6 | 0.044682 | 24.860 |
| Sol (default for these tasks) | 6/6 | 0.061214 | 14.223 |
| Astra | 6/6 | 0.260016 | 17.594 |
| Jev replay | 6/6 | 0.100877 | 15.303 |

Jev chose Sol five times and Astra for accounting. The six classifications
cost about $0.000141 for 3,351 input tokens. The Astra choice added $0.039522
over Sol. Terra saved 27% against Sol and took about 11 seconds longer at
the median. No Terra attempt needed a retry, so this run cannot measure
whether escalating after a failed test recovers the cost of rework.

All three also passed a [reverse-order repeat](examples/routing-code-repeat.jsonl)
of dependency ordering. Estimated spend across 21 generations and six
classifications was $0.43756. The table excludes the repeat.

The client ran on Windows x64 with Python 3.14.7. We rotated the order of
GPT-6.1 Terra, GPT-6.2 Sol and GPT-6.3 Astra, with one sequential attempt
per task per model, no lesson retrieval and no result reuse. Jev replay
adds measured classification time and cost to the selected attempt.
Timings exclude manual inspection, testing and host agent work. One pass
on small, fully specified tasks cannot establish production savings.
Keep defaults unchanged. Next, measure tasks where the agent must locate
the relevant code and handle incomplete requirements.

## Support ticket pilot, December 16

Three independent support tickets described duplicate sales, inconsistent
weekly totals and stale reports. Each model received the same seven Python
modules, including documented contracts. Models located the relevant logic
within supplied files. Repository discovery and host usage remain unmeasured.
The original service failed all three checks. All nine inspected proposals
passed their respective held-out checks. [Saved observations](examples/routing-tickets.jsonl)
include tokens, seconds and changed file counts.

| Policy | Passed | Estimated USD | Median seconds |
|---|---:|---:|---:|
| Terra | 3/3 | 0.037412 | 47.891 |
| Sol | 3/3 | 0.045554 | 23.301 |
| Astra (seven-file default) | 3/3 | 0.124536 | 14.751 |
| Jev replay | 3/3 | 0.071904 | 23.463 |

Same client and rotating order as the Python repair pilot. One independent
attempt per model per ticket, no memory or result reuse. Jev selected Astra
for replayed orders and Sol twice. Its replay includes 1,515 classification
tokens. Service latency varied and the sample is too small to predict
production response times.

Sol saved 63% relative to Astra. Terra saved another $0.008142 over Sol,
less than any one measured Sol retry would cost. No retry was triggered.
The first Terra order fix also changed dashboard invalidation and copying,
while Sol and Astra confined the fix to the journal. Functional tests do
not measure review effort or reward smaller changes.

All three passed the [reverse-order repeat](examples/routing-tickets-repeat.jsonl)
on replayed orders. Terra again changed three files and cost more than Sol
($0.012776 versus $0.010732). Total estimated spend including this control
was $0.26932. The table excludes the control.

Next, compare Sol with the five-file escalation rule on larger historical
changes with known failing tests. Track scope and time spent reviewing edits
before changing the production default.

## Historical repairs

Two single-module retrieval bugs from 99c1402 and 9c05876. Each parent failed
and each historical fix passed. All six proposals passed the original focused
CLI tests. Additional contract checks caught Terra allowing a filename to
support unrelated partial matches. [Saved results](examples/routing-history.jsonl)
include those checks. Replay with `python -B coding_pilot.py --history --report examples/routing-history.jsonl`.

| Policy | Passed | Estimated USD | Median seconds |
|---|---:|---:|---:|
| Terra | 1/2 | 0.034870 | 53.704 |
| Sol | 2/2 | 0.041280 | 20.380 |
| Astra | 2/2 | 0.123520 | 17.431 |
| Jev replay (Sol twice) | 2/2 | 0.041323 | 20.550 |
| Terra then Sol replay | 2/2 | 0.053736 | 62.150 |

After grading, a separate probe with “MarketData versus MarketData” against
“MarketData ledger” triggered an unrelated check only on Terra's first fix.
This observation is excluded from scoring. Keep Sol as the baseline for
this workload. Escalation requires a check that can detect the mistake.
The retry uses Sol's independent proposal and excludes test runtime.
One attempt per model per bug, same Windows Python client as above.
Astra's first preflight exceeded the local $3.10 reservation limit. We
resumed with $4, preserving completed measurements. Estimated total spend
was $0.199713 including both classifications. This small sample gives no
estimate of failure rates across other subsystems or larger changes.

## Paired memory pilot

The [available measurements](examples/memory-history.jsonl) contain one
complete comparison. For 9c05876, Terra passed without memory ($0.012133,
39.98 s) and with a relevant seeded lesson ($0.015804, 58.49 s). Sol passed
without memory ($0.021066, 20.92 s). Memory added 106 input tokens. The
response also used 713 more output tokens. One sample cannot separate
output variability from the effect of enabling memory and lesson generation.
No retry was triggered. The earlier Terra failure did not recur even without
memory. No evidence of savings from memory yet.

For 99c1402 both fresh Terra attempts stopped without usable results or
known charges. The first temporary ledger was lost. The second recorded
RemoteDisconnected. No resubmissions. The prior Terra control failed the
new repeated-name check and fresh Sol passed. Exclude this incomplete
comparison from totals. Four completed new calls cost an estimated $0.069037.
The harness now retains its private ledger. Reconcile provider usage before
repeating incomplete attempts. Keep memory optional and test on independent
tasks where project-specific knowledge is missing from the request.

## Missing project conventions

Sol on Windows x64, Python 3.14.7, three synthetic settings tasks run
[forward](examples/conventions.jsonl) and [backward](examples/conventions-repeat.jsonl).
All 18 payload fingerprints and costs matched the local ledgers. Two
fictional limits were supplied via seeded project lessons or inline text.
Plain requests omitted them. All prompts prohibited guessing. Every arm
solved the explicit tab count control twice.

| Strategy | Completed | Calls | Estimated USD |
|---|---:|---:|---:|
| Plain | 2/6 | 6 | 0.012496 |
| Memory | 6/6 | 6 | 0.015450 |
| Inline | 6/6 | 6 | 0.014166 |
| Plain then inline replay | 6/6 | 10 | 0.022270 |

Plain requests correctly withheld four edits. Replaying the independent
inline answers as follow-ups puts memory 31% below that modeled cost and
9% above providing the facts upfront. Actual estimated spend was $0.042112.
The replay excludes time spent locating facts and agent coordination.
Memory includes candidate generation and loads both lessons newest first.
No lesson acquisition or search at scale was tested. Keep memory optional.
Next measure how often real tasks lack relevant facts already in memory.

## Automatic lesson capture and reuse

Sol, two synthetic incidents, two new clients and one unrelated control.
[Default behavior](examples/learning.jsonl) fixed both incidents but returned
no candidates. Memory cost $0.012578 versus $0.011518 disabled. Both finished
three of five tasks. The initial scorer used the wrong shape for expected
edits. We rescored the saved proposals and checked request fingerprints.
No candidate was affected.

[Guidance](examples/guided.jsonl) explicitly requested durable component
limits. Both candidates were correct. The fixture rejected one for repeating
the same number. The [corrected run](examples/guided2.jsonl) accepted both
through MCP feedback and finished four tasks for $0.016040. This fixture
check uses known answers and cannot validate arbitrary production lessons.

[Selective replay](examples/select-learning.jsonl) required two common
terms. It included one lesson per relevant request and zero for the control,
down from two each. Both approaches fixed the catalog client and left the
importer unchanged. Naming the legacy queue recovered the correct limit
but still produced no edit. Naming the rows setting as well produced the
correct change. These last two probes are exploratory. Total estimated
cost across 25 requests was $0.071430. No net savings established.

Use these incidents as configuration regression cases in the broader
evaluation above. Their fields are specific to these examples.

## Cross-project capture pilot

The [16 synthetic observations](examples/general.jsonl) compare Sol with
memory enabled under the current prompt and the general instruction above.
Each of eight projects had a separate local store namespace per condition.
The model saw a short contract and one issue. Both arms used MCP investigate
with fresh requests. Order alternated by project on Windows with Python
3.14.7. Payload fingerprints and costs matched the local ledger.

| Capture | Candidates | Accepted against contract | Estimated USD | Median seconds |
|---|---:|---:|---:|---:|
| Current | 0/8 | 0/8 | 0.019310 | 3.09 |
| General instruction | 6/8 | 5/8 | 0.022186 | 3.47 |

Manual review accepted the mobile, kiosk, event, audit and checkout lessons.
The dashboard candidate implied that the difference between two totals
would equal the number of pending jobs. Matching populations and timing
were unverified. Frontend and documentation produced no candidate.

Offline replay with one eligible lesson per successful project selected
all five relevant and all five unrelated requests under recent-first
retrieval. Requiring two shared terms retained all five relevant matches
but also matched editor search, event validation and export compression.
Across all eight projects, useful coverage was five of eight. The other
three had no accepted candidate. No downstream calls or savings measured.

One observation per condition, one evaluator, one provider and scenarios
drawn from the design examples. Keep these as development examples. Next
freeze the prompt and compare on unseen projects with multiple lessons,
including no-lesson tasks and conflicting rules. Evaluate whether presenting
a lesson changes the final answer and total cost before rollout.

## Retrieval and downstream pilot

Five prior verified lessons and three new fictional projects produced
19 [queries](examples/retrieval.jsonl). Each project had 23 background
lessons and one or two target lessons. Rank one result within each project.
Keyword needs a unique winner with two overlapping terms. Both embedding
models use cosine similarity at least 0.35. Hybrid tries keyword first.

| Method | Correct lesson / 11 | Irrelevant returns / 8 | New tasks completed / 9 | Sol USD |
|---|---:|---:|---:|---:|
| Empty memory | 0 | 0 | 1 | 0.021122 |
| Keyword | 9 | 3 | 5 | 0.023010 |
| Local MiniLM | 10 | 5 | 7 | 0.024606 |
| Keyword then MiniLM | 11 | 7 | 7 | 0.024606 |
| OpenAI direct or keyword then OpenAI | 11 | 8 | 7 | 0.024606 |

One [Sol attempt](examples/retrieval-work.jsonl) per distinct task and
selected lesson. Identical choices reuse measurements. All semantic policies
chose the same lessons on the nine new tasks. On the six missing-fact
requests they completed six versus four for keyword and zero for empty
memory. All other outcomes were abstentions. Two explicit controls were
ambiguous about units. All six [reverse-order control attempts](examples/retrieval-controls.jsonl)
passed after clarifying units, with and without unrelated context.

Windows x64, Python 3.14.7. Local quantized MiniLM ran on CPU. A single
text-embedding-3-small batch encoded 34 distinct lessons and 19 queries
using 619 tokens. Sol requests cost $0.060742 across both runs. Policy
totals exclude embedding, lesson acquisition and host costs. This synthetic
batch tests selection and answer quality, not production latency or net
savings. No vector database was needed. Next calibrate when to return
nothing on a separate development set and test on unseen projects before
choosing a default.

## Retrieval threshold calibration

Use the previous 19 queries to select a similarity cutoff from 0.35 to
0.80 in 0.05 steps. Maximize correct top choices including abstentions,
then favor more useful hits and smaller margins and cutoffs. A separate
search over top-two score gaps from 0 to 0.20 selected zero for both
models. Six new synthetic projects supplied 21 held-out queries against
25 lessons each. No production settings changed.

| Search | Useful / 12 | Unrelated returns / 9 | Edits completed / 9 | Sol USD |
|---|---:|---:|---:|---:|
| No lessons | 0 | 0 | 3 | 0.019186 |
| MiniLM 0.35 | 11 | 9 | 9 | 0.024122 |
| MiniLM 0.45 | 7 | 4 | 6 | 0.021260 |
| OpenAI 0.35 | 12 | 9 | 9 | 0.024122 |
| OpenAI 0.50 | 9 | 2 | 6 | 0.020996 |

MiniLM at 0.35 also chose one wrong lesson on a relevant prose question.
Only the three settings projects had executable scoring. The remaining
three tested retrieval only. All six blank-context requests for missing
facts abstained. The three explicit controls succeeded even with unrelated
context. Both stricter cutoffs missed three paraphrases, raising Sol cost
per completed edit from $0.00268 to about $0.0035 before any retries.

In a post hoc diagnostic, omitting units boilerplate from the nine search
queries only restored MiniLM to 9/9 edits and OpenAI to 7/9 at the stricter
cutoffs. The full instructions still reached Sol. This diagnostic reused
identical measured attempts. Validate concise search queries on independent
projects before adopting a cutoff. Measure the impact of unrelated lessons
when plausible conflicting rules can change the answer.

Same client and models as above. One attempt per distinct context, 18
verified requests costing $0.043308. Two embedding batches used 1,984
tokens combined. Policy costs exclude embeddings and agent overhead.

## Jev routing and retrieval pilot

Reused 21 synthetic requests across six projects from the threshold
experiment. Three live Jev 1.14.0 calls per request in rotating order tested
scope alone, scope plus missing context and sentence selection, and scope
plus relevance of the single highest MiniLM match. Each variant uses one
request. Only the last sends a synthetic lesson to TypeSafe. The sentence
choice is limited to first or full on the nine settings requests.

| Policy | Useful / 12 | Unrelated / 9 | Model changes / 21 | Sol edits / 9 |
|---|---:|---:|---:|---:|
| Keyword | 8 | 2 | 0 | 7 |
| MiniLM 0.35 | 11 | 9 | 0 | 9 |
| Jev task only plus MiniLM | 11 | 6 | 1 | 9 |
| MiniLM then Jev relevance | 11 | 0 | 7 | 9 |

The first two rows use scope-only routing as the reference. The last
row moved four recommendations to cheaper tiers and three to pricier
tiers. One call per condition cannot separate model variation from prompt
effects. MiniLM offered a caption rule for a painting reproduction question.
Jev rejected it but could not recover the missing approval rule.

The [63 live calls](examples/jev-pilot.jsonl) used 32,994 input tokens
($0.001386 estimated). Median request times were 141, 137 and 147 ms in
the three conditions. Replaying nine prior Sol tasks with matching Jev
charges gives $0.024299 for MiniLM plus scope and $0.024121 with relevance.
Less than one percent separates these estimates. They hold Sol fixed and
exclude local compute and host costs. Actual routed execution remains
untested. Do not enable transmission of private lessons by default.
Next compare against a separate relevance check with a fixed route on
unseen cases and test whether a second candidate recovers missed facts.

## Routing with one or three lesson candidates

Three fictional projects each had 27 lessons. Local MiniLM supplied the
closest one or three without a threshold. Jev 1.14.0 judged each candidate
individually. The highest-ranked accepted lesson was the only one passed
to the working model. Nine [settings tasks](examples/shortlist.jsonl)
included six missing facts and three explicit values. All routed to Luna.

| Policy | Relevant lessons / 6 | Correct edits / 9 | Jev median ms | Estimated USD |
|---|---:|---:|---:|---:|
| Router only | 0 | 1 | 153 | 0.001677 |
| Combined, one candidate | 5 | 5 | 142 | 0.001825 |
| Combined, three candidates | 6 | 6 | 155 | 0.001955 |
| Separate, three candidates | 5 | 6 | 290 | 0.002027 |

The separate replay sums sequential classification times and charges the
original route plus an independent relevance call. Each policy reuses
identical [measured proposals](examples/shortlist-work.jsonl). Missing
edits were abstentions. Luna declined two explicit values due to uncertainty
about units. It also declined to treat an air circulator as a ventilation
fan. The fixture assumes equivalence, so that abstention is defensible.
The cinema cancellation rule ranked second behind the reservation opening
rule. Using three candidates recovered the correct edit.

Route-only repeats and both combined variants agreed on the model for all
18 requests including nine [mixed tasks](examples/shortlist-mixed.jsonl)
with routing only. This contrasts with the earlier 7/21 changes. Combined
selection attached an irrelevant offline draft lesson to a cinema migration
in the mixed set. Stability and relevance need independent checks.

Windows x64, Python 3.14.7. Order rotated. Estimated spend across 90 Jev
calls and 15 unique Luna attempts was $0.004705. Timings exclude MiniLM
and generation. No general cost advantage established. Keep router-only
available. Try combined top three only in opt-in tests where sending lesson
text to TypeSafe is permitted. Test private filtering and real development
tasks before any default change.

## Local combined routing prototype

Implemented behind `--jev-lessons` with explicit memory and TypeSafe
authorization. MCP development delegation ranks eligible project lessons
with local MiniLM, evaluates up to three in the scope call and forwards
at most one. Lesson capture uses general guidance and existing feedback.
The five-tool interface and storage schema are unchanged.

An isolated live cinema task picked the second lesson, routed to Luna
and proposed 28 hours. Only the cancellation rule reached the working
model. Local integration tests cover retirement, reuse, missing assets
and classifier failure. Before broad rollout, measure ranking latency
with larger histories and validate real project outcomes and permissions.

## First internal development trial

ReviewKit ran through MCP stdio in a separate local project. A fictional
search-service design question went to Jev and Astra. Private source stayed
local. The proposal took 22 seconds and cost about $0.03153 including Jev.
The host identified the issue, implemented the change and ran verification.
This trial measures delegation overhead, with no host-only cost comparison.

The MiniLM tokenizer and inference session now load once per process.
Against the original implementation at 1a4dc59, eight warm searches per
variant alternated order on Windows x64, Python 3.14.7, four inference
threads. Synthetic histories used the 23 background lessons from the
retrieval pilot with numbered variations. Median local shortlist latency
fell from 196.75 to 32.90 ms at 23 lessons and from 488.10 to 314.40 ms
at 230. Embeddings and ranked results matched exactly. This excludes cold
start and API calls. The process retains model resources and still embeds
each eligible lesson per request. Check larger real histories before adding
a persistent vector cache.

## Source-based internal trial

Only `memory_semantic.py` accompanied the development task to Astra. Jev
classified the task without lessons. The review took 21.17 seconds and
cost about $0.03738 including classification. Local testing verified the
distinction between resource reuse and vector reuse. MCP feedback activated
that lesson in the isolated local development project. The empty-list
failure in `encode_cases` reproduced, but the existing caller guards it.

Eight alternating warm searches compared joint query and lesson embedding
with `encode_cases` once followed by `scores` per query. For 23 lessons the
median fell from 23.90 to 2.66 ms after 31.46 ms of setup. For 230 it fell
from 285.39 to 3.44 ms after 276.60 ms of setup. These figures exclude
storage I/O. Repeated identical batches were stable, but changing batch
composition changed some vectors. Across 21 queries from the six threshold
test projects, nine ordered shortlists differed. Both placed the target
in the top three for all 12 positive queries. Check final relevance and
answer quality before adopting vector reuse. No search defaults changed.

## Local lesson vector reuse

Each opted-in MCP server now reuses the MiniLM batches after the first
16 inputs. The first batch contains the query and up to 15 lessons.
Keeping that batch intact preserves its quantization context. One snapshot
per server is keyed by the existing ordered lesson fingerprint and replaced
on the next search after a change. No vector storage service is required.

Warm CPU comparison on Windows with Python 3.14.7 and four inference
threads. Use the 23 background lessons from the retrieval pilot, repeating
them with numbered project suffixes for 230 lessons. Alternate the previous
joint embedding search and cached search on eight queries per size.

| Lessons | Previous median ms | Cached median ms |
|---:|---:|---:|
| 15 | 20.9 | 20.8 |
| 16 | 23.3 | 21.5 |
| 23 | 31.8 | 20.3 |
| 230 | 287.2 | 19.8 |

Building the 230-lesson snapshot with the model already loaded took 285 ms
including its first search. All 21 threshold test queries kept identical
ordered shortlists with all 12 positive targets present. These measurements
cover local ranking, excluding database reads and provider calls. They
do not establish lower API spend. Verify with larger real histories before
considering persistent vectors.

## Four-way API cost pilot

The question was whether cheaper routing survives one corrective call,
and whether memory saves work when a project convention is missing.
Replay the measurements offline with
`python -B cost_pilot.py examples/delegation-cost.jsonl`. A new paid
run requires `--live`, the MCP environment, MiniLM assets, both provider
keys and a new output path in an existing private directory.

Each path attempted the same four synthetic JSON repairs twice. The tasks
covered an explicit override, an omitted project convention, timeout arithmetic
and matching a restated quarter across five files. The memory path alone had
the convention plus two distractors. The direct baseline submitted the same
structured proposal format to Astra without MCP. The remaining paths used
MCP delegation with default routing, Jev, or Jev with local MiniLM retrieval
and candidate generation. Only synthetic fixtures went to providers.

Validation applied proposed edits in memory and checked the entire resulting
configuration against independently specified values, including unchanged
fields. No generated code ran. A failed proposal got one fresh direct Astra
attempt with a failure notice. For the missing convention, this correction
also supplied the project rule. The cost of finding the rule was excluded.
Failure here includes declining to guess a missing value.

Measurements used Python 3.14.7 on Windows 11, Intel family 6 model 140,
eight logical processors. Calls ran serially in rotating order with separate
project IDs, foreground responses and no explicit prompt caching. Elapsed
time starts after fixture and server setup and ends after scoring, including
any correction. The first semantic lookup includes cold model loading.
Network conditions and machine load were uncontrolled. Dollar amounts use
provider token counts and repository rates, including TypeSafe classification.

| Path | First pass | Final | Estimated USD by repeat | Total USD | Median seconds (range) |
| --- | --- | --- | --- | --- | --- |
| Direct Astra | 6/8 | 8/8 | 0.05762, 0.05754 | 0.11515 | 7.08 (4.43–10.30) |
| Default routing | 6/8 | 8/8 | 0.04215, 0.04082 | 0.08297 | 5.48 (2.45–10.19) |
| Jev | 6/8 | 8/8 | 0.03596, 0.03573 | 0.07169 | 6.51 (2.33–9.09) |
| Jev with memory | 8/8 | 8/8 | 0.03086, 0.03132 | 0.06218 | 5.11 (3.09–10.74) |

The 32 trials used 38 generations and 16 classifications, about $0.332
in total. Both memory trials with a missing rule avoided a correction.
On the six self-contained trials, the memory path cost $0.05647 versus
$0.04848 for Jev alone, about 16.5% more. Jev selected a lesson even on
both explicit overrides. Both outputs honored the requested override.
Model selection and output lengths also varied between paths.

Keep learning optional. Four unique tasks and two repetitions cannot
establish general savings. The direct API baseline excludes host agent
coordination, subscription usage, acquiring and verifying lessons and
human effort. Repeat on real development work with the host instrumented
before making a savings claim or changing the routing default.

## Remaining acceptance checks

### Continuous evaluation

Local recall feedback records explicit outcomes separately from exposure.
Count distinct learned rules marked useful alongside per-lookup outcomes.
Check the seven-day memory report on each client after reconnecting.
Keep unknowns separate from deliberate rejections. Investigate repeated
misses against held-out prompts before changing selection or ranking.

### 1. Measure the actual cost of delegation

Run matched tasks on a primary agent alone and through delegated execution.
Compare deterministic routing, classification on every request, selective
classification and explicit choices. Include retries, classification, cache
writes, retrieval, added context, provider fees and agent coordination.
Measure correctness, elapsed time, rework and usage separately. Keep the
current conservative policy provisional. Do not automatically retry
uncertain submissions.

### 2. Measure the incremental value of memory

Use independent tasks with and without applicable lessons. Compare no memory,
keyword, MiniLM, direct embeddings and hybrid search at identical budgets.
The synthetic benchmark tests proposed edits. Validate the outcome on
realistic tasks before choosing a production default. A hosted vector index
requires evidence of a speed, scale or cost benefit.

### 3. Roll out and verify

Update the second client with the seven-tool interface. Reconnect each
project under its own ID. Verify approved lessons, project isolation,
retirement and offline operation on separate physical devices. Confirm
the chosen spending policy before enabling execution on a new client.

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
