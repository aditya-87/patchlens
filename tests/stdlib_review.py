"""Optional local compatibility check. Read module text without importing targets."""
from collections import Counter
from pathlib import Path
import sys
import sysconfig

from lens.rules import inspect_source
from lens.source import read_source


def main():
    root = Path(sysconfig.get_path("stdlib"))
    findings = Counter()
    reviewed = skipped = 0
    for path in sorted(root.glob("*.py")):
        if path.name.startswith("_") or not path.is_file() or path.is_symlink():
            continue
        try:
            text = read_source(path)
        except (ValueError, OSError) as exc:
            print("Skipped", path.name, exc)
            skipped += 1
            continue
        issues = inspect_source(text, check_names=True)
        reviewed += 1
        findings.update(issue.code for issue in issues)
        if issues:
            print(path.name, " ".join(f"{i.code}@{i.line}" for i in issues))
    if not reviewed:
        raise SystemExit("No readable standard library modules found.")
    print("Python", sys.version.split()[0], "reviewed", reviewed, "skipped", skipped)
    print("Warnings by rule", dict(sorted(findings.items())))
    print("These counts describe compatibility only. No correctness labels are available.")


if __name__ == "__main__":
    main()
