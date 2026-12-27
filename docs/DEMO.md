# PatchLens in two minutes

Show how PatchLens separates a new bug from an older warning, then explain why a retried review can leave one comment on a pull request.

[Setup](../README.md#getting-started) · [Design](DESIGN.md) · [Recorded results](RESULTS.md) · [GitHub setup](GITHUB.md)

## Before the demo

Use the [Python setup](../README.md#getting-started) and open two terminals at the repository root. The walkthrough uses sample code and an offline GitHub simulation. It can run without credentials, a public endpoint or a model.

**Terminal 1** starts the workbench. Leave this process running.

```sh
.venv/bin/python -m uvicorn lens.web:app --host 127.0.0.1 --port 8000
```

Open [the browser workbench](http://127.0.0.1:8000). Select **Updated invoice**, choose **Rules only** and open the **Original** tab. Keep [the results table](RESULTS.md#live-github-validation) open in a second tab.

**Terminal 2** checks the setup before recording.

```sh
curl -sS http://127.0.0.1:8000/health
.venv/bin/python -m unittest discover
```

Look for `{"status":"ok"}` and a passing test suite. Clear the terminal before starting the walkthrough.

## Walkthrough

### 0:00–0:20 · Find the change

**Show** the original invoice. Point out `if tax == None:` on line 2. Switch to **Updated** and point out the new `unit_price` function.

> The original invoice already has a style issue. I want to know what this edit introduces. PatchLens reads the full file so it can understand the Python syntax, then filters findings to the changed lines.

### 0:20–0:45 · Fix the reported line

Select the **PL103** card. It highlights `return amount / 0` on line 8. Change the zero to `2` for the demonstration, keeping the indentation intact. Press **Command+Enter** or **Ctrl+Enter**.

| Checkpoint | Visible | Hidden | Reason |
| --- | ---: | ---: | --- |
| Updated invoice | 1 | 1 | The new division by zero overlaps the edit. |
| After changing the divisor | 0 | 1 | The old comparison is still outside the changed lines. |

> The warning disappears because the divisor is no longer zero. The right business calculation still depends on the actual quantity. These checks cannot tell us what the quantity should be.

### 0:45–1:05 · Explain the AI boundary

Open **Rule guide** and point to PL104. If you have a prepared local model, you can show an earlier reviewed example from [the local AI preview](RESULTS.md#local-ai-preview). Otherwise use the documented result.

> An early explanation reversed how Python equality works. An object can customize equality, while an identity check for None bypasses that method. PatchLens now lets the model choose from reviewed PL104 explanations and supplies a fallback if the choice is invalid. The rule determines the finding either way.

### 1:05–1:40 · Show what happens on a retry

Show [the two commits on PR #13](RESULTS.md#live-github-validation). The initial manual post created a summary with one PL104 finding. After the fix, the next manual post updated that same comment to zero. Repeating each post returned `unchanged`.

In **Terminal 2**, run the separate offline exercise.

```sh
.venv/bin/python -m tests.test_pipeline
```

The first three lines should read as follows.

```text
OFFLINE SIMULATION | No real GitHub calls
Deliveries: ['queued', 'duplicate'] | Worker: ['retry', 'done'] | Job states: {'done': 1}
Comment writes: 1
```

> The simulated GitHub service accepts the first write, but the worker loses the reply. On retry, the worker finds its existing summary and skips a second write. Two simultaneous publishers could still race, so this setup uses a single publisher.

### 1:40–2:00 · Report a result and a miss

```sh
.venv/bin/python -m lens.evaluate
```

Point to `tp`, `fp`, `fn` and `mismatched_examples`. The original set now gives 13 matches and no misses. The extended set reports 18 matches, two extra warnings and one miss. Its mismatched examples are 11, 12 and 34. Timing varies by machine.

> The checker catches the missing argument in case 33 even though the call uses an alias. Case 34 shows a limit. It can calculate `1 - 1`, but it misses the zero divisor in `x / (x - x)` for integer inputs. The timing covers local comparison and rule checks only.

Keep Terminal 1 running for the optional examples below. When finished, stop the workbench with **Control+C**.

## Check the 50-line examples

1. Select **Student report · 50 lines**. Expect ten findings with **Check names** enabled. Each example starts in **Rules only** mode.
2. Select **Errors (3)**. Click the **↓** button labelled **Next finding** three times. The editor highlights lines 28, 39 and 48. Clicking it again returns to line 28. **Copy all rules** still includes the full set of ten findings.
3. Select **Warnings (6)**, then open **Explanation and test idea** for PL114. Select the title to jump to line 40. You can also search for `PL114` inside **Rule guide**.
4. Correct `socre` to `score` and run again to see nine findings. Try **Reset example** and cancel. Your correction should remain.
5. Select **Corrected report · 50 lines** and confirm that the demo edit can be discarded. Expect zero findings.

In the original student report, inspect PL105 on line 6. An empty list makes the divisor zero. Two zero marks give a valid average of `0.0`. The corrected example chooses to raise `ValueError` for empty input. Returning zero would be a separate design choice.

## Compare a delivery fee at the cutoff

Select **Delivery fee · boundary**. The docstring promises free delivery for orders of 500 or more. The updated line deliberately changes `>=` to `>`. Expect zero rule findings. The workbench shows a boundary comparison and a possible docstring mismatch. At `delivery_fee(500)` the updated expression gives 50 while the docstring suggests 0.

| Order total | Original fee | Updated fee | Required fee |
| ---: | ---: | ---: | ---: |
| 499 | 50 | 50 | 50 |
| 500 | 0 | 50 | 0 |
| 501 | 0 | 0 | 0 |

The original and updated versions agree at 499. An AI suggestion that expects free delivery at 499 quotes the right line but contradicts the requirement. The regression test that catches this edit is `assert delivery_fee(500) == 0`.

Run **AI bug scan**. The only changed line already has a local comparison, so the model receives no request. **Copy report** includes the three inputs. Restore `>=` in **Updated** and review again. Both notes disappear when the updated line matches the original.

For a full-file check, reset the delivery example, leave **Updated** selected and switch off **Compare versions**. Select **AI bug scan** and run the review. The integer examples should give 50, 50 and 0 for inputs 499, 500 and 501. The table describes what the code does. Use the docstring to decide which output is wrong. This example needs no running model.

To try **AI bug scan** with a [local model](../README.md#local-ai), paste this into **Blank file**, select **AI bug scan** again and run the review.

```python
def area(width, height):
    """Return the area of a rectangle."""
    return width + height
```

The static checks give zero. A useful model suggestion would cite the addition on line 3. Manually check a rectangle with sides 2 and 3. Its area is 6 and the code returns 5. A model may miss it. Check the reported scan status before interpreting an empty result.

## Optional live model check

With Ollama running and [the model installed](../README.md#local-ai), choose **Blank file** and paste this example.

```python
def discount(price, member=None):
    if member == None:
        return price
    return price * 0.9 if member else price
```

1. Choose **Rules only** and choose **Run review**. Expect one PL104 finding on line 2.
2. Select **AI explanations** and run again. The count stays at one. Look for a reviewed observation or a labelled fallback. A fallback confirms that the rule still works when the model cannot provide an answer.
3. Change `member == None` to `member is None` and run again. The rule count should become zero. An optional general test idea does not count as a finding.

This short example uses different line numbers from the original [discount file](../examples/discount.py) on PR #13.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Python cannot find `lens` | Run commands from the directory containing `lens/` and `requirements.txt`. |
| Port 8000 is in use | Stop the previous server or container, then start one workbench. |
| Two findings appear on the invoice | Select **Updated invoice** again. Confirm that **Original** contains the existing comparison and **Updated** contains the added function. |
| The finding count shows a dash | Choose **Run review** after editing or changing the AI setting. |
| The model is unavailable | Continue with the rules. For a live model check, use native Python and verify the installed model with `ollama list`. |
| The PR link is private | Use the recorded results table or a redacted recording for viewers without repository access. |

## Recording and release checks

- [ ] Run the tests from a clean checkout and confirm the checks for the final commit.
- [ ] Reproduce the one-to-zero change in the invoice while one old warning stays hidden.
- [ ] Show the manual GitHub result and the offline retry result separately. Leave live webhook delivery marked unverified unless tested independently.
- [ ] Review the tracked files, commit history and any screenshots for private keys, environment values, personal details and private source.
- [ ] Confirm that all linked guides and diagrams render on the repository page before tagging a release.

For an optional workbench screenshot on macOS, use **Shift+Command+4** to capture only the sample editor and finding card. Save it as `docs/workbench.png`. After adding the image, the following Markdown can go under **Overview** in the root README.

```markdown
![PatchLens highlights a zero divisor on line 8 and hides one existing warning](docs/workbench.png)
```
