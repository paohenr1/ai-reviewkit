# AI ReviewKit

AI ReviewKit checks code, project plans and financial claims against files you select. Preview exactly what a model would receive, set a spending limit, then decide whether to submit. Each finding includes a source quote, its impact and a proposed correction.

The CLI checks that each quote appears in the supplied text. You still need to verify the interpretation and run any suggested tests. ReviewKit leaves your source files unchanged.

See the [project plan](PROJECT_PLAN.md) for current capabilities, next steps and open decisions.

## Try a review offline

Use Python 3.10 or newer from the root of this checkout. The CLI uses the standard library. You can preview requests and run tests without an API key. Run the scripts directly. The package named `reviewkit` on PyPI is a different project.

Try the fictional earnings example. The answer claims revenue grew 20%. The source reports an increase from $100 million to $110 million. That's 10% growth.

```sh
python review.py finance --task "Does the reported revenue support the growth claim?" --answer examples/answer.json examples/earnings.txt
```

The JSON preview includes an `id`, a `confirm` fingerprint, and a cost estimate in `pending_reserve_usd`. Check that `status` is `pending` and `api_requests` is zero. A pending preview contains no verdict. The `max_output_tokens` allowance covers reasoning and visible output together. New requests allow 16,384 tokens for Luna and Terra, 24,576 for Sol and 32,768 for Astra. Existing previews keep their original allowance. Larger allowances increase the maximum reservation. Recorded costs use actual token usage. Update the shared Worker before submitting new previews so it can reserve the requested allowance. A completed matching review can return its saved result with `reused=true`.

Replace `ID` with the returned ID to inspect the source, question, and model instructions.

```sh
python review.py payload ID
python review.py history
```

## Install on Windows

The CLI example above needs only Python. For a Codex connection, install Git, Python 3.14, PowerShell 7 and the Codex CLI. Run these commands on each computer with repository access.

```powershell
git clone https://github.com/paohenr1/ai-reviewkit.git
Set-Location ai-reviewkit
./install.ps1
```

The installer creates a local Python environment, installs pinned dependencies, runs offline checks and registers a stdio server named `ai-reviewkit`. Start a new Codex session and look for the `preview` tool. The server can read supported files in the checkout. Keep sensitive files outside that directory. For other projects you can use the CLI with `--project` or configure a separate MCP root.

Use `./install.ps1 -SkipCodex` for tests without registration. To register a shared project, first follow the [shared ledger setup](worker/README.md), then run `./install.ps1 -ProjectId sample -Cloud` with your authorized project name. Existing connections keep their settings. Use a different project ID for a second connection.

### Keep computers in sync

Run these commands from the checkout. Compare the installed commit on each machine.

```powershell
./update.ps1 -Check
./update.ps1
```

The first command fetches the current main branch and displays the installed and available commits. The second applies a fast-forward update, refreshes the local environment and repeats the checks. It stops on local changes or divergent history. If checks fail after the update, the new files remain on disk. Fix the reported issue and run `./install.ps1 -SkipCodex` before reconnecting.

Configure credentials on each device. Git does not synchronize API keys, device credentials, local history or review inputs. Keep private documents outside the checkout and use a separate device credential for each installation.

## Choose a model without a review

Use `route` for a recommendation without source files, memory, history or
OpenAI execution. The standard mode below returns Sol and an uncached
estimate of $0.003. Omit both counts for a null estimate.

```sh
python review.py route --task "Estimate a refactor" --input-tokens 1000 --output-tokens 100
```

The MCP tool `route` takes the same arguments with underscores. Fixed modes
use the selected model regardless of wording. Intelligent mode requires
`--mode intelligent --approve-jev` for one paid TypeSafe classification.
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

## Choose a mode

| Mode | Selection | Network use during preview |
| --- | --- | --- |
| `economy` | Terra | None |
| `standard` (default) | Sol | None |
| `deep` | Astra | None |
| `intelligent` (experimental) | Jev classifies the task. Simple development work can use Terra. Direct lookups use Luna, bounded work uses Sol and complex tasks use Astra. | One paid TypeSafe request with explicit approval |

