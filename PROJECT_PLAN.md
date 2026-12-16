# AI ReviewKit project plan

Updated December 16, 2026 · [Usage guide](README.md) · [Worker setup](worker/README.md)

## Goal

Reduce the cost of useful AI work without missing important findings. A developer
should be able to ask for a model recommendation, run a review or request a
development proposal through one MCP server. Project memory is optional.
Everyday work should continue when the computer holding the original evidence
is offline.

Measure progress by cost per completed task and the important issues caught or
missed on the same examples. Count classification, retrieval, cache writes,
storage and retries. Report model work avoided through local reuse separately.
Keep development and review spend separate.

## What works today

The baseline is Git commit `543d52e`. These entries describe repository capabilities.
Confirm the deployed Worker version before relying on shared features.

| Area | Implemented |
| --- | --- |
| Review and development | CLI and MCP previews for code, project and finance reviews. Development can investigate, design or propose implementation changes. Paid submission requires approval. |
| Routing | Fixed model choices, manual selection and optional paid Jev classification with distinct review and development policies. |
| Cost controls | Preview estimates, spending limits, local reuse of identical completed reviews, optional prompt caching and usage reporting. The cache layout has been audited. Realized savings still need measurement. |
| Findings | Source quote checks, decision history and a verification round for accepted fixes within a review. |
| Memory | Local history, verified lessons, project-specific checks, source-linked curation and optional offline similarity matching within an import. |
| Cross-device use | Optional Cloudflare Worker for shared budgets, history, reports, private archives and selected notes. Local result caches stay on each device. |

**Implemented locally, awaiting publication.** Standalone `route` is available
through Python, the CLI and MCP without opening a project database. It uses
ReviewKit's existing selection and pricing rules. The 57 Python tests, MCP
checks and Worker tests passed locally. Publish the changes and verify the
tool on a second device before marking the rollout complete.

**Research completed.** Private retrieval pilots compared keyword search,
OpenAI Vector Stores, direct embeddings and Cloudflare Vectorize. The pilot
data stays private. Shared vector retrieval remains an open decision.

## Proposed work, in order

### 1. Show what each pull request review covered

Generate a coverage receipt without another model call. Record the base and
head revisions. Compare the available PR inventory with the files and hunks
actually supplied. List exclusions, truncation and fetch failures. Mark the
inventory unknown for a pasted diff without a trustworthy file list.

**Done when** full, partial and unknown coverage have tests. A partial or
unknown review with no findings says “No findings in the supplied evidence.”
Reusing an identical model result still produces a receipt for the current
revisions. Keep the receipt separate from the input fingerprint.

### 2. Measure savings and improve retrieval

- Compare repeated paid requests with and without prompt caching. Include the
  first write, count actual hits and isolate local reuse.
- Compare blind reviews, keyword checks, embeddings and hybrid retrieval on
  the same held-out cases. Include questions where no lesson applies.
- Record relevant checks found, irrelevant checks added, missed findings,
  latency and total cost. Publish a reproducible summary using safe examples.

**Done when** the comparison shows which approach to use by default and when
the extra retrieval work pays for itself.

### 3. Make verified memory available across computers

Test a fresh device with the original machine offline. Start with shared
notes and archives. If step 2 justifies a vector index, index only approved
project material and retain source references. Define what evidence needs
to be kept and how to retire it before expanding ingestion.

**Done when** a second device can retrieve a relevant approved check, exclude
another project's checks and stop using retired material.

### 4. Track findings across revisions

Assign stable finding IDs. Use the coverage receipt to distinguish new,
still open, addressed, reappeared and unverified findings.

**Done when** skipping a file cannot close a finding, and a regression can
be linked to the original issue after a verified fix.

### 5. Reduce manual lesson processing

Let MCP draft a concise lesson from verified outcomes, link it to evidence
and flag likely duplicates. Keep activation explicit and project-scoped.

**Done when** a project can use the normal review workflow without a separate
extraction script. Reprocessing the same evidence creates no duplicate lessons.

## Options to evaluate later

### Evaluate CheaperInference as an optional provider

Keep direct OpenAI access as the default. Before adding [CheaperInference](https://www.cheaperinference.com/),
check its data retention terms and support for structured outputs and prompt caching.
Compare both providers on the same public or synthetic reviews using the same model.
Measure cost per completed review, including cache writes and retries, alongside
latency and finding quality. Treat advertised discounts as estimates until verified.

### Other open decisions

- **Patch previews.** Check that the source still matches before presenting a
  patch. Require separate approval to apply changes or post a PR comment.
- **Fine-tuning.** Revisit only if evaluations show recurring errors that
  prompts and retrieval cannot address. Confirm data rights and compare
  training and operating costs against the existing workflow.
