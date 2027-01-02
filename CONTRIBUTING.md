# Contributing to InferTrim

A useful bug report includes the command, Python version, expected result, and actual result. Use a small fictional input that reproduces the issue. Leave out API keys, review history, and real project files.

## Start a contribution

1. Fork the repository, clone your fork and create a topic branch.
2. Run the [offline example](README.md#try-it-offline) and the [test suite](#run-the-tests).
3. Add a regression test for a fix or an offline example in the [user guide](GUIDE.md) for a new command.
4. Open a pull request describing the behavior change, verification and any remaining limitations. Use [private reporting](SECURITY.md) for security issues.

Pull requests run offline checks on Linux and Windows and exercise a temporary Worker.
The [production job](worker/README.md#production-releases) runs only after tests pass on the upstream main branch.

## Working from two computers

GitHub carries code and documentation. The shared D1 project carries synced
lessons. Each checkout has its own settings, credentials, working tree and
local history. Pulling code does not refresh a running MCP process.

1. Read [the plan](PROJECT_PLAN.md) and check [open pull requests](https://github.com/paohenr1/infertrim/pulls).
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

For [shared lessons](GUIDE.md#share-verified-lessons-across-projects), use the same project ID on each device.
The Worker enforces one D1 budget for all cloud connections. Enroll each device once in D1. Keep device tokens private.
After upgrading, use `history(view="sync")` to retry verified uploads.
Check `history(view="budget")` and verify that `recall` reports `scope=bank`
for a known rule originating in another project. Compare `bank_number` and
text across devices. Evidence and local edit numbers belong to the source.
Check all three user hooks in Codex after moving from project-level hooks.
Refresh any Obsidian export from its own client. Never copy SQLite files
between active clients.

For the 0.4.0 database migration, follow the [shared memory upgrade
steps](GUIDE.md#upgrade-shared-memory) on every device.

If a checkout has an ignored `AGENTS.override.md`, include a pointer to
the repository's [agent instructions](AGENTS.md) in that local override.

## Retiring experiments

Keep one-off comparisons, their tests and saved outputs outside the
checkout. When a finding changes product behavior, test the behavior
through its normal entry point. Summarize publishable results and limits
in [RESEARCH.md](RESEARCH.md). Remove obsolete code and fixtures together.

Run `python -B -m unittest test_maintenance` locally. CI runs the same
check for pilot files, imports, stale instructions and saved comparison
outputs. Review the diff for experiments under other names.

## Lint and review

With Python 3.10+ and pip 25.1 or later, run these checks from the checkout.

```sh
python -m pip install --group lint
ruff check .
ruff check --select C901 --exit-zero .
```

CI blocks lint violations and reports complexity for review. Keyword-style
`dict(...)` calls are allowed. The Worker runs compiler checks with its tests.
Keep lint tools out of the installed application.

## Run the tests

From the repository root with Python 3.10 or newer, run the following command.

```sh
python -B -m unittest discover
```

Tests use temporary databases and simulated API responses. No API key or paid request is needed.

For a quicker local pass, run these two commands concurrently in separate
terminals opened at the repository root:

```sh
python -B -m unittest test_memory
python -B -m unittest test_activity test_learning test_maintenance test_review test_router test_setup
```

Both workers must pass. This split covers the current test modules; use
serial discovery for the final check and to include any newly added modules.
CI continues to run serial discovery.

## Publish a registry update

Keep the package version in `pyproject.toml` and both versions in `server.json`
in sync. After the PyPI release is available, run **Publish to MCP Registry**
from main in GitHub Actions. It tests the published package over stdio before
submitting the listing.

## Refresh Windows dependencies

After changing the MCP version in `pyproject.toml`, regenerate the Windows pins on Windows with `uv pip compile --python-version 3.14 --no-annotate --no-header pyproject.toml -o requirements.txt`. Verify the install in a clean checkout with `./install.ps1 -SkipCodex`. Run the [Worker tests](worker/README.md) for changes to reservations, pricing or shared history.

## Where to make a change

- [review.py](review.py) dispatches commands in `operate`. Start with `create_preview` for routing, `reserve_request` for holds and `complete_round` for usage and lesson capture.
- [obsidian.py](obsidian.py) formats activity reports and protects edited vault notes.
- [review_memory.py](review_memory.py) handles local case imports and collection checks. [memory_preview.py](memory_preview.py) previews documents using the cases already loaded by the caller.
- [infertrim_router.py](infertrim_router.py) owns model selection, Jev requests and token rates. Keep rates aligned with [worker/worker.ts](worker/worker.ts). Run the [Worker tests](worker/README.md#test-locally) to check every model against the Python catalog and verify that a pricing mismatch leaves the budget unchanged.
  When changing a model or score, verify the exact model ID and evaluation settings against the [published comparisons](RESEARCH.md#published-model-comparisons). Update the table, capability entry and `CATALOG_VERSION` together.
- [engine.py](engine.py) selects sources, builds requests, calculates reservations and checks responses.
- [test_review.py](test_review.py) exercises the workflow with synthetic inputs.

## Test the local MCP server

With uv installed, run the following from the checkout. The first run downloads the SDK. The test launches local stdio sessions with temporary files and history. It checks that two checkouts can inspect the same preview, changed files invalidate the preview, and a different project cannot retrieve it.

```sh
uv run --isolated --no-project --with . python -B check_mcp.py
```
