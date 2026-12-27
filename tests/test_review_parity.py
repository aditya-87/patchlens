"""Verify the same labelled changes through the API and a read-only PR preview."""
from difflib import unified_diff
import json
from pathlib import Path
import re
from unittest import TestCase

from lens.bot import summarize
from lens.web import app
from tests.local_client import LocalClient


class PullRequest:
    """A single Python file with a patch generated independently of the workbench."""

    def __init__(self, before, source):
        self.text = source
        rows = list(unified_diff(before.splitlines(), source.splitlines(), lineterm=""))[2:]
        self.file = {"filename": "sample.py", "status": "modified", "sha": "b" * 40,
                     "patch": "\n".join(rows), "additions": sum(r.startswith("+") for r in rows)}

    def files(self, number):
        return [self.file]

    def source(self, sha):
        return self.text


class ReviewParity(TestCase):
    def check_edit(self, before, source, expected):
        response = LocalClient(app).post("/api/review", json={
            "before": before, "source": source, "check_names": True,
        })
        self.assertEqual(response.status_code, 200, response.text)
        report = response.json()
        self.assertEqual(report["ai"]["status"], "off")
        self.assertEqual([[f["line"], f["code"]] for f in report["findings"]], expected)

        body = summarize(PullRequest(before, source), 7, "a" * 40)
        self.assertIn("1 Python files checked · 0 skipped", body)
        self.assertIn(f"{report['filtered']} existing findings hidden", body)
        self.assertIn(f"· {len(expected)} finding(s) on changed lines", body)
        rows = re.findall(r"^- `sample\.py:(\d+)` \*\*(PL\d+)\*\*", body, re.M)
        self.assertEqual([[int(line), code] for line, code in rows], expected)

    def test_labelled_edits(self):
        cases = json.loads(Path("examples/coverage_diffs.json").read_text(encoding="utf-8"))
        self.assertEqual(len(cases), 44)
        for case in cases:
            with self.subTest(case=case["id"]):
                self.check_edit(case["before"], case["source"], case["expected"])

    def test_separate_hunks_hide_existing_error(self):
        before = "x = 1\n" + "# unchanged\n" * 4 + "old = 1/0\n" + "# unchanged\n" * 4 + "y = 1"
        source = before.replace("x = 1", "x = 1/0").replace("y = 1", "y = missing")
        self.check_edit(before, source, [[1, "PL103"], [11, "PL114"]])

    def test_edit_inside_multiline_expression(self):
        before = "def save(xs: list):\n    return xs.append(\n        1\n    )"
        self.check_edit(before, before.replace("1", "2"), [[3, "PL120"]])

    def test_deletion_only(self):
        self.check_edit("x = 1/0\ny = 3", "x = 1/0", [])
