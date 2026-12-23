"""Small labeled fixture set and reproducible, rules-only microbenchmark."""
from collections import Counter
import json
from math import ceil
from pathlib import Path
import platform
from statistics import median
from time import perf_counter_ns

from .changes import review


def score(cases):
    tp = fp = fn = 0
    misses = []
    for i, case in enumerate(cases, 1):
        actual = Counter(f["code"] for f in review(case["source"], case.get("before"))["findings"])
        target = Counter(case["expected"])
        tp += sum((target & actual).values())
        fp += sum((actual - target).values())
        fn += sum((target - actual).values())
        if target != actual:
            misses.append(i)
    return {"tp": tp, "fp": fp, "fn": fn, "mismatched_examples": misses}


def benchmark(repeats=500):
    original = "".join(f"value_{i} = {i}\n" for i in range(120))
    updated = original + "price = 4 / 0\n"
    for _ in range(10):
        review(updated, original)
    times = []
    for _ in range(repeats):
        start = perf_counter_ns()
        review(updated, original)
        times.append((perf_counter_ns() - start) / 1e6)
    return median(times), sorted(times)[ceil(0.95 * repeats) - 1]


if __name__ == "__main__":
    cases = json.loads(Path("examples/review_cases.json").read_text())
    result = score(cases)
    print("Fixture set only | rule codes per example |", len(cases), "examples")
    print(result)
    tp, fp, fn = result["tp"], result["fp"], result["fn"]
    print(f"Precision {tp/max(tp+fp,1):.1%} | Recall {tp/max(tp+fn,1):.1%}")
    print("Python", platform.python_version(), platform.system(), platform.machine())
    p50, p95 = benchmark()
    print(f"500 sequential 121-line reviews | p50 {p50:.3f} ms | p95 {p95:.3f} ms")
    print("In-process rules and diff only. Excludes GitHub, server, queue and AI.")
