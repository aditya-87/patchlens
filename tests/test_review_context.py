"""Exercise the model boundary offline using the same input as the workbench."""
import json
from pathlib import Path
from unittest import TestCase

import httpx

from lens.ai_review import ai_review
from lens.benchmark import measure
from tests.test_discovery import ITEM, SOURCE, reply


class ContextTests(TestCase):
    def capture(self, source, changed, *items):
        requests = []

        def model(request):
            data = json.loads(request.content)
            message = json.loads(data["messages"][1]["content"])
            allowed = data["format"]["$defs"]["Issue"]["properties"]["line"]["enum"]
            self.assertEqual(allowed, message["changed_lines"])
            requests.append(message)
            return reply(*items)

        result = ai_review(source, changed, httpx.MockTransport(model))
        self.assertEqual(result["status"], "ready")
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]["changed_lines"], changed)
        return requests[0]["code"], result

    def test_global_data_is_context_only(self):
        text = 'colours = ("red", "blue")\nother = 999\nlast = colours[-3]'
        code, result = self.capture(text, [3], dict(ITEM, line=1, evidence="colours"))
        self.assertEqual(code, '1: colours = ("red", "blue")\n3: last = colours[-3]')
        self.assertEqual(result["rejected_by_reason"], {"outside_target": 1})

    def test_unchanged_signature(self):
        code, _ = self.capture("def fmt(n, *, digits):\n    return round(n, digits)\nfmt(3.75, 1)", [3])
        self.assertIn("1: def fmt(n, *, digits):", code)
        self.assertNotIn("round", code)

    def test_function_reads_global_but_parameter_shadows_global(self):
        code, _ = self.capture("rate: float = 0.2\nx = 333\ndef sale(x):\n    return x * rate", [4])
        self.assertIn("1: rate", code)
        self.assertNotIn("333", code)

    def test_multiline_statement(self):
        code, _ = self.capture('routes = {"/a":1,\n          "/a":2}', [2])
        self.assertIn('1: routes', code)

    def test_oversized_optional_context_keeps_target(self):
        code, _ = self.capture("data = '" + "x"*17000 + "'\nfirst = data[0]", [2])
        self.assertEqual(code, "2: first = data[0]")

    def test_ignore_later_module_assignment(self):
        code, _ = self.capture("x = 1\ny = x + 2\nx = 99", [2])
        self.assertNotIn("99", code)

    def test_equal_result_filter_only_rejects_explicit_match(self):
        same = dict(ITEM, test="Input: [], Expected Output: None, Actual Output: None")
        other = dict(ITEM, test="Input: 4 Expected: 1 Actual: 10")
        _, result = self.capture(SOURCE, [2], same, other)
        self.assertEqual(result["rejected_by_reason"], {"same_result": 1})
        self.assertEqual(result["findings"], [other])

    def test_combined_rule_skip(self):
        case = dict(id="zero", before="x = 4 / 2", source="x = 4 / 0", expected=[[1, "PL103"]])
        result = measure([case], combined=True, details=True,
                         transport=httpx.MockTransport(lambda req: self.fail()))
        self.assertEqual(result["statuses"], {"covered by rules": 1})
        self.assertEqual((result["tp"], result["incomplete"]), (1, 0))
        self.assertEqual(result["details"][0]["findings"], [])

    def test_comparison_is_not_a_confirmed_finding(self):
        cases = json.loads(Path("examples/diffs.json").read_text())
        case = next(row for row in cases if row["id"] == "inclusive-boundary-bug")
        result = measure([case], combined=True, details=True,
                         transport=httpx.MockTransport(lambda req: self.fail()))
        self.assertEqual(result["statuses"], {"compared locally": 1})
        self.assertEqual((result["fn"], result["incomplete"]), (1, 0))

    def test_combined_counts_model_and_rules_separately(self):
        case = dict(id="both", before="pass", source=SOURCE+"\nx = 5 / 0",
                    expected=[[2, "contract"], [3, "PL103"]])
        result = measure([case], combined=True, details=True,
                         transport=httpx.MockTransport(lambda req: reply(ITEM)))
        self.assertEqual((result["tp"], result["fp"], result["fn"]), (2, 0, 0))
        self.assertEqual(result["details"][0]["findings"], [ITEM])

    def test_logic_cases_paired(self):
        cases = json.loads(Path("examples/logic_diffs.json").read_text())
        self.assertEqual(len({row["id"] for row in cases}), 20)
        for bug, clean in zip(cases[::2], cases[1::2]):
            self.assertEqual(bug["before"], clean["before"])
            self.assertEqual(bug["expected"], [[3, "contract"]])
            self.assertFalse(clean["expected"])
            self.assertNotEqual(bug["source"], clean["source"])
