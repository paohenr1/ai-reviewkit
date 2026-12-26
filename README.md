# AI ReviewKit

ReviewKit helps coding agents choose a model, estimate API costs and reuse
verified lessons. Use it from the command line, import the Python router or
connect an agent through the Model Context Protocol (MCP).

[User guide](GUIDE.md) · [Codex plugin](PLUGIN.md) · [Data handling](SECURITY.md) · [Contributing](CONTRIBUTING.md)

## Try it offline

Use Git and Python 3.10 or newer. These examples use the standard library
and make no API calls. Run the scripts from the checkout. The similarly
named package on PyPI belongs to another project.

```sh
git clone https://github.com/paohenr1/ai-reviewkit.git
cd ai-reviewkit
python review.py route --task "Estimate a refactor" --input-tokens 1000 --output-tokens 100
```

The default standard mode selects Sol. With the [bundled rates](reviewkit_router.py),
the estimate is $0.003. Routing alone reads no project files and creates no history.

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

Replay a saved synthetic comparison without credentials.

```sh
python -B benchmark.py --report examples/routing-pilot.jsonl
```

Compare cost per successful task alongside failures and retries. The
[research notes](RESEARCH.md) describe the sample sizes and limitations.
Savings depend on your workload and the cost of checking the answer.

[MIT License](LICENSE) · Henry Pao
