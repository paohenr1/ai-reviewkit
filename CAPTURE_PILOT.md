# Does the agent save what it learned?

Keep the current capture prompt during the field trial. A more concrete
instruction recovered three missed rules on a small synthetic set. We
still need to measure how often a saved rule helps on a later task.

## December 19 synthetic trials

Each set contains eight constraints and four cases where the agent should
stay silent. Each case ran once per prompt through MCP development
delegation with Sol, memory enabled, no prior lessons, no reuse and no
background storage. Windows ran Python 3.14.7. We alternated submission
order. Set A allowed pairs to run concurrently. Set B ran sequentially.
Timing and throughput were outside the experiment.

| Set | Prompt | Supported candidates | Correct silence | Estimated USD |
|---|---|---:|---:|---:|
| A | Original | 5/8 | 4/4 | 0.031782 |
| A | Strict | 1/8 | 4/4 | 0.030972 |
| B | Original | 5/8 | 4/4 | 0.030454 |
| B | Concrete | 8/8 | 4/4 | 0.031458 |

On A the original captured queue, measure, manifest, directory and clock.
Strict captured only queue. All seven missed constraints appeared in the
strict answers. On B both captured postal, ledger, audio, roster and
library. Concrete also captured catalog, routing and print. It explicitly
allows a lasting constraint to appear in both the answer and lesson.

The author scored the candidates against the prewritten decisions with
prompt labels hidden. Compare arms within each set. We designed B after
seeing A. One sample per task gives no estimate of run-to-run variation.
These counts measure proposals before verification. The $0.001004 extra
on B covers all 12 calls and says nothing about downstream savings.

## Reproduce

Install the project MCP dependencies. Use a fresh directory for each run.
Collection sends synthetic cases to OpenAI and uses the project's configured
key. Each command below authorizes up to 24 calls with a $1 cumulative
limit. The original A run used separate project limits. The current
runner reserves against the remaining total for both sets independently.

```sh
python -B capture_pilot.py .evals/run-a --collect strict
python -B capture_pilot.py .evals/run-b --collect concrete
```

Review the saved results offline with the following commands for each folder.

```sh
python -B capture_pilot.py .evals/run-b --blind
python -B capture_pilot.py .evals/run-b --reveal
```

Before revealing assignments, compare each candidate to the third field
in its fixture. Require the correct action, scope and exceptions without
unsupported claims. A control passes only with no candidate. Keep incomplete
runs for reconciliation. Never resubmit an uncertain charge.

## Field trial before changing defaults

1. **Delegated work.** Freeze 20 independent, sanitized examples from
   completed fixes across at least three projects. Include ten durable
   rules and ten controls with duplicates, one-off facts and ambiguous
   evidence. With sharing permission, replay each example under both
   prompts three times in isolated stores. Keep model and context fixed.
   Blindly score the answers as well as the rules and record total cost.
2. **Ordinary work.** Observe 20 consecutive completed tasks without
   delegation. Use existing task evidence and local history. Count tasks
   with a reusable rule, proposals via `learn`, verified outcomes and misses.
   Separate missed triggers from unverified proposals. Mark unknowns when
   a hook event cannot be established. Keep only anonymous counts and
   failure categories. Avoid extra user prompts, model calls and raw logs.
3. **Decide where to intervene.** The Stop hook can rate recalled advice
   and defer a reminder. The test recovery reminder currently expects
   a Bash event and an integer exit code. Check the actual host event
   shape with a synthetic failing then passing test before adding another
   matcher. Change a hook only for a reproducible missed signal. Leave
   verification with the agent using existing evidence.
4. **Measure reuse.** For later applicable tasks compare accepted repairs,
   retries and total spend with memory enabled and disabled. Keep the
   original prompt unless capture improves without more false proposals
   or poorer answers. Require lower cost per accepted repair before claiming
   savings. Report inconclusive results when there are too few matches.
