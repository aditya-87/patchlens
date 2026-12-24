"""Exercise the comparison separately from free-form model accuracy."""
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx

from lens.ai_review import ai_review, main
from lens.benchmark import measure
from lens.changes import review
from lens.web import app
from tests.local_client import LocalClient
from tests.test_discovery import reply


ORIGINAL = '''def delivery_fee(order_total):
    """Delivery is free for orders of 500 or more. Otherwise the fee is 50."""
    return 0 if order_total >= 500 else 50'''
UPDATED = ORIGINAL.replace(">=", ">")
WRONG = {"line": 3, "evidence": "return 0 if order_total > 500 else 50", "severity": "high",
         "problem": "Orders below 500 should be free.", "test": "assert delivery_fee(499) == 0"}


class BoundaryTests(TestCase):
    def test_delivery_cutoff_in_all_workbench_modes(self):
        for mode in ({}, {"ai": True}, {"scan": True}):
            with self.subTest(mode=mode), patch("httpx.Client.post") as post:
                body = LocalClient(app).post("/api/review", json={
                    "source": UPDATED, "before": ORIGINAL, "check_names": True, **mode,
                }).json()
                post.assert_not_called()
                self.assertEqual(body["findings"], [])
                note, = body["boundaries"]
                self.assertEqual((note["name"], note["line"]), ("order_total", 3))
                self.assertEqual((note["from_op"], note["to_op"]), (">=", ">"))
                self.assertEqual(note["rows"], [
                    {"input": 499, "original": 50, "updated": 50},
                    {"input": 500, "original": 0, "updated": 50},
                    {"input": 501, "original": 0, "updated": 0},
                ])
                if mode.get("scan"):
                    self.assertEqual(body["suggestions"]["status"], "compared locally")
                    self.assertEqual(body["suggestions"]["skipped_boundary_lines"], 1)
                    self.assertEqual(body["suggestions"]["findings"], [])
                if mode.get("ai"):
                    self.assertEqual(body["ai"]["status"], "compared locally")

    def test_reversing_edit_swaps_outcomes_without_claiming_a_bug(self):
        result = review(ORIGINAL, UPDATED)
        self.assertEqual(result["findings"], [])
        note, = result["boundaries"]
        self.assertEqual(note["rows"][1], {"input": 500, "original": 50, "updated": 0})
        self.assertNotIn("boundaries", review(ORIGINAL, ORIGINAL))
        self.assertNotIn("boundaries", review(UPDATED))

    def test_both_orientations_and_negative_values(self):
        for condition, expected in (("x < -4", [True, False, False]),
                                    ("-4 > x", [True, False, False]),
                                    ("x > -4", [False, False, True]),
                                    ("-4 < x", [False, False, True])):
            with self.subTest(condition=condition):
                new = "def cutoff(x):\n    return " + condition
                old = new.replace("<", "<=").replace(">", ">=")
                note, = review(new, old)["boundaries"]
                self.assertEqual([row["input"] for row in note["rows"]], [-5, -4, -3])
                self.assertEqual([row["updated"] for row in note["rows"]], expected)
                self.assertIs(note["rows"][1]["original"], True)
                self.assertIs(note["rows"][1]["updated"], False)

    def test_match_by_function_across_line_shifts(self):
        new = "# new\n" + UPDATED + "\n\ndef tax(x):\n    return -2 if x <= 0 else 4"
        old = ORIGINAL + "\n\ndef tax(x):\n    return -2 if x < 0 else 4"
        left, right = review(new, old)["boundaries"]
        self.assertEqual((left["line"], right["line"]), (4, 7))
        self.assertEqual(right["rows"][1], {"input": 0, "original": 4, "updated": -2})

    def test_preserve_scan_for_ambiguous_edits(self):
        for old in ("def broken(", ORIGINAL.replace("500 else", "400 else"),
                    ORIGINAL.replace("return 0", "return 2"), ORIGINAL.replace(">=", "<"),
                    ORIGINAL.replace("or more", "exactly"), ORIGINAL.replace("delivery_fee", "f"),
                    ORIGINAL + "\n" + ORIGINAL):
            with self.subTest(before=old):
                self.assertNotIn("boundaries", review(UPDATED, old))
        self.assertNotIn("boundaries", review(UPDATED, ORIGINAL, changed={1}))

    def test_skip_uncertain_inputs_or_other_logic(self):
        for text in ("x >= y", "len(x) >= 2", "x >= True", "x >= 1.5", "x >= (2**64)",
                     "x >= 9007199254740991", "0 if x >= 1 else compute()", "z >= 5", "x >= 2 > 1",
                     "5 if x >= 1 else 5", "x >= 1 and x < 5"):
            with self.subTest(text=text):
                source = "def f(x):\n    return " + text
                self.assertNotIn("boundaries", review(source.replace(">=", ">"), source))
        for prefix in ("@custom\n", ""):
            source = prefix + "def f(x):\n    " + ("" if prefix else "x += 2\n    ") + "return x >= 2"
            self.assertNotIn("boundaries", review(source.replace(">=", ">"), source))

    def test_other_changes_remain_eligible_in_the_same_review(self):
        old = ORIGINAL + "\n\ndef area(w, h):\n    return w * h"
        new = UPDATED + "\n\ndef area(w, h):\n    return w + h"
        other = dict(WRONG, line=6, evidence="w + h", problem="Area needs multiplication.",
                     test="Check a rectangle with sides 2 and 3.")
        calls = []

        def simulate(request):
            payload = json.loads(request.content)
            calls.append(json.loads(payload["messages"][1]["content"])["changed_lines"])
            return reply(WRONG, other)

        def scan(source, changed, **opts):
            return ai_review(source, changed, httpx.MockTransport(simulate), **opts)

        with patch("lens.web.ai_review", side_effect=scan):
            body = LocalClient(app).post("/api/review", json={
                "source": new, "before": old, "scan": True,
            }).json()
        self.assertEqual(calls, [[6]])
        self.assertEqual(body["suggestions"]["findings"], [other])
        self.assertEqual(body["suggestions"]["rejected_by_reason"], {"outside_target": 1})

    def test_file_scan_can_still_measure_raw_model(self):
        with TemporaryDirectory() as directory:
            new, old = Path(directory) / "new.py", Path(directory) / "old.py"
            new.write_text(UPDATED, encoding="utf-8")
            old.write_text(ORIGINAL, encoding="utf-8")
            argv = ["lens.ai_review", str(new), "--before", str(old)]
            for flag, expected in (([], {3}), (["--include-flagged"], set())):
                with patch.object(sys, "argv", argv + flag), redirect_stdout(StringIO()) as out, \
                        patch("lens.ai_review.ai_review", return_value={}) as scan:
                    main()
                    self.assertEqual(scan.call_args.kwargs["boundary_lines"], expected)
                    self.assertEqual(json.loads(out.getvalue())["boundaries"][0]["line"], 3)

    def test_line_match_can_still_have_the_wrong_diagnosis(self):
        case = dict(id="cutoff", before=ORIGINAL, source=UPDATED, expected=[[3, "boundary"]])
        self.assertEqual(measure([case])["tp"], 0)
        result = measure([case], scan=True, details=True,
                         transport=httpx.MockTransport(lambda req: reply(WRONG)))
        self.assertEqual(result["tp"], 1)
        self.assertIn("line only", result["match"])
        self.assertEqual(result["details"][0]["findings"], [WRONG])


