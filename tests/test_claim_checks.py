"""Offline scanner checks and accounting for combined reviews."""
import ast
from collections import Counter
import json
from pathlib import Path
from unittest import TestCase

import httpx

from lens.ai_review import ai_review
from lens.benchmark import contribution, measure
from tests.test_discovery import ITEM, SOURCE, reply

PARSE = "def read(s):\n    try: return int(s)\n    except ValueError: return 0"
UNCAUGHT = "The function does not handle invalid text. It will raise a ValueError."
BRANCH = "def rate(x):\n    if x >= 50: return 8\n    if x >= 10: return 4\n    return 0"
BLOCKED = "The condition `x >= 50` will never be true because the next condition wins."
WRITE = "def record(k, data=None):\n    if data is None: data = {}\n    data[k] = 3\n    return data"
INCREMENT = "This statement increments the count for this key."


class ClaimTests(TestCase):
    def check_claim(self, source, line, problem, reason=None):
        item = dict(ITEM, line=line, problem=problem, evidence=source.splitlines()[line-1].strip())
        result = ai_review(source, [line], httpx.MockTransport(lambda req: reply(item)))
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["rejected_by_reason"], {reason: 1} if reason else {})
        self.assertEqual(len(result["findings"]), int(not reason))

    def test_caught_conversion(self):
        for cast in ("int", "float"):
            self.check_claim(PARSE.replace("int(", cast+"("), 2, UNCAUGHT, "handled_value_error")

    def test_other_handler(self):
        self.check_claim(PARSE.replace("ValueError", "TypeError"), 2, UNCAUGHT)

    def test_reraise_and_finally(self):
        self.check_claim(PARSE.replace("return 0", "raise"), 2, UNCAUGHT)
        self.check_claim(PARSE+"\n    finally: raise ValueError", 2, UNCAUGHT)

    def test_shadowed_error(self):
        self.check_claim(PARSE.replace("read(s)", "read(s, ValueError)"), 2, UNCAUGHT)

    def test_real_fallback_complaint(self):
        self.check_claim(PARSE, 2, "It does not handle ValueError as required. It should return None.")

    def test_earlier_branch(self):
        self.check_claim(BRANCH, 2, BLOCKED, "first_branch")
        self.check_claim(BRANCH, 2, "This condition will never be met if the previous condition wins.",
                         "first_branch")

    def test_later_branch_can_be_blocked(self):
        self.check_claim(BRANCH.replace(">= 50", ">= 5"), 3,
                         "This condition will never be met if the previous condition wins.")

    def test_other_condition(self):
        self.check_claim(BRANCH, 2, BLOCKED.replace("50", "10"))

    def test_nonliteral_comparison(self):
        self.check_claim(BRANCH.replace("x >= 50", "x != x"), 2,
                         "This condition will never be met if the previous condition wins.")

    def test_constant_assignment(self):
        self.check_claim(WRITE, 3, INCREMENT, "constant_write")
        self.check_claim("def mark(k, m=dict()):\n    m[k] = 7", 2, INCREMENT, "constant_write")
        self.check_claim("def mark(k):\n    m = {}\n    m[k] = 7", 3, INCREMENT, "constant_write")

    def test_real_increment(self):
        self.check_claim(WRITE.replace(" = 3", " += 3"), 3, INCREMENT)
        self.check_claim(WRITE.replace(" = 3", " = data[k] + 3"), 3, INCREMENT)

    def test_unrecognized_mapping(self):
        self.check_claim(WRITE.replace("{}", "custom()"), 3, INCREMENT)

    def test_real_assignment_complaint(self):
        self.check_claim(WRITE, 3, "This resets the count instead of incrementing it.")

    def test_other_scopes(self):
        self.check_claim("@wrapper\n"+PARSE, 3, UNCAUGHT)
        self.check_claim("int = special\n"+PARSE, 3, UNCAUGHT)

    def test_quote_first(self):
        source = PARSE
        item = dict(ITEM, problem=UNCAUGHT, evidence="int(other)")
        result = ai_review(source, [2], httpx.MockTransport(lambda req: reply(item)))
        self.assertEqual(result["rejected_by_reason"], {"bad_quote": 1})


class ContributionTests(TestCase):
    def test_duplicates_and_missed_lines(self):
        credit = contribution(Counter([1, 2, 2, 3]), Counter([1, 1, 2]), Counter([2, 2, 4]))
        self.assertEqual(credit, dict(rule_matches=2, rule_extras=1, ai_added_matches=1,
                                      ai_extras=2, missed=1))

    def test_combined(self):
        cases = [dict(id="area", source=SOURCE, before="pass", expected=[[2, "contract"]]),
                 dict(id="zero", source="x = 5 / 0", before="pass", expected=[[1, "PL103"]])]
        out = measure(cases, combined=True, details=True, transport=httpx.MockTransport(lambda req: reply(ITEM)))
        self.assertEqual(out["contribution"], dict(rule_matches=1, rule_extras=0, ai_added_matches=1,
                                                   ai_extras=0, missed=0))
        self.assertEqual(out["tp"], 2)
        self.assertEqual(out["details"][0]["contribution"]["ai_added_matches"], 1)
        self.assertNotIn("contribution", measure(cases))

    def test_contrast_pairs(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "contrast_diffs.json"
        cases = json.loads(path.read_text())
        self.assertEqual(len({case["id"] for case in cases}), 16)
        for bug, clean in zip(cases[::2], cases[1::2]):
            self.assertEqual(bug["before"], clean["before"])
            ast.parse(bug["before"])
            self.assertEqual(clean["expected"], [])
            self.assertEqual(len(bug["expected"]), 1)
            for case in (bug, clean):
                ast.parse(case["source"])
                self.assertEqual(case["split"], "contrast")
