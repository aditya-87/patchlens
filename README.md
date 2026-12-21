## Project Objective

PatchLens aims to automate repetitive code review tasks, help developers identify programming mistakes early, and provide actionable suggestions directly within
their development workflow.

# PatchLens

Review Python changes without executing the program. The goal is to show a developer which lines deserve a second look, why they matter and how to test a fix.

## Try a review in one minute

From the repository root with Python 3.12–3.14, use the following commands.

```sh
python3 -m lens.rules examples/cart.py
python3 -m lens.rules examples/cart_fixed.py
```

The first file produces two findings. The corrected file produces zero. This command needs only Python. The full test suite uses the extra dependencies described below.

| Code | Example | What to consider |
| --- | --- | --- |
| PL101 | `def f(items=[])` | A default collection can survive across calls. |
| PL102 | `except:` | A catch-all handler can swallow interrupts. |
| PL103 | `count / 0` | A literal zero divisor deserves a check. |
| PL104 | `value == None` | Prefer an identity comparison. |

## Full workbench

The project is being built in stages. These steps apply once the corresponding modules are present. Run from the repository root on macOS or Linux.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -v
.venv/bin/python -m uvicorn lens.web:app --host 127.0.0.1 --port 8000
```

Open [the local workbench](http://127.0.0.1:8000). Choose **Updated invoice** to see one new issue while an existing issue remains hidden. Click any finding to select its line. Stop with Control+C. Source is held in memory. Use only examples you have permission to review.

For an optional test suggestion, install [Ollama](https://ollama.com/download/mac) locally, start it and run `ollama pull qwen2.5-coder:1.5b`. Turn on Local AI and run a review. The deterministic checks remain available without a model. Verify suggestions yourself.

## GitHub integration

The full implementation includes a preview-first GitHub App and a separate, signed webhook receiver with a persistent SQLite queue. It targets small pull requests in one repository. It never runs code from a pull request. An offline demonstration uses synthetic payloads and an in-memory HTTP transport.

```sh
.venv/bin/python -m tests.test_pipeline
.venv/bin/python -m lens.evaluate
```

The first command simulates a lost API response. The second scores a small, hand-labeled fixture set and times a local diff. Neither command accesses a live repository. See the integration and design guides under `docs/` when available.

## Boundaries

Python only. One PR summary, with file names and line numbers. No merge decisions, automatic code edits or arbitrary execution. Supported input is UTF-8 Python up to 48,000 bytes and 1,500 lines per file. The syntax rules can miss real issues and can flag harmless code. This is a portfolio prototype for a controlled development environment.

## Development

This is an AI-assisted project. Review and test changes before relying on them. Keep keys, local databases, raw PR payloads and personal data out of commits.
