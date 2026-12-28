# PatchLens

[![Checks](https://github.com/aditya-87/patchlens/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/aditya-87/patchlens/actions/workflows/checks.yml)
[![Container smoke test](https://github.com/aditya-87/patchlens/actions/workflows/container.yml/badge.svg?branch=main)](https://github.com/aditya-87/patchlens/actions/workflows/container.yml)
[![Release v0.2.0](https://img.shields.io/badge/release-v0.2.0-22569a)](https://github.com/aditya-87/patchlens/releases/tag/v0.2.0)

**PatchLens reviews the Python lines you changed.** Give it two versions of a file and it hides warnings on untouched lines. Give it one version and it checks the whole file.

![Changing the free delivery cutoff from greater than or equal to 500 to strictly greater than 500 raises the fee from 0 to 50 at 500. Fees at 499 and 501 stay the same.](docs/delivery-fee.gif)

*One character changes who pays for delivery. PatchLens compares the fees at 499, 500 and 501 and flags a possible mismatch with the docstring at exactly 500.*

## Features

- **21 static checks** inspect Python’s abstract syntax tree (AST) without running the submitted code. They catch issues such as undefined names, missing arguments and division by zero.
- **Browser and command line** let you review a change or check a file. In the browser, select a finding to jump to its line and see a suggested fix and test idea.
- **GitHub integration** lets the bot update one pull request summary after each push. A worker processes signed webhook events through a SQLite queue and retries transient failures.
- **Optional local AI** uses Ollama to explain findings or suggest other possible bugs for human review.

## Quick start

Try the command line with Python 3.12–3.14. The rule checker uses only the standard library.

```sh
git clone https://github.com/aditya-87/patchlens.git
cd patchlens
python3 -m lens.rules examples/cart.py
```

Look for **PL101** on line 1 (a shared mutable default) and **PL102** on line 9 (a bare `except`). Try the same command with `examples/cart_fixed.py` to see a clean report.

### Browser workbench

From the repository root on macOS or Linux, run the following commands.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn lens.web:app --host 127.0.0.1 --port 8000
```

Open [the workbench](http://127.0.0.1:8000) and select **Delivery fee · boundary**. Leave **Rules only** selected. The example has zero rule findings, but the comparison shows the fee change. Restore `>=` in **Updated** and click **Run review**. Both the comparison and the docstring warning disappear.

### Local AI

Start Ollama and run `ollama pull qwen2.5-coder:1.5b`. Try the [explanation example](docs/DEMO.md#optional-live-model-check) or [scan for other bugs](docs/REFERENCE.md#look-beyond-the-rule-set). GitHub comments use static checks only.

## Architecture

![The browser, Python CLI and GitHub App share one Python review engine. Results appear as finding cards, terminal output or a pull request summary.](docs/architecture.png)

The JavaScript editor sends both versions to FastAPI. The backend matches findings to changed lines in the updated file. For pull requests, the worker gets those lines from GitHub’s patch and rechecks the commit before publishing. [See the review on PR #13](https://github.com/aditya-87/patchlens/pull/13).

## Results

All **314 tests** passed locally for v0.2.0, including 297 Python tests, 12 workbench control tests and 5 HTTP integration tests.

On hand-written edits, a match requires both the correct line and the correct rule code.

| Edit set | Cases | Issues found | Extra alerts | Missed |
| --- | ---: | ---: | ---: | ---: |
| Development | 40 | 19 of 20 | 0 | 1 |
| Reserved | 12 | 5 of 6 | 0 | 1 |
| PL119–PL121 regression tests | 28 | 14 of 14 | 0 | 0 |
| PL112, PL114 and PL120 regression tests | 44 | 22 of 22 | 0 | 0 |

The reserved set has been rerun, and the regression examples helped shape the rules. These results describe the examples above. [Reproduce the benchmarks and inspect the misses](docs/RESULTS.md).

## Limitations

- A signature change can break a call on an untouched line. Run a full-file review and your tests when changing interfaces.
- Files must fit within 48,000 UTF-8 bytes and 1,500 lines.
- Pull request reviews cover up to ten eligible Python files in one configured repository. Skipped candidates count toward that limit.
- Static checks can miss bugs or flag harmless code. Verify AI suggestions and their proposed tests before acting.

## Documentation

[Two-minute demo](docs/DEMO.md) · [All 21 rules](docs/RULES.md) · [System design](docs/DESIGN.md) · [API](docs/DESIGN.md#api-reference) · [Webhooks](docs/DESIGN.md#webhooks) · [GitHub setup](docs/GITHUB.md) · [Docker](docs/CONTAINER.md) · [Configuration and testing](docs/REFERENCE.md) · [Benchmark method](docs/MEASUREMENT.md)

PatchLens was developed with AI assistance.
