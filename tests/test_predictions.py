"""Use synthetic model replies. Never invoke submitted functions."""
import ast
from unittest import TestCase
from unittest.mock import patch

import httpx

from lens.ai_review import ai_review
from lens.benchmark import measure
from lens.predictions import check_example
from tests.test_discovery import ITEM, SOURCE, reply


class PredictionTests(TestCase):
    def check(self, expression, test, args="x"):
        tree = ast.parse(f"def f({args}):\n    return {expression}")
        return check_example(tree, 2, test)

    def test_parity(self):
        result = self.check("x % 2 == 1", "f(4) # Expected: False # Predicted: True")
        self.assertEqual(result, ("conflict", False))

    def test_conversion(self):
        result = self.check("x / 60", "f(2) Expected: 120 Predicted: 120.0")
        self.assertEqual(result, ("conflict", 2 / 60))

    def test_precedence(self):
        self.assertEqual(self.check("a + b / 2", "f(2, 4) Expected: 3 Got: 3.0", "a,b"),
                         ("conflict", 4))

    def test_numbers_and_booleans(self):
        self.assertEqual(self.check("x * 0.2", "Input: 100 Expected: 80 Actual: 20")[0], "consistent")
        self.assertEqual(self.check("x > 1", "f(3) Expected: 0 Actual: 1")[0], "conflict")

    def test_no_calls(self):
        with patch("builtins.print") as output:
            for expr, example in [("print(x)", "f(2)"), ("x", "f(print(2))")]:
                self.assertEqual(self.check(expr, example+" Expected: 1 Got: 2"), (None, None))
            output.assert_not_called()

    def test_limits(self):
        for expr in ["x ** 1000000", "x[0]", "x / 0", "x * 1e50", "x"+"+1"*16,
                     "2 ** 2", "x.real", "x * 'text'", "unknown", "1e999"]:
            with self.subTest(expr=expr):
                self.assertEqual(self.check(expr, "f(4) Expected: 1 Got: 2"), (None, None))

    def test_wrong_signature_or_function(self):
        for example in ["other(5)", "f(x=1,x=2)", "f()", "f(1,2)", "f(y=1)", "f(**{})"]:
            self.assertEqual(self.check("x", example+" Expected: 1 Got: 2"), (None, None))

    def test_skip_decorators_and_multi_statement(self):
        for text in ["@wrap\ndef f(x):\n return x", "def f(x):\n x += 1\n return x"]:
            self.assertEqual(check_example(ast.parse(text), 3, "f(1) Expected: 1 Got: 2"),
                             (None, None))

    def test_boolean_short_circuit(self):
        self.assertEqual(self.check("x or y", "f(False, True) Expected: False Got: True", "x,y"),
                         ("consistent", True))

    def test_style_only(self):
        style = dict(ITEM, problem="The function name 'area' is not descriptive.")
        result = ai_review(SOURCE, [2], httpx.MockTransport(lambda req: reply(style, ITEM)))
        self.assertEqual(result["rejected_by_reason"], {"style_only": 1})
        self.assertEqual(result["findings"], [ITEM])

    def test_suppress_conflicting_test_and_count(self):
        item = dict(ITEM, test="area(2, 3) Expected: 6 Predicted: 9")
        case = dict(id="area", before="pass", source=SOURCE, expected=[[2, "contract"]])
        data = measure([case], scan=True, details=True, transport=httpx.MockTransport(lambda r: reply(item)))
        finding = data["details"][0]["findings"][0]
        self.assertEqual(data["prediction_checks"], {"conflict": 1})
        self.assertIn("gives 5", finding["test"])
        self.assertNotIn("Predicted: 9", str(data))
        self.assertEqual(finding["problem"], ITEM["problem"])

    def test_equal_prediction_labels(self):
        for label in ("Got", "Actual", "Predicted"):
            self.assertEqual(self.check("x", f"f(2) Expected: 2 # {label}: 2")[0], "same_result")
