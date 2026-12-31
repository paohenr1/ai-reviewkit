# InferTrim

[![Awesome MCP Servers](https://mcpservers.org/badge.svg)](https://mcpservers.org/servers/paohenr1/infertrim)

Estimate API costs before your coding agent sends a request. InferTrim is an
open-source MCP server and Python CLI. Pick a model yourself or let Jev choose
one for each task. Shared spending limits and lesson memory are optional.

On [20 Python repairs](RESEARCH.md#twenty-python-repairs), Jev routing cut
estimated API spend by **80%** compared with always using Astra.
**One fewer repair passed.**

| Model selection | Estimated API total | Repairs passed |
| --- | ---: | ---: |
| Always Astra | $1.46 | 15/20 |
| Jev routing | $0.29 | 14/20 |

[![Illustrative routing between Luna and Sol as the coding task changes](examples/routing.gif)](examples/routing.mp4)

[Watch the 24-second demo with sound](examples/routing.mp4) · [Compare all four models and test conditions](RESEARCH.md#twenty-python-repairs)

[PyPI](https://pypi.org/project/infertrim/) · [User guide](GUIDE.md) · [Codex plugin](PLUGIN.md) · [Measured costs](RESEARCH.md) · [Data handling](SECURITY.md) · [Contributing](CONTRIBUTING.md)

## Install

Use [uv](https://docs.astral.sh/uv/getting-started/installation/) to install
the CLI and MCP server from PyPI. No Git checkout or API key is required.

```sh
uv tool install infertrim
```

## Try it offline

```sh
infertrim route --task "Estimate a refactor" --input-tokens 1000 --output-tokens 100
```

Expect `"alias": "sol"` and `"estimated_usd": 0.003`. This estimate uses the
[bundled rates](infertrim_router.py). It reads no project files, creates no
history and spends nothing. [Watch the offline demo](examples/offline-demo.gif).

## Choose who picks the model

Use `--model` to compare estimates offline.

```sh
infertrim route --model luna --task "Estimate a refactor" --input-tokens 1000 --output-tokens 100
```

Expect `"alias": "luna"` and `"estimated_usd": 0.00015`. The other choices are
`terra`, `sol` and `astra`.

When you ask an agent to delegate, name a model to bypass Jev. If you leave
the model out, a server with `--allow-jev` sends the task to TypeSafe for
paid selection. Other servers use Sol. See [model selection](GUIDE.md#choose-a-model-or-jev).

## Upgrade shared memory

InferTrim 0.4.0 removes lesson categories. If you sync lessons, [upgrade the
Worker and all clients together](GUIDE.md#upgrade-shared-memory) before resuming sync.

## Connect Codex

Run this command inside a trusted project folder with the Codex CLI installed.

```sh
infertrim setup
```

This registers a global Codex MCP server that can read files in that folder.
Start a new Codex session and ask it to use InferTrim to estimate a task.
Paid delegation, memory, hooks and cloud sync stay off by default.
See [one-command setup, upgrades and removal](GUIDE.md#install-with-uv).

## Connect another MCP client

For a client that supports local stdio servers, add this entry to its MCP
configuration. Replace the example path with a trusted project directory
and choose a unique project ID. The first launch downloads InferTrim from PyPI.

```json
{
  "mcpServers": {
    "infertrim": {
      "command": "uvx",
      "args": ["infertrim", "mcp", "--root", "/absolute/path/to/bookstore", "--project-id", "bookstore"]
    }
  }
}
```

Ask the agent to call `route` with 1,000 input tokens and 100 output tokens.
The default configuration needs no API key. See [MCP tools](GUIDE.md#delegate-through-mcp)
for permissions and optional services.

## Preview a sample review

With Git and Python 3.10 or newer, run the sample from a source checkout.

```sh
git clone https://github.com/paohenr1/infertrim.git
cd infertrim
python review.py finance --task "Does the reported revenue support the growth claim?" --answer examples/answer.json examples/earnings.txt
```

The answer claims 20% growth. The source shows $100 million rising to
$110 million, a 10% increase. The preview saves a local request for inspection.
Expect `status` to be `pending` and `api_requests` to be zero. To see exactly
what would be sent, replace `ID` with the returned `id` in `python review.py payload ID`.

## Choose a workflow

| Goal | Getting started |
| --- | --- |
| Choose a model in your application | [Import the Python router](GUIDE.md#reuse-the-router-in-python) or [choose a model or Jev](GUIDE.md#choose-a-model-or-jev). |
| Delegate an investigation or code review | [Connect an MCP client](GUIDE.md#delegate-through-mcp). Your agent chooses the files, applies changes and runs tests. |
| Remember a verified fix | [Enable memory](GUIDE.md#optional-learning). Save the decision and an independent observation. Recall ranks relevant lessons for later tasks. |
| Use Codex on Windows | [Install a local connection](GUIDE.md#install-on-windows) or [build the plugin](PLUGIN.md). Hooks are optional. |
| Share lessons and a budget across devices | [Deploy your own Cloudflare Worker and D1 database](worker/README.md). |

## Before spending or sharing data

- **CLI.** Inspect the payload and the model ID before [approving a paid request](GUIDE.md#send-a-paid-request). Check model access and rates with your provider.
- **MCP.** A local connection can preview requests. Enabling cloud delegation allows the agent to spend under the shared budget. Optional TypeSafe routing is billed separately.
- **Memory.** Memory is off by default. In a shared bank, a verified lesson from one project can reach another project's model. Keep sensitive details out of lessons. Read [what leaves your device](SECURITY.md) before connecting projects.

## Evaluate the results

See [how we evaluate InferTrim](RESEARCH.md) for first-pass success,
cost per successful task and cases where memory increased spending.

## Get help

Ask a [setup question](https://github.com/paohenr1/infertrim/discussions)
or [report a reproducible bug](https://github.com/paohenr1/infertrim/issues/new/choose).
Use a fictional example and leave out keys, project files and logs.
Report sensitive issues [privately](SECURITY.md).

[MIT License](LICENSE) · Henry Pao
