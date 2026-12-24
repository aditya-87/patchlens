# PatchLens

**A Python code reviewer for pull requests.** PatchLens reads the entire file for context, highlights findings on edited lines and can keep a single review summary up to date on GitHub.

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
| Single file | Run four Python syntax checks from the command line or browser. |
| Compare versions | Paste an original and an updated file to isolate warnings that touch edits. |
| Inspect a finding | Jump to its line, read a suggested fix and copy the review as Markdown. |
| Explore a test idea | Enable optional local explanations after the rules finish. |
| Review a pull request | Inspect a read-only preview, then explicitly publish a summary for the reviewed commit. |
| Process events | Queue signed pull request events and retry temporary failures in a separate worker. |

## Review rules

| Code | Severity | Example | Why it matters | Suggested change |
| --- | --- | --- | --- | --- |
| PL101 | Warning | `def add(item, cart=[]):` | A mutable default may retain changes between calls. | Default to `None` and create a fresh collection inside the function. |
| PL102 | Warning | `except:` | A bare handler can also catch a keyboard interrupt. | Catch the specific exception you expect. |
| PL103 | Error | `amount / 0` | Division, floor division or remainder by a literal numeric zero can fail. | Check the divisor and define how to handle zero. |
| PL104 | Style | `member == None` | An object can customize equality. | Use `is None` or `is not None` for identity. |

The [rule engine](lens/rules.py) walks Python’s abstract syntax tree (AST). A comment containing `except:` has no exception handler node, so it produces no warning. PL102 covers the handler header only. Editing a log statement inside the handler leaves an unchanged header hidden.

## Tech stack

| Layer | Technology | Responsibility |
| --- | --- | --- |
| Frontend | HTML, CSS, vanilla JavaScript | Editor, version tabs, finding cards and Markdown export |
| Web API | FastAPI, Pydantic, Uvicorn | Serve the editor, validate requests and return JSON |
| Analysis | Python `ast`, `difflib` | Parse Python and match findings to changed lines |
| GitHub | GitHub App, REST API, HTTPX, PyJWT | Authenticate the installation, read patches and maintain a summary |
| Background work | SQLite, Python `sqlite3` | Record deliveries, claim jobs and schedule retries |
| Optional inference | Ollama, `qwen2.5-coder:1.5b` | Suggest explanations and test ideas locally |
| Verification | `unittest`, GitHub Actions, Docker | Run automated checks and verify container startup |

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

1. **Identify the edit.** In the workbench, `SequenceMatcher` maps inserted and replaced lines to their positions in the updated file. On GitHub, PatchLens reads the added lines from each patch and fetches the file at its blob SHA.
2. **Parse the complete file.** A patch can start inside an indented block or a multiline expression. Parsing the full updated source preserves that context without executing the submitted code.
3. **Filter the findings.** Each rule reports a line span. PatchLens selects the first changed line in that span. A finding with no overlap increments the hidden count.
4. **Add optional context.** If enabled, the local model receives a limited excerpt of changed lines. The rules determine the finding codes, locations and counts.
5. **Return the review.** The workbench renders a JSON report. A GitHub preview prints Markdown and the current commit SHA. Publishing checks the commit again before writing.

## Frontend

The [editor](lens/static/index.html) runs in the browser with [CSS](lens/static/style.css) and [JavaScript](lens/static/app.js). FastAPI serves all three files. There is no separate frontend build.

- Select **Shopping cart**, **Corrected cart**, **Updated invoice** or **Blank file**.
- Use **Compare versions** to switch between **Original** and **Updated**. Select a finding to highlight its line in the updated source.
- Press **Command+Enter** on macOS or **Ctrl+Enter** on Linux to rerun the review. Editing the source clears stale results and cancels an outstanding request.
- Open **Rule guide** to inspect the checks or **Copy report** to copy Markdown.

## Backend

The [workbench API](lens/web.py) validates the request and passes the source to [the change filter](lens/changes.py). The filter calls the same rules as the file command. The API adds optional notes and reports elapsed time for the review handler, including any requested inference.

The [GitHub client](lens/github.py) exchanges an app-signed JWT for an installation token scoped to the configured repository. The [bot](lens/bot.py) assembles a summary with commit, coverage, skipped files and findings. It checks both the bot identity and the `<!-- patchlens:summary:v1 -->` marker to find a previous comment.

## API reference

| Service | Method | Route | Result |
| --- | --- | --- | --- |
| Workbench · 8000 | GET | `/` | HTML editor |
| Workbench · 8000 | GET | `/health` | `{"status":"ok"}` |
| Workbench · 8000 | POST | `/api/review` | Changed lines, findings, hidden count, AI status and elapsed time |
| Receiver · 8010 | POST | `/webhooks/github` | HTTP 202 with `queued`, `duplicate`, `ignored` or `pong` for a valid delivery |

### Compare two versions

