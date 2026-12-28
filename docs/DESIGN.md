# PatchLens system design

PatchLens parses a complete Python file, then uses the diff to decide which findings belong in a review. A developer can see a new division by zero without having to sort through warnings about code that was already there.

[README](../README.md) · [Rules](RULES.md) · [Review paths](#review-paths) · [Backend](#backend) · [API](#api-reference) · [Webhooks](#webhooks) · [Change filtering](#change-filtering) · [Background jobs](#background-jobs) · [GitHub comments](#github-comments) · [Local AI](#local-ai) · [Limits](#limits) · [Verification](#verification)

## Review paths

The browser workbench, manual GitHub commands and background worker share the same [rules](../lens/rules.py) and [change filter](../lens/changes.py). The workbench computes changed lines locally. Both GitHub paths read them from the PR patch.

```mermaid
flowchart TD
    Browser["Browser workbench"] --> Web["FastAPI /api/review"]
    Web --> Local["Compare original and updated text"]
    Hook["Signed GitHub event"] --> Gate{"Eligible event?"}
    Gate -->|No| Stop["Reject or ignore"]
    Gate -->|Yes| Queue[("SQLite queue")]
    Queue --> Worker["Worker"]
    Worker --> Fetch["Read PR patch and file contents"]
    CLI["Manual preview or post"] --> Fetch
    Fetch --> Core["Parse Python and filter findings"]
    Local --> Core
    Core --> Output{"Review path?"}
    Output -->|Browser| Cards["JSON and finding cards"]
    Output -->|Preview| Preview["Terminal summary"]
    Output -->|Publish| Check["Recheck commit and update PR summary"]
```

| Entry point | Input | Result |
| --- | --- | --- |
| [Browser](../lens/static/app.js) and [FastAPI](../lens/web.py) | The browser sends `source`, optional `before` and optional `check_names`, `ai` and `scan` flags to `POST /api/review`. | The UI shows findings and elapsed time. Comparison mode also shows how many warnings were hidden. Selecting a card highlights its line. Editing the source invalidates the previous result. |
| [Manual PR review](../lens/bot.py) | A PR number identifies the current revision. A manual post also requires the full previewed commit SHA. | Preview prints a summary. An explicit post can create or edit the bot comment. Neither command needs a queue. |
| [Webhook receiver](../lens/hooks.py) and [worker](../lens/bot.py) | A signed PR event identifies the repository, PR number and commit. | The receiver records eligible work in SQLite. A separately started worker with publishing enabled processes it. |

The [Docker image](../Dockerfile) starts the browser workbench. The [container check](../.github/workflows/container.yml) builds and runs the image, checks `GET /health` and runs the workbench HTTP tests against the container from the host. The receiver, worker and Ollama have separate lifecycles.

## Backend

The [workbench API](../lens/web.py) validates the request and passes the source to [the change filter](../lens/changes.py). The filter calls the same rules as the file command. The API adds optional notes and reports elapsed time for the review handler, including any requested inference.

The [GitHub client](../lens/github.py) exchanges an app-signed JWT for an installation token scoped to the configured repository. The [bot](../lens/bot.py) assembles a summary with commit, coverage, skipped files and findings. It checks both the bot identity and the `<!-- patchlens:summary:v1 -->` marker to find a previous comment.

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

## Change filtering

A diff hunk can start inside a function or a multiline expression. Parsing that fragment alone can lose the indentation and syntax needed to understand it. PatchLens uses `ast.parse` on the updated file without importing or executing the submitted program.

1. **Identify changed lines.** The workbench reviews the full file if the original is absent or blank. Otherwise it keeps the common prefix and suffix, then finds a longest common subsequence of the remaining lines. Unmatched lines in the updated file count as edits. The 1,500-line limit on each version caps the comparison at 2,250,000 cells. Identical lines can have several valid alignments, so a local comparison may differ from GitHub.
2. **Match findings to edits.** A finding has a start and end line. The filter reports its first changed line. If the span contains no changed line, the filter increments `filtered`.
3. **Keep the scope precise.** PL102 covers just the bare `except:` header. Changing a log statement in its body should leave an existing header warning hidden. For a multiline expression, editing any line in its span can bring an older warning back into view.

For GitHub reviews, `added_lines` counts the old and new lines of each hunk. The bot compares context and additions with the updated blob and checks the total number of additions. An incomplete or inconsistent patch makes that file a skip and the review partial. The bot does not fetch the old blob to verify deleted text.

[Source handling](../lens/source.py) treats LF, CRLF and CR as physical line endings. A form feed or Unicode separator in a string does not advance the Python line number. The diff, rule filter, AI evidence and explanations use the same positions.

### Regression example

In [`test_separated_lines`](../tests/test_regression.py), the original file contains only line 1. The edit appends a blank line and a division by zero.

| Updated line | Source | Review decision |
| ---: | --- | --- |
| 1 | `x = a == None` | Hide PL104 because this comparison was already present. |
| 2 | Blank line | Count the inserted line. It contains no expression to flag. |
| 3 | `y = 1 / 0` | Report PL103 on the new line. |

The expected finding lines are `[3]` and the hidden count is `1`. Reporting every warning would return `[1, 3]`. Dropping the blank line would move the new warning to line 2. The test catches both mistakes.

Two companion tests cover edits to a handler body (`test_exception_body_only`) and a comment inserted above an existing comparison (`test_shifted_line`). An unchanged line can move without becoming a new finding.

## What the static checks can infer

[Checks](../lens/checks.py) walks the syntax tree without importing the reviewed program. PL101 covers unshadowed collection constructors. PL103 folds a bounded subset of numeric literals with signs, addition, subtraction and multiplication. It avoids executing calls or expanding powers. PL105 checks whether a numeric length comparison in either order allows an empty collection on the path to division. Direct operations such as `xs.clear()` or `del xs[:]` can invalidate an earlier guard within its short lookback. Mutation, aliasing and indirect control flow can hide problems or cause warnings.

PL112 binds inert placeholders to plain top-level signatures. It follows simple module assignments like `charge = fee` in source order, including chains of these assignments. Each name must have a single binding in the file. Calls through an alias must appear on a later line. Decorators, argument expansion, ambiguous aliases and attribute calls are skipped. PL113 considers top-level imports and exempts explicit re-exports and package initializers on file-based paths. PL114 uses [lexical scopes](../lens/scopes.py) to look for visible names. Parameters belong to the function body. Defaults and decorators use the surrounding scope. Methods skip class attributes during bare name lookup. The first iterable of a comprehension uses the enclosing scope, while its loop variables stay inside. Direct uses of the standard `global_enum` decorator can expose enum members at module level.

The name check ignores assignment order and cannot guarantee that a name exists on every path. Star imports disable it. Type parameter names are treated conservatively. Dynamic exports, including updates to `globals()`, can still trigger warnings. PL115 considers a final conditional that can fall through in a function returning a value. Intentional implicit returns can also trigger it.

PL119 checks direct `remove`, `insert`, `pop`, `clear` and single-index deletion inside a loop over a name. A backwards walk distinguishes a guaranteed exit from a `continue` that bypasses a later `break`. The check skips rebinding, deferred generator or lambda bodies, aliases, attribute receivers and intentional worklist patterns such as `append`. Complex jumps and immediate consumption of generators can still fool it.

PL120 checks saved or returned results of in-place methods. For `reverse`, `append`, `extend`, `insert`, `clear` and `remove`, it checks the positional argument count and looks for a list literal, an unshadowed `list()` constructor or a simple list-annotated parameter with an unambiguous binding. For `sort`, it skips obvious constructors of local classes that define their own method. Other custom methods can still trigger warnings. PL121 skips ambiguous bindings of `NotImplemented`, including wildcard imports.

The 21 rules share a [message catalog](../lens/catalog.py) across the CLI, browser, GitHub and AI explanations. A rule has a code, severity, reason choices, fix and test idea. To add one, implement the check, register those fields and add both a triggering and a clean example.

## Webhooks

The [receiver](../lens/hooks.py) checks `X-Hub-Signature-256` against the HMAC-SHA256 signature of the raw body. It reads `X-GitHub-Event` and uses `X-GitHub-Delivery` to identify replays. It accepts `opened`, `reopened`, `synchronize` and `ready_for_review` events for open, non-draft pull requests originating in the configured repository.

The receiver and worker share the database at `local/jobs.sqlite3`. Run `.venv/bin/python -m lens.bot status` to see job counts. The [event setup guide](GITHUB.md#optional-event-processing) covers both processes.

## Background jobs

A single worker and a [SQLite queue](../lens/store.py) let a review survive a restart without requiring a separate message broker. The queue uses two unique keys. A delivery ID catches an exact replay. The combination of repository, PR number and head SHA catches separate deliveries for the same revision. A new commit gets a new job. A fresh delivery for a stale or failed revision resets its attempts. A replay, a running job or a completed revision stays unchanged.

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> running : Claim a due job
    running --> done : Publish or confirm existing summary
    running --> stale : PR or commit changed
    running --> pending : Retry after a delay
    running --> running : Reclaim expired lease
    running --> failed : Permanent error or attempts exhausted
    stale --> pending : Fresh delivery
    failed --> pending : Fresh delivery
```

A claim increments the attempt count and grants a ten-minute lease. The transaction ends before network calls begin. If a worker stops, another claim can recover the job after expiry. The worker renews a live lease just before calling the publisher. If the lease has expired or another worker has claimed the job, the worker skips publication. A previous lease holder cannot complete a reclaimed job. The worker reports a final failed attempt as `failed`.

Transient failures allow up to three attempts in total. The queue waits five seconds before the second attempt and ten before the third, or longer if GitHub requests it. Failed jobs remain available for inspection. Stale jobs stop because their requested revision is no longer eligible.

## GitHub comments

The [GitHub client](../lens/github.py) checks the PR head before review. It then looks for the app’s bot identity and the PatchLens marker in the same comment, scanning at most 300 comments. It checks the head again immediately before deciding whether to write.

| Existing bot summary | Action | Result |
| --- | --- | --- |
| None found after a complete search | Create a comment | `created` |
| Same body | Skip the write | `unchanged` |
| Different body | Edit the existing comment | `updated` |

If the search reaches three full pages without a match, publishing stops. If GitHub accepts a write but its reply is lost, a retry can find the existing summary. [`test_lost_reply`](../tests/test_pipeline.py) simulates this case and checks that only one write occurs.

**Remaining risk.** SQLite and GitHub cannot commit a change together. Concurrent publishers, delayed comment visibility or a new commit between the last check and the write can still cause duplicate or outdated feedback. Run one worker and avoid simultaneous manual posts for the same PR.

## Local AI

The [Ollama adapter](../lens/assistant.py) adds optional explanations after the rules have determined the findings and line numbers. The workbench can request notes for the first five findings. A read-only PR preview can include one explanation or a separate discovery scan. The worker and manual posts use rules only.

Each explanation request includes a short excerpt of changed lines, capped at 160 characters per line. The adapter checks the response shape and line number. A well-formed explanation can still reverse the meaning of a comparison.

All 21 rules constrain both attempts to reviewed reasons. Even a reply containing all the expected keywords can reverse a rule by adding “never”. Requiring an exact selection prevents that failure in the cart examples. PatchLens checks every selection against the allowed text and supplies test plans for all 21 rules. If the model fails, the first reviewed reason is shown as rule-based. The original failure status remains available and the fallback does not increase the model success count. The [coverage tests](../tests/test_ai_coverage.py) exercise both paths.

## Integer boundary comparisons

When both versions are available, the [comparison helper](../lens/boundaries.py) looks for a change between `>` and `>=` or between `<` and `<=` in either direction. It compares the syntax trees of same-named, undecorated top-level functions with a single return statement and an optional docstring. The remaining structure must match. It handles a direct comparison or a conditional with two distinct, statically known integer results. Complex expressions and ambiguous pairs receive no comparison.

For an ordinary integer parameter the helper computes three examples using only the comparison operator and known values. The middle row shows where behavior changes. A reviewer checks the requirement to decide whether that change is correct. Custom comparison methods and real caller inputs are outside this analysis.

The workbench and file scanner expose these notes in `boundaries` separately from rule and model findings. By default those lines skip free-form suggestions. Use `--include-flagged` in the file scanner to evaluate the model independently. The GitHub path uses changed line numbers without a complete original file, so these notes stay local.

With a missing or blank original, AI modes in the workbench and the default file scanner can return `probes`. Each shows the current results below, at and above a cutoff, with no claim about the intended behavior. This narrower case accepts only a single parameter, no defaults, a simple signature and the supported return shape. The whole simple function is excluded as a model target, including its docstring. Other functions remain eligible. The raw benchmark and `--include-flagged` remain independent. A probe can hide a different bug in that function. Neither a probe nor a comparison changes the static rule count.

## AI bug scan

The preview scanner sends one changed top-level function or method per request, with module imports. Nested definitions travel with their parent. Other changed lines form a final block with their enclosing module statements where available. For directly referenced names the scanner can add simple module assignments and function signatures as numbered context, up to 40 extra lines and 4,000 bytes within the request limit. One-line definitions include the body. This heuristic can miss indirect dependencies and ambiguous scopes. Only the original eligible lines can receive suggestions.

The scanner filters common naming and docstring complaints. It checks test ideas with explicit Expected and Actual, Predicted or Got labels. A bounded AST traversal can calculate a return expression on a simple path through if, elif, else and early returns for up to six numeric or boolean literal inputs. It supports basic arithmetic, single comparisons, conditional expressions and boolean combinations. Branch checks stop at six levels or more than twelve statements per block. A branch without an explicit supported result stays unchecked. It skips decorators, ambiguous signatures, calls inside expressions, indexing, powers, non-finite numbers, magnitudes above 10^15 and depth beyond 12. It never calls the submitted function.

The checker tracks the line numbers of the conditions and returns it reaches. If a supported input skips the cited statement, the workbench withholds the example and keeps the unverified suggestion for review. Repeated function bindings and ambiguous continuation lines can leave the output unchecked. Reaching a statement does not establish that every subexpression ran.

If the predicted value conflicts with the expression, the scanner replaces the test with a warning and the calculated value. It keeps the diagnosis unverified. If a local calculation agrees with both labeled results and the function has a docstring, the scanner keeps the lead and withholds the example. Otherwise identical labeled results cause rejection. A docstring is a clue about intent, even though its presence cannot establish the requirement. Unsupported examples can still appear without a calculation. A consistent prediction says nothing about whether the expected value or diagnosis is correct.

For a single top-level assignment, the scanner can reject narrowly worded claims of out-of-range literal indexing, mismatched flat unpacking and invalid decimal strings. It uses literal lengths, counts and decimal syntax. The integer check requires an isolated direct int call and assumes standard built-ins. These checks do not infer intent or validate arbitrary prose. For a supported operation that would fail if reached, the scanner replaces the model test with the locally inferred exception. The decimal check is limited to ASCII strings up to 64 characters. Dynamic inputs remain unchecked.

Workbench cards and copied notes distinguish a matching example, a conflicting prediction, a non-demonstrating example, a locally inferred exception and an unchecked output. Some claims using words such as “should” or “must” get a reminder to verify the requirement when neither an enclosing function nor the module has a docstring. This reminder does not filter findings. A matching output can still accompany a wrong explanation.

The scanner excludes blank lines and standalone comments. By default the workbench, file scanner and PR preview also exclude lines with existing rule findings from the list of eligible targets. These lines can still appear as context. Blocks without targets need no model request. This trades the chance to find another problem on the same line for less duplicate feedback. The standalone file scanner supports `--include-flagged` for an independent check.

The response schema lists each block's eligible line numbers. PatchLens checks those numbers again after decoding. It rejects incomplete or oversized batches, then checks the remaining items individually. One malformed item cannot hide an otherwise valid sibling. The scan reports counts of malformed suggestions, rule overlaps, ineligible locations, inadequate quotes and duplicate line and quote pairs. These checks cannot establish that a diagnosis or its test is correct.

The scan limits each file to 12 blocks and each numbered block to 16,000 UTF-8 bytes. The default is an 8,192-token context and 800 predicted tokens. A 120-second budget governs starting requests and setting HTTP timeouts. The workbench reports incomplete or unavailable scans separately. A PR preview shares the time budget across files. No model output is executed.

### Checking claims against simple functions

After validating the line and quote, the scanner can filter three narrow kinds of model claims. It recognizes a direct integer or float conversion with an explicit ValueError handler returning a constant, a first numeric branch claimed to be blocked by a later or nonexistent earlier check, and an integer assignment described as an increment on an ordinary dictionary. The workbench lists these rejection reasons separately.

These heuristics assume standard built-ins, ordinary dictionaries and unrestricted numeric inputs for comparisons. They apply to isolated, undecorated functions with simple parameters. A custom mapping, a domain restriction, or a mixed claim could invalidate the inference. Unrecognized wording can pass through. The scanner never imports or calls the submitted functions. Filtering a claim does not certify the surrounding function.

### Docstring checks

The local workbench and file preview show a possible mismatch when a changed, single-line return disagrees with a supported docstring. The calculation uses the same bounded arithmetic as the prediction checker. The checker never calls the submitted function or runs doctest. Each card shows one input, the calculated value, and the result suggested by the documentation. The requirement itself can be wrong or stale.

The most general format is an explicit example with a positional call and a numeric or boolean result on the next line.

```python
def double(amount):
    """Return twice the input.

    >>> double(4)
    8
    """
    return amount + 2
```

The checker considers only direct, undecorated top-level functions with simple signatures, a short docstring and one return. It supports up to six literal arguments. Unsupported or ambiguous expressions may be skipped. It also recognizes a small set of complete English statements about two-number averages, inclusive pass thresholds and free shipping. These templates use ordinary numeric semantics. Arbitrary prose, rounding policies and inferred business rules are outside scope. The checks stop at the first mismatch in each function. Passing an example cannot establish general correctness.

A separate scanner filter discards bare integer or floor division labels on simple true-division expressions under ordinary numeric semantics. It leaves mixed expressions with // and specific explanations for inspection. All AI suggestions remain unverified.

## Limits

| Boundary | Behaviour |
| --- | --- |
| Source file | Up to 48,000 UTF-8 bytes and 1,500 lines. The static rules cannot establish runtime correctness. |
| Pull request | One configured repository, no forks, at most 100 changed files. The first 10 eligible Python files consume the review budget, including skipped candidates. |
| Summary | Show up to 12 findings and retain the total. Missing patches, invalid source or inconsistent addition counts lead to a partial review. |
| Data | The queue stores delivery IDs, job identifiers, status and retry metadata. The reviewer handles source in memory. Keep the app key outside the repository. |
| Operations | The receiver and worker need access to the same writable SQLite database. Before adding workers, measure queue age, retry rates and rate-limit errors. Multiple publishers would need coordination per PR. |

## Verification

Run these checks from the repository root with the project environment installed.

```sh
.venv/bin/python -m unittest tests.test_regression -v
.venv/bin/python -m tests.test_pipeline
.venv/bin/python -m unittest discover -v
```

With Node.js 24 or 26, run `node --test tests/workbench_state.cjs` for simulated responses and `.venv/bin/python -m tests.workbench_http` for a temporary local API server. Both tests use a simulated DOM. Use the [browser demo](DEMO.md) to check rendering.

The pipeline simulation uses a fake GitHub client and a temporary database. [Recorded results](RESULTS.md) cover the separate live PR exercise and local benchmark. The [container guide](CONTAINER.md) explains how to check startup independently.
