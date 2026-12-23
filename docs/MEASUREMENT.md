# Measuring PatchLens

Run `.venv/bin/python -m lens.evaluate` from the repository. It compares counts of rule codes per example with a small hand-written reference set. It does not score line positions or language-model suggestions. Add a separate test for line positions when that is the question.

## Reference baseline

20 synthetic cases. The supplied implementation found 11 of 13 intended issues with zero extra rule codes in that set. It misses `list()` as a default argument and a computed divisor of `1-1`. The benchmark deliberately retains these cases. A high score on hand-written examples cannot establish real-world performance.

- Precision asks how many reported issues matched the labels. Calculate TP / (TP + FP).
- Recall asks how many labeled issues were found. Calculate TP / (TP + FN).
- p50 is the median elapsed time. 95% of measured samples complete at or below p95. Only the local diff and rule checks are timed. Ten warm-ups precede 500 sequential 121-line comparisons.

## Measure your own changes

Record the commit, machine, Python version, date and three runs. Preserve the original cases. Add five unseen examples before changing the rules and score them separately. Include misses and explain at least one. Do not describe the local timing as end-to-end GitHub latency.

## Check the model separately

Try a shared default, an invalid integer, a zero divisor, a None comparison and a correct file. Write the expected behavior first. Capture model name, whether the quoted line exists, whether the proposed test is runnable after editing, and whether the expected result is correct. Keep the raw examples synthetic. Report actual counts, including unavailable or invalid outputs. If no model ran, say so.

## Live integration evidence

Record the PR number, previewed commit, count of visible bot comments before and after a repeat, and what happened on a new commit. Report offline simulations separately. Never include a key, token, webhook secret or unredacted settings screenshot.