With the workbench running, use a second terminal. The JSON field `source` holds the updated file. Omit `before` to check every line. The optional Boolean `ai` defaults to `false`.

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
      "title": "Literal zero divisor",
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

Select **Local AI** and run a review. The [adapter](lens/assistant.py) can attach notes to the first five workbench findings or supply one note in an AI-enabled PR preview. When there are changed lines and zero findings, it can suggest a general test.

All four rules provide a test idea and an explanation if the model is unavailable or its answer fails validation. For PL101 and PL102, Ollama can write an explanation. If that fails, it gets one chance to select a reviewed reason. PL103 and PL104 use reviewed choices from the start to avoid inventing requirements or reversing the meaning of a comparison. The workbench distinguishes AI-written, AI-selected and rule-based reasons. Verify generated wording before acting on it.

## Environment variables

Only the GitHub paths need configuration. For a fresh setup, copy [`.env.example`](.env.example) to a private `.env` in the repository root. Keep existing settings if the file is already present.

| Variable | Needed by | Value |
| --- | --- | --- |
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

A claim changes `pending` to `running` and grants a ten-minute lease. A transient failure can return a job to `pending` for up to three attempts in total. Completed jobs end in `done`, `stale` or `failed`. Run `.venv/bin/python -m lens.bot status` to inspect counts.

The [event setup guide](docs/GITHUB.md#optional-event-processing) explains how to run the separate receiver and publishing worker. Keep the editor local. Only the receiver needs an HTTPS route for incoming GitHub events.

## Testing and CI

Run these checks from the repository root with dependencies installed.

```sh
.venv/bin/python -m unittest discover -v
.venv/bin/python -m tests.test_pipeline
.venv/bin/python -m lens.evaluate
```

| Check | What it verifies |
| --- | --- |
| [Automated suite](tests/) | Rules, change filtering, web API, model response handling, GitHub client, queue and retries |
| [Regression cases](tests/test_regression.py) | Changes inside an exception handler, shifted lines and findings separated by blank lines |
| [Offline simulation](tests/test_pipeline.py) | Duplicate deliveries and a lost API reply using a simulated GitHub service |
| [Evaluator](lens/evaluate.py) | Rule counts on labelled inputs and local review timings |
| [GitHub Actions](.github/workflows/checks.yml) | Unit tests on Python 3.12 and 3.14 for pushes and pull requests |
| [Container smoke test](.github/workflows/container.yml) | Image build, startup and health check on relevant pushes to `main` or a manual run |

## Results

**78 tests passed locally** after the three change-filter regression tests were added. The earlier [benchmark record](docs/RESULTS.md) identifies the 75-test snapshot used at measurement time.

### Live GitHub review

On [PR #13](https://github.com/aditya-87/patchlens/pull/13), the app published a manually triggered review of `examples/discount.py`. Both commits shared one visible bot comment.

| Commit | Line 5 | Findings | First publish | Repeat |
| --- | --- | ---: | --- | --- |
| `42516e8e1df0` | `member == None` | 1 · PL104 | `created` | `unchanged` |
| `bef2d4b4d436` | `member is None` | 0 | `updated` | `unchanged` |

The offline simulation separately recorded one queued delivery, one duplicate and a retry after a lost reply. The simulated GitHub service received one comment write. Live webhook delivery remains unverified.

### Detection and latency

Across [20 synthetic examples](examples/review_cases.json), PatchLens matched 11 of 13 expected rule occurrences and reported no extra codes. That gives **100.0% precision and 84.6% recall** on this set. The two misses were `list()` as a default argument and `10 / (1-1)` as a computed zero divisor.

On an Apple M4 running Python 3.13.15, three runs of 500 sequential 121-line reviews produced median times of **0.344–0.351 ms** and p95 times of **0.359–0.367 ms**. These timings cover the in-process diff and rules only. They exclude HTTP, GitHub, queue delays and model inference. See the [measurement method](docs/MEASUREMENT.md) for reproduction steps.

## Limitations

- **Coverage.** Four syntax rules can miss bugs and flag harmless code. A clean report leaves runtime behavior unverified. The benchmark scores rule counts per example and cannot establish line accuracy or model quality.
- **Input.** Each file must be UTF-8 Python within 48,000 bytes and 1,500 lines. A PR may contain up to 100 changed files. The first ten non-removed Python candidates consume the review budget, including skipped files.
- **Partial reviews.** Missing or incomplete patches, invalid syntax and oversized files can cause skips. The summary shows at most 12 finding details and retains the total count.
- **Publication.** The search stops after 300 comments if it cannot establish whether a summary exists. Concurrent publishers or a new commit during a write can still produce duplicate or outdated feedback. Use a single publisher per PR.
- **Scope.** PatchLens targets one repository and controlled local use. It leaves edits, tests of the reviewed program and merge decisions to the developer.

## Project structure

| Path | Contents |
| --- | --- |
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
