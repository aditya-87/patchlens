# PatchLens rules

[Back to the README](../README.md) · [Workbench controls](REFERENCE.md#workbench-controls)

These 21 checks run locally. Search for a code in the workbench’s **Rule guide** to see its explanation.

[How the checks work](DESIGN.md#what-the-static-checks-can-infer) · [Known limits](DESIGN.md#limits)

| Code | Severity | Example | Why it matters | Suggested change |
| --- | --- | --- | --- | --- |
| PL101 | Warning | `def add(item, cart=[]):` | A mutable default may retain changes between calls. | Default to `None` and create a fresh collection inside the function. |
| PL102 | Warning | `except:` | A bare handler can also catch a keyboard interrupt. | Catch the specific exception you expect. |
| PL103 | Error | `amount / 0` | Division, floor division or remainder by zero, including simple constant expressions, can fail. | Check the divisor and define how to handle zero. |
| PL104 | Style | `member == None` | An object can customize equality. | Use `is None` or `is not None` for identity. |
| PL105 | Warning | `sum(xs) / len(xs)` | An empty collection has length zero, so this operation can raise ZeroDivisionError. | Check for an empty collection before dividing by its length. |
| PL106 | Error | `[10, 20][2]` | A sequence with n elements has valid indexes from negative n through n minus one. | Use an index within the sequence or handle the missing position explicitly. |
| PL107 | Error | `"age" + 21` | These built-in operand types do not support this operation together. | Check the intended operation and convert the operands to compatible types. |
| PL108 | Warning | `{"x": 1, "x": 2}` | A later value replaces an earlier value under the same dictionary key. | Keep one entry per key or collect all intended values under that key. |
| PL109 | Warning | `return 1  # followed by more work` | Control leaves this block before the statement can run. | Remove the dead statement or put it on a path that can reach it. |
| PL110 | Warning | `if role == "A" or "B":` | This condition contains a value whose truth does not depend on the input. | Compare each alternative explicitly or use a membership test. Check for an accidental tuple. |
| PL111 | Error | `range(0, 5, 0)` | A step of zero cannot advance through a range or a built-in sequence. | Use a nonzero step with the intended direction. |
| PL112 | Error | `greet()  # requires name` | The supplied arguments cannot bind to this function signature. | Match the arguments to the function definition, including required keyword-only parameters. |
| PL113 | Style | `import math  # never used` | No direct reference to this import was found in the supplied file. | Remove the import if unused. Keep imports needed for registration or an intentional re-export. |
| PL114 | Warning | `print(socre)` | No visible definition or standard built-in was found for this name in the current scope. | Check the spelling, import or definition. Disable name checks for incomplete snippets. |
| PL115 | Warning | `if ok: return 1  # final branch` | Reaching the end of a function implicitly returns None. | Check whether every path should return a value. Make any intentional None result explicit. |
| PL116 | Warning | `status is 200` | Equal values can be separate objects, so an identity comparison can give an unintended result. | Use == or != to compare values. Reserve identity checks for singletons such as None. |
| PL117 | Error | `int("two")` | The supplied string cannot be parsed as a base-ten integer. | Pass decimal text to int or explicitly specify the intended base. |
| PL118 | Error | `x, y = [1]` | The number of values cannot satisfy this unpacking assignment. | Match the number of targets to the values or use a starred target for extra values. |
| PL119 | Warning | `for x in items: items.remove(x)` | Changing the size of a collection during iteration can skip items or raise RuntimeError. | Loop over a copy, such as `list(items)`, or build a new collection. |
| PL120 | Warning | `a = items.sort()` | List methods such as `sort` and `append` change the list in place and return `None`. | Call the method on its own line, then use the updated list. Copy the list first if needed. |
| PL121 | Error | `raise NotImplemented` | `NotImplemented` is not an exception, so raising it produces a `TypeError`. | Raise `NotImplementedError` instead. |

The [catalog](../lens/catalog.py) supplies the messages, reasons and test ideas. The command line, browser and GitHub integration check names by default. For partial snippets, turn off **Check names** or use `python3 -m lens.rules --snippet file.py`. The rule engine remains usable with just Python.

The [rule engine](../lens/checks.py) walks Python’s abstract syntax tree (AST). A comment containing `except:` has no exception handler node, so it produces no warning. PL102 covers the handler header only. Editing a log statement inside the handler leaves an unchanged header hidden.
