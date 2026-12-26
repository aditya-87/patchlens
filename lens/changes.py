"""Map a GitHub patch to NEW file lines. Use full source for Python syntax."""
from dataclasses import asdict
from difflib import SequenceMatcher
import re

from .boundaries import boundary_changes, integer_probes
from .rules import inspect_source
from .contracts import disagreements


def added_lines(patch: str) -> set[int]:
    added = set()
    line = None
    for row in patch.split("\n"):
        head = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", row)
        if head:
            line = int(head.group(1))
        elif line is not None:
            if row.startswith("+"):
                added.add(line)
                line += 1
            elif row.startswith(" "):
                line += 1
            elif row and not row.startswith(("-", "\\")):
                raise ValueError("Invalid patch row")
    if line is None:
        raise ValueError("Missing patch header")
    return added


def review(source, before=None, changed=None, *, check_names=False, package=False, probe=False):
    issues = inspect_source(source, check_names=check_names, package=package)
    lines = source.splitlines()
    full_file = changed is None and not (before or "").strip()
    if changed is None:
        changed = set(range(1, len(lines) + 1))
        if before is not None:
            changed.clear()
            diff = SequenceMatcher(None, before.splitlines(), lines)
            for op, _, _, start, stop in diff.get_opcodes():
                if op in ("replace", "insert"):
                    changed.update(range(start + 1, stop + 1))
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
