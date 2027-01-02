# InferTrim user guide

[Quick start](README.md) · [Codex plugin](PLUGIN.md) · [Worker setup](worker/README.md) · [Data handling](SECURITY.md)

Run commands from the repository root unless a section specifies another directory.
Replace uppercase placeholders with values from your own setup.

| Task | Start here |
| --- | --- |
| Preview a request | [Offline review](#try-a-review-offline) · [Routing](#choose-a-model-without-a-review) · [Model selection](#choose-a-model-or-jev) |
| Connect a coding agent | [One-command setup](#install-with-uv) · [Windows setup](#install-on-windows) · [MCP tools](#delegate-through-mcp) · [Permissions](#permissions-and-upgrades) |
| Use memory | [Learning](#optional-learning) · [Hooks](#optional-codex-reminders) · [Export](#read-memory-activity-or-export-a-note) · [Retirement](#manage-lesson-status) |
| Control spending | [Local delegation](#local-delegation-and-spending) · [Reuse](#reuse-and-prompt-costs) · [Paid CLI requests](#send-a-paid-request) · [Recovery](#recover-a-disconnected-request) |
| Review a change | [Check a fix](#check-a-fix) · [Decisions](#decision-history) · [Verified checks](#use-verified-checks-in-a-review) |
| Customize routing | [Jev](#optional-intelligent-routing) · [Python API](#reuse-the-router-in-python) |
| Manage shared data | [Local cases](#search-local-review-cases) · [Shared history](#share-history-through-cloudflare) · [Lesson bank](#share-verified-lessons-across-projects) |
| Evaluate outcomes | [Compare cost and quality](RESEARCH.md) |

## Install with uv

Install [uv](https://docs.astral.sh/uv/getting-started/installation/).
For Codex, install the Codex CLI and open a terminal in the project you want
InferTrim to read. Review the [installer](install.py) before running it.
This command runs the installer from GitHub main and installs the latest
InferTrim release from PyPI.

```sh
uv run --no-project https://raw.githubusercontent.com/paohenr1/infertrim/main/install.py
```

The installer adds two commands to your uv tools and registers a **global**
Codex MCP server rooted at this folder. Other Codex sessions can access that
server. Use a trusted project directory. Start a new session and ask Codex
to use InferTrim's `route` tool to estimate a task. Delegation returns
`handoff` until you configure a budget. Hooks, cloud sync, Jev and memory
stay off. Append `--memory` during setup to enable local memory.

For a folder called `Sample App`, the server name is `infertrim-sample-app`.
Check it with `codex mcp list`. Rerunning setup preserves an identical connection.
Use `--project-id another-app` for a different folder with the same name.
To change an existing setup registration, use `infertrim setup --update`
with all desired flags. Omitted flags turn off. Inspect custom registrations
with `codex mcp get SERVER_NAME` before changing them manually.

For the CLI and stdio server alone, run the following instead.

```sh
uv tool install infertrim
```

If the shell cannot find `infertrim`, run `uv tool update-shell` and reopen
the terminal. Use `infertrim` in place of `python review.py` and
`infertrim-mcp` in place of `python -B review_mcp.py`. Examples with
relative paths require the checkout. To add another project, run
`infertrim setup` in its folder. For hooks and cloud configuration,
follow the checkout instructions below.

See [upgrade instructions](#upgrade-shared-memory). To uninstall, remove each
connection with `codex mcp remove SERVER_NAME`, then run
`uv tool uninstall infertrim`. Your local history stays on disk.

## Local delegation and spending

Local delegation requires InferTrim 0.5.0 or later. If you installed an
earlier version with uv, run `uv tool upgrade infertrim`.

1. Save a dedicated OpenAI key with `infertrim key openai`. Enter it at the
   hidden prompt. Check your access to the [configured models](infertrim_router.py).
2. Set a local budget. For example, `infertrim budget --monthly-usd 10 --task-usd 2`
   allows up to $10 in estimated OpenAI charges per UTC calendar month, with
   a $2 reservation ceiling per delegation. Pick limits you can afford.
3. In a trusted folder, run `infertrim setup --local`. For a project already
   registered by setup, run `infertrim setup --update --local` instead.
   For another MCP client, add `--local` to its server arguments.
4. Start a new session. Ask the agent to use InferTrim to inspect a task first.
   Review the selected files. A request to delegate can send them to OpenAI.
   The agent remains responsible for applying and testing edits.

Local MCP projects using the same InferTrim home share one SQLite budget.
`infertrim budget` shows estimated spending, active holds and remaining funds.
A preview reserves nothing. At submission the client checks a conservative
upper bound, including the maximum output, under a database write lock.
When usage arrives, the token charge replaces the hold. Unknown charges keep
their holds across month boundaries. Resume a saved response by ID and avoid
resubmitting uncertain work. The local cap does not cover manual CLI approvals,
other devices, D1 connections, TypeSafe charges or provider price changes.

Setting the monthly limit replaces both caps. Omit `--task-usd` to clear the
task cap. Set `infertrim budget --monthly-usd 0` to stop new local MCP submissions.
Use `infertrim setup --update` and restart the client to return a connection
to offline defaults. Existing sessions retain their flags until restarted.

For paid automatic selection, run `infertrim key typesafe` and add
`--allow-jev` to the setup options. For example,
`infertrim setup --update --local --allow-jev --memory` enables local
delegation, paid routing and local lessons. TypeSafe receives the task
and can charge for routing even if the OpenAI reservation fails.
An explicit model bypasses Jev. Without Jev or a model, Sol is the default.
Use `--cloud` instead of `--local` for an existing [D1 budget](worker/README.md).
Starting in 0.7.0, **combining cloud and memory during setup shares verified lessons** across
projects on that deployment. Selected text can reach other projects’ models.
Use `--memory` alone for local memory or `--cloud` alone for shared spending.
`infertrim setup --jev-lessons` enables memory and sends selected lessons to TypeSafe for paid routing.

### Keys and reports

`infertrim activity-summary` (0.7.0 or later) reads seven days of local lesson counts by project.
It requires an existing history database and makes no changes or network requests.

`infertrim key openai` and `infertrim key typesafe` replace the respective
plaintext file in your private InferTrim home (`~/.infertrim` by default,
overridden by `INFERTRIM_HOME`). Protect that folder and keep it out of Git.
Dedicated `INFERTRIM_OPENAI_API_KEY` and `INFERTRIM_TYPESAFE_API_KEY`
environment variables take precedence. Ordinary provider variables are ignored.
An existing installation without a custom home can still read legacy key files
beside the package when the corresponding home file is absent. Move those keys
before reinstalling.

`infertrim usage` reports seven days of local MCP development delegation on this device.
Use `infertrim --mcp-project sample usage` or `infertrim --cloud sample usage`
for one project's local records. The development comparison prices the same
recorded tokens at Sol rates. It includes recorded Jev input charges on those
submissions and cannot predict how many tokens Sol would actually use.
Missing usage suppresses the savings estimate. Check provider invoices for
actual charges.

## Try a review offline

Use Python 3.10 or newer from the root of this checkout. The CLI uses the standard library. You can preview requests and run tests without an API key. Run the scripts directly.

Try the fictional earnings example. The answer claims revenue grew 20%. The source reports an increase from $100 million to $110 million. That's 10% growth.

```sh
python review.py finance --task "Does the reported revenue support the growth claim?" --answer examples/answer.json examples/earnings.txt
```

Check the preview before submitting anything.

1. Confirm `status` is `pending` and `api_requests` is zero. A preview has no verdict.
2. Save the request `id` and its `confirm` fingerprint. Check the estimated reservation in `pending_reserve_usd`.
3. Inspect the request with the commands below. A matching completed review may return a saved result with `reused=true`.

The output allowance covers reasoning and visible output together. New requests
allow 16,384 tokens for Luna and Terra, 24,576 for Sol and 32,768 for Astra.
Existing previews keep their original allowance. Larger allowances increase
reservations. InferTrim calculates the final cost from reported usage.

Replace `ID` with the returned ID to inspect the source, question, and model instructions.

```sh
python review.py payload ID
python review.py history
```

## Install on Windows

The CLI example above needs only Python. For a Codex connection, install Git, Python 3.14, PowerShell 7 and the Codex CLI. For a new checkout, run these commands once per computer. If you already cloned the repository, run only the installer from its root.

```powershell
git clone https://github.com/paohenr1/infertrim.git
Set-Location infertrim
./install.ps1
```

The installer creates a local Python environment, installs pinned dependencies, runs offline checks and registers a stdio server named `infertrim` by default. Start a new Codex session and look for the `delegate` tool. The server can read supported files in the checkout. Keep sensitive files outside that directory. To use your own project instead, run `./install.ps1 -ProjectRoot C:\work\bookstore -ProjectId bookstore -Memory -Hooks` from the InferTrim checkout. Choose your own directory and project ID. Local reminders work without an API key.

Use `./install.ps1 -SkipCodex` for tests without registration. To register a shared project, first follow the [shared ledger setup](worker/README.md), then run `./install.ps1 -ProjectId sample -Cloud` with your authorized project name. Cloud connections use the D1 budget automatically. Use the same project ID across devices for the same project. Choose a distinct ID for each different project.
Adding `-Memory`, `-Hooks` or `-JevLessons` to `-Cloud` also enables shared lessons.
Existing connections keep their names. To change options, run the checkout’s
`.venv/Scripts/python.exe -B review.py --project PATH setup --project-id ID --update`
with all desired setup flags.

### Keep computers in sync

Run these commands from the checkout. Compare the installed commit on each machine.

```powershell
./update.ps1 -Check
./update.ps1
```

The first command fetches the current main branch and displays the installed and available commits. The second applies a fast-forward update, refreshes the local environment and repeats the checks. It stops on local changes or divergent history. If checks fail after the update, the new files remain on disk. Fix the reported issue and run `./install.ps1 -SkipCodex` before reconnecting.

Configure credentials on each device. Git does not synchronize API keys, device credentials, local history or review inputs. Keep private documents outside the checkout and use a separate device credential for each installation.

## Choose a model without a review

Use `route` with token counts for a quote without source files, memory, history or
OpenAI execution. The offline default returns Sol and an uncached
estimate of $0.003. Omit both counts for a null estimate.

```sh
python review.py route --task "Estimate a refactor" --input-tokens 1000 --output-tokens 100
```

For a file comparison, run `infertrim estimate "Check totals" app.py --output-tokens 500`.
This uses the serialized development request size divided by four, rounded up.
Non-English text or dense code may need many more tokens. The MCP `route`
tool accepts `files` for this offline estimate. Omit model selection and
input counts when passing files.

For a token quote the MCP tool takes the same arguments with underscores. Choose an
alias with `--model` or use `--approve-jev` for one paid TypeSafe request.
Supply `--action implement` for development or `--review-type financial` for
a financial check. Estimates exclude Jev. Each intelligent route call is
separate and unrecorded. Go straight to a preview when preparing a review
to avoid classifying twice and to include enabled historical checks.

## Choose a task

| Command | Question | Default model alias |
| --- | --- | --- |
| `code` | Which inputs could break this implementation? | `sol` |
| `develop` | What caused the problem, how should it be solved, or which edits would fix it? | `sol` |
| `project` | What assumptions or dependencies could derail this plan? | `sol` |
| `finance` | Which claims are unsupported by the supplied evidence? | `sol` |

```sh
python review.py develop --action investigate --cache --task "Trace failed retries" review.py test_review.py
python review.py develop --action design --cache --task "Compare retry strategies" review.py test_review.py
python review.py develop --action implement --cache --task "Propose a retry fix and a regression test" review.py test_review.py
python review.py code --task "Could a retry send the same request twice?" review.py
python review.py project --task "Which setup steps could block a new contributor?" README.md
```

Use `--project PATH` before the command to review another directory. Supply file paths relative to that directory and repeat `--project PATH` for follow-up commands. Select individual files or a saved diff. For large inputs, narrow the question and select fewer files.

For finance reviews, supply the answer separately from its sources. See [the sample answer](examples/answer.json). The JSON object may also be wrapped in an `answer` field. Optional fields include `limitations` and `claims`. Each claim has `text` and a list of `citations` with `chunk_id` and `quote`. Source labels are numbered. Identifying details inside the text remain visible.

## Choose a model or Jev

| Selection | CLI | MCP |
| --- | --- | --- |
| Manual | `--model luna`, `terra`, `sol` or `astra` | Pass the alias in `model`. |
| Automatic | `--approve-jev` | Omit `model` on a Jev-enabled `delegate`. For `route` and `inspect`, pass `approve_jev=true`. |

A preview without either option uses Sol and makes no TypeSafe request.
An explicit model bypasses Jev. Verification keeps the approved model.
Do not combine a model with Jev approval.

```sh
python review.py project --model astra --task "Check the rollout plan for missing steps" README.md
```

### Limit automatic model selection

Set `INFERTRIM_JEV_MODELS` in your shell or MCP server environment to the
aliases your provider account can use. Restart the server after a change.
For example, set `INFERTRIM_JEV_MODELS=terra,sol` to allow only Terra and Sol
on new Jev routes. Leave it unset to allow all four models.

InferTrim applies the list after Jev and the review safeguards. An excluded
recommendation moves up to the next enabled model in Luna, Terra, Sol, Astra
order. This can cost more. The route records `availability_upgrade_from`.
With the example list, Luna moves to Terra. If a task requires Astra, the
CLI stops and MCP delegation hands back the task before OpenAI submission.
The Jev decision can still incur a charge.

This setting applies only to Jev. Explicit choices, the offline Sol default
and previously approved requests keep their models. A changed list prevents
reuse of results from a different routing policy.

## Upgrade shared memory

InferTrim 0.4.0 removes the `domain` argument from `learn` and `recall`.
All verified lessons share one pool. Regression checks stay with their project.

1. Stop clients that use the same local history. If you run a shared
   [Worker](worker/README.md#production-releases), deploy the matching version.
2. Upgrade each device. For a uv tool installation, run
   `uv tool upgrade infertrim`. For a source installation, update the checkout.
   Remove `domain` from saved MCP calls and new [curated notes](#share-history-through-cloudflare).
3. Restart the clients. The first open migrates local history. Keep older
   clients away from the upgraded database.
4. If you sync lessons, run `history(view="sync")` to retry queued submissions.
   Run `recall` again before rating a lesson. Bank numbers now depend only on
   text. Local edit numbers and existing verification records stay intact.

## Delegate through MCP

Install the MCP dependencies first. On Windows, use the installer above.
For a manual setup, run these commands with Python 3.14 in an activated virtual environment.

```sh
python -m pip install .
python -m pip check
```

Start with a trusted project root and a stable, unique project ID. A server
started without `--cloud` or `--local` can inspect and route offline. It returns
`handoff` for delegation. This example starts a stdio server. It waits for messages from an MCP client. Use the same arguments in your client configuration with absolute paths to the interpreter, script and project root.

```sh
python -B review_mcp.py --root examples --project-id demo
```

| Tool | Purpose |
| --- | --- |
| `delegate` | Prepare, reuse or submit a task within configured limits. |
| `route` | Compare prices for explicit files offline, or select a model and quote token counts. |
| `inspect` | Preview a task or pass just its `id` to inspect the outgoing request. |
| `learn` | Save a rule with an observed result, or propose it locally without verification. |
| `recall` | Rank relevant lessons locally, including shared guidance when enabled. |
| `feedback` | Record the outcome of a delegation or verify a candidate lesson independently. |
| `history` | List local summaries, inspect project learning with `view="memory"` or retrieve a pending response with `view="resume"` and its ID. Read the current budget with `view="budget"`. Cloud clients also support `shared` and `show`. |

Example arguments for `inspect` or `delegate` on the example project

```json
{"task":"Check the revenue growth calculation","role":"finance","files":["earnings.txt"],"answer":"answer.json"}
```

Ask your agent to delegate a single task, for example “Use InferTrim to
investigate the import failure.” For repeated use, put a standing instruction
such as “Use InferTrim for independent reviews of database migrations” in
your project's agent instructions. The hooks provide reminders and guidance.
They never submit a delegation. The agent decides whether to call the tool
under your instructions. An enabled server can accept paid calls within
its configured limits.

For development, supply `task`, `files` and an `action` of `investigate`,
`design` or `implement`. The agent selects relative files. InferTrim returns
proposals. The calling agent applies edits and runs tests. Use `role` of
`code`, `project` or `finance` for independent reviews.

### Permissions and upgrades

- `--cloud` (installer `-Cloud`) enables paid OpenAI delegation under one
  D1 budget across all projects and devices. Set the monthly amount once
  in D1. The Worker counts spending and outstanding holds together. An
  optional D1 task cap covers the initial request and verification together.
  TypeSafe is billed separately. Findings in cloud history may include
  quotations. On budget handoff, continue locally without retrying.
- `--local` enables [local MCP spending](#local-delegation-and-spending). It cannot be combined with `--cloud`.
- `--memory` enables project guidance and optional lesson candidates in the same
  model response. It is off by default. Normal task history and result reuse
  are separate. The memory-free `route` tool opens no database.
- With `--allow-jev`, a `delegate` request without a model sends its task
  to TypeSafe for paid routing. TypeSafe bills separately from OpenAI.
  Without that flag, omitted models default to Sol, including for finance,
  design and larger changes. Choose Astra explicitly when needed.
  OpenAI delegation requires a local or shared budget.
- Existing clients must replace `preview` and `payload` with `inspect`,
  `run_development` with `delegate` and `resume_development` with
  `history(view="resume", id=ID)`. Remove `--allow-development` and
  `--curate`. Historical imports and curation are CLI utilities. Restart
  the MCP server after updating. No skill installation is required.
  The [optional delegation instructions](examples/delegate/SKILL.md) show
  how to handle a request to delegate and use feedback without interrupting the user.

### Optional combined routing and lesson selection

For a new local MCP connection, add `--memory --allow-jev --jev-lessons`
to the server arguments, or use the installer switch `-JevLessons`.
This authorizes sending the development task, action and up to three
active project lessons to TypeSafe on a paid classification. Enable it
only for projects whose lesson text you can share. The usual OpenAI
limits still apply separately. No existing connection is upgraded automatically.

Install the optional MiniLM assets under “Find similar excerpts offline”
and configure the TypeSafe key first. The selector ranks available lessons
locally on each new request. It skips retired entries,
empty text, entries over 600 characters and detected sensitive patterns.
These checks cannot guarantee that a lesson is safe to share.

- Development `delegate` combines model and lesson selection with this option.
  Jev recommends a model and checks lesson relevance in one request. Only the highest-ranked
  accepted lesson goes to the working model. Separately activated archive
  checks still apply and are excluded from the Jev request.
- To preview this path use `inspect` with `approve_jev=true`. Check `routing.retrieval`, `routing.candidates`
  and the zero-based `routing.lesson_index` when candidates were sent.
  Inspect by ID for the actual working-model payload.
- With no lessons or missing MiniLM assets, Jev receives the task alone.
  A failed classification returns a delegation handoff. Check TypeSafe
  usage before retrying. Changes to eligible lessons invalidate reuse.
- Explicit models bypass Jev and retain ordinary
  memory behavior. Independent reviews and the standalone router keep
  their existing policies. Leave off all three flags for router-only use.

### Optional learning

With memory enabled, new development delegations ask for a lasting
constraint in the lesson field even when the answer already explains it.
Keep the condition, required behavior and applicable exceptions together.
Review requests keep their existing instructions. Blind requests omit learning.

If a result has a nonempty `candidate`, check that specific lesson against
observed evidence before sending `feedback` with `id`, `outcome="verified"` and `verification` describing
an existing test and its observed result or explicit confirmation. Use
`outcome="rejected"` to discard it. Never interrupt users or run tests
solely for feedback. The agent attests to the evidence. InferTrim does
not execute tests. Verified lessons become active only in that project.
Unverified candidates stay local, stay out of prompts and expire after seven days.
With lesson sync enabled, verified candidates wait for D1 confirmation before recall.
The lesson stores a verification summary and source ID. Review history
may separately contain excerpts and answers.

Keep the smallest observation that establishes the rule. For example,
“Changing the input forced a read. Editing the README reused the result.”
Feedback, manual lessons and note publication reject evidence that repeats
the proposed rule or a visible lesson, ignoring case, whitespace and final
sentence punctuation. The agent still has to verify the source. Rephrasing
an old lesson supplies no new evidence.

### Learn from ordinary work

Start the project MCP with `--memory`. A lesson can come from a verified fix,
a correction or a design decision even if you never delegated the work.

Describe the trigger in words someone facing the same problem might use.
Include an exception only if the source establishes it. A model proposal
stays out of recall until independently verified.

When the agent has already checked the cause and outcome, it can save both
in one call. The optional hook suggests this after a failed test command
passes on a later attempt. The agent decides whether the observation supports
a rule. A passing command alone cannot establish the cause.

```python
learn(
    lesson={
        "when": "reusing collector output",
        "action": "invalidate the cache on source changes",
        "prevents": "reuse of stale results",
        "exception": "unrelated edits leave the result valid"
    },
    verification="An unrelated edit preserved the cache. A changed source triggered a new read."
)
```

Omit `verification` to keep a proposal local. Use `feedback` with its ID once
the result is known. Repeating a pending suggestion returns its ID. A
verified submission waits locally if D1 is unavailable. Startup and
`history(view="sync")` retry it. Neither path needs another model call.

Use `recall(task="Investigate collector cache invalidation")` for up to three
matches. Hooks and recall search one pool of verified lessons and include
matching regression checks from the current project.
Recall tries topic words first, then local MiniLM if available. The query stays local.

InferTrim 0.6.0 replaces the free-form `learn` string in 0.5.0
with an object. Supply distinct phrases for `when`, `action` and `prevents`.
Omit `exception` in MCP or set it to null when no exception applies.
InferTrim joins the phrases into a single sentence and appends any exception.
Update clients that call `learn` directly. Existing saved lessons remain readable.

With learning enabled, a delegated model can return one rule or null.
An invalid lesson is discarded independently of the task result.
Resumed older requests keep their original response schema. Free-form
suggestions from those requests do not become new candidates.

Describe the observed result in the verification field. InferTrim rejects a verbatim restatement
as verification and treats a copied collection check as a duplicate.
The caller still has to judge whether the observation supports the rule.

Keep lessons and verification summaries at most 600 characters each. Remove
private data first. Pattern checks catch only some secrets. Verified guidance
may be included in later model requests. With lesson synchronization enabled,
verification also shares the lesson and evidence with the project.

### Local evidence cleanup

Preview eligible local records for a single project. Even with `--cloud`,
cleanup works only on the local database.

```powershell
python -B review.py --cloud sample cleanup --days 7
```

Add `--apply` to remove eligible evidence once. To set a policy for all
projects using the same local database, run one of these commands.

```powershell
python -B review.py cleanup --automatic on --days 7
python -B review.py cleanup --automatic off
```

Automatic cleanup defaults to seven days when InferTrim creates the retention
table. Existing policies stay unchanged. If an earlier version already created
an empty table, use the on command above to enable cleanup. An empty table
can mean a prior opt-out. Cleanup runs on the first normal database
open each UTC day. Seven days is the minimum. It removes unused first-round
previews with no routing attempt and clears the task, file list, memory
context and result of old completed development proposals. A compacted
record retains usage and billing details and cannot be reused.

Review findings, open work, unconfirmed charges, pending lesson evidence and
verified lessons stay intact. Cloud proposals require confirmed settlement.
Older records without completion or settlement information stay intact.
Byte counts measure the change in stored JSON, not space returned to the OS.

### Optional Codex reminders

Install the optional listener once per Codex user. For example, after the
Windows installation, register a local project with memory enabled.

```powershell
./install.ps1 -ProjectRoot C:\work\bookstore -ProjectId bookstore -Memory -Hooks
```

For an existing connection, run the following with the Python environment
that has InferTrim installed.

```sh
python -B review_hooks.py --install
```

If a server is scoped to a checkout's `.codex/config.toml`, include that
registration with `--include-root C:\work\bookstore` during hook installation.
The listener reads only the matching root and also discovers user-level
InferTrim registrations. Keep one listener. A user-level hook receives
events from all workspaces and filters them locally before reading memory.

Restart Codex and review the three user hooks under Settings > Hooks.
[Codex requires trust](https://developers.openai.com/codex/hooks/) for each
definition. Repeating setup preserves existing entries. If upgrading from
project command hooks, remove just the old InferTrim entries once the new
listener is verified. Disable individual hooks in Settings > Hooks to keep only the events you want.

The listener reads enabled local InferTrim registrations in the user
`config.toml` on startup. Each needs an absolute path to this checkout's
`review_mcp.py`, an absolute `--root`, a unique `--project-id` and
`--memory`. For a wrapper, pass `--adapter /absolute/path/to/launcher.py`
at installation. Add another project with its own root and ID and restart
Codex. The hook definitions stay the same. Ambiguous roots are skipped.
Linked Git worktrees share the registration for the same project subdirectory.
Review reminders inspect the active worktree's changes. A cloud registration
uses the local cache of the corresponding project.

Check `hooks` in `history(view="memory")` or the JSON from
`python review.py --cloud billing activity` with your project ID. Each hook
keeps only its latest local UTC time, status and number of lessons returned.
`ok` includes silent runs. `offline` means shared guidance was unavailable.
`error` means the handler failed. A missing entry means no event was recorded
for that project. Manual hook calls count too. Events that never reach the
listener or cannot open the local database leave no record.

The reminder hooks are user-wide. Codex sends prompts, matching tool inputs and
results, and final messages to the local listener, including in unregistered
folders. It checks the working directory before opening project memory.
No hook event is sent to a provider or stored as a transcript. The listener
requires a connected MCP server. If unavailable, Codex can continue without
reminders.

- Prompt submission reads available guidance, ranks lessons locally and can
  suggest checking a correction. Treat recalled text as reference material.
- After a delegation or history lookup, the hook can flag pending feedback.
  For a repeated test command in the same session, a failure followed by a
  pass can prompt a reminder. The listener uses an integer exit code when
  supplied. For plain shell output it recognizes standard Python unittest
  and pytest summaries. Ambiguous output is ignored. A reminder cannot
  create or verify a lesson.
- After a recognized test pass, the agent gets one nonblocking reminder per
  prompt to consider an independent InferTrim review if the registered Git
  root has at least 20 changed lines or two changed files. The count uses
  staged and unstaged changes against HEAD, excluding binary files, Markdown,
  plain text, reStructuredText and common lockfiles. Stage new files to count
  them. A completed code delegation or resumed code review in the same
  project and turn suppresses the reminder. The hook never submits a review,
  authorizes spending or establishes that a review covered the current diff.
- A final message mentioning a root cause or regression can leave one reminder
  for the next substantive prompt. The Stop hook also records explicit lesson
  decisions as described below. It never blocks completion.

The hooks ignore other roots and nested Git projects. They retain no prompts,
commands, responses or transcripts. Up to 512 short-lived hashes per project
suppress repeats for up to seven days. Expiry or eviction can allow another
reminder. The activity report reads completed work from the local review ledger
even when hooks were never installed. Its recall count measures requests that
returned guidance, not whether the guidance proved useful.

## Reuse and prompt costs

An identical completed first-round review in the same local project returns `reused=true` with its original ID, findings, historical spending and zero new cost. The current payload including source contents, task, model, lessons and options must match. Jev requests check the routing policy before reuse. Supply all relevant dependencies. Changed evidence requires another review. Use `--fresh` (MCP `fresh=true`) for a deliberately independent repeat. Shared usage and history do not copy the local result cache between machines.

For development, use `develop --action investigate|design|implement` or MCP `delegate` with `role="develop"` and the corresponding `action`. Inspect the preview and submit through the CLI or the optional development tool. Each action is independent. Supply relevant prior conclusions in the task if needed. Only implementation can propose edits. Each replacement references a unique, non-overlapping fragment of a supplied file. Include the relevant test files. Inspect proposals locally before applying them and run your own checks. InferTrim never writes or executes the proposed edits. Missing evidence can yield a proposal with no edits.

Shared development requires the updated Worker. It records the action and accounting metadata. The proposal stays in local history. Development has no finding decisions or verification round. Use a separate code review for applied changes.

For multiple questions about the same sources, add `--cache` (MCP `cache=true`) to each preview. New cached previews place one breakpoint after the instructions and sources. The question, lessons and prior findings follow it. Keep the model, role and source contents fixed across related requests. Changes to lessons still require a new preview. Existing previews retain their original layout. Leave caching off for one-off reviews. A write costs extra and a hit depends on provider eligibility, prefix length, timing and routing. Previews keep the full conservative reservation. Local history shows input, output, read and write tokens and estimated net savings against uncached input in `usage.cache_savings_usd`. Negative savings mean writes cost more than reads saved. Estimates use the default 30-minute write rate and exclude TypeSafe. See [OpenAI pricing](https://developers.openai.com/api/docs/pricing).

When comparing cache costs, include the first write. Inspect
`usage.cached_tokens` for actual hits and sum `usage.cache_savings_usd`
over distinct paid runs. A locally reused result has no new API cost.
Switching from development to code review changes instructions and schema,
so plan for a new prefix. See [OpenAI prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching).

## Send a paid request

For CLI submissions inspect `payload ID` first. Remove credentials, personal
data and anything you lack permission to share. File filters cannot detect
every sensitive value. MCP `delegate` uses the same provider key.

1. Check the model ID in the payload against your account's available models. To switch, create a new preview with `--model luna`, `--model terra`, `--model sol`, or `--model astra`. Check the configured rates in [infertrim_router.py](infertrim_router.py) against [OpenAI pricing](https://developers.openai.com/api/docs/pricing).
2. Run `infertrim key openai` and enter the key at the hidden prompt. See [key storage](#keys-and-reports).
3. Replace `ID`, `FINGERPRINT`, and `LIMIT` below with the preview ID, its `confirm` value, and the total USD amount you approve for this review, including verification.

```sh
python review.py run ID --confirm FINGERPRINT --approve-usd LIMIT
```

The CLI compares estimated spending plus the next reservation to your limit for this ID. Actual charges depend on provider pricing and usage. The limit applies separately to each review. If inputs change, inspect a fresh preview before spending.

### Recover a disconnected request

New development previews use background mode. Other reviews can opt in with
`--background`. Check `background` in the preview before approval. InferTrim keeps
`store: false`, but [OpenAI temporarily stores background data](https://developers.openai.com/api/docs/guides/your-data)
for roughly ten minutes with the default completion window. Use `--no-background`
or set `background=false` in MCP `inspect` or `delegate` to use foreground mode. Existing
previews keep their original settings.

InferTrim saves the response ID before polling. It retries interrupted reads,
never the submission. If the result is still pending after a short polling window,
use the review ID in the returned `resume` field promptly. Use the original device,
project, files and options, including `--cloud PROJECT` for shared work.

```sh
python review.py resume ID
```

For MCP use `history(view="resume", id=ID)`. A completed result can be
read again without a new charge.

The cloud MCP server checks for interrupted settlements at startup, even
with memory off. The CLI also checks before a cloud `run`. On the submitting
device, InferTrim compares the project's saved rounds with D1 history.
It needs a provider response ID and recorded usage that reproduces the saved
cost within the reservation. When D1 already recorded that cost, InferTrim
acknowledges it locally. Otherwise it retries settlement of the open hold.
An incomplete result stays incomplete. Recovery never submits another
model request. To retry one settlement immediately, use
`python review.py --cloud sample sync ID` on the original device.

If the initial submission disconnects before a response ID arrives, the
`client_request_id` in local history can help OpenAI support trace the request.
It cannot retrieve the response or prove a charge. Check provider usage before
resubmitting. Expired responses also need manual reconciliation. The local
`uncertain_usd` amount represents possible exposure.

## Check a fix

Read each finding against the original source. A matching quote can still be misinterpreted. Record a decision for every finding, numbered from 1. For example, after correcting the sample answer you could run the following if the first finding identified the growth error.

```sh
python review.py respond ID 1 accepted "Corrected growth from 20% to 10%."
python review.py verify ID
```

The other decisions are `deferred` and `disputed`. Resolve disputes and accept at least one finding before verification. Edit the original files before running `verify`. It prepares one follow-up review using the updated files. Inspect the payload and use the new fingerprint with the original ID and limit to approve that round.

You can rerun `verify ID` to refresh an unsent preview after editing files. Revising a decision with `respond` cancels the unsent preview. Prepare it again before submitting. A submitted verification cannot be replaced.

## Decision history

Run `python review.py show ID` to inspect the original findings in `rounds[0].result.findings`, current decisions in `responses`, and each revision in `decision_history`. Each entry records a finding number, status, reason and UTC time. Repeating the current decision and reason leaves the timeline unchanged. Changing just the reason creates a revision.

Verification sends the latest decision for each finding. Superseded explanations stay local. A confirmed fix adds a `resolved` entry with the accepted rationale. The verification result remains in the second round. Inspecting the payload still requires unchanged files, lessons and rates.

Older records show the last surviving explanation with an unknown time (`null`). A legacy resolution implies prior acceptance. Earlier overwritten explanations cannot be reconstructed.

## History and lessons

Call `history(view="usage")` for the last seven days of new MCP submissions
on this device. Each role and model has separate rows for requests with and without
lesson text. The report counts a resumed request once. Previews, handoffs
before submission and cached replays add no submissions. Tracking starts
at upgrade.

The `development` summary compares this project's local development
submissions over those seven days with Sol. It uses the same input, output,
cache reads and cache writes.
The estimate assumes identical usage. It cannot predict answer quality or
how many tokens another model would need.

- `estimated_total_usd` adds recorded OpenAI costs and the estimated Jev cost
  attached to submitted requests. Standalone routing, agent subscriptions
  and work outside InferTrim are excluded.
- `estimated_net_savings_usd` subtracts that total from the Sol estimate.
  Negative values mean the observed mix cost more. Missing usage or an output
  beyond Sol's limit makes the comparison unavailable.
- `estimated_usd_per_accepted` divides the entire total, including rework,
  discarded submissions and new attempts, by the number marked accepted.
  It stays null until there is an acceptance. Check `unknown` for missing feedback.

Unpriced submissions make the total and both derived metrics unavailable.
The report uses existing local records and makes no paid calls. See
[how to read the numbers](RESEARCH.md#how-to-read-the-numbers) for the
difference between a recorded acceptance and a successful benchmark trial.

When ordinary work establishes the outcome, call `feedback` with the original
request ID and `accepted` for a usable result, `reworked` for a result needing
substantive corrections, or `discarded` for an unusable result. The first
outcome stands. Missing reports stay unknown. These labels work without
memory and never activate lessons. The report cannot measure subscription
usage avoided or establish whether a lesson caused a better result.

InferTrim stores history in `~/.infertrim/history.sqlite3`. Set `INFERTRIM_HOME` to choose another directory. Projects are grouped by resolved directory path. Keep the database private. It can include filenames, questions, decisions, and source excerpts.

After a completed review, supply the action, trigger and failure prevented.

```sh
infertrim lesson ID "sum before rounding" --when "combining fractional cents" --prevents "rounding drift" --basis test --evidence "Two half-cent rows produced one cent."
```

Use `--exception` for a necessary qualification. Choose `test`, `independent`, or `user` according to how you checked the rule. InferTrim records your evidence without running the test.

Ordinary memory-enabled MCP requests, CLI reviews, hooks and explicit recall include up
to three matches. The first two matching archive checks take priority, then
relevant guidance fills the remaining slots. For new memory-enabled MCP
requests, hooks and recall, a matching opening condition (for example, “When importing invoices”)
adds 25% to the score within the top three keyword matches. It cannot admit a rule below the cutoff or
remove a rule from the shortlist. Semantic fallback keeps its original order.
A third check can appear when
no guidance matches. File context can affect check ranking during delegation.
All roles can retrieve relevant guidance from the same pool. Identical
text appears once. The opt-in Jev selector has its own ranking policy.
Use `--shared` only for lessons safe to include in other projects' requests.
Inspect lessons with `python review.py lessons` and retire one from its
original project with `python review.py retire NUMBER`.

### Read memory activity or export a note

With MCP memory enabled, call `history(view="memory")`. Each active and
retired item has a `kind`. The Markdown report groups active items by kind.

- **Project guidance** (`guidance`) describes a decision and when it applies.
  Keep the principle and its project limits together in the lesson. Record
  the observed result separately as evidence. For example, “For the billing
  export, round after summing because individual lines can contain fractional
  cents.” A test showing two half cents produce one cent supports that rule.
- **Regression checks** (`check`) describe a test to perform. For example,
  “Compare rounding before and after adding two half cents.” The title and
  source identify the case. A check alone cannot establish the result.
  Active checks include the component. Retired checks have a null component.
  The legacy `evidence` field on a check repeats its title.

Candidates stay separate until verified. The seven-day counts cover local proposals, verified feedback,
rejections, retirements and lesson inclusions in completed requests.
Previews and cached replays add no inclusions. One request can include
several lessons. Frequency alone cannot establish quality or savings.

### Evaluate recall during ordinary work

The prompt hook numbers the lessons it shows. When explaining a decision
in the final reply, the agent can start a line with either of these forms
and the Stop hook records the rating locally.

- InferTrim #12 led me to compare file contents because timestamps can repeat.
- I set aside InferTrim #15 because this cache only holds immutable data.

The first records `useful`, the second `ignored`. Use these only for an actual
change or deliberate decision. No separate tool call is needed. A passing
test, repeated lesson text or a missing explanation leaves the result unrated.
The hook accepts plain lines and bulleted or numbered list items. It skips
fenced code blocks, conflicting statements and ambiguous lookups. A decision
outside a code block still counts. It can match a later explanation after a restart in the
same session. It does not replay lost messages or read past conversations.

Explicit `recall` returns
a `lookup` ID and `lesson_numbers` in the same order as `lessons`. When the
outcome is known, call `feedback(id=lookup, lesson_number=number, outcome="useful")`
if a suggestion changed a decision, or use `ignored` if you deliberately set
it aside. Leave uncertain suggestions unrated. Use `missed` for an omitted
active lesson that was eligible at lookup time. An empty
explicit recall also provides a lookup ID. Empty prompt hooks stay silent.

The first rating for each lookup and lesson stands. Ratings stay local for
seven days. A useful rating breaks ties between equally strong keyword
matches in project recall. It cannot override regression checks, raise a
weaker match above a stronger one or activate a lesson. The ledger keeps
project, search scope, lookup ID, lesson number, time, outcome and a project-scoped
session hash for hook lookups. It stores neither prompts nor replies.
The memory report shows counts per lesson and totals by outcome.
`useful_learned_rules` counts distinct feedback or synced lessons reported
useful at least once during that window. A rating is the caller's assessment.
It cannot establish transfer across projects or prove an unreported miss.

Use the same `INFERTRIM_HOME` as the server. For a local MCP project named
`billing`, run the following from a private directory with the path to
`review.py` adjusted as needed.

```sh
python review.py --mcp-project billing activity
python review.py --mcp-project billing activity --markdown > InferTrim-billing.md
```

Use `--cloud billing` instead for that device's local copy of a cloud
project. Omit both flags for the current CLI project. The report makes
no network requests. New event counts start at upgrade. Older verified
lessons remain visible.

Open the Markdown snapshot in Obsidian or any text editor. Keep it private.
It can contain project details, evidence and pending candidates, even after
they expire in SQLite. Shell redirection overwrites edits. For managed notes
use a private directory and the built-in writer instead.

```sh
python review.py --mcp-project billing activity --vault /path/to/vault
python review.py --cloud billing activity --include-d1 --vault /path/to/vault
```

The second command reads project notes and all authorized collections from
D1, verifies source digests and writes a separate catalog. Both relevant
grants are required. Catalog entries describe the source, so an inactive or
locally retired check can still appear there. Reading the catalog does not
activate lessons. Refresh it on demand for each cloud project.

To refresh the local project note automatically, set `INFERTRIM_VAULT` on
the memory-enabled MCP server to a private folder. Start a new session.
Startup, completed requests, feedback and `history(view="memory")` refresh
the note. This makes no additional model or cloud calls. After CLI changes,
refresh with the activity command or the memory history view. A pre-existing
or edited note blocks replacement. Move it aside to resume updates.
Keep annotations in separate notes. Markdown is never read into model prompts.

### Manage lesson status

Run `lessons` in the original project to find local lesson numbers. Use the
same project flag and `INFERTRIM_HOME` for all commands. For example, with
two verified lessons in the same project on this device, 19 can replace 12.

```sh
python review.py --mcp-project billing retire 12
python review.py --mcp-project billing restore 12
python review.py --mcp-project billing supersede 12 19
```

Retirement excludes a lesson from future requests. Restoring it removes
the replacement link. For permanent local removal from lesson storage,
first retire it, then use `forget NUMBER --confirm "exact lesson text"`.
Be mindful of shell history. This clears lesson text, evidence and indexed
vectors and keeps a source marker to prevent reimport. It does not erase
review history, prior exports, original files, other devices or D1 records.
Sync a shared retirement before forgetting it locally.

Imported notes belong to their original project. Opening the database clears
legacy cross-project sharing on these imports. Explicitly shared manual lessons
remain shared. When converting an import to synced feedback, verify the source
project, origin, text and evidence first. Matching words alone cannot
prove that two projects share a decision.

The first open upgrades existing collection indexes in a SQLite transaction.
Collection checks receive local lesson numbers, count toward activity and
keep their topic filters. Only the index holds matching data and optional
vectors. Disabling a collection detaches it. Re-enabling the same digest
preserves numbers and retirements. Update clients before sharing a local
database because older versions expect inline check text.

## Use verified checks in a review

Local collections require explicit activation on each device. For an offline example, run the following in this checkout.
Use the SHA-256 printed by the first command.

```sh
python review.py memory import examples/cases.json
python review.py memory enable SHA256_FROM_PREVIEW --file examples/cases.json
python review.py memory status
python review.py code review.py --task "Check closing price units"
python review.py code review.py --task "Check closing price units" --blind
python review.py memory disable
```

For shared reviews select compact D1 lesson sets by digest. Each successful
activation records the selection for the project in D1. Conflicting case IDs or a digest
mismatch leave the previous selection intact. For local MCP projects use
`--mcp-project ID` with the local file commands.

```sh
python review.py --cloud sample memory list
python review.py --cloud sample memory enable FIRST_SHA256 SECOND_SHA256
python review.py --cloud sample memory status
```

Use the optional MiniLM setup under “Find similar excerpts offline” before
enabling `--semantic`. Activation stores one vector per eligible case in the
existing project index. CLI and MCP reviews first use topic matches. If
there are none, local inference selects at most one check when the cosine
score is at least 0.55 and leads any runner-up by at least 0.08. These are
heuristics. Inspect the preview before submitting. Semantic-only suggestions
show `memory.method` as `semantic` and do not increase the routing tier.
Re-enable without the flag for keyword-only retrieval. Restart a running MCP
server after updating its code. Each computer needs its own activation.

Only activate checks you are willing to share with the reviewer. Confirmed
and corrected cases are eligible. A topic match requires two distinct terms
from the case title or ID in the question. A compound name such as ExampleCorp
counts once. When the question covers a full multi-term title, a partial match
based only on that title's terms cannot add another check or raise the model tier.
A named function can also match indexed case terms with supporting
context in the question. File paths and check text help rank eligible cases.
Inspect the selected IDs and check text in the preview before submission.
At most three distinct project checks
fit within 1,200 bytes of JSON, in addition to separately saved lessons.
Only the check text enters the review request. Keep it free of private data
and expected answers. No network retrieval occurs during a preview.

For automatic routing, Jev sees the task description and, for development, the action.
MCP development can also share ranked lessons with `--jev-lessons`. After routing, a keyword match for a scope or architecture case requires Astra.
Other keyword matches require at least Sol. The original decision and reason
remain visible. An explicit model choice bypasses Jev. A change
to selected cases or their collection prevents reuse of the old result and
requires a new preview. Activate a replacement digest to change collections.
Disable a shared index with `python review.py --cloud sample memory disable`.
Removing remote access does not delete a previously downloaded local index.

Use `--blind` or MCP `inspect` with `blind=true` for a fresh first round without project
checks, saved lessons or completed-result reuse. Unlike `--fresh`, it also
excludes historical routing signals. Blind reviews cannot create lessons or
start a follow-up verification. Keep answer files and revealing instructions
out of the supplied input.

Use `python review.py outcomes ID` to see the recorded decisions, verified
resolutions and linked lessons. With `--cloud sample`, decisions come from
the shared ledger. Routing, blind status and selected cases require the local
preview. Reviewers must still confirm findings before writing reusable guidance
with `lesson`. No model output is automatically promoted.

## Optional intelligent routing

For `develop`, InferTrim sends Jev your task, the requested action, model
descriptions, rates and a [snapshot of public coding scores](RESEARCH.md#published-model-comparisons).
Jev uses the scores to compare models alongside the consequences of a mistake
and the checks you describe. The scores add no extra request or automatic retry.
The optional MCP `--jev-lessons` setting can also
include up to three candidate lessons. InferTrim does not automatically
send file contents, test output, your past model results or your budget
balance to Jev. Anything you paste into the task travels with it.

If you already know which check reproduces a bug, say so in the task.
For example, "Fix duplicate results when two items have the same timestamp.
The pagination regression test fails on the second page. I can rerun it
after applying the edit." Mention a prior failed approach if it matters.
Jev cannot verify these statements or run the test. Your coding agent
still needs to check the proposed edit.

Choose a model to bypass Jev. A preview never automatically escalates a failed submission or pays for a retry.

Jev estimates the reasoning a task needs from its description. You can require a specific level of review. Set `--review-type qualification` for financial qualification or accounting logic and `--review-type architecture` for architectural or cross-system proof. Both select Astra even when Jev returns a simpler classification. For other financial work use `--review-type financial` (automatic for the finance command). Confidence below 0.50 then selects Astra. This is a provisional threshold. Routine tasks follow the classifier subject to any enabled historical minimum. Manual model choices stay unchanged.

MCP uses `review_type` with the same three values. For development, compare `routing.recommendation` with `routing.reviewer`, the model selected after safeguards. Independent reviews retain `routing.scope` and `routing.effective_scope`. Both paths report `confidence` and `reason`. A new review type or routing policy invalidates completed-result reuse. Older pending requests and verification rounds keep their original model.

Run `infertrim key typesafe` to save the key. `infertrim check-jev` validates its format offline without confirming account access. Use `--approve-jev` to authorize one paid CLI selection.

Read the task before approving. The CLI sends the task and routing question
to TypeSafe. Files, paths and lessons stay private unless you put them in
the task. Each Jev preview can incur a charge outside the OpenAI ceiling.

Check `routing` for the decision, confidence, Jev version and input tokens.
If the process stops, round zero may show `routing_in_flight`,
`routing_uncertain` or `routed`. Check TypeSafe usage before retrying.
Choose an explicit model to continue without another TypeSafe call.

## Reuse the router in Python

Place [infertrim_router.py](infertrim_router.py) on your Python 3.10+ import path. This example runs offline with the standard library.

```python
from infertrim_router import route

decision = route("Estimate a refactor", model="sol", tokens=(1000, 100))
print(decision["model"], decision["estimated_usd"])
```

For automatic selection, pass a `classifier` callable to `route`. This
example sends the task to TypeSafe and can incur a charge. Run it only
after approval with your TypeSafe API key in `key`.

```python
from infertrim_router import classify, route

action = "implement"
decision = route(
    "Fix pagination for empty pages",
    action=action,
    classifier=lambda text: classify(text, api_key=key, action=action),
)
```

For independent reviews, omit `action` from both calls and pass an optional
`review_type` to `route`. Your application handles credentials, approvals,
budget reservations, model submissions and history.

## Search local review cases

Use a private collection for findings and their supporting records. The CLI stores
these separately in `memory.sqlite3` under `INFERTRIM_HOME` (default `~/.infertrim`).
The resolved project directory determines which records you see. The local commands below
work offline and never add cases to model prompts, active lessons or cloud history.

### Preview a journal or collection

Run `python review.py --project . memory preview REVIEWS.md --history HISTORY.md`.
This previews without saving. Use project-relative files and omit history for a standalone
journal or a version 1 JSON collection. Only the specified history is read.
Missing or ambiguous anchors in it stop the preview. Other linked Markdown
targets count toward `skipped_links`.

Markdown headings identify review sections. Without a history file, ordinary
subheadings stay with their section. Use separate lines starting with
`Finding:`, `Check:`, `Expected:`, `Correction:`, `Revision:`, `Category:` or
`Component:`. A severity or failure keyword can suggest a candidate.
Every Markdown draft remains unresolved. Check its source and line before
curating a case. Draft IDs hash the title and nonblank body outside code fences.

JSON cases use the existing validator. Confirmed and corrected cases are
eligible for consideration. Other statuses stay held. The preview identifies
duplicates within the input and compares IDs with this directory's local cases
to flag existing records and conflicts. It never changes stored cases.

Results include input SHA-256 hashes and totals for the entire selection.
Use `--offset` and `--limit` (maximum 25) for excerpts.
The estimate assumes four UTF-8 bytes per token for titles, components,
categories, findings and checks of candidates and eligible cases. Supply
`--usd-per-million` for an illustrative cost.
No embedding, model call, upload or activation occurs.

To triage recurring issues, add `--consolidate`.
The result pages through repeated groups, largest first. `members` counts grouped
candidates and eligible cases. `singletons` counts the rest of those two categories.
The original counts and cost estimate still cover the full input.

- `matching_check` requires the same finding, check, expected result, correction,
  component, category and status. Revisions can differ.
- `related_topic` suggests a shared phase or title prefix (up to four words
  after removing a leading date, time and common review wording) when structured evidence is incomplete. A phase can
  contain unrelated issues. Review each source before combining findings.

Each group shows the first and last excerpts in input order. Use each listed
offset in the ordinary preview with the same input hashes to inspect its sources.
No group establishes a resolution or replaces any record.

### Draft lessons from reviews

Use `memory preview REVIEWS.md --distill`. Each draft links to its source section or case ID and the
input hashes in the response. Only candidates and eligible cases appear.
Use separate lines labeled `Finding:`, `Cause:`, `Fix:`, `Check:` and
`Expected:` to describe a lesson. `Correction:` identifies a revision.

For narrative reviews, the preview suggests a problem excerpt and optional
quotes under `leads`. These are keyword matches and can refer to different
issues. Verify them against the section. Missing fields stay explicit,
conflicting labels appear in `ambiguous`, and Markdown stays unresolved.
Only complete labeled drafts with identical lesson fields, component,
category, correction and status share one set of references. Topic and
semantic matches never authorize a merge. Drafts are not importable cases.

### Find similar excerpts offline

Use `memory preview REVIEWS.md --semantic` instead of `consolidate`. This compares only the remaining
singletons within one input. It returns reciprocal nearest pairs scoring at
least 0.80 cosine similarity. That threshold is a review heuristic. Similar
text can describe different fixes or opposite outcomes. Inspect the original
offsets before curating a lesson. The ordinary full-input cost estimate
does not represent a charge for local inference.

Install optional dependencies in the Python environment running InferTrim
with `python -m pip install onnxruntime==1.32.0 tokenizers==0.23.3`.
From [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41)
save `tokenizer.json` and `onnx/model_quint8_avx2.onnx` directly under
`~/.cache/infertrim/minilm/` and restart the MCP server. Both hashes are
checked locally. On Windows, the server loads the installed inference libraries
before starting its standard input reader to prevent an import hang.
The first successful MiniLM load keeps the verified tokenizer and CPU
session in memory until process exit. Restart the server after replacing
assets. A failed load can be retried.

With `--jev-lessons`, each MCP server keeps one in-memory snapshot of
lesson vectors. MiniLM results can depend on neighboring texts, so each
search recomputes the query and the first 15 lessons together. Later
batches are reused while the ordered lesson pool stays unchanged. The
next search drops the snapshot if the pool changes. Small pools of up
to 15 lessons get no vector reuse. This cache stores no queries or lesson
text and writes no vectors to disk.

Only excerpts are compared. Each field is capped at 480 characters, long
hexadecimal identifiers are removed, and the model reads up to 256 tokens
per entry. This preview recomputes the vectors in memory. It does not upload or save
the journal or vectors, or change active guidance.

### Curate source-linked lessons

Use the reviewing model or a human to write a proposed lesson. Pipe a JSON list
to `python review.py --project . memory curate` for a local preview.
Each entry needs a stable lowercase hyphenated `id`, `title`, `component`,
`category`, `problem`, `cause`, `fix`, `check`, `expected` and a nonempty
`sources` list. Each source supplies a project-relative Markdown `file`,
one-based `line` and exact `quote` of 20 to 600 characters on that line.
The check establishes that the quote exists. Review the surrounding text
to establish whether the lesson is supported.

The CLI accepts the same input again with `--confirm SHA256_FROM_PREVIEW`.
Only confirm after reviewing the proposed additions and replacements.
This stores confirmed cases under `lesson-<id>` in the existing local
database. A changed record replaces that ID within a transaction. Preview
again after any change to the proposed content or affected stored records.
An unchanged lesson needs no write. Neither step creates staging files,
updates active guidance, or sends anything to cloud storage.

### Import verified cases

Run the example from a project directory, using the path to this checkout's
`review.py`. The first command prints a preview without writing anything.
Read the input before confirming its exact SHA-256.

```sh
python review.py memory import examples/cases.json
python review.py memory import examples/cases.json --confirm SHA256_FROM_PREVIEW
python review.py memory search price unit
python review.py memory inspect price
python review.py memory verify
python review.py memory export
```

Use the [example collection](examples/cases.json) as a template. Give each case a
stable lowercase identifier. Record the original revision and correction, using
an explicit reason when a correction is unavailable. Status is one of
`confirmed`, `corrected`, `rejected`, `unresolved` or `superseded`. Search matches
all terms in the case fields, including status, and skips evidence text.
Evidence labels are unique within a case. Each digest covers the exact UTF-8
bytes of the decoded text, including line endings.

Importing the same records twice is safe. A changed record needs a new ID.
One conflicting record rejects the whole batch. Verification checks stored
record and evidence integrity. It cannot establish the truth of a finding
or rerun the reviewed code. Export prints the full collection as JSON,
including private excerpts. Save it as UTF-8 outside the repository and use
the same import procedure to restore it. Keep solutions away from blind tests.

## Share history through Cloudflare

The optional [Cloudflare Worker](worker/README.md) coordinates a shared OpenAI budget and review history between trusted computers. Local requests keep review history in SQLite. Adding `--cloud PROJECT` selects a separate project by slug. Existing local history stays on the device.

After connecting the device, replace `sample` with its authorized project. Keep the same flag for every command on a shared review.

```sh
python review.py --cloud sample budget
python review.py --cloud sample history
python review.py --cloud sample report
python review.py --cloud sample code --task "Check the approval flow" review.py
python review.py --cloud sample payload ID
```

Use the normal `run ID --confirm FINGERPRINT --approve-usd LIMIT` command with the same project flag and an approved limit. Before sending the local request to OpenAI, the CLI must obtain a D1 reservation. All cloud projects share a monthly billing cycle. The Worker returns the start month in `period` and the next renewal in `next_reset_utc`. The [Worker reset setting](worker/README.md#monthly-reset) defaults to the first of the month. The budget counts estimated OpenAI costs and unresolved reservations for shared runs. Standalone and TypeSafe charges are separate.

The budget shows confirmed costs in `spent_usd`. It subtracts both spending
and the full `held_usd` from the monthly limit to calculate `available_usd`.
For example, a $6 reservation reduces $100 available to $94. If the actual
charge is $0.30, settlement brings the available balance to $99.70.

`recent_held_usd` and `unresolved_held_usd` divide that same held total
by age. The latter includes holds at least 24 hours old, counted in
`unresolved_count`. Age cannot tell whether a request is still running.
It never releases funds. These numbers cover the current billing cycle.

`report` summarizes the entire shared project by review role and model. It counts
completed first rounds and verifications separately. Spending includes both rounds.
Pending rounds still hold their reservations. Each first-round finding counts once,
under its latest decision or as undecided. Verified fixes count as resolved.
Use `respond` to record decisions and `outcomes ID` to inspect their history.
Compare models on similar tasks with reviewed findings. Raw finding counts alone
cannot establish accuracy.

On either authorized device, inspect a submitted review, record a decision, or export the project to a new private file.

```sh
python review.py --cloud sample show ID
python review.py --cloud sample respond ID 1 accepted "Updated the calculation"
python review.py --cloud sample export ../sample-history.jsonl
```

Use the same device and project directory for preview, verification and submission. When another computer revises a decision, rerun `verify ID` before submitting the second round. If settlement failed after a successful review, use `sync ID` on the original device to send the saved result without another OpenAI request. For shared requests with a confirmed response ID and verified usage, the client settles the cost even if the output is incomplete or invalid. The report counts these rounds as `incomplete` and excludes them from completed reviews and verifications. A missing result cannot be used as a clean review. If settlement fails, retry `sync ID` from the original device. Deploy the updated Worker before using incomplete settlement. A disconnect without usage leaves the reservation outstanding. Check provider records before correcting it. Never infer zero cost from a missing response.

Cloudflare receives model and review metadata, a request fingerprint, costs, findings including quoted excerpts and source labels, and the decision timeline. Raw input files, the task, model credentials and unsent previews stay on the computer. Verified cloud lessons are shared as described below. Model-generated findings can still contain sensitive content. Keep exports private. JSONL exports contain one versioned record per submitted review. They exclude grants and are not database backups.

Start MCP with `--cloud --project-id sample` to use the matching shared project.

### Share verified lessons across projects

Use the same authorized project ID on both devices.

- **PyPI 0.7.0 or later.** In the project folder, run `infertrim setup --project-id sample --cloud --memory`. Replace `sample` with the authorized project ID. For an existing connection, add `--update` and repeat all flags you want to keep.
- **Source checkout.** Run `python review.py --project PATH setup --project-id sample --cloud --memory` from the checkout. Replace `PATH` and `sample` with your project folder and ID. To update a registration, add `--update` and repeat all flags you want to keep.
- **PyPI 0.6.0 or manual MCP configuration.** Include `--cloud --memory --sync-lessons` in the server arguments. The 0.6.0 Python setup command omits `--sync-lessons`.

Restart the client and check that `recall` reports `scope=bank`.

A device with bank access reads active verified lessons and
approved notes across all projects automatically. Recall and delegation
match the task locally by relevance. The bank request sends no
task or files. Only verified lesson text and restore status travel across projects. Write
lessons without private details because selected text can reach another
project's configured model. Reviews, evidence, proposals, regression checks
and Obsidian snapshots stay with their source. Manage retirements there.
Cloud recall omits bank guidance during an outage. It can still select
local regression checks. The recall response reports `scope` as `bank`,
`offline` or `local`. The previous vault snapshot stays intact when offline.
A bank entry has a stable `bank_number` for ratings. Edit the original
lesson using its local number from the source project's CLI.

Verification sends the lesson, origin and evidence summary to D1.
Only confirmed lessons enter recall. If the network is down, verified
candidates remain queued beyond the ordinary seven-day expiry. Startup and
`history(view="sync")` retry them. Retirement and restoration require a
current D1 revision and an online write. Refresh before retrying a stale edit.
A refresh never uploads a cached lesson merely because it exists locally.
If two bank projects verify identical feedback,
the first saved rule keeps its evidence and retirement status. Reconnecting
with another copy cannot restore it. Use an explicit restore to reactivate
the rule. Pending proposals with identical text in one project reuse the
first proposal. InferTrim collapses whitespace in proposals and preserves
case and punctuation. Similar wording still requires review. Before using
`supersede`, check that the replacement preserves every trigger and exception.
Existing source records keep their IDs and revision histories.
Local recall ratings, private case evidence, replacement links and search
vectors stay on the device.

Cloud collection selection and reviewed-note approval apply to the project.
The existing notes API stores these decisions as fingerprints with no lesson
text. A new device with the same project and memory grants loads the approved
content during sync. For an existing installation, follow the
[shared memory upgrade steps](#upgrade-shared-memory).

The manual `--cloud PROJECT lesson` command submits verified guidance and its
evidence to that project. Use a local project for private lessons. Cloud
projects do not support cross-project `--shared` publication.

### Share a reviewed summary

Use a note for short, verified guidance and a D1 lesson set for topic-specific checks.

Importing a note approves it for the cloud project. Other authorized devices cache its lessons on sync. Enabling a lesson set adds matching checks separately. Disabling the set leaves imported lessons active. Approving a source does not restore retired items. Use `--blind` to exclude both sources for a benchmark.

Apply the updated Worker schema and deploy the matching Worker first. Notes are separate from paid reviews, budgets and review exports. Run these commands independently of answer generation. Manual notes upload only on explicit publication.

Create a UTF-8 JSON file with a `summary` of up to 1,200 characters,
`evidence` of up to 600 characters and a `lessons` array of one to ten
verified rules. Each rule uses the same fields as `learn`. Include
`"exception": null` when none applies. The CLI sends the assembled text
to D1. Anyone with project access can read these fields. Exclude transcripts,
credentials and private paths.

```sh
python review.py --cloud sample publish-note note.json
python review.py --cloud sample notes
python review.py --cloud sample import-note ID --confirm FULL_FINGERPRINT
```

Inspect the text returned by `notes` before approving a note for the project. Publishing identical content is safe to retry. Import records approval in D1 and caches lessons for the selected project. New previews can use them without fetching notes again. Bank readers can retrieve the approved text across projects. Reimport skips duplicates and retired lessons. Publishing revised text creates a separate note. Retire outdated lessons for the project with `python review.py --cloud sample retire NUMBER`.
