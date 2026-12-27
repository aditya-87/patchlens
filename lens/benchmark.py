"""Score small labeled diffs. AI line matches require human review of each explanation."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
from statistics import mean
from time import perf_counter

from .ai_review import ai_review
from .assistant import model_options
from .changes import review
from .boundaries import local_lines


def contribution(expected, rule_lines, ai_lines):
    """Credit rules first, counting each expected occurrence at most once."""
    matched = expected & rule_lines
    extra = (expected - matched) & ai_lines
    return dict(rule_matches=sum(matched.values()), rule_extras=sum((rule_lines - matched).values()),
                ai_added_matches=sum(extra.values()), ai_extras=sum((ai_lines - extra).values()),
                missed=sum((expected - matched - extra).values()))


def measure(cases, *, scan=False, combined=False, details=False, transport=None):
    scan = scan or combined
    by_engine = Counter()
    advisories = Counter(on_expected_lines=0, on_other_lines=0)
    reasons = Counter()
    statuses = Counter()
    predictions = Counter()
    counts = Counter(tp=0, fp=0, fn=0, clean_cases_with_alerts=0, rejected=0, incomplete=0)
    missed = []
    times = []
    rows = []
    for case in cases:
        start = perf_counter()
        report = review(case["source"], case["before"], check_names=True, probe=combined)
        if scan:
            rules = report["findings"] if combined else []
            result = ai_review(case["source"], report["changed"], transport,
                               rule_lines={r["line"] for r in rules},
                               boundary_lines=local_lines(report) if combined else ())
            statuses[result["status"]] += 1
            reasons.update(result["rejected_by_reason"])
            counts["rejected"] += result["rejected"]
            counts["incomplete"] += int(result["status"] not in {
                "ready", "covered by rules", "compared locally", "no changes"
            })
            findings = result["findings"]
            predictions.update(f.get("prediction_check", "unchecked") for f in findings)
            expected = Counter(line for line, _ in case["expected"])
            actual = Counter(item["line"] for item in findings)
            if combined:
                rule_lines = Counter(item["line"] for item in rules)
                credit = contribution(expected, rule_lines, actual)
                by_engine.update(credit)
                advisory_lines = {n["line"] for n in report.get("contracts", ())}
                advisories["on_expected_lines"] += len(advisory_lines & set(expected))
                advisories["on_other_lines"] += len(advisory_lines - set(expected))
                actual.update(rule_lines)
        else:
            findings = report["findings"]
            expected = Counter(tuple(pair) for pair in case["expected"])
            actual = Counter((item["line"], item["code"]) for item in findings)
        times.append(perf_counter() - start)
        counts["tp"] += sum((expected & actual).values())
        counts["fp"] += sum((actual - expected).values())
        counts["fn"] += sum((expected - actual).values())
        counts["clean_cases_with_alerts"] += int(not expected and bool(actual))
        if expected != actual:
            missed.append(case["id"])
        if details:
            row = {"id": case["id"], "expected": case["expected"], "findings": findings}
            if scan:
                row.update(status=result["status"], problems=result["problems"])
                row["rejected_by_reason"] = result["rejected_by_reason"]
                if combined:
                    row["rule_findings"] = rules
                    row["contribution"] = credit
                    row["contracts"] = report.get("contracts", [])
            rows.append(row)

    tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
    output = {
        "engine": model_options()["model"] if scan else "PatchLens rules",
        "match": "line only, verify claims manually" if scan else "line and rule code",
        "cases": len(cases), **counts, "mismatches": missed,
        "precision": round(tp / (tp + fp), 4) if tp + fp else None,
        "recall": round(tp / (tp + fn), 4) if tp + fn else None,
        "mean_seconds_per_review": round(mean(times), 6) if times else None,
    }
    if scan:
        output.update(mode="combined" if combined else "ai", statuses=dict(statuses),
                      rejected_by_reason=dict(reasons), prediction_checks=dict(predictions))
    if details:
        output["details"] = rows
    if combined:
        output["contribution"] = dict(by_engine)
        output["contract_advisories"] = dict(advisories)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    splits = ("development", "holdout", "mistakes", "logic", "challenge", "transfer", "contrast", "coverage")
    parser.add_argument("--split", choices=splits, default="development")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--combined", action="store_true", help="Score rules and workbench AI by line.")
    modes.add_argument("--ai", action="store_true", help="Score AI discovery by line. Uses local Ollama.")
    parser.add_argument("--model", help="Override PATCHLENS_MODEL for this run")
    parser.add_argument("--details", action="store_true", help="Include each result for manual verification")
    args = parser.parse_args()
    if args.model:
        if not (args.ai or args.combined):
            parser.error("--model requires --ai or --combined")
        os.environ["PATCHLENS_MODEL"] = args.model
    filename = {"development": "diffs.json", "holdout": "diffs.json",
                "mistakes": "mistake_diffs.json"}.get(args.split, f"{args.split}_diffs.json")
    cases = json.loads((Path("examples") / filename).read_text(encoding="utf-8"))
    batch = [case for case in cases if case["split"] == args.split]
    result = measure(batch, scan=args.ai, combined=args.combined, details=args.details)
    if args.details and (args.combined or args.ai):
        for row in result["details"]:
            for item in row["findings"]:
                item["diagnosis_review"] = "unreviewed"
    print(json.dumps({"split": args.split, **result}, indent=2))
    if result["incomplete"]:
        raise SystemExit("Incomplete model benchmark. Check the model and inspect --details.")


if __name__ == "__main__":
    main()
