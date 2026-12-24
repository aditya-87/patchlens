# PatchLens in two minutes

Show how PatchLens separates a new bug from an older warning, then explain why a retried review can leave one comment on a pull request.

[Setup](../README.md#getting-started) · [Design](DESIGN.md) · [Recorded results](RESULTS.md) · [GitHub setup](GITHUB.md)

## Before the demo

Use the [Python setup](../README.md#getting-started) and open two terminals at the repository root. The walkthrough uses sample code and an offline GitHub simulation. It can run without credentials, a public endpoint or a model.

**Terminal 1** starts the workbench. Leave this process running.

```sh
.venv/bin/python -m uvicorn lens.web:app --host 127.0.0.1 --port 8000
```

Open [the browser workbench](http://127.0.0.1:8000). Select **Updated invoice**, leave **Local AI** off and open the **Original** tab. Keep [the results table](RESULTS.md#live-github-validation) open in a second tab.

**Terminal 2** checks the setup before recording.

```sh
curl -sS http://127.0.0.1:8000/health
.venv/bin/python -m unittest discover
```

Look for `{"status":"ok"}` and a passing test suite. The documented revision ran 78 tests. Clear the terminal before starting the walkthrough.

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

> The warning disappears because the divisor is no longer zero. The right business calculation still depends on the actual quantity. These four rules cannot tell us what the quantity should be.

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

Point to `tp`, `fp`, `fn` and `mismatched_examples`. The benchmark should report 11 matches, no extra rule codes and two misses in examples 3 and 11. Timing varies by machine.

> The rules caught 11 of 13 labelled issues on 20 synthetic examples. One miss was a divisor written as one minus one. The rule recognizes a literal zero and leaves computed expressions unevaluated. The timing covers local comparison and rule checks only.

Stop the workbench with **Control+C** in Terminal 1.

## Optional live model check

With Ollama running and [the model installed](../README.md#local-ai), choose **Blank file** and paste this example.

```python
def discount(price, member=None):
    if member == None:
        return price
    return price * 0.9 if member else price
```

1. Leave **Local AI** off and choose **Run review**. Expect one PL104 finding on line 2.
2. Enable **Local AI** and run again. The count stays at one. Look for a reviewed observation or a labelled fallback. A fallback confirms that the rule still works when the model cannot provide an answer.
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
