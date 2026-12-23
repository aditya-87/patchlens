"""Test per-finding AI coverage entirely offline."""
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import httpx

from lens.assistant import explain_findings, suggest
from lens.changes import review
from lens.web import app
from tests.local_client import LocalClient


CART = Path("examples/cart.py").read_text(encoding="utf8")


def reply(line, test="Try two separate calls and expect independent results.", reason="stop", observation=None):
    if observation is None:
        observation = {
            1: "Calls that omit the cart can share items from earlier calls.",
            9: "A bare handler can hide unexpected exceptions.",
        }.get(line, "A potential issue on this line.")
    content = {"line": line, "observation": observation, "test": test}
    return httpx.Response(200, json={"message": {"content": json.dumps(content)},
                                     "done": True, "done_reason": reason})


def finding(request):
    payload = json.loads(request.content)
    data = json.loads(payload["messages"][1]["content"])
    return data["finding"]


class CoverageTests(TestCase):
    def test_cart_via_api(self):
        seen = []

        def answer(request):
            target = finding(request)
            seen.append((target["code"], target["line"]))
            return reply(target["line"])

        def mocked(source, report):
            return explain_findings(source, report, httpx.MockTransport(answer))

        with patch("lens.web.suggest", side_effect=mocked):
            response = LocalClient(app).post("/api/review", json={"source": CART, "ai": True})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(seen, [("PL101", 1), ("PL102", 9)])
        self.assertEqual(len(body["findings"]), 2)
        self.assertEqual(body["ai"]["explained"], 2)
        self.assertEqual([(x["code"], x["line"]) for x in body["ai"]["items"]], seen)

    def test_wrong_line_does_not_replace_valid_note(self):
        data = explain_findings(CART, review(CART), httpx.MockTransport(lambda r: reply(1)))
        self.assertEqual(data["status"], "partial")
        self.assertEqual(data["explained"], 1)
        self.assertEqual(data["items"][1]["status"], "invalid line")
        self.assertNotIn("test", data["items"][1])

    def test_retries_truncated_reply(self):
        calls = []

        def answer(request):
            line = finding(request)["line"]
            calls.append(line)
            if len(calls) == 1:
                return reply(line, observation="The default can retain earlier items when each")
            return reply(line)

        data = explain_findings(CART, review(CART), httpx.MockTransport(answer))
        self.assertEqual(calls, [1, 1, 9])
        self.assertEqual(data["explained"], 2)
        self.assertNotIn("when each", str(data))

    def test_rejects_length_capped_output(self):
        data = explain_findings(CART, review(CART), httpx.MockTransport(
            lambda r: reply(finding(r)["line"], reason="length")))
        self.assertEqual(data["explained"], 0)
        self.assertTrue(all("test" not in item for item in data["items"]))

    def test_only_new_issues_beyond_line_40(self):
        old = "x = 1 / 0"
        text = old + "\n" + "# extra\n" * 55 + "if x == None: pass"
        answer = "An identity check for None avoids calling a custom equality method."
        data = explain_findings(text, review(text, old), httpx.MockTransport(lambda r: reply(57, observation=answer)))
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["code"], "PL104")
        self.assertEqual(data["items"][0]["status"], "ready")

    def test_multiple_findings_same_line(self):
        text = "flag = (1 / 0 == None)"
        notes = explain_findings(text, review(text), httpx.MockTransport(lambda r: reply(1)))
        self.assertEqual([(n["index"], n["code"]) for n in notes["items"]], [(0,"PL103"), (1,"PL104")])

    def test_limit_preserves_full_rule_report(self):
        text = "x = 1/0\n" * 6
        report = review(text)
        data = explain_findings(text, report, httpx.MockTransport(lambda r: reply(finding(r)["line"])))
        self.assertEqual((len(report["findings"]), data["explained"], data["total"]), (6, 5, 6))

    def test_offline_stops_early(self):
        requests = []

        def offline(request):
            requests.append(request)
            raise httpx.ConnectError("offline")

        report = review(CART)
        data = explain_findings(CART, report, httpx.MockTransport(offline))
        self.assertEqual(len(requests), 1)
        self.assertEqual((data["status"], data["explained"]), ("unavailable", 0))
        self.assertEqual(len(report["findings"]), 2)

    def test_single_note_interface_still_works(self):
        data = suggest(CART, review(CART), httpx.MockTransport(lambda r: reply(1)))
        self.assertEqual((data["status"], data["line"]), ("ready", 1))
        self.assertIn("test", data)

    def test_rules_reject_off_topic_explanations_in_the_cart_report(self):
        def misleading(request):
            n = finding(request)["line"]
            return reply(n, observation=(
                "The function can behave unexpectedly with the same argument." if n == 1
                else "It should not return 0 for invalid numeric text."))

        result = explain_findings(CART, review(CART), httpx.MockTransport(misleading))
        self.assertEqual(result["explained"], 0)
        for note in result["items"]:
            self.assertEqual(note["status"], "explanation withheld")
            self.assertNotIn("observation", note)
            self.assertIn("rule_test", note)

    def test_rule_plans_override_spurious_model_tests(self):
        def unsolicited(request):
            return reply(finding(request)["line"], "Pass a fresh empty list on every call.")

        result = explain_findings(CART, review(CART), httpx.MockTransport(unsolicited))
        first, second = result["items"]
        self.assertNotIn("fresh empty list", str(result))
        self.assertIn("omitting", first["rule_test"])
        self.assertIn("unrelated", second["rule_test"])
        self.assertEqual(result["explained"], 2)

    def test_valid_explanation_needs_no_model_test(self):
        def answer(request):
            data = json.loads(request.content)
            self.assertNotIn("test", data["format"]["required"])
            payload = {"line": 1, "observation": "Calls that omit the cart share a single default list."}
            return httpx.Response(200, json={"message": {"content": json.dumps(payload)}})
        source = "def add(item, cart=[]): cart.append(item)"
        result = explain_findings(source, review(source), httpx.MockTransport(answer))
        self.assertEqual(result["explained"], 1)

    def test_cart_default_regression(self):
        # Only trusted fixtures shipped with the tests are imported, never review input.
        from examples import cart, cart_fixed
        for mod in (cart, cart_fixed):
            self.assertEqual(mod.add_to_cart("apple", []), ["apple"])
            self.assertEqual(mod.add_to_cart("banana", []), ["banana"])
        cart.add_to_cart("apple")
        self.assertIn("apple", cart.add_to_cart("banana"))
        cart_fixed.add_to_cart("apple")
        self.assertEqual(cart_fixed.add_to_cart("banana"), ["banana"])

    def test_cart_exception_regression(self):
        from examples import cart, cart_fixed
        for mod in (cart, cart_fixed):
            self.assertEqual(mod.read_quantity("abc"), 0)
        self.assertEqual(cart.read_quantity(None), 0)
        with self.assertRaises(TypeError):
            cart_fixed.read_quantity(None)
