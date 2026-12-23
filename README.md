# PatchLens

PatchLens reviews Python code locally without running it. Check a whole file or compare two versions to see findings only on lines you added or edited. Each finding points to a line and suggests a fix.

For example, the **Updated invoice** demo adds `amount / 0` to a file that already contains `tax == None`. PatchLens reports the new division by zero and leaves the unchanged comparison out of the review.

## Try it in the terminal

Run these commands from the repository root with Python 3.12–3.14. The command-line reviewer uses only the Python standard library.

```sh
python3 -m lens.rules examples/cart.py
python3 -m lens.rules examples/cart_fixed.py
```

The [original cart](examples/cart.py) produces two findings. The [corrected cart](examples/cart_fixed.py) produces zero.

| Line | Finding | Why it matters |
| --- | --- | --- |
| 1 | PL101 · Shared mutable default | Calls that omit `cart` can share the same list, so a new cart can inherit earlier items. |
| 9 | PL102 · Bare exception handler | A bare `except:` can hide unrelated errors. Catching `ValueError` still handles invalid numeric text. |

## Run the web workbench

From the repository root on macOS or Linux, create a virtual environment, install the dependencies and start the FastAPI server.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn lens.web:app --host 127.0.0.1 --port 8000
```

Open [PatchLens in your browser](http://127.0.0.1:8000).

1. Select **Shopping cart** and click a finding to jump to its line.
2. Select **Corrected cart** to check the fixes.
3. Select **Updated invoice** and switch between **Original** and **Updated**. Expect one finding and one hidden issue.
4. Choose **Copy report** to copy the review as Markdown.

To review your own change, choose **Blank file**, enable **Compare versions**, paste the full file into each corresponding tab and click **Run review**. Press **Control+C** in the terminal to stop the server.

## How reviews work

The [rule engine](lens/rules.py) parses Python into an abstract syntax tree (AST), so a string like `"10 / 0"` does not trigger a division warning. The [comparison logic](lens/changes.py) checks the full updated file, then keeps findings whose line ranges overlap added or replaced lines. This also catches edits inside multiline expressions.

| Rule | Pattern | Suggested change |
| --- | --- | --- |
| PL101 | A list, dictionary or set literal as a function default | Use `None` and create a fresh collection when the argument is omitted. |
| PL102 | A bare `except:` | Catch the specific exception you expect. |
| PL103 | A literal zero divisor with `/`, `//` or `%` | Check the divisor and decide how to handle zero. |
| PL104 | `== None` or `!= None` | Use `is None` or `is not None`. |

PatchLens accepts UTF-8 Python files up to 48,000 bytes and 1,500 lines each. A clean report means none of these four rules matched within the review scope.

## Optional local AI

