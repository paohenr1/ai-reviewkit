# Contributing to AI ReviewKit

A useful bug report includes the command, Python version, expected result, and actual result. Use a small fictional input that reproduces the issue. Leave out API keys, review history, and real project files.

## Run the tests

From the repository root with Python 3.10 or newer, run the following command.

```sh
python -B -m unittest discover
```

Tests use temporary databases and simulated API responses. No API key or paid request is needed.

## Refresh Windows dependencies

After changing the MCP version in `requirements.in`, regenerate the Windows pins on Windows with `uv pip compile --python-version 3.14 --no-annotate --no-header requirements.in -o requirements.txt`. Verify the install in a clean checkout with `./install.ps1 -SkipCodex`. Run the [Worker tests](worker/README.md) for changes to reservations, pricing or shared history.

## Where to make a change

- [review.py](review.py) handles commands, local history, spending approval, and verification.
- [reviewkit_router.py](reviewkit_router.py) owns model selection, Jev classification and token rates. Keep rates aligned with [worker/worker.ts](worker/worker.ts) and check routing with [test_router.py](test_router.py).
- [engine.py](engine.py) selects sources, builds requests, calculates reservations and checks responses.
- [test_review.py](test_review.py) exercises the workflow with synthetic inputs.

Fork the repository and open a pull request with one focused change. Describe the behavior a user will see and how you tested it. For a bug fix, add a test that reproduces the failure before the change. For a new command, include an offline example in the README.

## Test the local MCP server

With uv installed, run the following from the checkout. The first run downloads the SDK. The test launches local stdio sessions with temporary files and history. It checks that two checkouts can inspect the same preview, changed files invalidate the preview, and a different project cannot retrieve it.

```sh
uv run --isolated --no-project --with mcp==1.30.0 python -B check_mcp.py
```
