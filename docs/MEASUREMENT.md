# Measuring PatchLens

Run `.venv/bin/python -m lens.evaluate` from the repository. It compares counts of rule codes per example with a small hand-written reference set. It does not score line positions or language-model suggestions. Add a separate test for line positions when that is the question.

## Two rule-code sets

The 20 original snippets use partial-file mode. All 13 labelled issues now match, including the two earlier misses. The separate [34-case set](../examples/extended_cases.json) uses name checks. It records 18 matches, two extra PL115 warnings for possible implicit returns in cases 11 and 12, and one miss in case 34. PL112 now catches the alias call in case 33. The engine does not infer that `x-x` will be zero for ordinary integers.

## Line-level benchmark

The [52 synthetic edits](../examples/diffs.json) consist of 26 buggy changes paired with 26 clean ones. Each case includes both source versions. Use the 40 development edits for tuning. Reserve the other 12 for a separate comparison. This is a small, hand-written suite. It cannot establish general performance.

```sh
.venv/bin/python -m lens.benchmark
.venv/bin/python -m lens.benchmark --split holdout
```

The static scorer matches the line and rule code. It reports false alarms, misses, affected clean edits and mean seconds per review, including the diff. On development edits it found 19/20 issues and missed an inclusive boundary. On the reserved split it found 5/6 and missed the rectangle formula. The earlier score was 4/6. The alias pattern was already known from the extended examples, so the new result is a repeat comparison. Neither split produced an extra alert. See the 34-case set above for extra warnings.

### Scope, call and list regression checks

Run `.venv/bin/python -m lens.benchmark --split coverage --details`. The [44 edits](../examples/coverage_diffs.json) pair each buggy change with a clean alternative. These cases guided development. The same line and rule labels were used before and after the changes.

| Rule | Earlier matches | Current matches | Clean edits flagged before / after |
| --- | ---: | ---: | ---: |
| PL112, function aliases | 0/5 | 5/5 | 0 / 0 |
| PL114, name visibility | 1/9 | 9/9 | 0 / 0 |
| PL120, list mutations | 1/8 | 8/8 | 0 / 0 |

Run `.venv/bin/python -m tests.stdlib_review` for a separate offline compatibility check. It reads public, top-level Python files from the local standard library, excluding symlinks. The reviewer parses source text without running the files. It prints warning locations so changes can be inspected directly.

On Linux, 120 modules on Python 3.12.16 and 104 on Python 3.13.5 fit the limits. Each installation had 26 additional files exceeding the limits. The first scope implementation flagged six uses of exported enum names in `calendar.py`. After handling that decorator, warning locations and codes matched the earlier version on these files. Existing warnings remain, including dynamic enum exports in `plistlib.py`. Counts vary by installation. The modules have no correctness labels, so the counts cannot measure precision or recall.

### Regression checks for PL119 to PL121

Run `.venv/bin/python -m lens.benchmark --split mistakes`. The [28 additional edits](../examples/mistake_diffs.json) pair 14 mistakes with 14 clean changes. On the earlier implementation, PL119 missed one issue and raised three extra warnings. PL120 missed one and raised one extra warning. PL121 matched all four issues. After tuning, the exact line and rule match on all 14 issues with no extras. These are regression checks. They leave the original development and reserved splits unchanged and cannot establish results on new projects.

### Optional model runs