class SingleFileBoundaryTests(TestCase):
    def test_pasted_delivery_needs_no_model_and_makes_no_claim_about_intent(self):
        for mode in ({"ai": True}, {"scan": True}):
            for before in (None, "", "  "):
                with self.subTest(mode=mode, before=before), patch("httpx.Client.post") as post:
                    body = LocalClient(app).post("/api/review", json={
                        "source": UPDATED, "before": before, **mode,
                    }).json()
                    post.assert_not_called()
                    self.assertEqual(body["findings"], [])
                    self.assertNotIn("boundaries", body)
                    note, = body["probes"]
                    self.assertEqual(note["rows"], [
                        {"input": 499, "updated": 50},
                        {"input": 500, "updated": 50},
                        {"input": 501, "updated": 0},
                    ])
                    status = body["suggestions"] if "scan" in mode else body["ai"]
                    self.assertEqual(status["status"], "compared locally")
                    self.assertNotIn(WRONG["problem"], str(body))

    def test_probe_scope(self):
        self.assertNotIn("probes", review(UPDATED))
        self.assertNotIn("probes", review(UPDATED, UPDATED, probe=True))
        self.assertNotIn("probes", review(UPDATED, changed={3}, probe=True))
        for arg in ("x: float", "x=other()", "x, y", "x: type_of()"):
            self.assertNotIn("probes", review(f"def f({arg}):\n    return x > 1", probe=True))
        note, = review("def f(x: int):\n    return -3 >= x", probe=True)["probes"]
        self.assertEqual([row["updated"] for row in note["rows"]], [True, True, False])

    def test_scan_keeps_other_functions_and_ignores_moved_claims(self):
        source = UPDATED + "\n\ndef area(w, h):\n    return w + h"
        other = dict(WRONG, line=6, evidence="w + h", problem="Area needs multiplication.",
                     test="Check a rectangle with sides 2 and 3.")

        def simulate(request):
            msg = json.loads(json.loads(request.content)["messages"][1]["content"])
            self.assertEqual(msg["changed_lines"], [5, 6])
            self.assertNotIn("order_total", msg["code"])
            return reply(WRONG, other)

        def scan(source, changed, **kwargs):
            return ai_review(source, changed, httpx.MockTransport(simulate), **kwargs)

        with patch("lens.web.ai_review", side_effect=scan):
            body = LocalClient(app).post("/api/review", json={"source": source, "scan": True}).json()
        self.assertEqual(body["suggestions"]["findings"], [other])
        self.assertEqual(body["suggestions"]["skipped_boundary_lines"], 3)

    def test_cli_opt_out_keeps_raw_model_diagnostics_available(self):
        with TemporaryDirectory() as folder:
            target = Path(folder) / "fee.py"
            target.write_text(UPDATED, encoding="utf8")
            for flags, lines in (([], {1, 2, 3}), (["--include-flagged"], set())):
                argv = ["lens.ai_review", str(target), *flags]
                with patch.object(sys, "argv", argv), redirect_stdout(StringIO()) as output, \
                        patch("lens.ai_review.ai_review", return_value={}) as scan:
                    main()
                self.assertEqual(scan.call_args.kwargs["boundary_lines"], lines)
                self.assertEqual("probes" in json.loads(output.getvalue()), not flags)
