# ReviewKit for Codex

ReviewKit can remember a project decision, show it again when a similar question comes up, and track whether it helped. It can also preview a review of files you select. You decide what to verify and what to change.

## Try these prompts

- Show me what ReviewKit has learned in this project over the last week.
- Preview a review of the files I changed. Do not spend money.
- We verified that two half cents add up to one cent. Save our rule to round the invoice after adding the lines.

A proposed lesson stays out of recall until you supply supporting evidence. The caller is responsible for checking the evidence. The plugin does not independently verify a factual claim.

## Choose one setup

Use Codex CLI and Python 3.14 on Windows. Run the commands from this folder. Keep the marketplace folder in place while the plugin is installed.

### Existing ReviewKit users

Keep existing connections, project permissions, spending limits and global hooks. This package adds two skills and registers no additional servers or hooks.

```powershell
python -B build_plugin.py ./local-market
```

If you already have a built marketplace, skip the build command. Continue with installation below.

### Fresh computer

Clone the repository into a permanent folder and open PowerShell there. Install the pinned dependencies in a virtual environment. This step needs access to the Python package index. Replace the example paths with existing project folders. Each ID must start with a lowercase letter and contain only lowercase letters, digits and hyphens (64 characters maximum). Include all projects in one build.

```powershell
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt
./.venv/Scripts/python.exe -B build_plugin.py ./local-market --project books C:/work/books --project weather C:/work/weather
```

This build registers one local server per project and one listener with three hooks. It needs no API key. Paid execution, cloud synchronization and paid routing are disabled. Keep the source folder and Python environment in place. The generated marketplace uses absolute paths specific to this machine. Do not distribute it.

## Install

```powershell
codex plugin marketplace add ./local-market
codex plugin add reviewkit@reviewkit-local
```

Start a fresh Codex session. For fresh installations, review the three plugin entries in Settings > Hooks. Hooks receive events across the user account locally. The listener checks the registered folder before opening memory. Parent directories and nested repositories are outside the registration. Review the project and its files before allowing access. The server can read supported files within its root.

Try the get-started skill and ask for the memory report. The reviewkit-delegate skill guides investigations, reviews and feedback. A free preview estimates a reservation. It does not return a paid model's opinion.

## Update or remove

```powershell
codex plugin remove reviewkit@reviewkit-local
codex plugin marketplace remove reviewkit-local
```

This preserves the separate ReviewKit ledger and any pre-existing servers. To update, rebuild in a new empty directory and install from that directory. Keep project IDs stable to retain project history. For a clean installation check run `python -B check_plugin.py` with the MCP dependencies installed. It uses a disposable Codex profile and may trigger the CLI's normal background service checks.
