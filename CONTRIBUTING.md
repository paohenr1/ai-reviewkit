# Contributing to AI ReviewKit

A useful bug report includes the command, Python version, expected result, and actual result. Use a small fictional input that reproduces the issue. Leave out API keys, review history, and real project files.

## Working from two computers

GitHub carries code and documentation. The shared D1 project carries synced
lessons. Each checkout has its own settings, credentials, working tree and
local history. Pulling code does not refresh a running MCP process.

1. Read [the plan](PROJECT_PLAN.md) and check [open pull requests](https://github.com/paohenr1/ai-reviewkit/pulls).
   Run `git status -sb`, `git fetch origin --prune` and `git branch -r`.
   Check unmerged branches even when there is no pull request.
2. For independent work, start from the latest shared baseline with
   `git switch --no-track -c codex/your-task origin/main`. Use a separate
   worktree if this checkout has unfinished work. Keep one active writer per
   branch. If both computers need the same files, agree on the merge order.
3. To continue a handoff, confirm the previous writer has pushed and stopped.
   For a new local branch use `git switch --track origin/codex/your-task`.
   For an existing one, switch to it and run `git merge --ff-only origin/codex/your-task`.
   If histories diverge, inspect both sides before reconciling. Never discard
   local work to make a pull succeed.
4. Run the checks below. With permission, push the topic branch with
   `git push -u origin HEAD`. Record the commit, checks, open questions
   and next step in the pull request or handoff. A local commit alone
   is invisible to the other computer.
5. After merge, on each clean checkout run `git switch main` and
   `git pull --ff-only origin main`. Reload affected services only when
   their code or settings changed. Verify the running project's identity.

For each checkout, use its source project ID and `--cloud --memory --sync-lessons`.
Use `--shared-budget` in place of local `--limits-usd` when the Worker controls
paid access. Enroll each device once in D1. Keep device tokens private.
After upgrading, use `history(view="sync")` to retry verified uploads.
Check `history(view="budget")` and verify that `recall` reports `scope=bank`
for a known rule originating in another project. Compare `bank_number` and
text across devices. Evidence and local edit numbers belong to the source.
Check all three user hooks in Codex after moving from project-level hooks.
Refresh any Obsidian export from its own client. Never copy SQLite files
between active clients.

If a checkout has an ignored `AGENTS.override.md`, include a pointer to
the repository's [agent instructions](AGENTS.md) in that local override.

## Retiring experiments

Use a root-level Python file ending in `_pilot.py` for a temporary runner.
Register it under **Active experiments** in [the plan](PROJECT_PLAN.md)
with a specific decision that ends the experiment. Use the existing entries
as examples. Name its tests by prefixing the runner name with `test_`.
Keep runtime code and permanent tests independent of pilot imports.

Run `python -B -m unittest test_maintenance` locally. The existing GitHub
test job runs it through discovery. It checks the pilot list, static Python
imports, orphaned pilot tests and pilot filenames in Markdown. Document
each retained JSONL replay under `examples/` in Markdown. The check flags
missing files and unreferenced outputs without reading their data. It cannot
decide whether a research question has been answered. Review that condition
when changing an experiment or adopting its result.

When the condition is met, preserve the conclusion and its limitations,
remove the runner, its entry and unused evidence, and update consumers.
In the PR, identify removed work and explain any remaining temporary files.
After merge, pull on each computer to remove tracked files there too.

## Run the tests

From the repository root with Python 3.10 or newer, run the following command.

```sh
python -B -m unittest discover
```

Tests use temporary databases and simulated API responses. No API key or paid request is needed.

## Refresh Windows dependencies

After changing the MCP version in `requirements.in`, regenerate the Windows pins on Windows with `uv pip compile --python-version 3.14 --no-annotate --no-header requirements.in -o requirements.txt`. Verify the install in a clean checkout with `./install.ps1 -SkipCodex`. Run the [Worker tests](worker/README.md) for changes to reservations, pricing or shared history.

## Where to make a change

- [review.py](review.py) handles commands, local history, spending approval, and verification.
- [reviewkit_router.py](reviewkit_router.py) owns model selection, Jev classification and token rates. Keep rates aligned with [worker/worker.ts](worker/worker.ts) and check routing with [test_router.py](test_router.py).
- [engine.py](engine.py) selects sources, builds requests, calculates reservations and checks responses.
- [test_review.py](test_review.py) exercises the workflow with synthetic inputs.

Fork the repository and open a pull request with one focused change. Describe the behavior a user will see and how you tested it. For a bug fix, add a test that reproduces the failure before the change. For a new command, include an offline example in the README.

## Test the local MCP server

With uv installed, run the following from the checkout. The first run downloads the SDK. The test launches local stdio sessions with temporary files and history. It checks that two checkouts can inspect the same preview, changed files invalidate the preview, and a different project cannot retrieve it.

```sh
uv run --isolated --no-project --with mcp==1.30.0 python -B check_mcp.py
```
