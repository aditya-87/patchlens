"""Small Python reviewer. Parses text, never imports or runs the reviewed program."""
import argparse
import ast
from dataclasses import dataclass
from pathlib import Path

MAX_BYTES = 48_000
MAX_LINES = 1500


@dataclass(frozen=True, order=True)
class Finding:
    line: int
    code: str
    severity: str
    title: str
    fix: str
    # A multi-line expression may be changed below its first line.
    end: int


def inspect_source(source: str) -> list[Finding]:
    try:
        size = len(source.encode())
    except UnicodeEncodeError:
        raise ValueError("File must be UTF-8 Python text.") from None
    if size > MAX_BYTES or len(source.splitlines()) > MAX_LINES:
        raise ValueError("File exceeds the 48 KB or 1,500 line limit.")
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ValueError(f"Invalid Python near line {exc.lineno}. Check the syntax.") from None
    except (RecursionError, OverflowError):
        raise ValueError("Expression is too deeply nested.") from None

    issues = []

    def add(node, code, severity, title, fix, single=False):
        end = node.lineno if single else node.end_lineno or node.lineno
        issues.append(Finding(node.lineno, code, severity, title, fix, end))

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for value in node.args.defaults + node.args.kw_defaults:
                if isinstance(value, (ast.Dict, ast.List, ast.Set)):
                    add(value, "PL101", "warning", "Shared mutable default",
                        "Use None as the default and create a fresh collection inside the function.")
        elif isinstance(node, ast.ExceptHandler) and node.type is None:
            add(node, "PL102", "warning", "Bare exception handler",
                "Catch the specific error, such as ValueError for invalid numeric text.", True)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)):
            right = node.right
            if (isinstance(right, ast.Constant) and type(right.value) in (int, float)
                    and right.value == 0 and not (isinstance(node.op, ast.Mod)
                    and isinstance(node.left, ast.Constant) and isinstance(node.left.value, str))):
                add(node, "PL103", "error", "Literal zero divisor",
                    "Check the denominator and define what should happen when it is zero.")
        elif isinstance(node, ast.Compare):
            parts = [node.left] + node.comparators
            for index, op in enumerate(node.ops):
                pair = parts[index:index + 2]
                if isinstance(op, (ast.Eq, ast.NotEq)) and any(
                        isinstance(v, ast.Constant) and v.value is None for v in pair):
                    add(node, "PL104", "style", "Equality check against None",
                        "Use is None or is not None to test identity.")
                    break
    return sorted(issues)


def main():
    parser = argparse.ArgumentParser(description="Review one Python file without running it.")
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        with args.file.open("rb") as handle:
            findings = inspect_source(handle.read(MAX_BYTES + 1).decode("utf-8-sig"))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    for item in findings:
        print(f"{item.code}  line {item.line}  {item.title}\n       {item.fix}")
    print(f"{len(findings)} finding(s)")


if __name__ == "__main__":
    main()