Start [Ollama](https://ollama.com/download/mac) locally and download the model once.

```sh
ollama pull qwen2.5-coder:1.5b
```

Enable **Local AI** in the workbench and click **Run review**. The [AI adapter](lens/assistant.py) asks Ollama to explain up to five findings using nearby changed lines. The rule engine determines the count and line numbers. If Ollama is offline or a response fails validation, the rule findings remain available.

PL101 and PL102 include rule-based test ideas when Local AI is enabled. Check model-generated advice before applying it.

## Test the project

After installing the web dependencies, run the suite from the repository root.

```sh
.venv/bin/python -m unittest discover -v
```

The [tests](tests/) cover rule detection, changed-line filtering, AI response handling and the web API. They simulate model responses so the suite can run without Ollama. [GitHub Actions](.github/workflows/checks.yml) runs the suite on Python 3.12 and 3.14 for pushes and pull requests.

## Persistent Review Queue

PatchLens uses a SQLite-backed job queue to store review requests and manage their processing reliably.

### Reliability features

- Persistent job storage across application restarts.
- Duplicate event detection.
- Concurrent job claiming using database transactions.
- Automatic recovery of expired job claims.
- Retry scheduling with exponential backoff.
- A maximum of three processing attempts per job.

### Duplicate prevention

The queue uses two unique identifiers to prevent redundant work.

- **Delivery ID** prevents the same incoming event from being processed repeatedly.
- **Repository, pull request number and commit SHA** prevent multiple events from creating duplicate review jobs for the same code revision.

A new commit on an existing pull request can still trigger a new review.

## GitHub Webhook Processing

PatchLens includes a dedicated webhook receiver that validates incoming GitHub events before scheduling code reviews.

### Event validation

- HMAC-SHA256 signature verification.
- Request payload size limits.
- Pull request payload validation.
- Duplicate delivery detection.
- Repository-level event filtering.
- Separation of webhook and workbench endpoints.

### Supported pull request events

| Event | Behaviour |
|-------|-----------|
| Opened | Queue an eligible review |
| Reopened | Queue an eligible review |
| New commits pushed | Queue the updated revision |
| Ready for review | Queue an eligible review |
| Draft pull request | Ignore |
| Forked pull request | Ignore |
| Duplicate delivery | Skip duplicate processing |

Eligible events are submitted to the persistent SQLite review queue for background processing.

Webhook behaviour is currently tested using simulated GitHub deliveries. Live webhook deployment remains pending.

## GitHub App Integration

PatchLens implements a GitHub REST API client for retrieving pull request changes and managing automated review summaries.

### Authentication and permissions

- JWT-based GitHub App authentication.
- Repository-scoped installation access tokens.
- Read-only preview mode.
- Separate permissions for review publication.
- Environment-based configuration.

### Pull request operations

- Retrieve pull request metadata and changed files.
- Fetch source code for static analysis.
- Verify the latest commit before publishing a review.
- Create and update bot-generated review summaries.
- Skip unchanged review comments.
- Preserve comments belonging to other users.

### API failure handling

| Scenario | Behaviour |
|----------|-----------|
| HTTP 429 | Respect rate limit retry delays |
| HTTP 503 | Identify temporary service failures |
| Permission denied | Report non-retryable access errors |
| Outdated commit | Prevent stale review publication |

The GitHub client is currently tested using simulated API responses. Live installation and end-to-end validation remain pending.

## Background Review Worker

The background worker connects webhook processing, persistent
job storage, GitHub API communication and static code analysis
into a unified review pipeline.

### System Architecture

```mermaid
flowchart TD
    A[GitHub Pull Request] --> B[Webhook Receiver]
    B --> C[Signature Validation]
    C --> D[SQLite Job Queue]
    D --> E[Background Worker]
    E --> F[GitHub API Client]
    F --> G[Changed-line Analysis]
    G --> H[Generate Review Summary]
    H --> I[Publish Review Comment]
    I --> J{Successful?}
    J -->|Yes| K[Mark Job Completed]
    J -->|Temporary Failure| L[Schedule Retry]
    L --> D
```

### Reliability Features

- Persistent review job processing.
- Duplicate webhook detection.
- Retry scheduling with exponential backoff.
- Recovery from lost API responses.
- Duplicate comment prevention during retries.
- Stale commit detection.
- Partial review reporting for incomplete patches.
- Changed-line filtering to reduce unrelated findings.

## Failure Recovery Demonstration

An offline integration simulation reproduces a scenario
where the GitHub API saves a review comment but the worker
loses the response before receiving confirmation.

Run the simulation from the repository root after installing
the project dependencies.

```bash
.venv/bin/python -m tests.test_pipeline
```

### Observed Simulation Results

```text
Deliveries: ['queued', 'duplicate']
Worker: ['retry', 'done']
Job states: {'done': 1}
Comment writes: 1
```

| Metric | Result |
|--------|--------|
| Webhook deliveries | 2 |
| Unique review jobs | 1 |
| Worker attempts | 2 |
| Completed jobs | 1 |
| Comment writes | 1 |
| Duplicate comments | 0 |

The worker recovered from the simulated network failure
by checking for an existing bot-generated comment before
attempting another write.

This demonstration uses simulated GitHub API responses.
Live GitHub integration remains to be validated.

## Roadmap

- Configure a live GitHub App installation.
- Validate review publication on a real pull request.
- Measure review accuracy and processing latency.
- Containerize the application using Docker.
- Expand regression testing and architecture documentation.