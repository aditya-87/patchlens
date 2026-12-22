import unittest
from pathlib import Path

from lens.rules import inspect_source


class RuleTests(unittest.TestCase):
    def test_example(self):
        result = inspect_source(Path("examples/cart.py").read_text())
        self.assertEqual([(f.code, f.line) for f in result], [("PL101", 1), ("PL102", 9)])

    def test_fixed(self):
        self.assertEqual(inspect_source(Path("examples/cart_fixed.py").read_text()), [])

    def test_does_not_execute(self):
        self.assertEqual(inspect_source("raise RuntimeError('stop')"), [])

    def test_syntax_error(self):
        with self.assertRaisesRegex(ValueError, "line 1"):
            inspect_source("def (:")

    def test_comments_are_ignored(self):
        self.assertEqual(inspect_source("# except:\nprint('x == None')"), [])

    def test_keyword_only_default(self):
        self.assertEqual(inspect_source("async def f(*, x={}): pass")[0].code, "PL101")

    def test_arithmetic(self):
        self.assertEqual(inspect_source("x = a // 0")[0].code, "PL103")
        self.assertEqual(inspect_source("x = '%d' % 0"), [])

    def test_comparison(self):
        self.assertEqual(inspect_source("if None != x: pass")[0].code, "PL104")
        self.assertEqual(inspect_source("if x is None: pass"), [])

    def test_file_limit(self):
        with self.assertRaises(ValueError):
            inspect_source("a" * 48001)

    def test_real_division_vs_text(self):
        source = "print('10 / 0')\nresult = 10 / 0"
        findings = inspect_source(source)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].code, "PL103")
        self.assertEqual(findings[0].line, 2)


