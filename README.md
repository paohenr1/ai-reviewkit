# AI ReviewKit

Estimate what a coding task could cost before sending it. ReviewKit is an
open-source MCP server and Python CLI for model routing, cost previews and
optional memory. Connect a coding agent or use the Python router on its own.

**[Install](#install)** · [Try it offline](#try-it-offline) · [Watch the 45-second demo](examples/offline-demo.gif) · [Compare measured costs](RESEARCH.md)

[User guide](GUIDE.md) · [Codex plugin](PLUGIN.md) · [Data handling](SECURITY.md) · [Contributing](CONTRIBUTING.md)

## Install

With [uv](https://docs.astral.sh/uv/getting-started/installation/), Git and
the Codex CLI installed, run this in a trusted project folder.

```sh
uv run --no-project https://raw.githubusercontent.com/paohenr1/ai-reviewkit/main/install.py
```

The [installer](install.py) runs from GitHub main. It installs the CLI and
adds a global Codex connection that can read this folder. Start a new Codex
session to use it. Paid delegation, memory, hooks and cloud sync stay off.

**CLI only** (no Codex required)

```sh
uv tool install git+https://github.com/paohenr1/ai-reviewkit.git
```

Check either install with `ai-reviewkit route --task "Estimate a refactor"`.
Expect `"alias": "sol"`. See [setup, upgrades and removal](GUIDE.md#install-with-uv).

## Try it offline

Use Git and Python 3.10 or newer. These examples use the standard library
and make no API calls. Run the scripts from the checkout. The similarly
named package on PyPI belongs to another project.

```sh
git clone https://github.com/paohenr1/ai-reviewkit.git
cd ai-reviewkit
python review.py route --task "Estimate a refactor" --input-tokens 1000 --output-tokens 100
```

Look for `"alias": "sol"` and `"estimated_usd": 0.003`. Standard mode uses a
fixed model. The $0.003 estimate uses the [bundled rates](reviewkit_router.py).
This command spends nothing, reads no project files and creates no history.

Next, preview a review of a fictional earnings report.

```sh
python review.py finance --task "Does the reported revenue support the growth claim?" --answer examples/answer.json examples/earnings.txt
```

The answer claims 20% growth. The source shows $100 million rising to
$110 million, a 10% increase. The preview saves a local request for inspection.
Expect `status` to be `pending` and `api_requests` to be zero. To see exactly
what would be sent, replace `ID` with the returned `id` in `python review.py payload ID`.

## Choose a workflow

| Goal | Getting started |
| --- | --- |
| Choose a model in your application | [Import the Python router](GUIDE.md#reuse-the-router-in-python) or [select a mode](GUIDE.md#choose-a-mode). |
| Delegate an investigation or code review | [Connect an MCP client](GUIDE.md#delegate-through-mcp). Your agent chooses the files, applies changes and runs tests. |
| Remember a verified fix | [Enable memory](GUIDE.md#optional-learning). Save the decision and an independent observation. Recall ranks relevant lessons for later tasks. |
| Use Codex on Windows | [Install a local connection](GUIDE.md#install-on-windows) or [build the plugin](PLUGIN.md). Hooks are optional. |
| Share lessons and a budget across devices | [Deploy your own Cloudflare Worker and D1 database](worker/README.md). |

## Before spending or sharing data

- **CLI.** Inspect the payload and the model ID before [approving a paid request](GUIDE.md#send-a-paid-request). Check model access and rates with your provider.
- **MCP.** A local connection can preview requests. Enabling cloud delegation allows the agent to spend under the shared budget. Optional TypeSafe classification is billed separately.
- **Memory.** Memory is off by default. In a shared bank, a verified lesson from one project can reach another project's model. Keep sensitive details out of lessons. Read [what leaves your device](SECURITY.md) before connecting projects.

## Evaluate the results

Compare two sets of six synthetic edits without credentials.

```sh
python -B benchmark.py --report examples/routing-pilot.jsonl
python -B benchmark.py --report examples/routing-multifile.jsonl
```

All three measured policies passed every check in both sets. Jev routing
cost less than the default for the single-file tasks and more for the
multi-file tasks. See [methods and limitations](RESEARCH.md) before
extrapolating to your workload.

## Get help

Ask a [setup question](https://github.com/paohenr1/ai-reviewkit/discussions)
or [report a reproducible bug](https://github.com/paohenr1/ai-reviewkit/issues/new/choose).
Use a fictional example and leave out keys, project files and logs.
Report sensitive issues [privately](SECURITY.md).

[MIT License](LICENSE) · Henry Pao
