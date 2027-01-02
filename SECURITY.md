# Security and data handling

## Report a security issue

Use [private vulnerability reporting](https://github.com/paohenr1/infertrim/security/advisories/new)
when available. If the form is unavailable, ask the maintainer for a private
channel without describing the issue publicly. Include the affected revision,
a minimal synthetic example and the impact. Never include active credentials,
customer data, review exports or raw logs.

If a credential was exposed, revoke it at its issuer before cleaning up files.
For a compromised device, remove its project grants and bank access in the [Worker database](worker/README.md#operations).
Removing a file from a branch leaves earlier copies in Git history.

## Provider keys

Use `infertrim key openai` or `infertrim key typesafe` in a private terminal.
These commands store plaintext credentials under your InferTrim home. Protect
that folder and exclude it from repositories and shared drives. See [key
precedence](GUIDE.md#keys-and-reports). Restart existing clients after changing
their configuration. Paid delegation grants an agent access to the configured
budget and selected files inside the trusted project.

## What leaves your device

| Feature | Data boundary |
| --- | --- |
| Offline pricing | Uses token counts or reads explicitly selected files for a local estimate. Neither path sends data or writes history. |
| Local MCP budget | Tracks estimated OpenAI charges and outstanding holds in the local history database. Paid requests still send data to OpenAI. |
| Local preview | Saves the request locally. Use `payload ID` or MCP `inspect` to review the contents before submission. |
| OpenAI submission | Sends the selected context, task, instructions and any included lessons or checks. MCP development tasks default to background processing with temporary provider storage. Set `background=false` to opt out of background processing. |
| Prompt caching | On repeated requests, InferTrim may ask OpenAI to cache the instructions and selected sources. This is independent of background processing. The [cache decision](GUIDE.md#reuse-and-prompt-costs) uses local history. |
| TypeSafe routing | Sends your task and a routing question to TypeSafe. For development, the question includes the action and model rates. Optional lesson selection also sends candidate guidance. Avoid pasting sensitive code into the task. |
| Shared Worker | Stores accounting records and project history in D1. Findings can quote source material. Lesson verification includes an evidence summary. Devices with bank access can retrieve verified guidance across projects. |
| Codex hooks | A user-level listener receives events even outside trusted projects. It checks the working directory locally before reading memory. Review the [hook scope](GUIDE.md#optional-codex-reminders) before enabling it. |

## Keep project data private

1. Review which folders you trust in Codex. Inspect selected files for secrets and
   personal information. Treat model output and recalled text as suggestions
   that need verification before use.
2. Keep provider keys, device tokens, SQLite databases, generated plugin
   configurations, exported notes and private benchmarks out of Git.
   Check staged changes before pushing. Use fictional inputs in issues and tests.
3. Share a lesson bank only among projects permitted to exchange guidance.
   For separate trust boundaries, use separate deployments or local memory.
4. Check [local cleanup rules](GUIDE.md#local-evidence-cleanup) before relying
   on retention limits. Local cleanup does not remove cloud records, provider
   copies, exports or backups.

## Maintainer release checks

Review changes to workflows, dependencies and deployment scripts before merging.
Only the upstream repository deploys from `main`. Its production environment
holds a Worker-scoped token. Pull requests run tests without that credential.
Review historical logs and repository visibility settings before publishing.
Follow the [deployment guide](worker/README.md#production-releases) for binding checks.