```sh
python review.py project --mode deep --task "Check the rollout plan for missing steps" README.md
```

Use `--model luna` for a manual GPT-6 Luna review of focused tasks. Shared runs require a Worker version that accepts Luna.

Choose a mode or use `--model` to select an alias directly. Verification reuses the approved model. To request Astra for a difficult task, select `deep`.

## Preview through MCP

The optional local MCP server supports three offline modes and opt-in intelligent routing. `preview` builds a request, `history` lists project summaries, and `payload` returns the full request to the connected client. Only use intelligent mode after approval for one paid TypeSafe classification of the task text. Set both `mode="intelligent"` and `approve_jev=true`. By default the server cannot submit OpenAI requests. Only connect a trusted client. It can select supported files under the configured root and read their contents through `payload`.

To try the bundled example, configure a stdio client to launch this command from the checkout with [uv](https://docs.astral.sh/uv/) installed. The first launch downloads the Python MCP SDK.

```sh
uv run --isolated --no-project --with mcp==1.30.0 python -B review_mcp.py --root examples --project-id earnings-demo
```

The process waits for an MCP client on standard input. If the client starts elsewhere, use absolute paths for the script and directory. Call `preview` with these arguments.

```json
{
  "role": "finance",
  "task": "Does the reported revenue support the growth claim?",
  "files": ["earnings.txt"],
  "answer": "answer.json"
}
```

Call `payload` with the returned `id` to inspect the request. For real projects, choose a separate ID for each project. Two checkouts with the same ID and local database share MCP history. The project ID groups records and offers no authentication. The server communicates over standard input and output. Use the same root and history directory with `python review.py --project PATH --mcp-project ID payload REVIEW_ID`. For a server started with `--cloud`, use `--cloud ID` instead of `--mcp-project ID`. Inspect the payload, then use the same flags for CLI submission. Earlier MCP-only records remain accessible through local history.

## Reuse and prompt costs

An identical completed first-round review in the same local project returns `reused=true` with its original ID, findings, historical spending and zero new cost. The current payload including source contents, task, model, lessons and options must match. Intelligent mode checks the routing policy before reuse. Supply all relevant dependencies. Changed evidence requires another review. Use `--fresh` (MCP `fresh=true`) for a deliberately independent repeat. Shared usage and history do not copy the local result cache between machines.

For development, use `develop --action investigate|design|implement` or MCP `preview` with `role="develop"` and the corresponding `action`. Inspect the preview and submit through the CLI or the optional development tool. Each action is independent. Supply relevant prior conclusions in the task if needed. Only implementation can propose edits. Each replacement references a unique, non-overlapping fragment of a supplied file. Include the relevant test files. Inspect proposals locally before applying them and run your own checks. ReviewKit never writes or executes the proposed edits. Missing evidence can yield a proposal with no edits.

Shared development requires the updated Worker. It records the action and accounting metadata. The proposal stays in local history. Development has no finding decisions or verification round. Use a separate code review for applied changes.

For multiple questions about the same sources, add `--cache` (MCP `cache=true`) to each preview. New cached previews place one breakpoint after the instructions and sources. The question, lessons and prior findings follow it. Keep the model, role and source contents fixed across related requests. Changes to lessons still require a new preview. Existing previews retain their original layout. Leave caching off for one-off reviews. A write costs extra and a hit depends on provider eligibility, prefix length, timing and routing. Previews keep the full conservative reservation. Local history shows input, output, read and write tokens and estimated net savings against uncached input in `usage.cache_savings_usd`. Negative savings mean writes cost more than reads saved. Estimates use the default 30-minute write rate and exclude TypeSafe. See [OpenAI pricing](https://developers.openai.com/api/docs/pricing).

When comparing cache costs, include the first write. Inspect
`usage.cached_tokens` for actual hits and sum `usage.cache_savings_usd`
over distinct paid runs. A locally reused result has no new API cost.
Switching from development to code review changes instructions and schema,
so plan for a new prefix. See [OpenAI prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching).

## Send a paid request

To enable paid development requests, start the trusted MCP server with `--allow-development`. This grants the connected client the ability to spend. Enable it only for clients that obtain your approval before submitting. With `--cloud`, use a Worker that supports development and the shared spending limit. Without `--cloud`, only the per-request limit applies.

1. Call `preview` with `role="develop"` and the desired action. If it returns a saved proposal, no submission is needed.
2. Inspect `payload` for that ID and approve the selected content and maximum spend.
3. Call `run_development` with the preview's `id`, full `confirm` fingerprint and `approve_usd` as a decimal string such as `"1.00"`. The tool returns the local proposal. Changes to inputs require another preview. If settlement fails, use the CLI sync procedure instead of resubmitting.

Only CLI `run` and the opt-in MCP `run_development` submit generation requests to OpenAI. Inspect `payload ID` first. Remove credentials, personal data, and anything you lack permission to share. The file filters cannot catch every sensitive value.

1. Check the model ID in the payload against your account's available models. To switch, create a new preview with `--model luna`, `--model terra`, `--model sol`, or `--model astra`. Check the configured rates in [reviewkit_router.py](reviewkit_router.py) against [OpenAI pricing](https://developers.openai.com/api/docs/pricing).
2. Create a private `.env.local` next to `review.py` containing one unquoted assignment, `OPENAI_API_KEY=your-key-here`. Replace the placeholder with your key. Blank lines and full lines starting with `#` are allowed. The CLI ignores shell credentials.
3. Replace `ID`, `FINGERPRINT`, and `LIMIT` below with the preview ID, its `confirm` value, and the total USD amount you approve for this review, including verification.

```sh
python review.py run ID --confirm FINGERPRINT --approve-usd LIMIT
```

The CLI compares estimated spending plus the next reservation to your limit for this ID. Actual charges depend on provider pricing and usage. The limit applies separately to each review. If inputs change, inspect a fresh preview before spending.

### Recover a disconnected request

New development previews use background mode. Other reviews can opt in with
`--background`. Check `background` in the preview before approval. ReviewKit keeps
`store: false`, but [OpenAI temporarily stores background data](https://developers.openai.com/api/docs/guides/your-data)
for roughly ten minutes with the default completion window. Use `--no-background`
or set `background=false` in the MCP preview to use foreground mode. Existing
previews keep their original settings.

ReviewKit saves the response ID before polling. It retries interrupted reads,
never the submission. If the result is still pending after a short polling window,
use the review ID in the returned `resume` field promptly. Use the original device,
project, files and options, including `--cloud PROJECT` for shared work.

```sh
python review.py resume ID
```

For MCP development use `resume_development(id=ID)`. A completed result can be
read again without a new charge. If shared settlement fails after completion,
use `sync ID` on the submitting device.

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

AI ReviewKit stores history in `~/.local-review/history.sqlite3`. Set `REVIEW_HOME` to choose another directory. Projects are grouped by resolved directory path. Keep the database private. It can include filenames, questions, decisions, and source excerpts.

After a completed review, save a rule you have verified with `python review.py lesson ID "Rule" --basis test --evidence "Test and observed result"`. Choose `test`, `independent`, or `user` according to how you checked the rule. AI ReviewKit records your evidence without running the test.

The next request includes up to ten recent active lessons in its domain. Code and project reviews share the engineering domain. Finance is separate. Use `--shared` only for lessons safe to include in other projects' requests. Inspect lessons with `python review.py lessons` and retire one from its original project with `python review.py retire NUMBER`.

## Use verified checks in a review

Activation is explicit per project and device. Import and download alone leave
guidance off. For an offline example, run the following in this checkout.
Use the SHA-256 printed by the first command.

```sh
python review.py memory import examples/cases.json
python review.py memory enable SHA256_FROM_PREVIEW --file examples/cases.json
python review.py memory status
python review.py code review.py --task "Check closing price units"
python review.py code review.py --task "Check closing price units" --blind
python review.py memory disable
```

For shared reviews, use the same project slug as the reviewer. Activation
downloads the selected archives, verifies their digests and embedded evidence, and saves a
local index in the history database. A local MCP project uses
`--mcp-project ID` with the offline file commands instead.

```sh
python review.py --cloud sample memory collections
python review.py --cloud sample memory enable FIRST_SHA256 SECOND_SHA256 --semantic
python review.py --cloud sample memory status
```

Specify one or more shared collection digests together. Each activation
replaces the whole selection on that device. Matching IDs with identical
records count once. A conflicting ID or a failed download leaves the
previous index intact. The status lists contributing archives. For multiple
archives, the overall digest identifies the selection and cannot be used to
download an individual archive.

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
At most three distinct archive checks
fit within 1,200 bytes of JSON, in addition to separately saved lessons.
Only the check text enters the review request. Keep it free of private data
and expected answers. No archive retrieval occurs during a preview.

In intelligent mode, Jev sees the task description and, for development, the action. After classification,
a keyword match for a scope or architecture case raises the minimum to deep. Other keyword matches
raise the minimum to bounded. The original classification and effective reason
remain visible. Explicit model choices and fixed modes are unchanged. A change
to selected cases or their collection prevents reuse of the old result and
requires a new preview. Activate a replacement digest to change collections.
Disable a shared index with `python review.py --cloud sample memory disable`.
Removing remote access does not delete a previously downloaded local index.

Use `--blind` or MCP `blind=true` for a fresh first round without archive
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

For `develop`, intelligent routing sends the task description and selected action to Jev. Source files and saved lessons stay out of that request. Documentation edits and lookups use Luna. Simple tests and explicit condition changes use Terra. Bug fixes and refactoring within a workflow use Sol. Financial qualification, conflicting evidence, irreversible storage changes and cross-system design call for Astra. Use a fixed model to bypass Jev. A preview never automatically escalates a failed submission or pays for a retry.

Jev estimates the reasoning a task needs from its description. You can require a specific level of review. Set `--review-type qualification` for financial qualification or accounting logic and `--review-type architecture` for architectural or cross-system proof. Both select Astra even when Jev returns a simpler classification. For other financial work use `--review-type financial` (automatic for the finance command). Confidence below 0.50 then selects Astra. This is a provisional threshold. Routine tasks follow the classifier subject to any enabled historical minimum. Fixed modes and direct model choices stay unchanged.

MCP uses `review_type` with the same three values. Inspect `routing.scope`, `confidence`, `effective_scope`, `reason` and the selected reviewer before approving a run. A new review type or routing policy invalidates completed-result reuse. Older pending requests and verification rounds keep their original model.

Run `python review.py check-jev` to validate the format of `.env.typesafe.local` beside `review.py`. Use one unquoted `TYPESAFE_API_KEY` assignment. Blank lines and full lines starting with `#` are allowed. The check runs offline and cannot confirm account access. To enable routing for one preview, combine `--mode intelligent` with `--approve-jev` on the CLI.

Read the task text before approving. The CLI sends it with a fixed classification question to TypeSafe. File contents, paths and lessons stay out of that request unless you include them in the task. Each new intelligent preview can incur a separate TypeSafe charge outside the OpenAI review ceiling. The preview records the scope, confidence, model and input token count in `routing`. The CLI records each routing attempt before the call. If the process stops, a round-zero entry can remain in `routing_in_flight`, `routing_uncertain` or `routed` (classification finished before the preview was saved). Inspect the record and check TypeSafe usage before retrying. A new approval can incur another charge. Choose an offline mode to continue without TypeSafe.

## Reuse the router in Python

Place [reviewkit_router.py](reviewkit_router.py) on your Python 3.10+ import path. This example runs offline with the standard library.

```python
from reviewkit_router import route, ScopePolicy, select_model

decision = route("Estimate a refactor", tokens=(1000, 100))
print(decision["model"], decision["estimated_usd"])

# An application can limit complex tasks to Sol.
policy = ScopePolicy(deep="sol")
assert select_model("intelligent", scope="deep", policy=policy) == "sol"
```

Fixed modes (`economy`, `standard`, `deep`) work without a scope. For intelligent routing, supply `lookup`, `local`, `bounded`, or `deep`. Both classified and explicit deep reviews default to Astra.

If you want Jev to assign the scope, call `classify(task, api_key=key)` from the same module after approval and pass the decision and optional review type to `review_route`. This sends the task and classification question to TypeSafe and can incur a charge. The calling application manages credentials, approvals, budget reservations, model requests and history. Importing the router alone does not connect an app to the shared budget.

## Search local review cases

Use a private collection for findings and their supporting records. The CLI stores
these separately in `memory.sqlite3` under `REVIEW_HOME` (default `~/.local-review`).
The resolved project directory determines which records you see. The local commands below
work offline and never add cases to model prompts, active lessons or cloud history.

### Preview a journal or collection

Run `python review.py --project . memory preview REVIEWS.md --history HISTORY.md`
or call the MCP tool `memory_import` with `{"file":"REVIEWS.md","history":"HISTORY.md"}`.
Both only preview. Use project-relative files and omit history for a standalone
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
Use `--offset` and `--limit` (MCP `offset` and `limit`, maximum 25) for excerpts.
The estimate assumes four UTF-8 bytes per token for titles, components,
categories, findings and checks of candidates and eligible cases. Supply
`--usd-per-million` (MCP `usd_per_million`) for an illustrative cost.
No embedding, model call, upload or activation occurs.

To triage recurring issues, add `--consolidate` or set MCP `consolidate=true`.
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

Use `memory preview REVIEWS.md --distill` or MCP `memory_import` with
`distill=true`. Each draft links to its source section or case ID and the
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

Use `memory preview REVIEWS.md --semantic` or MCP `memory_import` with
`semantic=true` instead of `consolidate`. This compares only the remaining
singletons within one input. It returns reciprocal nearest pairs scoring at
least 0.80 cosine similarity. That threshold is a review heuristic. Similar
text can describe different fixes or opposite outcomes. Inspect the original
offsets before curating a lesson. The ordinary full-input cost estimate
does not represent a charge for local inference.

Install optional dependencies in the Python environment running ReviewKit
with `python -m pip install onnxruntime==1.32.0 tokenizers==0.23.3`.
From [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41)
save `tokenizer.json` and `onnx/model_quint8_avx2.onnx` directly under
`~/.cache/reviewkit/minilm/` and restart the MCP server. Both hashes are
checked locally. On Windows, the server loads the installed inference libraries
before starting its standard input reader to prevent an import hang.

Only excerpts are compared. Each field is capped at 480 characters, long
hexadecimal identifiers are removed, and the model reads up to 256 tokens
per entry. This preview recomputes the vectors in memory. It does not upload or save
the journal or vectors, or change active guidance.

### Curate source-linked lessons

Use the reviewing model or a human to write a proposed lesson. Send a list
to MCP `memory_curate` as `lessons`, or pipe the same JSON list to
`python review.py --project . memory curate`. Both preview locally.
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

## Archive a collection privately

An operator can enable a [private archive](worker/README.md) for selected devices.
Preview an explicit version 1 file offline. Inspect the file, including all
evidence text, before sharing it. The preview lists case summaries, the R2
object key, byte count, content digest and a separate confirmation bound to
the project and content. No referenced local paths are followed.

```sh
python review.py --cloud sample memory upload examples/cases.json
```

Only run the next commands against a configured Worker with permission to
share the collection. Substitute the two distinct values from the preview.

```sh
python review.py --cloud sample memory upload examples/cases.json --confirm CONFIRM_FROM_PREVIEW
python review.py --cloud sample memory collections
python review.py --cloud sample memory download SHA256_FROM_PREVIEW restored.json
python review.py memory import restored.json
```

The archive contains a compact, key-sorted UTF-8 representation of the full
collection. Existing archives and local cases are never overwritten. Download
verifies the digest and all embedded evidence before creating a new file.
Import is a separate local decision. A collection may include up to 100 cases,
8 MiB of JSON and 64 KiB of summary metadata. Split larger collections.
Sharing an archive does not enable automatic retrieval in model prompts.

## Share history through Cloudflare

The optional [Cloudflare Worker](worker/README.md) coordinates a shared OpenAI budget and review history between trusted computers. Commands without `--cloud` use local SQLite only. Adding `--cloud PROJECT` selects a separate project by slug. Existing local history stays on the device.

After connecting the device, replace `sample` with its authorized project. Keep the same flag for every command on a shared review.

```sh
python review.py --cloud sample budget
python review.py --cloud sample history
python review.py --cloud sample report
python review.py --cloud sample code --task "Check the approval flow" review.py
python review.py --cloud sample payload ID
```

Use the normal `run ID --confirm FINGERPRINT --approve-usd LIMIT` command with the same project flag and an approved limit. Before sending the local request to OpenAI, the CLI must obtain a D1 reservation. Each UTC month starts a new shared budget across projects. The budget counts estimated OpenAI costs and unresolved reservations for shared runs. Standalone and TypeSafe charges are separate.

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

Cloudflare receives model and review metadata, a request fingerprint, costs, findings including quoted excerpts and source labels, and the decision timeline. Raw input files, the task, model credentials, unsent previews and lessons stay on the computer. Model-generated findings can still contain sensitive content. Keep exports private. JSONL exports contain one versioned record per submitted review. They exclude grants and are not database backups.

Start the local MCP server with `--cloud --project-id sample` to add read-only `cloud_history`, `cloud_show` and `cloud_budget` tools. New shared previews use the CLI cloud project namespace in the local database. Paid development submissions require the CLI or explicit server opt-in. The Worker exposes an HTTP API for the CLI and local MCP server.

### Share a reviewed summary

Use a note for short, verified guidance that applies across a project's finance or engineering reviews. Use a private case archive when reviewers need checks selected for a specific task and you want to retain the underlying evidence. Both stay within the selected cloud project. Neither activates on another device automatically.

Importing a note adds its lessons to that device's local lesson list. Enabling an archive adds matching checks separately. Disabling the archive leaves imported lessons active. Retire those lessons individually if they become obsolete. Use `--blind` to exclude both sources for a benchmark.

Apply the updated Worker schema and deploy the matching Worker first. Notes are separate from paid reviews, budgets and review exports. Run these commands independently of answer generation. Nothing uploads automatically.

Create a UTF-8 JSON file with exactly four fields. Use `finance` or `engineering` for `domain`, a short `summary`, an `evidence` reference and a `lessons` array of up to ten verified statements. Limit each text field to 1,200 characters. Anyone with access to the shared project can read these fields. Exclude transcripts, credentials and private paths.

```sh
python review.py --cloud sample publish-note note.json
python review.py --cloud sample notes
python review.py --cloud sample import-note ID --confirm FULL_FINGERPRINT
```

Inspect the text returned by `notes` before importing on each device. Publishing identical content is safe to retry. Import adds lessons to the local cache for the selected cloud project and domain only. New previews can use them without fetching notes again. Existing local-only reviews and other projects are unaffected. Reimport skips duplicates and retired lessons. Publishing revised text creates a separate note. Retire outdated lessons on each device with `python review.py --cloud sample retire NUMBER`.

## Contributing

See [Contributing](CONTRIBUTING.md) for offline tests and example contributions.

[MIT License](LICENSE) · Henry Pao
