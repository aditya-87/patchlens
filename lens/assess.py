"""Summarize reviewer-supplied judgments for a saved --details AI benchmark."""
import argparse
from collections import Counter
import json
from pathlib import Path

LABELS = ("correct", "partial", "incorrect", "uncertain", "unreviewed")


def _summary(counts):
    decided = sum(counts[label] for label in ("correct", "partial", "incorrect"))
    return {**{label: counts[label] for label in LABELS}, "decided": decided,
            "fraction_correct_among_decided": round(counts["correct"] / decided, 4) if decided else None}


def assess(run):
    if (run.get("mode") not in ("combined", "ai") or not isinstance(run.get("details"), list)
            or not run["details"] or len(run["details"]) != run.get("cases")):
        raise ValueError("Use an AI or combined benchmark with all detail rows.")
    if run.get("incomplete") != 0:
        raise ValueError("Only complete runs can be assessed.")
    all_notes, on_target = Counter(), Counter()
    for row in run["details"]:
        targets = {line for line, _ in row["expected"]}
        for item in row["findings"]:
            label = item.get("diagnosis_review", "unreviewed")
            if label not in LABELS:
                raise ValueError(f"Invalid diagnosis_review in {row['id']}. Choose from {LABELS}.")
            all_notes[label] += 1
            if item["line"] in targets:
                on_target[label] += 1
    return {"split": run.get("split"), "engine": run["engine"], "mode": run["mode"],
            "ai_suggestions": sum(all_notes.values()), "all": _summary(all_notes),
            "on_expected_lines": _summary(on_target)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        raw = json.loads(args.path.read_text(encoding="utf-8"))
        runs = raw if isinstance(raw, list) else [raw]
        if not runs:
            raise ValueError("No runs in this file.")
        print(json.dumps([assess(run) for run in runs], indent=2))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
