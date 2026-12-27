"""Use Python's physical source lines for edits, syntax positions and AI evidence."""
from pathlib import Path

MAX_BYTES = 48_000
MAX_LINES = 1500


def source_lines(source: str) -> list[str]:
    # str.splitlines also splits on form feeds and Unicode separators in Python strings.
    lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not lines[-1]:
        lines.pop()
    return lines


def validate_text(source: str) -> None:
    try:
        size = len(source.encode())
    except UnicodeEncodeError:
        raise ValueError("File must be UTF-8 Python text.") from None
    if size > MAX_BYTES or len(source_lines(source)) > MAX_LINES:
        raise ValueError("File exceeds the 48 KB or 1,500 line limit.")


def read_source(path: Path) -> str:
    # Allow three optional UTF-8 BOM bytes and read one more to detect overflow.
    with path.open("rb") as handle:
        source = handle.read(MAX_BYTES + 4).decode("utf-8-sig")
    validate_text(source)
    return source
