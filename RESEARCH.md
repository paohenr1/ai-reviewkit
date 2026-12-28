# What InferTrim measured

Start with the [research methodology](METHODOLOGY.md) for the comparison
rules, worked example and evidence behind the design. This page records
the individual studies, including cases where routing or memory cost more.

The saved routing runs used the earlier task classifier. They do not measure
Jev's [current development model recommendations](GUIDE.md#choose-a-model-or-jev).

**The cost of automatic routing depended on the task.** Across six single-file edits, Jev
routing cost $0.007536 versus $0.014600 for the default. Across six multi-file
edits, Jev cost $0.074706 versus $0.061366. Both policies passed every check
in both sets. Fixed Terra also passed both sets and cost the least on the
multi-file set. These small samples cannot predict costs for your repository.

**Memory helped when the model lacked a rule.** In a separate comparison, a
saved convention prevented two corrective calls. On the six attempts that
already had enough information, adding memory increased estimated cost by
16.5%. The [four-way comparison](#four-way-api-cost-pilot) explains how we scored retries.

| Question | Evidence |
| --- | --- |
| How do I check these numbers? | [Replay saved results](#replay-saved-results) |
| When did a cheaper model fail? | [Historical repairs](#historical-repairs) |
| Could I supply the rule myself? | [Missing project conventions](#missing-project-conventions) |
| Can a prompt produce better lessons? | [Capture trials](#december-19-lesson-capture-trials) and [public replay](#public-release-replay-december-19) |
| When does retrieval add irrelevant context? | [Thresholds](#retrieval-threshold-calibration) and [cross-project retrieval](#december-19-storage-and-retrieval-pilot) |
| Does reusing local embeddings speed up retrieval? | [Local ranking time](#local-lesson-vector-reuse) |

These experiments describe the software and prices used in December 2026.
Luna, Terra, Sol and Astra are model aliases. Jev is an optional TypeSafe
router. Historical defaults vary by experiment. See the [user guide](GUIDE.md)
for current behavior and [data handling](SECURITY.md) for sharing boundaries.

## Published model comparisons

InferTrim's December 28, 2026 snapshot gives Jev two comparisons for
development tasks. These scores come from external evaluations. The price
columns show standard USD per million uncached input or output tokens.

| Model | Terminal-Bench 4.1 | FrontierCode-AA 2.0 | Input | Output |
| --- | ---: | ---: | ---: | ---: |
| GPT-6 Luna | 15.2% | 25.2% | $0.10 | $0.50 |
| GPT-6.1 Terra | 53.3% | 42.1% | $1 | $5 |
| GPT-6.2 Sol | 61.5% | 44.4% | $2 | $10 |
| GPT-6.3 Astra | 68.2% | 48.4% | $8 | $40 |

[Terminal-Bench](https://www.tbench.ai/?version=4.1) reports Codex runs
at maximum effort. OpenRouter lists Artificial Analysis's best published
FrontierCode-AA results for [Luna and Terra](https://openrouter.ai/compare/openai/gpt-6-luna/openai/gpt-6.1-terra)
and [Sol and Astra](https://openrouter.ai/compare/openai/gpt-6.2-sol/openai/gpt-6.3-astra).
Rates come from [OpenAI pricing](https://developers.openai.com/api/docs/pricing).

InferTrim uses medium effort. Compare models within each column. A score
cannot tell you the odds of fixing a particular bug or whether showing Jev
these numbers saves money. To test that, compare both prompts on the same
repairs and count accepted changes, retries and total cost.

## Replay saved results

From the repository root, run these commands with Python 3.10 or newer.
They use saved measurements and make no provider calls.

```sh
python -B benchmark.py --report examples/routing-pilot.jsonl
python -B benchmark.py --report examples/routing-multifile.jsonl
python -B retrieval_pilot.py --picks examples/retrieval.jsonl --report examples/retrieval-work.jsonl
python -B threshold_pilot.py examples/threshold.jsonl --report examples/threshold-work.jsonl
python -B threshold_pilot.py examples/threshold-short.jsonl --report examples/threshold-work.jsonl
```

The routing reports sum recorded generation costs and estimated Jev input
charges. They count saved pass flags. They do not regenerate proposals or
rerun the original edit checks. Rows labeled replay recombine measured
attempts, so adding all policy totals would double-count some costs.
The retrieval reports reuse recorded outcomes where the selected context
matched. The last command repeats a shorter-query diagnostic.

Other sections summarize historical runs. Counts refer to the units in each
table. Repeats of one task are correlated. API estimates exclude subscription
usage and unmeasured human work. A lower API estimate alone cannot establish
a lower bill or a better repair.

## Four-way API cost pilot

The question was whether cheaper routing survives one corrective call,
and whether memory saves work when a project convention is missing.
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
human effort.

## Routing pilot, December 16

All six synthetic tasks specified enough information to solve them without
memory. At collection, the scorer checked the complete JSON object and
rejected duplicate keys, unrelated changes and overlapping edits. The
[single-file sample](examples/routing-pilot.jsonl) contains 18 measured attempts.

| Policy | Correct | Estimated USD for six tasks | Total seconds |
| --- | ---: | ---: | ---: |
| Default policy (Sol throughout) | 6/6 | 0.014600 | 20.719 |
| Explicit Terra | 6/6 | 0.007890 | 31.134 |
| Jev for every task | 6/6 | 0.007536 | 20.609 |
| Selective replay | 6/6 | 0.009280 | 26.611 |

Jev chose Luna three times, Sol twice and Terra once. The estimate includes
2,758 classifier input tokens at [TypeSafe's published rate](https://help.typesafe.ai/articles/5187202169-how-much-does-jev-cost).
Selective replay substitutes the explicit Terra attempts for the first two
literal assignments. The small cost advantage of Jev over fixed Terra
could disappear with different output lengths.

## Multi-file routing pilot

Six synthetic changes spanned two to five JSON files. The tasks covered
coordinated page sizes, schema rollout, retry timeouts, connection pools,
quarterly restatements and memory allocation. The scorer checked every
field in every supplied file. [Saved measurements](examples/routing-multifile.jsonl)
include 20 paid attempts.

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
The comparison covers one pass and excludes host subscription usage.

## Python repair pilot, December 16

Six synthetic tasks covered interval unions, cursor pagination across two
modules, signed allocation, as-of accounting, dependency ordering and
nested transactions. Each original failed its held-out regression test.
All 18 independently generated proposals passed after manual inspection
and local testing.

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

All three also passed a reverse-order repeat
of dependency ordering. Estimated spend across 21 generations and six
classifications was $0.43756. The table excludes the repeat.

The client ran on Windows x64 with Python 3.14.7. We rotated the order of
GPT-6.1 Terra, GPT-6.2 Sol and GPT-6.3 Astra, with one sequential attempt
per task per model, no lesson retrieval and no result reuse. Jev replay
adds measured classification time and cost to the selected attempt.
Timings exclude manual inspection, testing and host agent work. One pass
on small, fully specified tasks cannot establish production savings.

## Support ticket pilot, December 16

Three independent support tickets described duplicate sales, inconsistent
weekly totals and stale reports. Each model received the same seven Python
modules, including documented contracts. Models located the relevant logic
within supplied files. Repository discovery and host usage remain unmeasured.
The original service failed all three checks. All nine inspected proposals
passed their respective held-out checks. Saved observations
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

All three passed the reverse-order repeat
on replayed orders. Terra again changed three files and cost more than Sol
($0.012776 versus $0.010732). Total estimated spend including this control
was $0.26932. The table excludes the control.

## Historical repairs

Two single-module retrieval bugs from 99c1402 and 9c05876. Each parent failed
and each historical fix passed. All six proposals passed the original focused
CLI tests. Additional contract checks caught Terra allowing a filename to
support unrelated partial matches. The reported results include those checks.

| Policy | Passed | Estimated USD | Median seconds |
|---|---:|---:|---:|
| Terra | 1/2 | 0.034870 | 53.704 |
| Sol | 2/2 | 0.041280 | 20.380 |
| Astra | 2/2 | 0.123520 | 17.431 |
| Jev replay (Sol twice) | 2/2 | 0.041323 | 20.550 |
| Terra then Sol replay | 2/2 | 0.053736 | 62.150 |

After grading, a repeated-name probe triggered an unrelated check on Terra's
first fix. We excluded it from scoring. The retry row substitutes Sol's
independent proposal and excludes test runtime. A retry policy needs a check
that detects the error. Each model had one attempt per bug. Two bugs cannot
establish a general failure rate.

## Paired memory pilot

The available measurements contain one
complete comparison. For 9c05876, Terra passed without memory ($0.012133,
39.98 s) and with a relevant seeded lesson ($0.015804, 58.49 s). Sol passed
without memory ($0.021066, 20.92 s). Memory added 106 input tokens. The
response also used 713 more output tokens. One sample cannot separate
output variability from the effect of enabling memory and lesson generation.
No retry was triggered. The earlier Terra failure did not recur even without
memory.

For 99c1402, two fresh Terra attempts returned no usable results. One
ledger was lost and the second recorded a disconnect. Their charges are
unknown. We excluded this incomplete pair. The earlier Terra control failed
the additional repeated-name check and a fresh Sol proposal passed.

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

## Missing project conventions

Sol on Windows x64, Python 3.14.7, three synthetic settings tasks run
forward and backward.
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

## Automatic lesson capture and reuse

Sol, two synthetic incidents, two new clients and one unrelated control.
Default behavior fixed both incidents but returned
no candidates. Memory cost $0.012578 versus $0.011518 disabled. Both finished
three of five tasks. The initial scorer used the wrong shape for expected
edits. We rescored the saved proposals and checked request fingerprints.
No candidate was affected.

Guidance explicitly requested durable component
limits. Both candidates were correct. The fixture rejected one for repeating
the same number. The corrected run accepted both
through MCP feedback and finished four tasks for $0.016040. This fixture
check uses known answers and cannot validate arbitrary production lessons.

Selective replay required two common
terms. It included one lesson per relevant request and zero for the control,
down from two each. Both approaches fixed the catalog client and left the
importer unchanged. Naming the legacy queue recovered the correct limit
but still produced no edit. Naming the rows setting as well produced the
correct change. These last two probes are exploratory. Total estimated
cost across 25 requests was $0.071430. No net savings established.

## Cross-project capture pilot

Eight synthetic projects each supplied a short contract and one issue.
We alternated the original prompt and this instruction, with separate stores
for each condition. Each project contributed one Sol response per condition.

> Suggest at most one fact from this task that could change a future
> decision in this project. Say when it applies, what was established
> and why it matters if known. Preserve important exceptions. Use only
> supplied evidence. Return null for guesses, generic advice, transient
> state or a restatement of an existing lesson.

| Capture | Candidates | Accepted against contract | Estimated USD | Median seconds |
|---|---:|---:|---:|---:|
| Original | 0/8 | 0/8 | 0.019310 | 3.09 |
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

A single evaluator judged the 16 proposals. The scenarios came from the
design examples, so these results describe development cases.

## December 19 lesson capture trials

Can the agent identify a reusable rule while answering a normal question?
The paired capture pilot used 48 fresh Sol investigations
through MCP with memory enabled, isolated local projects and no prior lessons.
Each pair used the same synthetic source and task. Only the lesson
instruction changed. Each set had eight established constraints and four
controls covering routine work, temporary facts or insufficient evidence.
The expected decisions were written before collection. I checked candidates
against those decisions and exceptions with arm labels hidden, then checked
the recorded charges against the local ledgers.

| Set | Instruction | Supported rules | Correct silence | Estimated USD |
|---|---|---:|---:|---:|
| A | Original | 5/8 | 4/4 | 0.031782 |
| A | Only if it changes a future decision | 1/8 | 4/4 | 0.030972 |
| B | Original | 5/8 | 4/4 | 0.030454 |
| B | Capture an established constraint even when explained in the answer | 8/8 | 4/4 | 0.031458 |

In set A, the stricter prompt explained all seven missed constraints in
the answer while omitting the lesson. We discarded the stricter version.
On fresh set B, the concrete prompt also captured stable catalog links,
fallback after connection failure and printer-specific resolution. Its
extra cost was $0.001004 across 12 calls. Compare within sets only.
One run per task, a single reviewer and short synthetic sources limit
the result. The experiment measured proposed rules before verification.
It did not test ordinary nondelegated work, real reuse or net savings.

## Public release replay, December 19

Field fixtures paraphrase changes in
[Flask](https://flask.palletsprojects.com/en/stable/changes/),
[Requests](https://requests.readthedocs.io/en/latest/community/updates/)
and [pytest](https://docs.pytest.org/en/stable/changelog.html).
The questions and incomplete-evidence controls are constructed. No private
repositories, live user tasks or production memory were used.

Each run used 40 calls. The reviewer graded proposals before revealing prompt assignments.

| Run | Original supported / 10 | Concrete supported / 10 | Original USD | Concrete USD |
|---|---:|---:|---:|---:|
| 1 | 2 | 9 | 0.052402 | 0.054182 |
| 2 | 2 | 9 | 0.051522 | 0.054112 |
| 3 | 1 | 10 | 0.050622 | 0.053782 |

Across three repeats of the same 20 tasks, the concrete prompt produced
28 supported proposals in 30 positive attempts. The original produced five.
Each arm stayed silent
on all 30 control attempts. All five original candidates met the expected
decision. The concrete prompt produced 30 candidates. Two failed on
Requests #7328 (masked positions 0 and 5). One shifted responsibility
to the walker and the other added an unsupported exception. Both versions
sometimes qualified the underlying answer, so assess answer quality separately.
Keep verification before activation.

The three runs overlapped, with alternating arm order by case. The ledger
contained 120 distinct completed responses. Estimated additional cost for
the concrete prompt was $0.007530 over 60 calls. We did not measure speed,
real task correctness or later savings. Repetitions share the same sources.
The operator reviewed proposed lessons with labels hidden. The controls
cover unresolved or incidental facts, leaving duplicate handling untested.

## Hook investigation and rollout

A direct listener test delivered a numeric exit code. The same commands in
a desktop session initially produced no reminder. The [Codex execution path](https://github.com/openai/codex/blob/rust-v0.179.0-alpha.5.1/codex-rs/core/src/tools/context.rs#L530)
can deliver plain output. After adding support for recognized summaries,
a failing unittest followed by two identical successful runs produced one
reminder on the first pass. This checks delivery. It cannot verify the lesson
or establish whether the agent learned anything useful.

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
ambiguous about units. All six reverse-order control attempts
passed after clarifying units, with and without unrelated context.

Windows x64, Python 3.14.7. Local quantized MiniLM ran on CPU. A single
text-embedding-3-small batch encoded 34 distinct lessons and 19 queries
using 619 tokens. Sol requests cost $0.060742 across both runs. Policy
totals exclude embedding, lesson acquisition and host costs. This synthetic
batch tests selection and answer quality, not production latency or net
savings. The experiment used in-memory search.

## Retrieval threshold calibration

We used the previous 19 queries to select a similarity cutoff from 0.35 to
0.80 in 0.05 steps. We maximized correct top choices including abstentions,
then favored more useful hits and smaller margins and cutoffs. A separate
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
identical measured attempts. It needs an independent test set.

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

The 63 live calls used 32,994 input tokens
($0.001386 estimated). Median request times were 141, 137 and 147 ms in
the three conditions. Replaying nine prior Sol tasks with matching Jev
charges gives $0.024299 for MiniLM plus scope and $0.024121 with relevance.
Less than one percent separates these estimates. The replay held Sol fixed
and excluded host and local compute costs. It did not test the models Jev
would have chosen for execution.

## Routing with one or three lesson candidates

Three fictional projects each had 27 lessons. Local MiniLM supplied the
closest one or three without a threshold. Jev 1.14.0 judged each candidate
individually. The highest-ranked accepted lesson was the only one passed
to the working model. Nine settings tasks
included six missing facts and three explicit values. All routed to Luna.

| Policy | Relevant lessons / 6 | Correct edits / 9 | Jev median ms | Estimated USD |
|---|---:|---:|---:|---:|
| Router only | 0 | 1 | 153 | 0.001677 |
| Combined, one candidate | 5 | 5 | 142 | 0.001825 |
| Combined, three candidates | 6 | 6 | 155 | 0.001955 |
| Separate, three candidates | 5 | 6 | 290 | 0.002027 |

The separate replay sums sequential classification times and charges the
original route plus an independent relevance call. Each policy reuses
identical measured proposals. Missing
edits were abstentions. Luna declined two explicit values due to uncertainty
about units. It also declined to treat an air circulator as a ventilation
fan. The fixture assumes equivalence, so that abstention is defensible.
The cinema cancellation rule ranked second behind the reservation opening
rule. Using three candidates recovered the correct edit.

Route-only repeats and both combined variants agreed on the model for all
18 requests including nine mixed tasks
with routing only. This contrasts with the earlier 7/21 changes. Combined
selection attached an irrelevant offline draft lesson to a cinema migration
in the mixed set. Stability and relevance need independent checks.

Windows x64, Python 3.14.7. Order rotated. Estimated spend across 90 Jev
calls and 15 unique Luna attempts was $0.004705. Timings exclude MiniLM
and generation. We found no general cost advantage.

## December 19 storage and retrieval pilot

**Prior evidence.** The second threshold pilot reused 21 evaluation
queries. Keyword overlap scored 15/21 and OpenAI small scored 16/21.
MiniLM scored 12/21 and OpenAI large scored 14/21. One net improvement
on familiar queries was weak evidence. Transcript passage search has a
different objective and should be reported separately.

**Completed experiment.** Eight projects each retain a private fact.
Each has one transferable example written as an incident and as a rule.
Only one version is active per run. The next project in the fixture asks
the transfer question. Each project also has a private fact question and
a related question where silence is correct. Each column has eight tasks
except the last, which counts all unwanted results across the top three.

| Pooled wording | Method | Local first | Transfer first | Correct silence | Unwanted results |
|---|---|---:|---:|---:|---:|
| Incident | Current recall | 8 | 1 | 6 | 2 |
| Rule | Keyword only | 8 | 6 | 4 | 5 |
| Rule | Current recall | 8 | 8 | 3 | 6 |
| Rule | MiniLM | 8 | 8 | 6 | 2 |
| Rule | OpenAI small | 8 | 8 | 8 | 1 |

In this experiment, “current recall” used keyword overlap first, then MiniLM if no keyword
match qualified. This isolates the guidance selector without prior ratings,
archive checks or Jev. Automatic Jev delegation has its own path. It can
shortlist three lessons with MiniLM before asking Jev to choose one or none.
Direct vector comparisons used cosine thresholds of 0.45 for MiniLM and
0.50 for OpenAI small from the prior pilot. The latter used 713 tokens in
one batch. The experiment scores vectors in memory with an exact scan.
No hosted vector service was involved.

Project-only recall with rules scored 8 local, 0 transfer and 7 correct
silences. The source rule is absent from the destination by construction.
All pooled incident variants found only one transfer. We wrote both the
questions and answers, so shared vocabulary and clearer examples can
inflate the benefit. This tests retrieval under known permissions. It
does not establish that the new prompt produces better lessons, that a
model follows them correctly or that pooling reduces cost.

## Local lesson vector reuse

The timing tests compared two optimizations on Windows x64, Python 3.14.7,
with four CPU inference threads and synthetic histories.

1. **Reuse the model.** Keeping the MiniLM tokenizer and inference session
   loaded reduced median warm search time from 196.75 to 32.90 ms at 23
   lessons and from 488.10 to 314.40 ms at 230. Eight alternating searches
   per variant produced identical rankings. This excluded cold start.
2. **Reuse embeddings.** Encoding all lessons separately from the query
   reduced warm latency but changed nine of 21 ordered shortlists. Batch
   composition affected quantization. Both methods still placed all 12
   positive targets in the top three.

The revised cache kept the query and first 15 lessons together, reusing
later batches while the ordered lesson fingerprint stayed unchanged.
The test alternated joint embedding and cached search on eight queries
per size. Larger histories used numbered variations of the same lessons.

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
do not establish lower API spend.

## Related research

The [methodology](METHODOLOGY.md#why-we-use-these-controls) explains the
routing and cost comparisons. The following studies concern the reuse of
experience. They leave the choice of database layout open.

- Kim et al., [Memory Transfer Learning](https://arxiv.org/abs/2604.14004),
  report a 3.7% average performance gain across six coding benchmarks.
  General procedures transferred more reliably than detailed execution
  traces. The reported gain measures performance, not API savings.
- Zhu, Hu and Wu, [SWE-ContextBench](https://arxiv.org/abs/2602.08316),
  studied 300 base tasks and 99 related tasks. Relevant summaries reduced
  runtime and token cost. Poorly selected experience could hurt results.

### What vectors can answer

[Dense Passage Retrieval](https://arxiv.org/abs/2004.04906) improved
top-20 passage retrieval for open-domain questions using a trained dense
retriever. [BEIR](https://arxiv.org/abs/2104.08663) found BM25 competitive
across diverse data and higher computation costs for several stronger
methods. Neither tests the decision to withhold irrelevant advice from a
coding agent. An embedding model scores meaning. A vector index speeds
up searching those scores. Evaluate these decisions separately.
