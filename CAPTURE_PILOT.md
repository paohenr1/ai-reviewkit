# Does the agent save what it learned?

Use the concrete prompt for the internal development trial. It recovered
three missed rules on a small synthetic set. Two unsupported proposals
in the public replay reinforce the need for separate verification. We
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

## Public release replay, December 19

[Field fixtures](field_capture.py) paraphrase changes in
[Flask](https://flask.palletsprojects.com/en/stable/changes/),
[Requests](https://requests.readthedocs.io/en/latest/community/updates/)
and [pytest](https://docs.pytest.org/en/stable/changelog.html).
The questions and incomplete-evidence controls are constructed. No private
repositories, live user tasks or production memory were used.

Run `python -B field_capture.py .evals/trial1 --collect` once per fresh
directory. Each run permits 40 paid calls with a cumulative $1 limit.
For offline assessment pass all three directories in a fixed order and
use `--blind` followed by `--reveal`. Grade against the third fixture field
before revealing the arm. An absent output on a positive is a miss.

| Run | Original supported / 10 | Concrete supported / 10 | Original USD | Concrete USD |
|---|---:|---:|---:|---:|
| 1 | 2 | 9 | 0.052402 | 0.054182 |
| 2 | 2 | 9 | 0.051522 | 0.054112 |
| 3 | 1 | 10 | 0.050622 | 0.053782 |

These are three repeats of the same 20 tasks. Each arm stayed silent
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

The [Codex unified exec implementation](https://github.com/openai/codex/blob/rust-v0.179.0-alpha.5.1/codex-rs/core/src/tools/context.rs#L530)
can deliver plain command output to the hook, while the code-mode tool
result separately exposes an exit code. ReviewKit previously rejected
all text responses. A real unittest failure and two passes replayed through
an isolated MCP listener produced exactly one reminder on the first pass.
After the December 19 desktop restart, a live unittest run failed on a
missing fixture. Creating that fixture and repeating the identical command
triggered one automatic reminder. A third run passed without a reminder.
This verifies desktop delivery for unittest. Exclude the probe from field counts.

New memory-enabled development requests record the constraint prompt
version. Saved requests without a version retain their old instructions.
The restarted session's development preview contained the concrete instruction
and made zero provider requests. A pre-upgrade process can keep serving the old prompt.

## Field trial before broader rollout

1. **Delegated work.** Beyond the release replay, freeze 20 independent, sanitized examples from
   completed fixes across at least three projects. Include ten durable
   rules and ten controls with duplicates, one-off facts and ambiguous
   evidence. With sharing permission, replay each example under both
   prompts three times in isolated stores. Keep model and context fixed.
   Blindly score the answers as well as the rules and record total cost.
2. **Ordinary work.** Use the [seven-day activity report](worker/README.md#seven-day-activity-across-devices)
   across projects and devices. The workspace counter was retired. Treat
   unobserved learning opportunities as unknown. No raw session logs are needed.
3. **Decide where to intervene.** The Stop hook can rate recalled advice
   and defer a reminder. The test recovery reminder expects a Bash
   event with a numeric code or a recognized summary. Check the host event
   shape with a synthetic failing then passing test before adding another
   matcher. Change a hook only for a reproducible missed signal. Leave
   verification with the agent using existing evidence.
4. **Measure reuse.** For later applicable tasks compare accepted repairs,
   retries and total spend with memory enabled and disabled. Revisit the
   trial prompt if unsupported proposals increase or answers get worse.
   Require lower cost per accepted repair before claiming
   savings. Report inconclusive results when there are too few matches.
