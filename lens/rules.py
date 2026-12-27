"""Small Python reviewer. Parses text, never imports or runs the reviewed program."""
import argparse
import ast
from pathlib import Path

from .checks import Checks, Finding
from .source import MAX_BYTES as MAX_BYTES, MAX_LINES as MAX_LINES
from .source import read_source, validate_text


def inspect_source(source: str, *, check_names=False, package=False) -> list[Finding]:
    validate_text(source)
    try:
        tree = ast.parse(source)
        return Checks(tree, check_names=check_names, package=package).run()
    except SyntaxError as exc:
        raise ValueError(f"Invalid Python near line {exc.lineno}. Check the syntax.") from None
    except (RecursionError, OverflowError):
        raise ValueError("Expression is too deeply nested.") from None


def main():
    parser = argparse.ArgumentParser(description="Review one Python file without running it.")
    parser.add_argument("file", type=Path)
    parser.add_argument("--snippet", action="store_true", help="Allow names defined outside a pasted fragment")
    args = parser.parse_args()
    try:
        source = read_source(args.file)
        findings = inspect_source(source, check_names=not args.snippet, package=args.file.name == "__init__.py")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    for item in findings:
        print(f"{item.code}  line {item.line}  {item.title}\n       {item.fix}")
    print(f"{len(findings)} finding(s)")


if __name__ == "__main__":
    main()
