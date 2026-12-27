"""Map edits to updated-file lines. Use the complete source for Python syntax."""
from dataclasses import asdict
import re

from .boundaries import boundary_changes, integer_probes
from .contracts import disagreements
from .rules import inspect_source
from .source import source_lines, validate_text


_HUNK = re.compile(r"^@@ -([0-9]+)(?:,([0-9]+))? \+([0-9]+)(?:,([0-9]+))? @@(?: .*)?$")


def added_lines(patch: str, *, source: str | None = None) -> set[int]:
    """Reject incomplete hunks and, when available, check the new side against the blob."""
    lines = source_lines(source) if source is not None else None
    added = set()
    old_left = new_left = 0
    old_end = new_end = 0
    line = None
    for row in patch.removesuffix("\n").split("\n"):
        row = row.removesuffix("\r")
        head = _HUNK.fullmatch(row)
        if head:
            if old_left or new_left:
                raise ValueError("Incomplete patch hunk")
            old, old_left, line, new_left = (int(n) if n is not None else 1 for n in head.groups())
            # Empty ranges point to the line before the insertion/deletion.
            old_start = old - bool(old_left)
            new_start = line - bool(new_left)
            if old_start < old_end or new_start < new_end or not (old_left or new_left):
                raise ValueError("Invalid patch range")
            old_end, new_end = old_start + old_left, new_start + new_left
            if lines is not None and new_end > len(lines):
                raise ValueError("Patch outside source")
            continue
        if line is None:
            if row.startswith("@@"):
                raise ValueError("Invalid patch header")
            continue
        if row == "\\ No newline at end of file":
            continue
        if not row or row[0] not in " +-":
            raise ValueError("Invalid patch row")
        if row[0] != "+":
            old_left -= 1
        if row[0] != "-":
            new_left -= 1
            if new_left < 0:
                raise ValueError("Unexpected new-file line")
            if lines is not None:
                text = row[1:]
                if line == 1:
                    text = text.removeprefix("\ufeff")
                if text != lines[line - 1]:
                    raise ValueError("Patch does not match source")
            if row[0] == "+":
                added.add(line)
            line += 1
        if old_left < 0:
            raise ValueError("Unexpected old-file line")
    if line is None or old_left or new_left:
        raise ValueError("Missing or incomplete patch hunk")
    return added


def _changed_lines(old, new):
    """Anchor equal ends before matching repeated lines in the bounded middle."""
    start = 0
    a, b = len(old), len(new)
    while start < min(a, b) and old[start] == new[start]:
        start += 1
    while min(a, b) > start and old[a - 1] == new[b - 1]:
        a -= 1
        b -= 1
    old, new = old[start:a], new[start:b]
    if not old or not new:
        return set(range(start + 1, b + 1))

    # Longest common subsequence, capped at 1,500 x 1,500 cells by validate_text.
    # Keep one row of lengths and one byte per cell for reconstructing the edit.
    same, removed, added = 1, 2, 3
    lengths = [0] * (len(new) + 1)
    steps = []
    for original in old:
        row = bytearray(len(new))
        diagonal = 0
        for j, updated in enumerate(new, 1):
            above = lengths[j]
            if original == updated:
                lengths[j] = diagonal + 1
                row[j - 1] = same
            elif above >= lengths[j - 1]:
                row[j - 1] = removed
            else:
                lengths[j] = lengths[j - 1]
                row[j - 1] = added
            diagonal = above
        steps.append(row)

    changed = set()
    i, j = len(old), len(new)
    while i and j:
        step = steps[i - 1][j - 1]
        if step == added:
            changed.add(start + j)
        if step != added:
            i -= 1
        if step != removed:
            j -= 1
    changed.update(range(start + 1, start + j + 1))
    return changed


def review(source, before=None, changed=None, *, check_names=False, package=False, probe=False):
    if before is not None:
        validate_text(before)
    issues = inspect_source(source, check_names=check_names, package=package)
    full_file = changed is None and not (before or "").strip()
    if changed is None:
        lines = source_lines(source)
        changed = set(range(1, len(lines) + 1)) if full_file else _changed_lines(source_lines(before), lines)
    items = []
    for issue in issues:
        touched = next((i for i in range(issue.line, issue.end + 1) if i in changed), None)
        if touched is not None:
            items.append({**asdict(issue), "line": touched})
    report = {"changed": sorted(changed), "findings": items, "filtered": len(issues) - len(items)}
    notes = boundary_changes(before, source, changed)
    if notes:
        report["boundaries"] = notes
    if probe and full_file:
        probes = integer_probes(source)
        if probes:
            report["probes"] = probes
    contracts = disagreements(source, changed)
    if contracts:
        report["contracts"] = contracts
    return report
