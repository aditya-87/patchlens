"""Regression and negative controls for locally checkable AI statements."""
import ast
from unittest import TestCase
import httpx

from lens.ai_review import ai_review
from lens.predictions import check_example
from tests.test_discovery import ITEM, reply

INDEX = "IndexError: list index out of range"
UNPACK = "Unpacking error"
INT = "Invalid literal for int() with base 10"


class LiteralChecks(TestCase):
    def scan(self, source, problem, reason=None, exception=None):
        line = len(source.splitlines())
        issue = dict(ITEM, line=line, evidence=source.splitlines()[-1], problem=problem)
        result = ai_review(source, [line], httpx.MockTransport(lambda req: reply(issue)))
        if exception:
            self.assertEqual(len(result["findings"]), 1)
            note = result["findings"][0]
            self.assertEqual(note["prediction_check"], "local_exception")
            self.assertIn(exception, note["test"])
            self.assertEqual(note["problem"], issue["problem"])
        else:
            self.assertEqual(result["findings"], [] if reason else [issue])
        self.assertEqual(result["rejected_by_reason"], {reason: 1} if reason else {})

    def test_index_limits(self):
        for i in (-2, -1, 0, 1):
            self.scan(f"answer = ['a','b'][{i}]", INDEX, "valid_index")
        for i in (-3, 2):
            self.scan(f"answer = ['a','b'][{i}]", INDEX, exception="IndexError")

    def test_index_ambiguous(self):
        self.scan("a = [][0]", INDEX, exception="IndexError")
        for text in ("a = values[0]", "a = [*unknown][0]", "a = [1][i]",
                     "a = [1][0]; b = [1][9]", "a = [other[4]][0]"):
            self.scan(text, INDEX)

    def test_other_claim_kept(self):
        self.scan("a = [0][0]", "Index out of range if the input changes.")

    def test_unpack_with_star(self):
        self.scan("x,y,*z = [1,2]", UNPACK, "valid_unpack")
        self.scan("first,*body,last = 'abc'", UNPACK, "valid_unpack")
        self.scan("x,y,*z = [1]", UNPACK, exception="ValueError")

    def test_unpack_plain(self):
        self.scan("x,y = 1,2", UNPACK, "valid_unpack")
        self.scan("x,y,z = [1,2]", UNPACK, exception="ValueError")
        self.scan("x,(y,z) = [1,2]", UNPACK)
        self.scan("x,y = [*items]", UNPACK)

    def test_decimal(self):
        self.scan('size = int("1_600")', INT + ": '1_600'", "valid_decimal")
        self.scan("count = int(' -10 ')", INT, "valid_decimal")

    def test_invalid_decimal(self):
        for value in ("1.6", "1__600", "2_", "0x20", "", "++3"):
            self.scan(f"n = int({value!r})", INT, exception="ValueError")

    def test_conversion_unknown(self):
        for text in ("int = convert\nx = int('5')", "n = int('3', 2)", "n = int(x)"):
            self.scan(text, INT)

    def test_early_returns(self):
        tree = ast.parse("def level(n):\n if n > 90: return 1\n if n > 70: return 2\n return 3")
        for n, value in [(95, 1), (85, 2), (70, 3)]:
            self.assertEqual(check_example(tree, 2, f"level({n}) Expected: 5 Got: 9"),
                             ("conflict", value))

    def test_conditional_return(self):
        tree = ast.parse("def f(x): return 10 if x else 1 / 0")
        self.assertEqual(check_example(tree, 1, "f(True) Expected: 2 Got: 10"), ("consistent", 10))
        self.assertEqual(check_example(tree, 1, "f(False) Expected: 2 Got: 10"), (None, None))

    def test_nested_else(self):
        tree = ast.parse("def f(x):\n if x < 0: return 0\n elif x < 5: return 1\n else: return 2")
        self.assertEqual(check_example(tree, 3, "f(8) Expected: 0 Got: 1"), ("conflict", 2))

    def test_unknown_paths(self):
        for body in ("if x: return 1", "if fn(x): return 3", "if x: yield 3\n return 5",
                     "if x: return 3\n print(1)\n return 2"):
            tree = ast.parse("def f(x):\n "+body)
            self.assertEqual(check_example(tree, 2, "f(0) Expected: 0 Got: 1"), (None, None))
