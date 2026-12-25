"""Regression cases for mixed static and local model reports. No live Ollama calls."""
import json
import sys
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx

from lens.ai_review import ai_review, main
from lens.assistant import explain_findings
from lens.changes import review
from lens.web import app
from tests.local_client import LocalClient
from tests.test_discovery import ITEM, SOURCE, reply


STUDENT = Path("lens/static/report.txt").read_text(encoding="utf-8")
AVERAGE = dict(ITEM, line=6, evidence="return sum(marks) / len(marks)",
               problem="Division is not guaranteed to return an integer.",
               test="Verify that an empty list and a list of zeros both return zero.")


class ScanQualityTests(TestCase):
    def test_multiline_test_replay(self):
        source = '''def rectangle_area(length, width):
    """Return the area of a rectangle."""
    return length + width


def calculate_discount(price):
    """Return the final price after a 20 percent discount."""
    return price * 0.2


def is_even(number):
    """Return True if the number is even."""
    return number % 2 == 1


def square(number):
    """Return the square of a number."""
    return number * number'''
        area = dict(line=3, evidence="return length + width", severity="high",
                    problem="wrong calculation", test="Input: length=5, width=3\nExpected: 15\nActual: 8")
        discount = dict(line=8, evidence="return price * 0.2", severity="high",
                        problem="The calculation is incorrect. It returns 20% of the price "
                                "instead of the final price after a 20% discount.",
                        test="Input: 100\nExpected: 80\nActual: 20")
        replies = iter([reply(area), reply(discount), reply(), reply()])
        result = ai_review(source, range(1, 19), httpx.MockTransport(lambda req: next(replies)))
        self.assertEqual(result["status"], "ready", result)
        self.assertEqual(result["completed_blocks"], 4)
        self.assertEqual(result["failed_blocks"], 0)
        self.assertEqual(result["rejected"], 0)
        self.assertEqual(result["findings"], [
            dict(area, prediction_check="consistent", test="Input: length=5, width=3 Expected: 15 Actual: 8"),
            dict(discount, prediction_check="consistent", test="Input: 100 Expected: 80 Actual: 20"),
        ])

    def test_test_line_breaks_do_not_relax_quote_checks(self):
        item = dict(ITEM, test="Try 2 and 3.\r\nExpect 6.")
        items = [item, dict(item, evidence="w * h"), dict(item, evidence="w\n+ h"),
                 dict(item, line=1)]
        result = ai_review(SOURCE, [2], httpx.MockTransport(lambda req: reply(*items)))
        self.assertEqual(result["findings"], [dict(item, test="Try 2 and 3. Expect 6.")])
        self.assertEqual(result["rejected_by_reason"], {"bad_quote": 2, "outside_target": 1})

    def test_invalid_test_text_is_still_rejected(self):
        for text in ("\n  \n  ", "a\nb", "a\r\nbc", "bad\x00test", "bad\x1btest",
                     "x" * 299 + "\n\n", "bad\u202etest", 12345):
            with self.subTest(text=text):
                item = dict(ITEM, test=text)
                result = ai_review(SOURCE, [2], httpx.MockTransport(lambda req: reply(item)))
                self.assertEqual(result["rejected_by_reason"], {"malformed": 1})

    def test_student_report_rejects_ai_claim_on_line_six(self):
        calls = []

        def model(request):
            data = json.loads(request.content)
            context = json.loads(data["messages"][1]["content"])
            allowed = data["format"]["$defs"]["Issue"]["properties"]["line"]["enum"]
            self.assertEqual(allowed, context["changed_lines"])
            self.assertFalse(set(allowed) & {2, 6, 9, 17, 23, 28, 33, 39, 40, 48})
            if "6:     return sum(marks)" in context["code"]:
                calls.append(1)
                return reply(AVERAGE)
            return reply()

        def simulate(source, changed, **opts):
            return ai_review(source, changed, httpx.MockTransport(model), **opts)

        with patch("lens.web.ai_review", side_effect=simulate):
            body = LocalClient(app).post("/api/review", json={
                "source": STUDENT, "scan": True, "check_names": True
            }).json()
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(body["findings"]), 10)
        self.assertIn((6, "PL105"), [(f["line"], f["code"]) for f in body["findings"]])
        scan = body["suggestions"]
        self.assertEqual(scan["findings"], [])
        self.assertEqual(scan["skipped_rule_lines"], 10)
        self.assertEqual(scan["rejected_by_reason"], {"rule_line": 1})
        self.assertNotIn(AVERAGE["problem"], str(body))

    def test_same_line_and_already_covered_need_no_model(self):
        text = "ok = (1 / 0 == None)"
        body = LocalClient(app).post("/api/review", json={"source": text, "scan": True}).json()
        self.assertEqual(len(body["findings"]), 2)
        self.assertEqual(body["suggestions"]["skipped_rule_lines"], 1)
        self.assertEqual(body["suggestions"]["status"], "covered by rules")
        with patch("lens.ai_review.httpx.Client") as client:
            ai_review(text, [1], rule_lines=[1, 1])
            client.assert_not_called()

    def test_rejected_items_do_not_hide_a_valid_sibling(self):
        candidates = [dict(ITEM, evidence="return"), dict(ITEM, line="two"),
                      dict(ITEM, line=1), ITEM, ITEM]
        scan = ai_review(SOURCE, [2], httpx.MockTransport(lambda req: reply(*candidates)))
        self.assertEqual(scan["findings"], [ITEM])
        self.assertEqual(scan["rejected"], 4)
        self.assertEqual(scan["rejected_by_reason"],
                         {"duplicate": 1, "bad_quote": 1, "malformed": 1, "outside_target": 1})
        self.assertEqual(scan["status"], "ready")

    def test_invalid_batch_limits_and_malformed_model_fails_closed(self):
        for items in ([None], [ITEM] * 6):
            with self.subTest(items=len(items)):
                scan = ai_review(SOURCE, [2], httpx.MockTransport(lambda req: reply(*items)))
                self.assertEqual(scan["status"], "unavailable")
                self.assertEqual(scan["problems"], ["invalid model output"])
                self.assertEqual(scan["findings"], [])

    def test_covered_blocks_do_not_consume_request_budget(self):
        source = "def f(): return 1 / 0\n" + SOURCE
        with patch("lens.ai_review.MAX_BLOCKS", 1):
            scan = ai_review(source, [1, 3], httpx.MockTransport(
                lambda req: reply(dict(ITEM, line=3))), rule_lines=[1])
        self.assertEqual(scan["status"], "ready")
        self.assertEqual(scan["completed_blocks"], 1)
        self.assertEqual(scan["findings"][0]["line"], 3)

    def test_cli_can_request_independent_scan(self):
        with TemporaryDirectory() as directory:
            file = Path(directory) / "student.py"
            file.write_text(STUDENT, encoding="utf-8")
            for argv, count in (([], 10), (["--include-flagged"], 0)):
                with patch.object(sys, "argv", ["lens.ai_review", str(file), *argv]), \
                        patch("lens.ai_review.ai_review", return_value={}) as mock, \
                        redirect_stdout(StringIO()):
                    main()
                    self.assertEqual(len(mock.call_args.kwargs["rule_lines"]), count)

    def test_explanation_totals_include_all_ten_findings(self):
        def choose(req):
            props = json.loads(req.content)["format"]["properties"]
            note = {"line": props["line"]["enum"][0], "observation": props["observation"]["enum"][0]}
            return httpx.Response(200, json={"message": {"content": json.dumps(note)}})

        review_data = review(STUDENT, check_names=True)
        for model, ready in [(choose, 5), (lambda req: httpx.Response(503), 0)]:
            notes = explain_findings(STUDENT, review_data, httpx.MockTransport(model))
            self.assertEqual(notes["coverage"], {
                "ai_selected": ready, "ai_written": 0, "rule_based": 10 - ready, "outside_limit": 5
            })
            self.assertEqual(len(notes["items"]), 5)
            self.assertEqual(notes["explained"], ready)
