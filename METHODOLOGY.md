# How we evaluate InferTrim

**Does InferTrim reduce the cost of an accepted change without making the
developer fix more mistakes?** We compare the same work under different
conditions and count what happens after the first answer.

InferTrim lets a developer estimate cost before submitting a request, choose
a model or delegate that choice to Jev, and optionally reuse verified project
lessons. Each feature solves a different problem. A spending limit can prevent
an expensive request. To find out whether routing or memory saved money,
compare the cost of finishing the same work with and without that feature.

## What the evidence supports

These results come from small synthetic studies. The routing studies used an
earlier classifier. They illustrate the trade-offs behind the design.
The [routing guide](GUIDE.md#optional-intelligent-routing) describes
what Jev receives today.

| Question | What happened | Practical implication |
| --- | --- | --- |
| Can automatic routing cost less? | On [six single-file edits](RESEARCH.md#routing-pilot-december-16), Jev cost $0.007536 and the Sol baseline cost $0.014600. Both passed all six checks. | Compare the router with the model you would actually use. Explicit Terra also passed for $0.007890. |
| Can routing cost more? | On [six multi-file edits](RESEARCH.md#multi-file-routing-pilot), Jev cost $0.074706, the historical default cost $0.061366 and explicit Terra cost $0.014447. All three passed every check. | File count alone is a poor reason to pay for a stronger model on these examples. |
| When does memory help? | In a [four-task study](RESEARCH.md#four-way-api-cost-pilot), Jev with memory passed 8/8 first attempts. Jev alone passed 6/8. Both misses involved the same missing rule. | Reuse a verified rule when the next task would otherwise omit it. On the six self-contained trials, memory added 16.5% to estimated cost. |

In a [separate comparison](RESEARCH.md#missing-project-conventions), putting
the rules directly in the request cost $0.014166, compared with $0.015450
for memory. Both completed six of six trials. If you already know the rule,
include it. The open question is how much effort it takes to find and repeat
that rule across tasks and devices.

## How to run a fair comparison

Use this protocol for new comparisons. The historical studies vary in
which checks and costs they include. Each study lists its own limits.

1. **Define success before running a model.** Pick representative tasks and
   keep a separate set for the final evaluation. For a repair, reproduce the
   defect on the original revision and check that a reference fix passes.
   Keep the acceptance checks hidden from every model. Include checks for
   behavior that must stay unchanged.
2. **Compare the same work.** Give each strategy the same starting revision,
   task description, files, tools and verification budget. Include the
   developer's usual model and a lower-cost explicit model. Give those
   models the same diagnostic evidence as the router. Record model versions,
   output limits, reasoning settings, cache policy and rates.
3. **Change one thing at a time.** To test routing, hold memory constant.
   To test memory, hold the model constant and compare the same task with
   the rule omitted, retrieved or supplied directly. Include unrelated
   lessons and explicit overrides. Show when the system should stay silent.
4. **Score the first answer separately.** Count invalid edits, failures and
   requests that needed clarification. If a task lacks a necessary fact,
   distinguish a justified refusal to guess from an incorrect edit. Decide
   the retry policy in advance and apply it equally. Charge each strategy
   for its own failed attempts and corrections.
5. **Repeat and report the variation.** Rotate run order. Report distinct
   tasks, repetitions, first-pass results, final results, elapsed time and
   costs by task type. Two runs of one task still represent one task. For
   claims about transfer, hold out entire projects.

For design and investigation, use a written rubric and independent reviewers
who cannot see the model name or price. Check correctness, missed constraints,
unnecessary complexity and the work needed to use the answer. Passing tests
alone cannot establish maintainability or developer acceptance.

## How to read the numbers

**API cost per successful task** is the total API cost of all attempts,
including routing, corrections and paid verification, divided by the number
of successful trials. Count each trial once even if it took several
calls. If no trial succeeds, report the spend and zero successes. Leave the
ratio undefined.

Suppose ten tasks cost $1.20 in total. Six pass immediately, two pass after
correction and two remain unresolved. The first-pass rate is 60%, the final
rate is 80% and the cost per successful task is $1.20 divided by eight, or
$0.15. The two unresolved tasks still contribute to the cost.

| Evidence | What it answers | What it leaves open |
| --- | --- | --- |
| Paired model runs | What did each model cost and which checks passed on the same tasks? | Whether the result transfers to other tasks or users. |
| [Seven-day usage report](GUIDE.md#history-and-lessons) | What did local submissions cost per recorded acceptance? How would Sol price the same token and cache counts? | Sol could produce a different answer, use different tokens or require more work. Missing feedback limits the acceptance metric. |
| [Shared budget](GUIDE.md#share-history-through-cloudflare) | How much spend and outstanding reserved capacity constrain the next request? | A reservation is a hold. Use settled usage to measure spend and show unresolved amounts separately. |

Report host-agent usage, developer review time, latency and infrastructure
costs separately. Include the cost of acquiring, verifying and retrieving
lessons when assessing memory. Fewer subscription tokens translate into a
cash saving only if the bill changes.

## Why we use these controls

The following studies inform the method. They evaluated other systems.

- [AI Agents That Matter](https://arxiv.org/abs/2407.01502) explains how
  accuracy-only comparisons and weak holdouts can reward expensive or
  overfitted systems. We report cost alongside correctness.
- [Routesplain](https://arxiv.org/abs/2511.09373) studies interpretable
  features of software tasks. It motivates comparing routing decisions by
  task type and reasoning demands.
- [Scrouting](https://arxiv.org/abs/2608.04804) found that a low-cost model
  given the same repository findings matched the routed system on its
  evaluation. Giving every model the same findings helps isolate the value
  of model selection.
- [SWE Context Bench](https://arxiv.org/abs/2602.08316) examines reuse of
  previous experience on related coding tasks. We compare retrieval with
  supplying the same information directly.

## Check the evidence

Use the [offline replay commands](RESEARCH.md#replay-saved-results) to
recalculate totals from published observations. Replays read saved pass
flags. They make no provider calls and cannot independently verify the
original edits. The [research record](RESEARCH.md) identifies which studies
have replay files and which provide historical summaries.

For a new workload, prefer a cheaper strategy only when the comparison
also meets the team's requirements for correctness, first-pass success and
developer effort. If every strategy passes, the experiment identifies the
cheapest observed option for those examples. Harder cases are needed to
find where stronger models earn their price.
