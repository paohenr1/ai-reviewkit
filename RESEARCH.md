# How we evaluate InferTrim

Measure the cost of finishing a task at the required quality. A cheaper
first call can cost more after corrections. Track first-pass success and
developer effort alongside API spend.

## Twenty Python repairs

In December 2026, we compared one-shot repairs on 20 historical issues
from 17 repositories in [VibeMemBench](https://huggingface.co/datasets/Tongyi-ConvAI/VibeMemBench/tree/11164976b4f920cdb0d0cd570ca572e49acea1e8).
The choice of baseline matters. Compared with Sol, routing passed two
more tasks and cost less. Compared with Astra, it passed one fewer.

| Selection | Tasks passed | Estimated API total | Cost per pass |
| --- | ---: | ---: | ---: |
| Luna | 7/20 | $0.0317 | $0.0045 |
| Terra | 12/20 | $0.2204 | $0.0184 |
| Sol | 12/20 | $0.4066 | $0.0339 |
| Astra | 15/20 | $1.4596 | $0.0973 |
| Jev routing | 14/20 | $0.2866 | $0.0205 |

We tested each issue in an isolated container. Four other candidates
failed the setup or reference checks and were excluded before model calls.
Each included case reproduced the failure and passed with the reference
repair. Each model received the same issue and pre-change code, with
medium reasoning effort and a 4,096-token output limit. We used the
reference diff to locate files and center excerpts of long files. Models
did not see the solution or grading patch. This measures editing with
the relevant code supplied. It excludes file discovery.

We counted a pass only if the selected test files ran successfully and
the expected fixes and regression checks passed. Empty or unusable edits
counted as failures. Jev selected Sol nine times, Terra eight times and
Luna three times. We scored its choices using the corresponding model
attempts. The routing total includes those attempts and Jev's decisions.

Divide estimated token charges for all attempts under a policy by its
passing task count. That gives a **79% lower cost per pass** for Jev
than Astra in this sample. This excludes developer time, local compute
and retries. It does not predict subscription savings.

The sample is small. A repeat of the failed RDT repair passed without
changing the prompt. A manually selected rule helped on one setuptools
attempt, but automatic retrieval selected no lessons in the original
20 tasks. These results do not establish a benefit from automatic memory.

## Earlier comparisons

These small December 2026 comparisons used earlier software and prices.
The routing results measure the previous classifier. See the [guide](GUIDE.md#choose-a-model-or-jev)
for current model selection.

| Question | Observation | Decision |
| --- | --- | --- |
| Does routing save money? | Jev and the baseline passed all six single-file edits ($0.007536 vs $0.014600) and all six multi-file edits ($0.074706 vs $0.061366). Explicit Terra passed both sets. | Compare against the model the developer would use. File count alone did not justify a more expensive model. |
| How much testing is enough? | On two historical repairs, all six proposals passed the original focused tests. An extra check caught Terra matching unrelated content by filename. | Verify the intended fix and what must stay unchanged. |
| When does memory help? | Across four tasks run twice, Jev with memory passed 8/8 first attempts versus 6/8 without it. Both misses involved one missing convention. Memory raised estimated cost 16.5% on the six self-contained attempts. | Measure how often a task needs missing context and how often retrieval adds noise. |
| Could the caller just supply the rule? | Across three synthetic tasks run twice, Sol completed 2/6 plain requests. Inline rules and saved lessons each reached 6/6 at $0.014166 and $0.015450 respectively. | Compare memory with a complete request as well as an incomplete one. |
| What makes a lesson reusable? | In eight synthetic transfer questions, keyword search with a MiniLM fallback ranked the correct lesson first once with incident wording and eight times with rule wording. Correct silence fell from 6/8 to 3/8. | Write rules with explicit conditions. Test unrelated prompts too. |
| How should we prompt for lessons? | On one synthetic set, asking for established constraints even when explained in the answer raised supported captures from 5/8 to 8/8. Both prompts stayed silent on four controls. | Check capture separately from later usefulness. |

The [historical study record](https://github.com/paohenr1/infertrim/blob/78c4d6406df1069548d0eb8b73f6409c83b03062/RESEARCH.md)
contains the original methods, measurements and limitations. Use fresh
tasks to evaluate a change.

## How to run a fair comparison

Use this protocol for new comparisons. The historical studies vary in
which checks and costs they include. See the historical record for individual limits.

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
   Freeze eligible lessons before each task. Exclude the task's own fix,
   later work and lessons derived from either before building the index.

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

## What vectors can answer

[Dense Passage Retrieval](https://arxiv.org/abs/2004.04906) improved
top-20 passage retrieval for open-domain questions using a trained dense
retriever. [BEIR](https://arxiv.org/abs/2104.08663) found BM25 competitive
across diverse data and higher computation costs for several stronger
methods. Neither tests the decision to withhold irrelevant advice from a
coding agent. An embedding model scores meaning. A vector index speeds
up searching those scores. Evaluate these decisions separately.
