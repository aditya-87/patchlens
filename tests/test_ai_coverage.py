"""Test per-finding AI coverage entirely offline."""
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import httpx

from lens.assistant import explain_findings, suggest
from lens.catalog import RULES
from lens.changes import review
from lens.web import app
from tests.local_client import LocalClient


CART = Path("examples/cart.py").read_text(encoding="utf8")


def reply(line, test="Try two separate calls and expect independent results.", reason="stop", observation=None):
    if observation is None:
        observation = {
            1: RULES["PL101"].reasons[0],
            9: RULES["PL102"].reasons[0],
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
            if len(calls) == 2:
                choices = json.loads(request.content)["format"]["properties"]["observation"]["enum"]
                return reply(line, observation=choices[0])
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

        def select_reason(request):
            choices = json.loads(request.content)["format"]["properties"]["observation"]["enum"]
            return reply(finding(request)["line"], observation=choices[0])

        data = explain_findings(text, report, httpx.MockTransport(select_reason))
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
            payload = {"line": 1, "observation": RULES["PL101"].reasons[1]}
            return httpx.Response(200, json={"message": {"content": json.dumps(payload)}})
        source = "def add(item, cart=[]): cart.append(item)"
        result = explain_findings(source, review(source), httpx.MockTransport(answer))
        self.assertEqual(result["explained"], 1)

    def test_reversed_claims_with_relevant_keywords_fall_back(self):
        wrong = {
            1: "Calls that omit the argument never share earlier changes.",
            9: "A bare except never catches unexpected exceptions.",
        }

        def contradict(request):
            line = finding(request)["line"]
            return reply(line, observation=wrong[line])

        data = explain_findings(CART, review(CART), httpx.MockTransport(contradict))
        self.assertEqual(data["explained"], 0)
        self.assertEqual(data["coverage"]["rule_based"], 2)
        for note in data["items"]:
            self.assertEqual(note["status"], "explanation withheld")
            self.assertEqual(note["rule_explanation"], RULES[note["code"]].reasons[0])
            self.assertNotIn(wrong[note["line"]], str(data))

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


class ExplanationFallbackTests(TestCase):
    # Keep the four finding locations from the 50-line marks demonstration.
    source = "\n".join({
        4: "def add_mark(mark, marks=[]):",
        5: "    marks.append(mark)",
        12: "try:",
        13: "    mark = int(text)",
        14: "except:",
        15: "    mark = None",
        23: "if mark == None: pass",
        44: "average = total / 0",
    }.get(line, "#") for line in range(1, 51))

    def test_workbench_rejections_preserve_reasons_and_line_numbers(self):
        def answer(request):
            line = finding(request)["line"]
            if line == 4:
                return reply(line, observation="An unfinished sentence")
            if line == 14:
                return reply(line, observation="Change the return value.")
            if line == 23:
                return reply(line, observation="An identity check for None avoids calling a custom equality method.")
            return reply(line, observation="Return a message when calculating an average.")

        def explain(source, report):
            return explain_findings(source, report, httpx.MockTransport(answer))

        with patch("lens.web.suggest", side_effect=explain):
            response = LocalClient(app).post("/api/review", json={"source": self.source, "ai": True})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["findings"], review(self.source)["findings"])
        data = body["ai"]
        self.assertEqual((data["status"], data["explained"]), ("partial", 1))
        self.assertEqual([(n["line"], n["status"]) for n in data["items"]], [
            (4, "invalid response"), (14, "explanation withheld"),
            (23, "ready"), (44, "explanation withheld"),
        ])
        for item in data["items"]:
            self.assertTrue(item["rule_test"])
            if item["status"] != "ready":
                self.assertTrue(item["rule_explanation"])
                self.assertNotIn("observation", item)
        self.assertIn("ZeroDivisionError", data["items"][3]["rule_explanation"])
        self.assertNotIn("Return a message", str(data))

    def test_cart_uses_reviewed_choices_on_both_attempts(self):
        for source in ("def append(x, values=[]): values.append(x)", "try: run()\nexcept: pass"):
            with self.subTest(source=source):
                seen = []

                def answer(request):
                    schema = json.loads(request.content)["format"]
                    choices = schema["properties"]["observation"].get("enum")
                    seen.append(choices)
                    text = choices[-1] if len(seen) == 2 else "An unreviewed explanation."
                    return reply(finding(request)["line"], observation=text)

                note = suggest(source, review(source), httpx.MockTransport(answer))
                self.assertEqual(len(seen), 2)
                self.assertEqual(seen[0], list(RULES[note["code"]].reasons))
                self.assertEqual(seen[1], seen[0])
                self.assertEqual(note["observation_source"], "ai_selected")
                self.assertEqual(note["observation"], seen[1][-1])
                self.assertNotIn("rule_explanation", note)

    def test_zero_divisor_uses_reviewed_reason_and_ignores_invented_test(self):
        def answer(request):
            schema = json.loads(request.content)["format"]
            self.assertEqual(set(schema["required"]), {"line", "observation"})
            choices = schema["properties"]["observation"]["enum"]
            return reply(1, test="Return an error message.", observation=choices[0])

        for source in ("total / 0", "total // 0", "total % 0"):
            with self.subTest(source=source):
                note = suggest(source, review(source), httpx.MockTransport(answer))
                self.assertEqual(note["observation_source"], "ai_selected")
                self.assertEqual(note["test_source"], "rule")
                self.assertNotIn("Return an error message", str(note))
                self.assertIn("nonzero", note["rule_test"])

    def test_all_four_rules_explain_failures_without_model_credit(self):
        for error, status in [(httpx.ConnectError, "unavailable"), (httpx.ReadTimeout, "timed out")]:
            with self.subTest(status=status):
                requests = []

                def unavailable(request):
                    requests.append(request)
                    raise error("model unavailable")

                report = review(self.source)
                result = explain_findings(self.source, report, httpx.MockTransport(unavailable))
                self.assertEqual((len(requests), result["explained"], result["total"]), (1, 0, 4))
                for item in result["items"]:
                    self.assertEqual(item["status"], status)
                    self.assertTrue(item["rule_explanation"])
                    self.assertTrue(item["rule_test"])
                    self.assertNotIn("observation_source", item)
