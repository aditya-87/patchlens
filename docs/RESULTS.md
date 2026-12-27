# PatchLens benchmark results

## Current rule results

The rules found **13 of 13** labelled issues in the original snippets and **18 of 19** in the extended snippets. The extended set had two extra warnings, giving 90.0% precision and 94.7% recall.

| Set | Cases | Expected issues | Matches | Extra alerts | Misses |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Original snippets](../examples/review_cases.json) | 20 | 13 | 13 | 0 | 0 |
| [Extended snippets](../examples/extended_cases.json) | 34 | 19 | 18 | 2 | 1 |
| [Development edits](../examples/diffs.json) | 40 | 20 | 19 | 0 | 1 |
| [Reserved edits](../examples/diffs.json) | 12 | 6 | 5 | 0 | 1 |
| [PL119–PL121 regression edits](../examples/mistake_diffs.json) | 28 | 14 | 14 | 0 | 0 |
| [PL112, PL114 and PL120 regression edits](../examples/coverage_diffs.json) | 44 | 22 | 22 | 0 | 0 |

The [snippet evaluator](../lens/evaluate.py) counts occurrences of each rule code within a case. The [edit benchmark](../lens/benchmark.py) also requires the correct line. Keep the scores separate. These examples are hand-written, the reserved set has been rerun and the regression sets informed the rule changes. They cannot establish accuracy on unfamiliar repositories or the quality of AI suggestions.

### Where the rules still disagree with the labels

- In extended cases 11 and 12, PL115 flags a possible implicit return that the labels allow. In case 33, PL112 follows `f = add` and catches the missing argument in `f(1)`.
- In extended case 34, PL103 misses `x / (x - x)`. It calculates simple numeric constants such as `1 - 1` but does not simplify expressions involving variables.
- The development set still misses `inclusive-boundary-bug`. The reserved set misses `rectangle-bug`. Both require knowing the intended behavior.

### Reproduce the current counts

Run these commands from the repository root after [setup](../README.md#getting-started). They use the rules alone. Compare the counts above independently of the timing output.

```sh
.venv/bin/python -m lens.evaluate
for split in development holdout mistakes coverage
do
    .venv/bin/python -m lens.benchmark --split "$split"
done
```

## Original v0.1.0 baseline

The following detection and timing results describe an earlier implementation. The current rules catch both of the original misses.

PatchLens found **11 of 13 labelled issues** across 20 synthetic Python examples. Every reported rule code matched an expected code. Two examples exposed gaps in how the rules handle expressions.

### Detection quality

All three runs produced the same findings on the same [20 examples](../examples/review_cases.json). The [evaluator](../lens/evaluate.py) counts occurrences of each rule code within each example, including repeated codes. It matched the full set of expected counts in 18 of 20 examples.

| Rule | Check | Expected | Found | Missed | Extra |
| --- | --- | ---: | ---: | ---: | ---: |
| PL101 | Shared mutable default | 4 | 3 | 1 | 0 |
| PL102 | Bare exception handler | 1 | 1 | 0 | 0 |
| PL103 | Zero divisor | 5 | 4 | 1 | 0 |
| PL104 | Equality comparison with `None` | 3 | 3 | 0 | 0 |
| **Total** | | **13** | **11** | **2** | **0** |

- **Precision was 100.0%** because all 11 reports matched labels.
- **Recall was 84.6%** because the reviewer found 11 of the 13 labelled issues.

These scores apply only to this small, hand-written set. They do not measure line accuracy, AI explanation quality or performance on unfamiliar repositories.

#### Why two issues were missed

| Example | Input | What the original rules recognised |
| --- | --- | --- |
| 3 · PL101 | `def f(a=list()): pass` | The rule recognises list, dictionary and set literals. Python parses `list()` as a function call, so this default goes unflagged. |
| 11 · PL103 | `x = 10 / (1-1)` | The rule checks for a literal numeric zero. The divisor is a subtraction expression, and the reviewer does not evaluate it. |

Both examples remain in the reference set so future versions can be compared against this baseline.

### Local review latency

On 23 December 2026, the benchmark ran on an Apple M4 with macOS (Darwin arm64) and Python 3.13.15. The working tree on `perf/measure` contained the new benchmark files on top of base commit `3db29e9`. All 75 automated tests passed in a separate run.

Each review compared a 120-line file with a 121-line version that added `price = 4 / 0`. Each run began with 10 untimed warm-ups, followed by 500 sequential reviews. The timer covered the [local diff and rule checks](../lens/changes.py) only. GitHub requests, server processing, queue delays and AI inference were excluded.

| Run | Timed reviews | Median (p50) | 95th percentile (p95) |
| ---: | ---: | ---: | ---: |
| 1 | 500 | 0.344 ms | 0.359 ms |
| 2 | 500 | 0.348 ms | 0.364 ms |
| 3 | 500 | 0.351 ms | 0.367 ms |

Across the three runs, median review time ranged from **0.344 to 0.351 ms**. In each run, at least 475 of 500 reviews finished within that run’s p95.

## Live GitHub validation

On [pull request #13](https://github.com/aditya-87/patchlens/pull/13), the GitHub App published a rules-only summary for `examples/discount.py`. Each publish was triggered manually.

| Previewed commit | Line 5 | Findings | First publish | Repeat | Bot comments before → after repeat |
| --- | --- | ---: | --- | --- | --- |
| `42516e8e1df0` | `member == None` | 1 (PL104) | `created` | `unchanged` | 1 → 1 |
| `bef2d4b4d436` | `member is None` | 0 | `updated` | `unchanged` | 1 → 1 |

The corrected commit updated the original comment in place. This exercise did not test automatic webhook delivery.

### Local AI preview

An early read-only preview with `qwen2.5-coder:1.5b` incorrectly claimed that `==` bypasses custom equality methods. After [PR #15](https://github.com/aditya-87/patchlens/pull/15) constrained PL104 explanations, the model selected a reviewed sentence explaining why an identity check avoids calling a custom equality method. PatchLens supplied the test idea from the rule. This was a single example, separate from the benchmark.

## Comparing revisions

Use the [measurement guide](MEASUREMENT.md) and [scoring tests](../tests/test_eval.py) to compare revisions. Record the commit, Python version and machine with each run. To compare timings, repeat the same command on the same machine for each revision. Keep the original examples unchanged and report new examples separately.