The model benchmark scans independently, including lines that the workbench would compare locally. In the [delivery example](DEMO.md#compare-a-delivery-fee-at-the-cutoff), a suggestion that quotes line 3 and expects a zero fee at 499 gets a line match. Count that diagnosis and its proposed test as incorrect. The only changed result is at 500. The [regression test](../tests/test_boundaries.py) replays this failure with a simulated model response.

If the models are installed locally, run each on the same split. The commands below are examples. No live model score is included.

```sh
.venv/bin/python -m lens.benchmark --ai --model qwen2.5-coder:1.5b --details
.venv/bin/python -m lens.benchmark --ai --model qwen2.5-coder:7b --details
.venv/bin/python -m lens.benchmark --ai --model qwen3.5:9b --details
```

Use `--split holdout` after tuning. Model output uses line matches only. Check every claim and test idea before counting a correct diagnosis. A wrong claim on a labelled line can inflate the line score. Incomplete cases stay in the denominator and cause a nonzero exit. Record the status, missed cases, rejected quotes and hardware alongside the timings. A missing model does not constitute an accuracy result.

### Optional workbench state test

With Node.js installed, run `node --test tests/workbench_state.cjs` from the repository root. It simulates a successful scan, a connection failure, a stale click and a retry using a minimal document and HTTP stubs. It also checks that copied notes and the on-screen warning agree when an example skips the cited statement. Check the layout and hidden tabs in a browser separately.

## Original v0.1.0 reference baseline

20 synthetic cases. The supplied implementation found 11 of 13 intended issues with zero extra rule codes in that set. It missed `list()` as a default argument and a computed divisor of `1-1`. The benchmark deliberately retains these cases. A high score on hand-written examples cannot establish real-world performance.

- Precision asks how many reported issues matched the labels. Calculate TP / (TP + FP).
- Recall asks how many labeled issues were found. Calculate TP / (TP + FN).
- p50 is the median elapsed time. 95% of measured samples complete at or below p95. Only the local diff and rule checks are timed. Ten warm-ups precede 500 sequential 121-line comparisons.

## Measure your own changes

Record the commit, machine, Python version, date and three runs. Preserve the original cases. Add five unseen examples before changing the rules and score them separately. Include misses and explain at least one. Do not describe the local timing as end-to-end GitHub latency.

## Check the model separately

Try a shared default, an invalid integer, a zero divisor, a None comparison and a correct file. Write the expected behavior first. Capture model name, whether the quoted line exists, whether the proposed test is runnable after editing, and whether the expected result is correct. Keep the raw examples synthetic. Report actual counts, including unavailable or invalid outputs. If no model ran, say so.

## Live integration evidence

Record the PR number, previewed commit, count of visible bot comments before and after a repeat, and what happened on a new commit. Report offline simulations separately. Never include a key, token, webhook secret or unredacted settings screenshot.

## Compare AI discovery with the workbench

Run these from the repository root with Ollama running. Keep the model fixed when comparing modes.

```sh
.venv/bin/python -m lens.benchmark --ai --model qwen2.5-coder:7b --details
.venv/bin/python -m lens.benchmark --combined --model qwen2.5-coder:7b --details
.venv/bin/python -m lens.benchmark --split logic --ai --model qwen2.5-coder:7b --details
```

The first command keeps the original 40 development edits and scans all changed lines independently. The second uses the workbench's rule and comparison exclusions with name checks enabled. It scores rule and AI findings together by line, listing rule findings separately in each detail row. Local comparison tables are informational and earn no detection credit. Skipped cases covered locally are complete. Inspect the status counts before comparing timings, since skipping a request saves time.

The [logic set](../examples/logic_diffs.json) pairs ten incorrect implementations with ten correct ones. Each changes only the return expression under a written requirement. These are development examples. Keep the reserved split separate. A line match alone does not verify the explanation or test. Check both against the contract and record any incorrect predictions. The runner never executes submitted examples.

The AI benchmark records prediction_checks for accepted model suggestions. A consistent result matches the return expression on one input. An `off_path` result means that input skipped the cited statement, so PatchLens withheld the example. The suggestion still counts toward line matching. A conflict means PatchLens withheld the model test. Unchecked examples lack a supported calculation. Review each explanation separately because these counts cannot measure whether a requirement is correct.

## Additional paired examples

Run `.venv/bin/python -m lens.benchmark --split challenge --ai --model qwen2.5-coder:7b --details` for six new buggy edits and six clean controls. Check the [examples](../examples/challenge_diffs.json) manually. They exercise indexing, unpacking, decimal parsing, thresholds, unit conversion and clamping. The development and holdout splits are unchanged. These twelve examples are synthetic and will become regression examples once used for tuning.

## Testing new examples

Run `.venv/bin/python -m lens.benchmark --split transfer --ai --model qwen2.5-coder:7b --details` to review [eight buggy edits and eight clean controls](../examples/transfer_diffs.json). Report these synthetic examples separately from the challenge and development results. Keep the original holdout separate.

In `prediction_checks`, `local_exception` means a local check replaced the test with an inferred exception. With `no_difference`, the proposed input gives the expected result and the scanner withholds the example. Neither label validates the diagnosis. Inspect `check_requirement` in individual findings for reminders about possible assumptions. Compare fresh model runs separately from replays of saved findings, which only exercise filtering and formatting.

## Incremental AI results

Run the following from the project directory with Ollama available.

```sh
.venv/bin/python -m lens.benchmark --combined --split contrast --model qwen2.5-coder:7b --details
```

The [contrast set](../examples/contrast_diffs.json) contains eight buggy edits and their eight clean counterparts. It includes arithmetic contracts, predicates, exception handling and two cases covered by existing rules. Compare against the development split separately. These small hand-written sets do not estimate accuracy on arbitrary repositories. Once used for tuning, treat the contrast set as regression coverage. The original holdout stays separate.

In combined mode, the contribution object gives rules first credit for each expected line occurrence. AI earns credit only for remaining matches. Duplicate or unexpected findings count as extras for the engine that reported them. The same breakdown appears on each detail row.

- rule_matches + ai_added_matches = tp
- rule_extras + ai_extras = fp
- missed = fn

A line match can carry an incorrect explanation or expected value. Inspect the actual diagnostic, test and clean controls before assessing usefulness. Results with incomplete scans require a retry. Offline replay of previously accepted suggestions only measures filtering of those suggestions.

## Checking an explanation independently of its location

Combined reports count possible docstring mismatches under `contract_advisories`. Inspect each row's `contracts` for its input and values. This count stays separate from rule and AI detection scores. An AI suggestion removed for an incorrect explanation can reduce measured line recall even when the workbench still shows a useful calculation.

AI and combined CLI exports with `--details` include a `diagnosis_review` field on each AI finding. Keep the original JSON unchanged. In a copy, review the problem description against the benchmark source and requirement. Use one label per suggestion.

| Label | Meaning |
| --- | --- |
| correct | Identifies the underlying mistake and explains it accurately. |
| partial | Identifies a real symptom but the explanation is incomplete. |
| incorrect | Misstates the behavior, cause or requirement. |
| uncertain | Evidence is insufficient to decide. |
| unreviewed | No decision recorded. This is also the default for older files. |

Run `.venv/bin/python -m lens.assess reviewed.json` from the repository. It accepts one detailed run or an array of complete runs. The tool summarizes supplied judgments only. It reports all AI suggestions and the subset on expected lines separately. The denominator includes correct, partial and incorrect judgments. Only correct counts in the numerator. With no decided labels the fraction is null. Keep counts alongside percentages. Report the reviewer and whether the cases influenced development. The calculation label on a proposed test is independent of the diagnosis.
