"""Regression checks for common false positives. Extend with your own examples."""
from unittest import TestCase

from lens.changes import review


class RegressionTests(TestCase):
    def test_exception_body_only(self):
        before = "try: run()\nexcept:\n    log(1)"
        after = "try: run()\nexcept:\n    log(2)"
        self.assertEqual(review(after, before)["findings"], [])

    def test_shifted_line(self):
        existing = "if a == None: pass"
        self.assertEqual(review("# greeting\n" + existing, existing)["findings"], [])

    def test_separated_lines(self):
        before = "x = a == None"
        after = before + "\n\ny = 1 / 0"
        result = review(after, before)
        lines = [item["line"] for item in result["findings"]]
        self.assertEqual(lines, [3])
        self.assertEqual(result["filtered"], 1)
