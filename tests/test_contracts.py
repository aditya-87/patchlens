"""Offline tests for docstring checks, diagnosis filtering and separate grading."""
from unittest import TestCase
from unittest.mock import patch

import httpx

from lens.assess import assess
from lens.benchmark import measure
from lens.changes import review
from lens.ai_review import ai_review
from lens.web import app
from tests.local_client import LocalClient
from tests.test_discovery import ITEM, reply

MEAN = 'def middle(a, b):\n    """Return the mean of two numbers."""\n    return a + b / 2'
PASS = 'def eligible(points):\n    """Pass at 65 and above."""\n    return points > 65'
EXAMPLE = 'def larger(x):\n    """Example\n    >>> larger(3)\n    6\n    """\n    return x + 2'


class Contracts(TestCase):
    def test_precedence(self):
        note, = review(MEAN)["contracts"]
        self.assertEqual((note["expected"],note["calculated"]), ("4.0","5.0"))
        self.assertIn("before addition",note["reason"])
        self.assertNotIn("contracts", review(MEAN.replace("a + b", "(a + b)")))

    def test_threshold(self):
        note, = review(PASS)["contracts"]
        self.assertEqual((note["call"],note["expected"],note["calculated"]), ("eligible(65)","True","False"))
        self.assertNotIn("contracts",review(PASS.replace(">", ">=")))

    def test_delivery_example(self):
        source = ('def price(x):\n    """Shipping is free for orders of 42 or more. Otherwise the fee is 4."""'
                  '\n    return 0 if 42 < x else 4')
        note, = review(source)["contracts"]
        self.assertEqual(note["calculated"],"4")
        self.assertEqual(note["expected"],"0")
        self.assertNotIn("contracts", review(source.replace("42 <", "42 <=")))

    def test_numeric_example(self):
        note, = review(EXAMPLE)["contracts"]
        self.assertEqual((note["line"], note["call"],note["calculated"]),(6,"larger(3)","5"))
        self.assertNotIn("contracts", review(EXAMPLE.replace("x + 2","x * 2")))

    def test_boolean_distinct_from_integer(self):
        note, = review(EXAMPLE.replace("    6","    True").replace("x + 2","1"))["contracts"]
        self.assertEqual(note["calculated"], "1")

    def test_diff_filter(self):
        self.assertNotIn("contracts",review(PASS, PASS))
        self.assertNotIn("contracts",review(PASS, changed={1}))
        self.assertEqual(len(review(PASS, PASS.replace(">", ">="))["contracts"]),1)

    def test_ambiguous_text(self):
        for source in (PASS.replace("above.", "above unless disqualified."),
                       MEAN.replace("two numbers", "two numbers rounded up"),
                       PASS.replace("Pass at","Do not pass at"), EXAMPLE.replace(">>> larger",">>> other")):
            self.assertNotIn("contracts",review(source))

    def test_dynamic_code_is_skipped(self):
        with patch("builtins.print") as printer:
            for source in (EXAMPLE.replace("larger(3)", "larger(print(3))"),
                           EXAMPLE.replace("x + 2","print(x)"), EXAMPLE.replace("x + 2","1 / 0"),
                           EXAMPLE.replace("x + 2","x ** 100000"), "@wrap\n"+EXAMPLE,
                           EXAMPLE.replace("larger(x)", "larger(x=1)"),
                           EXAMPLE.replace("larger(x)", "larger(x: str)"),EXAMPLE+"\n"+EXAMPLE):
                self.assertNotIn("contracts",review(source))
            printer.assert_not_called()

    def test_rules_only_web(self):
        with patch("httpx.Client.post") as post:
            body = LocalClient(app).post("/api/review",json={"source":MEAN}).json()
            post.assert_not_called()
        self.assertEqual(body["findings"], [])
        self.assertEqual(body["contracts"][0]["line"],3)

    def test_misleading_division_label(self):
        for source in (MEAN,"def rate(x):\n    return x / 100"):
            line = len(source.splitlines())
            item = dict(ITEM, line=line, evidence=source.splitlines()[-1].strip(),problem="Integer division")
            result = ai_review(source,[line],httpx.MockTransport(lambda req:reply(item)))
            self.assertEqual(result["rejected_by_reason"],{"true_division":1})

    def test_keep_floor_operations_and_specific_diagnoses(self):
        for expr, problem in (("x // 2","Integer division"),("x // 2 + x / 3","Integer division"),
                              ("x / 2","Expected integer division to count full pairs.")):
            item = dict(ITEM,evidence=expr,problem=problem)
            result = ai_review("def half(x):\n    return "+expr,[2],httpx.MockTransport(lambda req:reply(item)))
            self.assertEqual(result["findings"],[item])

    def test_advisories_do_not_change_credit(self):
        case = dict(id="limit",source=PASS,before=PASS.replace(">",">="),expected=[[3,"boundary"]])
        result = measure([case],combined=True,details=True,transport=httpx.MockTransport(lambda req:self.fail()))
        self.assertEqual(result["contract_advisories"],dict(on_expected_lines=1,on_other_lines=0))
        self.assertEqual(result["contribution"]["missed"],1)
        self.assertEqual(result["tp"],0)


class Grading(TestCase):
    def run_data(self):
        return dict(cases=1,mode="combined",engine="mock",incomplete=0,details=[
            dict(id="x",expected=[[3,"contract"]],findings=[
                dict(line=3,diagnosis_review="incorrect",prediction_check="consistent"),
                dict(line=4,diagnosis_review="partial"),dict(line=5)])])

    def test_separate_labels(self):
        out = assess(self.run_data())
        self.assertEqual(out["on_expected_lines"]["incorrect"],1)
        self.assertEqual(out["all"]["partial"],1)
        self.assertEqual(out["all"]["unreviewed"],1)
        self.assertEqual(out["all"]["fraction_correct_among_decided"],0)

    def test_ungraded(self):
        data = self.run_data()
        data["details"][0]["findings"] = [dict(line=3)]
        self.assertIsNone(assess(data)["all"]["fraction_correct_among_decided"])

    def test_invalid_grades(self):
        data = self.run_data()
        data["details"][0]["findings"][0]["diagnosis_review"]="yes"
        with self.assertRaises(ValueError):
            assess(data)

    def test_partial_run(self):
        with self.assertRaises(ValueError):
            assess(dict(self.run_data(),incomplete=1))
