# PatchLens reference

[Back to the README](../README.md) · [Setup](../README.md#quick-start) · [System design](DESIGN.md) · [GitHub App](GITHUB.md)

- [Review rules](RULES.md)
- [Workbench controls](#workbench-controls)
- [API reference](DESIGN.md#api-reference)
- [Local AI](#local-ai)
- [Environment variables](#environment-variables)
- [Testing and CI](#testing-and-ci)
- [Project structure](#project-structure)
- [Development history](#development-history)

## Workbench controls

The [editor](../lens/static/index.html) runs in the browser with [CSS](../lens/static/style.css) and [JavaScript](../lens/static/app.js). FastAPI serves all three files. There is no separate frontend build.

- Select a cart, invoice or student report example, or choose **Blank file** to paste your own code.
- Use **Compare versions** to switch between **Original** and **Updated**. Select a finding to highlight its line in the updated source.
- Press **Command+Enter** on macOS or **Ctrl+Enter** on Linux to rerun the review. Editing the source clears stale results and cancels an outstanding request.
- Choose **Errors**, **Warnings** or **Style** to filter rule cards and editor markers. The total count stays visible. The arrows and **F8** or **Shift+F8** move through the visible findings. A Mac keyboard may also require **Fn**.
- Expand **Explanation and test idea** for more detail. Open **Rule guide** and search by rule code or keyword. The guide and filters work locally.
- **Copy report** includes all rule findings in Markdown, even when a filter is active. The button reads **Copy all rules** while filtering. Use **Copy AI notes** separately for unverified suggestions.
- **Original** and **Updated** remember their cursor positions while you compare them. A blank original triggers a full-file review. Switching examples or resetting asks before discarding edits. Reloading the page clears both versions.

## Local AI

Start Ollama on the same machine as the native workbench and download the model once.

```sh
ollama pull qwen2.5-coder:1.5b
```

Select **AI explanations** and run a review. The [adapter](../lens/assistant.py) can attach notes to the first five workbench findings or supply one note in an AI-enabled PR preview. When there are changed lines and zero findings, it can suggest a general test.

The explanation counts cover every finding. For example, when the model selects five reviewed reasons for the ten findings in **Student report**, the workbench shows five AI-selected and five rule-based explanations. A failed request also uses a rule-based explanation.

For all 21 rules, Ollama selects a reviewed reason. PatchLens checks the line and the exact wording. A rejected choice gets one retry within the time budget. If the model is unavailable or both choices fail, the built-in reason appears with a rule-based label. The rule always supplies the test idea for a finding. General test suggestions on clean edits and the separate AI bug scan still require human review.

### Look beyond the rule set

Select **AI bug scan** and **Run review**. The [scanner](../lens/ai_review.py) asks a model to find logic errors even when the rules return zero. It sends numbered changed functions or methods, module imports and remaining changed lines to the loopback Ollama endpoint. Use an installed local model for private code. Run a preview from the repository root with one of these commands.

```sh
.venv/bin/python -m lens.ai_review lens/static/report.txt
.venv/bin/python -m lens.ai_review updated.py --before original.py
.venv/bin/python -m lens.bot preview 7 --scan
```

The scan skips lines with rule findings. With no original file, the workbench’s two AI modes and the default file scanner can calculate results for three inputs to a simple integer threshold function. They skip that function as a model target. The table leaves the intended result for you to check. In the workbench and file scans with an original version, it also skips lines with a local [integer boundary comparison](../lens/boundaries.py). This can miss a second issue on a skipped line. To include those lines in a standalone file scan, append `--include-flagged` to either `lens.ai_review` command above. The model benchmark also checks all eligible changed lines so you can measure the model independently.

Each suggestion needs a matching quote on an eligible line, an explanation, a severity and a test idea. Matching the quote establishes the location only. Verify the claim manually. The scan reports skipped blocks and model failures. Expand the rejected count for a breakdown of formatting, location, quotation and duplication problems.

After a scan, **Rules** opens first. **Copy report** keeps AI scan suggestions out of the rule report. Switch to **AI suggestions** to inspect them or use **Copy AI notes** to copy a separate, unverified list. Review any quoted code for private data before sharing. Both GitHub publishing paths use static checks only.

## Environment variables

The default model is optional. Only GitHub operations require credentials. For a fresh setup, copy [`.env.example`](../.env.example) to a private `.env` in the repository root. Keep existing settings if the file is already present.

| Variable | Needed by | Value |
| --- | --- | --- |
| `PATCHLENS_MODEL` | Optional local AI | Installed Ollama name, default `qwen2.5-coder:1.5b` |
| `PATCHLENS_REPO` | GitHub client and receiver | One repository in `owner/name` format |
| `GITHUB_APP_ID` | GitHub client | Numeric app ID |
| `GITHUB_KEY_PATH` | GitHub client | Path to the app’s private `.pem` file outside the checkout |
| `WEBHOOK_SECRET` | Receiver only | A random shared secret of at least 24 characters |

Keep credentials, local databases and raw payloads out of commits. The [GitHub setup guide](GITHUB.md) covers installation, permissions and troubleshooting.

## Testing and CI

[Recorded results](RESULTS.md) · [Reproduce the benchmarks](MEASUREMENT.md)

Run these checks from the repository root with the Python dependencies installed. The simulation uses a temporary database and a fake GitHub client.

```sh
.venv/bin/python -m unittest discover -v
.venv/bin/python -m tests.test_pipeline
.venv/bin/python -m lens.evaluate
```

With Node.js 24 or 26 installed, run both workbench suites. They use Node's built-in test runner and need no npm packages.

```sh
node --test tests/workbench_state.cjs
.venv/bin/python -m tests.workbench_http
```

The second command starts a temporary Uvicorn server on a free loopback port and shuts it down after the run. It exercises the actual JavaScript handlers and HTTP responses with a simulated DOM and clipboard. The tests never need Ollama, Docker or GitHub credentials. For a visual check in a browser, follow the [demo](DEMO.md).

| Check | What it verifies |
| --- | --- |
| [Automated suite](../tests/) | Rules, change filtering, web API, model response handling, GitHub client, queue and retries |
| [Regression cases](../tests/test_regression.py) | Changes inside an exception handler, shifted lines and findings separated by blank lines |
| [Offline simulation](../tests/test_pipeline.py) | Duplicate deliveries and a lost API reply using a simulated GitHub service |
| [Evaluator](../lens/evaluate.py) | Rule counts on labelled inputs and local review timings |
| [API and PR comparison](../tests/test_review_parity.py) | Web reviews and simulated PR summaries match the expected lines and codes for 44 labelled edits plus three edge cases |
| [Workbench state](../tests/workbench_state.cjs) | Filtering, navigation, stale replies and AI display using simulated responses |
| [HTTP integration](../tests/workbench_http.cjs) | Served assets, filtering, copied reports, example corrections, changed lines and syntax error recovery |
| [GitHub Actions](../.github/workflows/checks.yml) | Pushes and pull requests run Python 3.12–3.14 plus both workbench suites on Node.js 24 and 26 with Python 3.13 |
| [Container smoke test](../.github/workflows/container.yml) | Image build, health and HTTP integration checks on relevant pushes to `main` or a manual run |

## Project structure

[Review paths](DESIGN.md#review-paths) · [Background jobs](DESIGN.md#background-jobs) · [GitHub comments](DESIGN.md#github-comments)

| Path | Contents |
| --- | --- |
| [`lens/checks.py`](../lens/checks.py) · [`lens/catalog.py`](../lens/catalog.py) | Detectors, rule text, explanations and test ideas |
| [`lens/scopes.py`](../lens/scopes.py) · [`lens/source.py`](../lens/source.py) | Name visibility and consistent source line numbers |
| [`lens/boundaries.py`](../lens/boundaries.py) · [`lens/contracts.py`](../lens/contracts.py) | Integer boundary examples and docstring comparisons |
| [`lens/predictions.py`](../lens/predictions.py) · [`lens/literal_checks.py`](../lens/literal_checks.py) · [`lens/claim_checks.py`](../lens/claim_checks.py) | Limited static checks on model examples and claims |
| [`lens/ai_review.py`](../lens/ai_review.py) · [`lens/benchmark.py`](../lens/benchmark.py) | Preview suggestions and diff evaluation |
| [`lens/rules.py`](../lens/rules.py) · [`lens/changes.py`](../lens/changes.py) | AST rules and changed-line filtering |
| [`lens/web.py`](../lens/web.py) · [`lens/static/`](../lens/static/) | Local API and browser interface |
| [`lens/assistant.py`](../lens/assistant.py) | Ollama requests, output validation and fallback explanations |
| [`lens/github.py`](../lens/github.py) · [`lens/bot.py`](../lens/bot.py) | Installation authentication, PR reviews and comment updates |
| [`lens/hooks.py`](../lens/hooks.py) · [`lens/store.py`](../lens/store.py) | Signed event receiver and persistent queue |
| [`lens/evaluate.py`](../lens/evaluate.py) · [`examples/`](../examples/) | Evaluation code, sample programs and labelled fixtures |
| [`tests/`](../tests/) · [`.github/workflows/`](../.github/workflows/) | Local checks and automation |
| [`docs/`](../docs/) · [`requirements.txt`](../requirements.txt) · [`Dockerfile`](../Dockerfile) | Guides, dependencies and container build |

## Development history

| Milestone | Evidence |
| --- | --- |
| Verified a review before and after a fix | [PR #13](https://github.com/aditya-87/patchlens/pull/13) |
| Constrained PL104 explanations after a misleading model response | [PR #15](https://github.com/aditya-87/patchlens/pull/15) |
| Recorded baseline precision, recall and local latency | [Benchmark results](RESULTS.md) |
| Built and checked the containerized workbench | [PR #19](https://github.com/aditya-87/patchlens/pull/19) |
| Added regression cases for changed-line filtering | [Regression tests](../tests/test_regression.py) and [design notes](DESIGN.md) |
| Expanded static analysis, AI validation and workbench testing | [PR #24](https://github.com/aditya-87/patchlens/pull/24) · [v0.2.0](https://github.com/aditya-87/patchlens/releases/tag/v0.2.0) |

The [demo](DEMO.md) shows how to reproduce the main review and inspect the evidence behind the results.
