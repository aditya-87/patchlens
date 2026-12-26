"""Replay small model outputs offline, including clean and ambiguous examples."""
from unittest import TestCase

import httpx

from lens.ai_review import ai_review
from tests.test_discovery import ITEM, reply

CAP = 'def cap(n):\n    """Limit the result to 100."""\n    return n'
CLAIM = "The result should be capped at 100."


class ExampleQuality(TestCase):
    def review(self, source, test="Input: 2 Expected: 3 Actual: 2", problem=CLAIM):
        lines = source.splitlines()
        issue = dict(ITEM, line=len(lines), evidence=lines[-1].strip(), test=test, problem=problem)
        result = ai_review(source, [len(lines)], httpx.MockTransport(lambda req: reply(issue)))
        self.assertEqual(result["failed_blocks"], 0)
        return result

    def exception(self, source, kind):
        finding, = self.review(source, "This returns four.", "The operation fails.")["findings"]
        self.assertIn(kind, finding["test"])
        self.assertNotIn("returns four", finding["test"])
        self.assertEqual(finding["prediction_check"], "local_exception")

    def test_negative_index(self):
        self.exception("last = (7,9,4)[-4]", "IndexError")

    def test_starred_unpack(self):
        self.exception("a,*middle,b = [42]", "ValueError")

    def test_decimal_separator(self):
        self.exception('n = int("8__015")', "ValueError")

    def test_ambiguous_conversion(self):
        for source in ('n = int("１２")', 'int = convert\nn = int("8__015")', 'n = int(get_text())'):
            with self.subTest(source=source):
                item, = self.review(source, problem="Check the conversion.")["findings"]
                self.assertNotIn("prediction_check", item)

    def test_withhold_non_demonstrating_example(self):
        item, = self.review(CAP, "cap(25) == 25, expected 25, got 25")["findings"]
        self.assertEqual(item["prediction_check"], "no_difference")
        self.assertNotIn("cap(25)", item["test"])
        self.assertEqual(item["problem"], CLAIM)

    def test_equal_without_contract(self):
        result = self.review("def cap(n):\n    return n", "cap(25) Expected: 25 Got: 25")
        self.assertEqual(result["rejected_by_reason"], {"same_result": 1})

    def test_distinguishing_example(self):
        test = "cap(125) Expected: 100 Actual: 125"
        item, = self.review(CAP, test)["findings"]
        self.assertEqual(item["test"], test)
        self.assertEqual(item["prediction_check"], "consistent")
        self.assertNotIn("check_requirement", item)

    def test_missing_requirement(self):
        item, = self.review("def cap(n):\n    return n")["findings"]
        self.assertTrue(item["check_requirement"])

    def test_module_docstring(self):
        item, = self.review('"""Limit the result to 100."""\ndef cap(n):\n    return n')["findings"]
        self.assertNotIn("check_requirement", item)

    def test_conflicting_prediction_precedes_equal_labels(self):
        item, = self.review(CAP, "cap(125) Expected: 100 Actual: 100")["findings"]
        self.assertEqual(item["prediction_check"], "conflict")
        self.assertIn("125", item["test"])

    def test_style_only_feedback(self):
        for phrase in ("too generic", "ambiguous"):
            result = self.review("def choose(x): return x",
                                 problem=f"The function name 'choose' is {phrase}.")
            self.assertEqual(result["rejected_by_reason"], {"style_only": 1})

    def test_verbose_unpack_message(self):
        claim = "ValueError: not enough values to unpack (expected 3, got 2)"
        result = self.review("a,b,*rest = [1,2]", problem=claim)
        self.assertEqual(result["rejected_by_reason"], {"valid_unpack": 1})
        item, = self.review("a,b,*rest = [1]", problem=claim)["findings"]
        self.assertEqual(item["prediction_check"], "local_exception")

    def test_unrelated_unpack_comment(self):
        result = self.review("a,b,*rest = [1,2]", problem="Unpacking error in nested loop.")
        self.assertEqual(len(result["findings"]), 1)

    def test_different_predicted_label(self):
        result = self.review("def active(x): return x == 'enabled'",
                             "active(123) # Expected: False # Different predicted: False")
        self.assertEqual(result["rejected_by_reason"], {"same_result": 1})

    def test_equal_labels_but_different_calculation(self):
        item, = self.review(CAP, "cap(125) Expected: 100 Different predicted: 100")["findings"]
        self.assertEqual(item["prediction_check"], "conflict")

    def test_assertion_repeats_expected(self):
        item, = self.review(CAP, "cap(20) == 20 expected: 20 predicted: 25")["findings"]
        self.assertEqual(item["prediction_check"], "conflict")
        self.assertIn("20", item["test"])
