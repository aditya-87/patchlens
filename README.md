# PatchLens

**Review Python changes with 21 static checks and an optional local AI bug scan.** PatchLens checks a full file for context, highlights findings on edited lines and updates one GitHub summary. It never executes submitted code.

Try **Student report · 50 lines** in the [workbench](#running-locally). The ten findings include a misspelled name, an invalid call and a possible empty-input failure. **Corrected report · 50 lines** shows zero. Both examples work without Ollama or GitHub credentials.

| Synthetic regression cases | Expected rule matches | Misses | Extra alerts |
| --- | ---: | ---: | ---: |
| 40 development edits | 19 of 20 | 1 | 0 |
| 12 reserved edits | 5 of 6 | 1 | 0 |
| 28 regression edits for PL119–PL121 | 14 of 14 | 0 | 0 |
| 44 regression edits for PL112, PL114 and PL120 | 22 of 22 | 0 | 0 |

The [diff benchmark](docs/MEASUREMENT.md) matches the exact line and rule code on small, hand-written changes. The original two splits are unchanged. Both regression sets helped guide the rule changes. Run `.venv/bin/python -m lens.benchmark --split coverage` for the latest set. Real projects can produce false alarms. On the separate [34-snippet set](docs/RESULTS.md#current-rule-results), the rules matched 18 of 19 expected issues and raised two extra warnings.

Try **Delivery fee · boundary** to see how changing `>=` to `>` affects an order of exactly 500. The workbench compares three integer inputs locally. The [demo](docs/DEMO.md) explains why an AI suggestion can quote the right line and still recommend the wrong test.

[Quick start](#getting-started) · [Two-minute demo](docs/DEMO.md) · [System design](docs/DESIGN.md) · [Measured results](docs/RESULTS.md)

## Table of contents

| Use PatchLens | Understand the implementation | Verify the results |
| --- | --- | --- |
| [Overview](#overview) · [Getting started](#getting-started) | [Tech stack](#tech-stack) | [Testing and CI](#testing-and-ci) |
| [Running locally](#running-locally) | [Architecture](#architecture) | [Results](#results) |
| [Core features](#core-features) | [Data flow](#data-flow) | [Limitations](#limitations) |
| [Review rules](#review-rules) | [Frontend](#frontend) | [Project structure](#project-structure) |
| [Local AI](#local-ai) | [Backend](#backend) | [Development history](#development-history) |
| [Environment variables](#environment-variables) | [API reference](#api-reference) | [Two-minute demo](docs/DEMO.md) |
| [GitHub App](#github-app) | [Webhooks and job processing](#webhooks-and-job-processing) | [Benchmark method](docs/MEASUREMENT.md) |

## Overview

Imagine adding a unit price calculation to an invoice. The file already contains an equality check against `None`. Which line belongs in the review of this change?

```diff
 def total(price, tax):
     if tax == None:
         tax = 0
     return price + tax
+
+
+def unit_price(amount):
+    return amount / 0
```

| Updated line | What PatchLens sees | Review result |
| --- | --- | --- |
| 2 | `tax == None` is unchanged. | PL104 stays hidden. |
| 8 | `amount / 0` introduces a literal zero divisor. | PL103 appears on line 8. |

The **Updated invoice** example in the browser reproduces this review. Four lines were added, including two blank lines. One finding is visible and one is hidden. Selecting the finding takes you to the division on line 8.

## Getting started

Use Python 3.12–3.14. The commands below assume macOS or Linux. If you already have a checkout, open its root directory and skip the clone step.

```sh
git clone https://github.com/aditya-87/patchlens.git
cd patchlens
```

### Try the rules with just Python

```sh
python3 -m lens.rules examples/cart.py
python3 -m lens.rules examples/cart_fixed.py
```

The [original cart](examples/cart.py) produces two findings. A default list on line 1 can leak items between calls, and a bare exception handler on line 9 can swallow unexpected exceptions. The [corrected cart](examples/cart_fixed.py) produces zero findings.

### Install the workbench and tests

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -v
```

Once installed, the workbench, tests and offline simulation run without GitHub credentials, a model or an `.env` file.

## Running locally

### Python

```sh
.venv/bin/python -m uvicorn lens.web:app --host 127.0.0.1 --port 8000
```

Open [the workbench](http://127.0.0.1:8000) and select **Updated invoice**. Click the PL103 card, change `return amount / 0` to `return amount / 2` for this demonstration and choose **Run review**. The visible count drops to zero. The older comparison stays hidden. In a real invoice, the divisor should come from the intended quantity.

Use **Control+C** to stop the server. The [health endpoint](http://127.0.0.1:8000/health) returns `{"status":"ok"}` while it is running.

### Docker

Stop any process already using port 8000. From the repository root with Docker running, build and start the workbench.

```sh
docker build -t patchlens:local .
docker run --rm -p 127.0.0.1:8000:8000 patchlens:local
```

The [Dockerfile](Dockerfile) runs Uvicorn as a non-root user and checks `/health`. The [build context](.dockerignore) excludes private keys, environment files and Python caches. The image starts only the workbench. Use the native Python setup to connect to Ollama running on the host. See the [container guide](docs/CONTAINER.md).

## Core features

| Workflow | What you can do |
| --- | --- |
| Single file | Run 21 Python checks from the command line or browser. |
| Compare versions | Paste an original and an updated file to isolate warnings that touch edits. |
| Check a documented example | Compare a simple return value with a supported docstring example and inspect the input that exposes a mismatch. |
| Inspect a finding | Jump to its line, read a suggested fix and copy the review as Markdown. |
| Explore a test idea | Read built-in explanations and test ideas, or ask a local model to explain a finding. |
| AI bug scan | Inspect quotes from changed lines and see whether a local calculation agrees with a model’s predicted output. The diagnosis still needs review. |
| Review a pull request | Inspect a read-only preview, then explicitly publish a summary for the reviewed commit. |
| Process events | Queue signed pull request events and retry temporary failures in a separate worker. |

## Review rules

| Code | Severity | Example | Why it matters | Suggested change |
| --- | --- | --- | --- | --- |
| PL101 | Warning | `def add(item, cart=[]):` | A mutable default may retain changes between calls. | Default to `None` and create a fresh collection inside the function. |
| PL102 | Warning | `except:` | A bare handler can also catch a keyboard interrupt. | Catch the specific exception you expect. |
| PL103 | Error | `amount / 0` | Division, floor division or remainder by zero, including simple constant expressions, can fail. | Check the divisor and define how to handle zero. |
| PL104 | Style | `member == None` | An object can customize equality. | Use `is None` or `is not None` for identity. |
| PL105 | Warning | `sum(xs) / len(xs)` | An empty collection has length zero, so this operation can raise ZeroDivisionError. | Check for an empty collection before dividing by its length. |
| PL106 | Error | `[10, 20][2]` | A sequence with n elements has valid indexes from negative n through n minus one. | Use an index within the sequence or handle the missing position explicitly. |
| PL107 | Error | `"age" + 21` | These built-in operand types do not support this operation together. | Check the intended operation and convert the operands to compatible types. |
| PL108 | Warning | `{"x": 1, "x": 2}` | A later value replaces an earlier value under the same dictionary key. | Keep one entry per key or collect all intended values under that key. |
| PL109 | Warning | `return 1  # followed by more work` | Control leaves this block before the statement can run. | Remove the dead statement or put it on a path that can reach it. |
| PL110 | Warning | `if role == "A" or "B":` | This condition contains a value whose truth does not depend on the input. | Compare each alternative explicitly or use a membership test. Check for an accidental tuple. |
| PL111 | Error | `range(0, 5, 0)` | A step of zero cannot advance through a range or a built-in sequence. | Use a nonzero step with the intended direction. |
| PL112 | Error | `greet()  # requires name` | The supplied arguments cannot bind to this function signature. | Match the arguments to the function definition, including required keyword-only parameters. |
| PL113 | Style | `import math  # never used` | No direct reference to this import was found in the supplied file. | Remove the import if unused. Keep imports needed for registration or an intentional re-export. |
| PL114 | Warning | `print(socre)` | No visible definition or standard built-in was found for this name in the current scope. | Check the spelling, import or definition. Disable name checks for incomplete snippets. |
| PL115 | Warning | `if ok: return 1  # final branch` | Reaching the end of a function implicitly returns None. | Check whether every path should return a value. Make any intentional None result explicit. |
| PL116 | Warning | `status is 200` | Equal values can be separate objects, so an identity comparison can give an unintended result. | Use == or != to compare values. Reserve identity checks for singletons such as None. |
| PL117 | Error | `int("two")` | The supplied string cannot be parsed as a base-ten integer. | Pass decimal text to int or explicitly specify the intended base. |
| PL118 | Error | `x, y = [1]` | The number of values cannot satisfy this unpacking assignment. | Match the number of targets to the values or use a starred target for extra values. |
| PL119 | Warning | `for x in items: items.remove(x)` | Changing the size of a collection during iteration can skip items or raise RuntimeError. | Loop over a copy, such as `list(items)`, or build a new collection. |
| PL120 | Warning | `a = items.sort()` | List methods such as `sort` and `append` change the list in place and return `None`. | Call the method on its own line, then use the updated list. Copy the list first if needed. |
| PL121 | Error | `raise NotImplemented` | `NotImplemented` is not an exception, so raising it produces a `TypeError`. | Raise `NotImplementedError` instead. |

The [catalog](lens/catalog.py) supplies the messages, reasons and test ideas. The command line, browser and GitHub integration check names by default. For partial snippets, turn off **Check names** or use `python3 -m lens.rules --snippet file.py`. The rule engine remains usable with just Python.

The [rule engine](lens/checks.py) walks Python’s abstract syntax tree (AST). A comment containing `except:` has no exception handler node, so it produces no warning. PL102 covers the handler header only. Editing a log statement inside the handler leaves an unchanged header hidden.

## Tech stack

| Layer | Technology | Responsibility |
| --- | --- | --- |
| Frontend | HTML, CSS, vanilla JavaScript | Editor, version tabs, finding cards and Markdown export |
| Web API | FastAPI, Pydantic, Uvicorn | Serve the editor, validate requests and return JSON |
| Analysis | Python `ast`, longest common subsequence | Parse Python and match findings to changed lines |
| GitHub | GitHub App, REST API, HTTPX, PyJWT | Authenticate the installation, read patches and maintain a summary |
| Background work | SQLite, Python `sqlite3` | Record deliveries, claim jobs and schedule retries |
| Optional inference | Ollama, `qwen2.5-coder:1.5b` | Suggest explanations and test ideas locally |
| Verification | Python `unittest`, Node.js test runner, GitHub Actions, Docker | Run automated checks and verify container startup |

## Architecture

The browser and GitHub integrations share one review engine. The webhook receiver runs separately so it can acknowledge a delivery before the worker fetches files or posts feedback.

```mermaid
flowchart TD
    UI["Browser workbench"] --> API["FastAPI review endpoint"]
    API --> DIFF["Compare two versions"]
    EVENT["GitHub pull request event"] --> HOOK["Verify signature and eligibility"]
    HOOK --> DB[("SQLite queue")]
    DB --> WORK["Review worker"]
    CLI["Manual preview or post"] --> GH["GitHub client"]
    WORK --> GH
    GH --> PR["Read patch and file contents"]
    PR --> CORE["Parse Python and filter findings"]
    DIFF --> CORE
    CORE -.-> AI["Optional local Ollama"]
    AI -.-> OUT["Assemble review"]
    CORE --> OUT
    OUT --> CARDS["Browser results"]
    OUT --> TERM["Terminal preview"]
    OUT --> BOT["GitHub summary"]
```

The browser path handles source in memory. The queue stores identifiers, job state and retry information. Manual reviews bypass the queue. The [design notes](docs/DESIGN.md) cover failure handling and the remaining risks of concurrent publishing.

## Data flow

1. **Identify the edit.** The workbench matches unchanged lines in order and reviews the remaining lines in the updated file. For GitHub, PatchLens checks each patch against the updated file at its blob SHA. If a hunk is incomplete or its text disagrees with the file, the summary marks the review as partial.
2. **Parse the complete file.** A patch can start inside an indented block or a multiline expression. Parsing the full updated source preserves that context without executing the submitted code.
3. **Filter the findings.** Each rule reports a line span. PatchLens selects the first changed line in that span. A finding with no overlap increments the hidden count.
4. **Add optional context.** Explanations use nearby changed lines. The optional discovery scan also uses enclosing functions and module imports. The rules determine the finding codes, locations and counts.
5. **Return the review.** The workbench renders a JSON report. A GitHub preview prints Markdown and the current commit SHA. Publishing checks the commit again before writing.

## Frontend

The [editor](lens/static/index.html) runs in the browser with [CSS](lens/static/style.css) and [JavaScript](lens/static/app.js). FastAPI serves all three files. There is no separate frontend build.

- Select a cart, invoice or student report example, or choose **Blank file** to paste your own code.
- Use **Compare versions** to switch between **Original** and **Updated**. Select a finding to highlight its line in the updated source.
- Press **Command+Enter** on macOS or **Ctrl+Enter** on Linux to rerun the review. Editing the source clears stale results and cancels an outstanding request.
- Choose **Errors**, **Warnings** or **Style** to filter rule cards and editor markers. The total count stays visible. The arrows and **F8** or **Shift+F8** move through the visible findings. A Mac keyboard may also require **Fn**.
- Expand **Explanation and test idea** for more detail. Open **Rule guide** and search by rule code or keyword. The guide and filters work locally.
- **Copy report** includes all rule findings in Markdown, even when a filter is active. The button reads **Copy all rules** while filtering. Use **Copy AI notes** separately for unverified suggestions.
- **Original** and **Updated** remember their cursor positions while you compare them. A blank original triggers a full-file review. Switching examples or resetting asks before discarding edits. Reloading the page clears both versions.

## Backend

The [workbench API](lens/web.py) validates the request and passes the source to [the change filter](lens/changes.py). The filter calls the same rules as the file command. The API adds optional notes and reports elapsed time for the review handler, including any requested inference.

The [GitHub client](lens/github.py) exchanges an app-signed JWT for an installation token scoped to the configured repository. The [bot](lens/bot.py) assembles a summary with commit, coverage, skipped files and findings. It checks both the bot identity and the `<!-- patchlens:summary:v1 -->` marker to find a previous comment.

## API reference

| Service | Method | Route | Result |
| --- | --- | --- | --- |
| Workbench · 8000 | GET | `/` | HTML editor |
| Workbench · 8000 | GET | `/health` | `{"status":"ok"}` |
| Workbench · 8000 | GET | `/api/workbench` | Rule guide, built-in explanations and two 50-line examples |
| Workbench · 8000 | POST | `/api/review` | Changed lines, findings, hidden count, AI status and elapsed time |
| Receiver · 8010 | POST | `/webhooks/github` | HTTP 202 with `queued`, `duplicate`, `ignored` or `pong` for a valid delivery |

### Compare two versions

With the workbench running, use a second terminal. The JSON field `source` holds the updated file. Omit `before` to check every line. Set `check_names` to `true` for a complete file. Use `ai` for explanations or `scan` for additional preview suggestions. These three API fields default to `false` to preserve snippet behavior. Setting both AI options returns HTTP 422.

```sh
curl -sS http://127.0.0.1:8000/api/review \
  -H 'Content-Type: application/json' \
  -d '{"before":"x = a == None","source":"x = a == None\n\ny = 1 / 0","ai":false}'
```

The inserted blank line counts as line 2. The response below omits the variable `elapsed_ms` field.

```json
{
  "changed": [2, 3],
  "findings": [
    {
      "line": 3,
      "code": "PL103",
      "severity": "error",
      "title": "Zero divisor",
      "fix": "Check the denominator and define what should happen when it is zero.",
      "end": 3
    }
  ],
  "filtered": 1,
  "ai": {"status": "off"}
}
```

The workbench rejects cross-site POST requests (403), missing or invalid lengths and bodies over 600,000 bytes (413), non-JSON submissions (415) and invalid inputs or Python syntax (422). The receiver rejects malformed events (400), invalid signatures (401) and payloads over 1,000,000 bytes (413).

## Local AI

Start Ollama on the same machine as the native workbench and download the model once.

```sh
ollama pull qwen2.5-coder:1.5b
```

Select **AI explanations** and run a review. The [adapter](lens/assistant.py) can attach notes to the first five workbench findings or supply one note in an AI-enabled PR preview. When there are changed lines and zero findings, it can suggest a general test.

The explanation counts cover every finding. For example, when the model selects five reviewed reasons for the ten findings in **Student report**, the workbench shows five AI-selected and five rule-based explanations. A failed request also uses a rule-based explanation.

For all 21 rules, Ollama selects a reviewed reason. PatchLens checks the line and the exact wording. A rejected choice gets one retry within the time budget. If the model is unavailable or both choices fail, the built-in reason appears with a rule-based label. The rule always supplies the test idea for a finding. General test suggestions on clean edits and the separate AI bug scan still require human review.

### Look beyond the rule set

Select **AI bug scan** and **Run review**. The [scanner](lens/ai_review.py) asks a model to find logic errors even when the rules return zero. It sends numbered changed functions or methods, module imports and remaining changed lines to the loopback Ollama endpoint. Use an installed local model for private code. Run a preview from the repository root with one of these commands.

```sh
.venv/bin/python -m lens.ai_review lens/static/report.txt
.venv/bin/python -m lens.ai_review updated.py --before original.py
.venv/bin/python -m lens.bot preview 7 --scan
```

The scan skips lines with rule findings. With no original file, the workbench’s two AI modes and the default file scanner can calculate results for three inputs to a simple integer threshold function. They skip that function as a model target. The table leaves the intended result for you to check. In the workbench and file scans with an original version, it also skips lines with a local [integer boundary comparison](lens/boundaries.py). This can miss a second issue on a skipped line. To include those lines in a standalone file scan, append `--include-flagged` to either `lens.ai_review` command above. The model benchmark also checks all eligible changed lines so you can measure the model independently.

Each suggestion needs a matching quote on an eligible line, an explanation, a severity and a test idea. Matching the quote establishes the location only. Verify the claim manually. The scan reports skipped blocks and model failures. Expand the rejected count for a breakdown of formatting, location, quotation and duplication problems.

After a scan, **Rules** opens first. **Copy report** keeps AI scan suggestions out of the rule report. Switch to **AI suggestions** to inspect them or use **Copy AI notes** to copy a separate, unverified list. Review any quoted code for private data before sharing. Both GitHub publishing paths use static checks only.

## Environment variables

The default model is optional. Only GitHub operations require credentials. For a fresh setup, copy [`.env.example`](.env.example) to a private `.env` in the repository root. Keep existing settings if the file is already present.

| Variable | Needed by | Value |
| --- | --- | --- |
| `PATCHLENS_MODEL` | Optional local AI | Installed Ollama name, default `qwen2.5-coder:1.5b` |
| `PATCHLENS_REPO` | GitHub client and receiver | One repository in `owner/name` format |
| `GITHUB_APP_ID` | GitHub client | Numeric app ID |
| `GITHUB_KEY_PATH` | GitHub client | Path to the app’s private `.pem` file outside the checkout |
| `WEBHOOK_SECRET` | Receiver only | A random shared secret of at least 24 characters |

Keep credentials, local databases and raw payloads out of commits. The [GitHub setup guide](docs/GITHUB.md) covers installation, permissions and troubleshooting.

## GitHub App

Install the app on one practice repository. Preview needs read access to contents and pull requests. Publishing needs write access to pull requests. Manual operation works with webhooks disabled.

Replace `7` with an open, non-draft pull request number in the configured repository.

```sh
.venv/bin/python -m lens.bot preview 7
```

Inspect the repository, commit, changed files and findings. Append `--ai` to try an optional read-only explanation. For a real comment, use the full 40-character SHA from a rules-only preview in `.venv/bin/python -m lens.bot post 7 --sha SHA_FROM_PREVIEW`. A new commit requires a fresh preview.

| What the publisher finds | Action | Output |
| --- | --- | --- |
| No matching summary after a complete search | Create one comment | `created` |
| An identical summary | Skip the write | `unchanged` |
| A summary with different content | Edit the original comment | `updated` |

## Webhooks and job processing

The [receiver](lens/hooks.py) checks `X-Hub-Signature-256` against the HMAC-SHA256 signature of the raw body. It reads `X-GitHub-Event` and uses `X-GitHub-Delivery` to identify replays. It accepts `opened`, `reopened`, `synchronize` and `ready_for_review` events for open, non-draft pull requests originating in the configured repository.

```mermaid
sequenceDiagram
    participant G as GitHub
    participant H as Receiver
    participant Q as SQLite
    participant W as Worker
    G->>H: Signed pull request event
    H->>Q: Record delivery and revision
    Q-->>H: Queued or duplicate
    H-->>G: HTTP 202
    W->>Q: Claim pending job
    W->>G: Check head and read patch
    W->>W: Review changed lines
    W->>G: Find summary and recheck head
    alt Newer commit or ineligible PR
        W->>Q: Mark stale
    else Current revision
        W->>G: Write only if content changed
        W->>Q: Mark done
    end
```

Two separate deliveries can refer to the same commit. The [queue](lens/store.py) also enforces a unique combination of repository, PR number and SHA so those deliveries produce one job. The receiver and worker share `local/jobs.sqlite3`.

A claim changes `pending` to `running` and grants a ten-minute lease. The worker renews that lease before publishing and stops if it has lost ownership. A transient failure can return a job to `pending` for up to three attempts in total. A fresh delivery can restart a stale or failed job. A replay or another delivery for a completed review leaves it alone. Run `.venv/bin/python -m lens.bot status` to inspect counts.

The [event setup guide](docs/GITHUB.md#optional-event-processing) explains how to run the separate receiver and publishing worker. Keep the editor local. Only the receiver needs an HTTPS route for incoming GitHub events.

## Testing and CI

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

The second command starts a temporary Uvicorn server on a free loopback port and shuts it down after the run. It exercises the actual JavaScript handlers and HTTP responses with a simulated DOM and clipboard. The tests never need Ollama, Docker or GitHub credentials. For a visual check in a browser, follow the [demo](docs/DEMO.md).

| Check | What it verifies |
| --- | --- |
| [Automated suite](tests/) | Rules, change filtering, web API, model response handling, GitHub client, queue and retries |
| [Regression cases](tests/test_regression.py) | Changes inside an exception handler, shifted lines and findings separated by blank lines |
| [Offline simulation](tests/test_pipeline.py) | Duplicate deliveries and a lost API reply using a simulated GitHub service |
| [Evaluator](lens/evaluate.py) | Rule counts on labelled inputs and local review timings |
| [API and PR comparison](tests/test_review_parity.py) | Web reviews and simulated PR summaries match the expected lines and codes for 44 labelled edits plus three edge cases |
| [Workbench state](tests/workbench_state.cjs) | Filtering, navigation, stale replies and AI display using simulated responses |
| [HTTP integration](tests/workbench_http.cjs) | Served assets, filtering, copied reports, example corrections, changed lines and syntax error recovery |
| [GitHub Actions](.github/workflows/checks.yml) | Pushes and pull requests run Python 3.12–3.14 plus both workbench suites on Node.js 24 and 26 with Python 3.13 |
| [Container smoke test](.github/workflows/container.yml) | Image build, health and HTTP integration checks on relevant pushes to `main` or a manual run |

## Results

The local integration run passed **314 tests** across three suites. The 297 Python tests cover the rules, API and review pipeline. The 12 workbench state tests use simulated responses. Five more tests exercise the JavaScript against a running local API. Both JavaScript suites simulate the browser DOM.

The [current rule results](docs/RESULTS.md#current-rule-results) include the misses and extra warnings for each set. The original 20 snippets now yield 13 of 13 matches, up from 11 in the first release. These checks do not measure AI accuracy.

### Live GitHub review

On [PR #13](https://github.com/aditya-87/patchlens/pull/13), the app published a manually triggered review of `examples/discount.py`. Both commits shared one visible bot comment.

| Commit | Line 5 | Findings | First publish | Repeat |
| --- | --- | ---: | --- | --- |
| `42516e8e1df0` | `member == None` | 1 · PL104 | `created` | `unchanged` |
| `bef2d4b4d436` | `member is None` | 0 | `updated` | `unchanged` |

The offline simulation separately recorded one queued delivery, one duplicate and a retry after a lost reply. The simulated GitHub service received one comment write. Live webhook delivery remains unverified.

### Original v0.1.0 detection and latency

The original version was measured before the new checks. Across [20 synthetic examples](examples/review_cases.json), PatchLens matched 11 of 13 expected rule occurrences and reported no extra codes. That gives **100.0% precision and 84.6% recall** on this set. The two misses were `list()` as a default argument and `10 / (1-1)` as a computed zero divisor.

On an Apple M4 running Python 3.13.15, three runs of 500 sequential 121-line reviews produced median times of **0.344–0.351 ms** and p95 times of **0.359–0.367 ms**. These timings cover the in-process diff and rules only. They exclude HTTP, GitHub, queue delays and model inference. See the [measurement method](docs/MEASUREMENT.md) for reproduction steps.

## Limitations

- **Coverage.** Static checks can miss bugs and flag harmless code. A clean report leaves runtime behavior unverified. The snippet evaluation counts rule codes. The diff benchmark checks lines and codes. Neither measures whether a model explanation is correct.
- **Input.** Each file must be UTF-8 Python within 48,000 bytes and 1,500 lines. A PR may contain up to 100 changed files. The first ten non-removed Python candidates consume the review budget, including skipped files.
- **Partial reviews.** Missing or incomplete patches, invalid syntax and oversized files can cause skips. The summary shows at most 12 finding details and retains the total count.
- **Publication.** The search stops after 300 comments if it cannot establish whether a summary exists. Concurrent publishers or a new commit during a write can still produce duplicate or outdated feedback. Use a single publisher per PR.
- **Scope.** PatchLens targets one repository and controlled local use. It leaves edits, tests of the reviewed program and merge decisions to the developer.

## Project structure

| Path | Contents |
| --- | --- |
| [`lens/checks.py`](lens/checks.py) · [`lens/catalog.py`](lens/catalog.py) | Detectors, rule text, explanations and test ideas |
| [`lens/scopes.py`](lens/scopes.py) · [`lens/source.py`](lens/source.py) | Name visibility and consistent source line numbers |
| [`lens/boundaries.py`](lens/boundaries.py) · [`lens/contracts.py`](lens/contracts.py) | Integer boundary examples and docstring comparisons |
| [`lens/predictions.py`](lens/predictions.py) · [`lens/literal_checks.py`](lens/literal_checks.py) · [`lens/claim_checks.py`](lens/claim_checks.py) | Limited static checks on model examples and claims |
| [`lens/ai_review.py`](lens/ai_review.py) · [`lens/benchmark.py`](lens/benchmark.py) | Preview suggestions and diff evaluation |
| [`lens/rules.py`](lens/rules.py) · [`lens/changes.py`](lens/changes.py) | AST rules and changed-line filtering |
| [`lens/web.py`](lens/web.py) · [`lens/static/`](lens/static/) | Local API and browser interface |
| [`lens/assistant.py`](lens/assistant.py) | Ollama requests, output validation and fallback explanations |
| [`lens/github.py`](lens/github.py) · [`lens/bot.py`](lens/bot.py) | Installation authentication, PR reviews and comment updates |
| [`lens/hooks.py`](lens/hooks.py) · [`lens/store.py`](lens/store.py) | Signed event receiver and persistent queue |
| [`lens/evaluate.py`](lens/evaluate.py) · [`examples/`](examples/) | Evaluation code, sample programs and labelled fixtures |
| [`tests/`](tests/) · [`.github/workflows/`](.github/workflows/) | Local checks and automation |
| [`docs/`](docs/) · [`requirements.txt`](requirements.txt) · [`Dockerfile`](Dockerfile) | Guides, dependencies and container build |

## Development history

| Milestone | Evidence |
| --- | --- |
| Verified a review before and after a fix | [PR #13](https://github.com/aditya-87/patchlens/pull/13) |
| Constrained PL104 explanations after a misleading model response | [PR #15](https://github.com/aditya-87/patchlens/pull/15) |
| Recorded baseline precision, recall and local latency | [Benchmark results](docs/RESULTS.md) |
| Built and checked the containerized workbench | [PR #19](https://github.com/aditya-87/patchlens/pull/19) |
| Added regression cases for changed-line filtering | [Regression tests](tests/test_regression.py) and [design notes](docs/DESIGN.md) |

PatchLens was developed with AI assistance. The [demo](docs/DEMO.md) shows how to reproduce the main review and inspect the evidence behind the results.
