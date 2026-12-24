"""Display text shared by the workbench, CLI, GitHub and Ollama adapter."""
from typing import NamedTuple


class Rule(NamedTuple):
    severity: str
    title: str
    fix: str
    reasons: tuple[str, ...]  # First choice is also the offline explanation.
    test: str
    writing_prompt: str = ""


RULES = {
    "PL101": Rule(
        "warning", "Shared mutable default",
        "Use None as the default and create a fresh collection inside the function.",
        (
            "Python creates the default collection once. Calls that omit it can share changes made by earlier calls.",
            "Mutating the default can affect later calls that omit the argument. Passing a fresh collection avoids this.",
        ),
        "Call the function twice, omitting the optional collection both times. "
        "After the fix, the second call should not inherit changes from the first.",
        "Explain how calls that omit the argument can share earlier changes. "
        "Mention the omitted argument and the shared default. Avoid claiming that every call uses it.",
    ),
    "PL102": Rule(
        "warning", "Bare exception handler",
        "Catch the specific error, such as ValueError for invalid numeric text.",
        (
            "A bare except catches unexpected failures too. This can hide a bug by treating it like an expected error.",
            "A bare except can catch KeyboardInterrupt and SystemExit, preventing an intended interruption or exit.",
        ),
        "Check that the expected exception still gets handled. Trigger an unrelated "
        "exception in the same block and check that it propagates after the fix.",
        "Explain why catching unexpected exceptions here can hide a bug. "
        "Do not judge the fallback value or invent a requirement.",
    ),
    "PL103": Rule(
        "error", "Zero divisor",
        "Check the denominator and define what should happen when it is zero.",
        (
            "The divisor is zero. For ordinary numbers this operation raises ZeroDivisionError when reached.",
            "For built-in numbers, a zero divisor prevents this expression from producing a numeric result.",
        ),
        "Check the result with a known nonzero divisor. If zero is possible, test its intended handling separately.",
    ),
    "PL104": Rule(
        "style", "Equality check against None",
        "Use is None or is not None to test identity.",
        (
            "An identity check for None avoids calling a custom equality method.",
            "An object can compare equal to None even when it is a different object.",
            "Equality can invoke a custom comparison method, while an identity check for None bypasses it.",
        ),
        "Try None and an object that compares equal to None. "
        "Verify that the condition distinguishes the two by identity.",
    ),
    "PL105": Rule(
        "warning", "Possibly empty divisor",
        "Check for an empty collection before dividing by its length.",
        (
            "An empty collection has length zero, so this operation can raise ZeroDivisionError.",
            "The length can be zero if empty input reaches this arithmetic operation.",
        ),
        "Try an empty collection and a collection with two values. Check both outcomes against the intended behavior.",
    ),
    "PL106": Rule(
        "error", "Index outside sequence",
        "Use an index within the sequence or handle the missing position explicitly.",
        (
            "A sequence with n elements has valid indexes from negative n through n minus one.",
            "Reading beyond either end of a built-in sequence raises IndexError.",
        ),
        "Try the first and last valid positions and the positions just outside both ends.",
    ),
    "PL107": Rule(
        "error", "Incompatible operands",
        "Check the intended operation and convert the operands to compatible types.",
        (
            "These built-in operand types do not support this operation together.",
            "Python raises TypeError for this combination of operand types.",
        ),
        "Exercise both types with representative values and verify the result and its type.",
    ),
    "PL108": Rule(
        "warning", "Repeated dictionary key",
        "Keep one entry per key or collect all intended values under that key.",
        (
            "A later value replaces an earlier value under the same dictionary key.",
            "Equal dictionary keys share one entry, so only the last assigned value survives.",
        ),
        "Check the number of entries and the value stored under the repeated key.",
    ),
    "PL109": Rule(
        "warning", "Unreachable statement",
        "Remove the dead statement or put it on a path that can reach it.",
        (
            "Control leaves this block before the statement can run.",
            "The preceding control flow prevents execution from reaching this statement.",
        ),
        "Exercise each exit path and verify that required work happens before leaving.",
    ),
    "PL110": Rule(
        "warning", "Constant truth value in condition",
        "Compare each alternative explicitly or use a membership test. Check for an accidental tuple.",
        (
            "This condition contains a value whose truth does not depend on the input.",
            "A constant truth value can cause the same branch to run for different inputs.",
        ),
        "Try an input that should take the branch and one that should skip it.",
    ),
    "PL111": Rule(
        "error", "Zero step",
        "Use a nonzero step with the intended direction.",
        (
            "A step of zero cannot advance through a range or a built-in sequence.",
            "Python rejects zero as the step of a range or built-in sequence slice.",
        ),
        "Check forward and reverse steps, then verify the intended response to zero.",
    ),
    "PL112": Rule(
        "error", "Function call does not match signature",
        "Match the arguments to the function definition, including required keyword-only parameters.",
        (
            "The supplied arguments cannot bind to this function signature.",
            "Python checks the number, names and kinds of arguments before entering the function.",
        ),
        "Try the minimum required arguments and a call using optional parameters by name.",
    ),
    "PL113": Rule(
        "style", "Possibly unused import",
        "Remove the import if unused. Keep imports needed for registration or an intentional re-export.",
        (
            "No direct reference to this import was found in the supplied file.",
            "An unnecessary import can add startup work or an avoidable dependency.",
        ),
        "After cleanup, check startup and any public imports or registration side effects.",
    ),
    "PL114": Rule(
        "warning", "Possibly undefined name",
        "Check the spelling, import or definition. Disable name checks for incomplete snippets.",
        (
            "No binding for this name was found in the supplied Python file or standard built-ins.",
            "Looking up a missing name can raise NameError when this code runs.",
        ),
        "Check the path in a clean environment without variables left over from an earlier session.",
    ),
    "PL115": Rule(
        "warning", "Possible missing return",
        "Check whether every path should return a value. Make any intentional None result explicit.",
        (
            "Reaching the end of a function implicitly returns None.",
            "A caller expecting a result can receive None on an uncovered branch.",
        ),
        "Check the return value for inputs on both sides of the condition.",
    ),
    "PL116": Rule(
        "warning", "Identity comparison with a literal",
        "Use == or != to compare values. Reserve identity checks for singletons such as None.",
        (
            "Equal values can be separate objects, so an identity comparison can give an unintended result.",
            "Object reuse can make an identity check appear to work for some literal values.",
        ),
        "Compare two equal values created separately and then two different values.",
    ),
    "PL117": Rule(
        "error", "Invalid integer text",
        "Pass decimal text to int or explicitly specify the intended base.",
        (
            "The supplied string cannot be parsed as a base-ten integer.",
            "This literal will raise ValueError during ordinary decimal integer conversion.",
        ),
        "Check a valid number, signed decimal text and invalid text.",
    ),
    "PL118": Rule(
        "error", "Unpacking length mismatch",
        "Match the number of targets to the values or use a starred target for extra values.",
        (
            "The number of values cannot satisfy this unpacking assignment.",
            "Python raises ValueError when a fixed sequence cannot fill the unpacking targets.",
        ),
        "Try the expected sequence length and a sequence with one fewer or one more value.",
    ),
    "PL119": Rule(
        "warning", "Collection changed while looping",
        "Loop over a copy, such as list(items), or build a new collection.",
        (
            "Changing the size of a collection during iteration can skip items or raise RuntimeError.",
            "The loop and the change use the same collection, so the loop may not visit what you expect.",
        ),
        "Try two matching values next to each other and check that both are handled.",
    ),
    "PL120": Rule(
        "warning", "Saved result of an in-place method",
        "Call sort or reverse on its own line, or use sorted or reversed to get a result.",
        (
            "The list methods sort and reverse change the list in place and return None.",
            "Saving or returning this result can pass None to later code instead of a list.",
        ),
        "Check that the saved or returned value contains the expected items in order.",
    ),
    "PL121": Rule(
        "error", "Raising NotImplemented",
        "Raise NotImplementedError instead.",
        (
            "NotImplemented is not an exception, so raising it produces a TypeError.",
            "NotImplemented is a value for comparison and arithmetic methods to return, not an error to raise.",
        ),
        "Call the method and check that it raises NotImplementedError.",
    ),
}
