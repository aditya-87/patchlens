# PatchLens benchmark results

PatchLens found **11 of 13 labelled issues** across 20 synthetic Python examples. Every reported rule code matched an expected code. Two examples exposed gaps in how the rules handle expressions.

## Detection quality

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

### Why two issues were missed

| Example | Input | What the [rules](../lens/rules.py) recognise |
| --- | --- | --- |
| 3 · PL101 | `def f(a=list()): pass` | The rule recognises list, dictionary and set literals. Python parses `list()` as a function call, so this default goes unflagged. |
| 11 · PL103 | `x = 10 / (1-1)` | The rule checks for a literal numeric zero. The divisor is a subtraction expression, and the reviewer does not evaluate it. |

Both examples remain in the reference set so future versions can be compared against this baseline.

## Local review latency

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

## Reproduce the benchmark

Use a revision containing the benchmark files. From the repository root with dependencies installed in `.venv`, run the test suite and then repeat the measurement three times.

```sh
.venv/bin/python -m unittest discover -v
for run in 1 2 3
do
    .venv/bin/python -m lens.evaluate
done
```

See the [measurement guide](MEASUREMENT.md) and [scoring tests](../tests/test_eval.py) for the evaluation method. Keep the original examples unchanged and report any new examples separately.
