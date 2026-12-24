"""Check both sides of the new rules and their integration with real review entry points."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch

import httpx

from lens.assistant import explain_findings
from lens.benchmark import measure
from lens.bot import summarize
from lens.catalog import RULES
from lens.changes import review
from lens.rules import inspect_source, main
from lens.web import app
from tests.local_client import LocalClient


def codes(source, *, names=True, package=False):
    return [f.code for f in inspect_source(source, check_names=names, package=package)]


class ExtendedTests(TestCase):
    def test_full_review_default_constructors(self):
        for expression in ("dict()", "set()", "list()", "bytearray()", "[i for i in range(2)]"):
            with self.subTest(expression=expression):
                self.assertEqual(codes("def add(*, xs="+expression+"): return xs"), ["PL101"])
        self.assertFalse(codes("def list(): return ()\ndef f(items=list()): pass"))
        self.assertFalse(codes("def f(items=tuple()): pass"))

    def test_small_arithmetic_only(self):
        for expr in ("-0", "(1-1)", "(2*5-10)", "len('')", "0.0"):
            self.assertEqual(codes("print(4 // "+expr+")"), ["PL103"])
        self.assertEqual(codes("k = 0\nprint(4 % k)"), ["PL103"])
        for expr in ("'%d' % 0", "b'%d' % 0", "10 / (2 ** 9999999999)", "10 / 0.001"):
            self.assertFalse(codes(expr))

    def test_empty_input_and_count_alias(self):
        for expr in ("return sum(xs) / len(xs)", "n = len(xs)\n    return sum(xs) / n"):
            self.assertEqual(codes("def f(xs):\n    "+expr), ["PL105"])
        for expr in ("if not xs: return 0", "if len(xs) == 0: raise ValueError()", "if len(xs) < 1: return None"):
            self.assertFalse(codes(f"def f(xs):\n    {expr}\n    total = sum(xs)\n    return total / len(xs)"))
        self.assertFalse(codes("def f(xs): return sum(xs) / len(xs) if xs else None"))
        self.assertFalse(codes("def f(xs): return xs and sum(xs) / len(xs)"))
        self.assertFalse(codes("xs = [2,3]\nprint(1 / len(xs))"))

    def test_index_and_slices(self):
        for src in ("'abc'[3]", "(2, 4)[-3]", "items=[]\nx=items[0]"):
            self.assertEqual(codes(src), ["PL106"])
        self.assertFalse(codes("a = [1,2][-2]\nb = 'abc'[:10]"))
        self.assertEqual(codes("a = [1,2][::0]\nb = range(0,3,0)"), ["PL111", "PL111"])

    def test_incompatible_addition(self):
        self.assertEqual(codes("age = 24\nprint('years ' + age)"), ["PL107"])
        self.assertFalse(codes("a = 2 + 3.5\nb = (1,) + ()\nc = [1] + [3]"))

    def test_mapping_keys(self):
        self.assertEqual(codes("d = {1: 0, True: 'a', None: 2, None:3}"), ["PL108", "PL108"])
        self.assertFalse(codes("a = {}\nd = {'a': 1, **a, 'b': 1}"))

    def test_control_flow(self):
        self.assertEqual(codes("def f():\n    raise ValueError()\n    print('oops')"), ["PL109"])
        self.assertEqual(codes("def f(v):\n    if v: return 0\n    else: return 1\n    return 2"), ["PL109"])
        self.assertEqual(codes("def f(v):\n    if v: return v"), ["PL115"])
        self.assertFalse(codes("def f(v):\n    if v: return v\n    else: raise ValueError()"))
        self.assertFalse(codes("def f(v):\n    if v: yield v"))
        self.assertFalse(codes("def f(v):\n    if v: return None"))

    def test_conditions_and_identity(self):
        self.assertEqual(codes("if (False,): pass"), ["PL110"])
        self.assertEqual(codes("if 1 == 2 or 'other': pass"), ["PL110"])
        self.assertEqual(codes("def f(x): return x is not 5"), ["PL116"])
        self.assertFalse(codes("def f(x): return x is None or x is False"))

    def test_signature_binding(self):
        header = "def f(a, /, b=1, *, c): return a+b+c\n"
        for call in ("f(1)", "f(1, 2, 3, c=4)", "f(a=1, c=4)", "f(1, d=3, c=2)"):
            self.assertEqual(codes(header+call), ["PL112"])
        for call in ("f(1, c=2)", "f(1, b=3, c=4)", "f(*[1], **{'c': 2})"):
            self.assertFalse(codes(header+call))
        self.assertFalse(codes("def wrap(f): return f\n@wrap\ndef f(a): pass\nf()"))
        self.assertFalse(codes("def f(*a, **kw): pass\nf(1, b=3)"))

    def test_imports_and_exports(self):
        self.assertEqual(codes("from pathlib import Path as P"), ["PL113"])
        self.assertFalse(codes("import math", package=True))
        self.assertFalse(codes("from abc import ABC as ABC"))
        self.assertFalse(codes("import math\n__all__=['math']"))
        self.assertFalse(codes("from __future__ import annotations\nfrom math import sqrt\nprint(sqrt(4))"))

    def test_name_check(self):
        self.assertEqual(codes("print(ttoal)"), ["PL114"])
        self.assertFalse(codes("print(ttoal)", names=False))
        self.assertFalse(codes("from mod import *\nprint(unknown)"))
        self.assertFalse(codes("def f(xs): return [v for v in xs if v]"))
        self.assertFalse(codes("try: print(1)\nexcept Exception as exc: print(exc)"))
        self.assertFalse(codes("match 1:\n    case x: print(x)"))

    def test_int_and_unpacking(self):
        self.assertEqual(codes("int('7.25')\na, b = [1]"), ["PL117", "PL118"])
        self.assertFalse(codes("int('  -5 ')\nint('AF',16)\na, *b = (1,2,3)"))
        self.assertFalse(codes("def f(int): return int('no')"))

    def test_changed_lines(self):
        before = "print(unknown)\nprint([5][0])"
        report = review("print(unknown)\nprint([5][3])", before, check_names=True)
        self.assertEqual([(f["line"], f["code"]) for f in report["findings"]], [(2,"PL106")])
        self.assertEqual(report["filtered"], 1)
        self.assertEqual(review("a = [4][\n 5\n]", "a = [4][\n 0\n]")["findings"][0]["line"], 2)

    def test_no_submission_execution(self):
        text = "import absent_package\nabsent_package.start()\nraise RuntimeError()"
        self.assertFalse(codes(text))

    def test_cli_name_switch(self):
        for extra, n in [([], 10), (["--snippet"], 9)]:
            dest = StringIO()
            with patch.object(sys, "argv", ["lens.rules", "lens/static/report.txt", *extra]), redirect_stdout(dest):
                main()
            self.assertIn(f"{n} finding(s)", dest.getvalue())

    def test_both_50_line_examples_via_web(self):
        client = LocalClient(app)
        samples = client.get("/api/workbench").json()
        self.assertEqual(set(samples["rules"]), set(RULES))
        for key in ("report", "corrected"):
            source = samples["examples"][key]
            self.assertEqual(len(source.splitlines()), 50)
            report = client.post("/api/review", json={"source": source, "check_names": True}).json()
            self.assertEqual(report["ai"]["status"], "off")
            lines = [(f["line"], f["code"]) for f in report["findings"]]
            expected = [(2,"PL113"), (6,"PL105"), (9,"PL115"), (17,"PL110"), (23,"PL108"),
                        (28,"PL107"), (33,"PL109"), (39,"PL112"), (40,"PL114"), (48,"PL106")]
            self.assertEqual(lines, expected if key == "report" else [])

    def test_every_new_rule_has_prechecked_reasons_and_an_offline_test(self):
        cases = json.loads(Path("examples/extended_cases.json").read_text())
        seen = set()

        def choose(request):
            props = json.loads(request.content)["format"]["properties"]
            item = {"line": props["line"]["enum"][0], "observation": props["observation"]["enum"][0]}
            return httpx.Response(200, json={"message":{"content":json.dumps(item)}})

        for case in cases[:28]:
            source = case["source"]
            report = review(source, check_names=True)
            if not report["findings"]:
                continue
            notes = explain_findings(source, report, httpx.MockTransport(choose))
            for note in notes["items"]:
                seen.add(note["code"])
                self.assertEqual(note["observation_source"], "ai_selected")
                self.assertTrue(note["rule_test"])
                self.assertEqual(note["observation"], RULES[note["code"]].reasons[0])
        self.assertEqual(seen, {f"PL{i}" for i in range(105,119)})

    def test_pr_preview_checks_names(self):
        class Example:
            def files(self, number):
                return [{"filename":"file.py", "status":"added", "sha":"a"*40,
                         "patch":"@@ -0,0 +1 @@\n+print(totaln)", "additions":1}]

            def source(self, sha):
                return "print(totaln)"

        body = summarize(Example(), 1, "a"*40)
        self.assertIn("PL114", body)
        self.assertIn("totaln", body)

    def test_diffs_are_distinct_labeled_edits(self):
        data = json.loads(Path("examples/diffs.json").read_text())
        self.assertEqual(len({(c["before"], c["source"]) for c in data}), len(data))
        self.assertGreaterEqual(len(data), 50)
        for case in data:
            rows = review(case["source"], case["before"])["changed"]
            self.assertTrue(rows)
            self.assertTrue(all(i in rows for i, _ in case["expected"]))
        result = measure(data)
        self.assertEqual(result["cases"], len(data))
        self.assertEqual(result["tp"] + result["fn"], 26)
