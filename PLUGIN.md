# InferTrim for Codex

InferTrim can remember a project decision, show it again when a similar question comes up, and track whether it helped. It can also preview a review of files you select. You decide what to verify and what to change.

## Try these prompts

- Show me what InferTrim has learned in this project over the last week.
- Preview a review of the files I changed. Do not spend money.
- We verified that two half cents add up to one cent. Save our rule to round the invoice after adding the lines.

A proposed lesson stays out of recall until you supply supporting evidence. The caller is responsible for checking the evidence. The plugin does not independently verify a factual claim.

## Build the companion

Use the [one-time Codex setup](GUIDE.md) for the server and optional hooks.
The companion adds two skills and shares that connection across trusted
workspaces. Build it in a new directory and keep it in place while installed.

```powershell
python -B build_plugin.py ./local-market
```

## Install

```powershell
codex plugin marketplace add ./local-market
codex plugin add infertrim@infertrim-local
```

Start a fresh Codex session. Review any new global hooks in Settings > Hooks.
The listener checks workspace trust before opening memory.

Try the get-started skill and ask for the memory report. The infertrim-delegate skill guides investigations, reviews and feedback. A free preview estimates a reservation. It does not return a paid model's opinion.

## Update or remove

```powershell
codex plugin remove infertrim@infertrim-local
codex plugin marketplace remove infertrim-local
```

This preserves the separate InferTrim ledger and any pre-existing servers. To update, rebuild in a new empty directory and install from that directory. For a clean installation check run `python -B check_plugin.py` with the MCP dependencies installed. It uses a disposable Codex profile and may trigger the CLI's normal background service checks.
