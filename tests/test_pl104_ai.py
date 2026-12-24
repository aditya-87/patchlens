"""Regression checks for the optional explanation on a None comparison."""
import json
import unittest
from operator import eq, ne

import httpx

from lens.assistant import explain_findings, suggest
from lens.changes import review


# Complete the non-None branch so this fixture isolates PL104 from missing-return warnings.
SOURCE = "def discount(price, member=None):\n    if member == None:\n        return price\n    return price * 0.9 if member else price\n"
OBSERVATION = "An identity check for None avoids calling a custom equality method."


def mock_reply(**values):
    return httpx.Response(200, json={"done": True, "message": {"content": json.dumps(values)}})


class NoneComparisonTests(unittest.TestCase):
    def test_pl104_needs_only_a_line_and_explanation(self):
        def answer(request):
            schema = json.loads(request.content)["format"]
            self.assertEqual(set(schema["required"]), {"line", "observation"})
            self.assertEqual(schema["properties"]["line"]["enum"], [2])
            return mock_reply(line=2, observation=OBSERVATION)

        note = suggest(SOURCE, review(SOURCE), httpx.MockTransport(answer))
        self.assertEqual((note["status"], note["observation"]), ("ready", OBSERVATION))
        self.assertEqual(note["test_source"], "rule")
        self.assertIn("None", note["test"])

    def test_retry_asks_for_one_observation_and_ignores_a_generated_test(self):
        prompts = []

        def answer(request):
            prompts.append(json.loads(request.content)["messages"][0]["content"])
            if len(prompts) == 1:
                return mock_reply(line=2, observation="This is incomplete because")
            return mock_reply(line=2, observation=OBSERVATION, test="Untrusted test.")

        note = suggest(SOURCE, review(SOURCE), httpx.MockTransport(answer))
        self.assertEqual(len(prompts), 2)
        self.assertNotIn("two short", prompts[1])
        self.assertEqual(note["status"], "ready")
        self.assertNotIn("Untrusted test", str(note))

    def test_rejected_ai_does_not_erase_or_relocate_pl104(self):
        for line, explanation, expected in [
            (1, OBSERVATION, "invalid line"),
            (2, "The None check should", "invalid response"),
        ]:
            with self.subTest(expected=expected):
                def answer(request):
                    return mock_reply(line=line, observation=explanation)

                report = review(SOURCE)
                note = suggest(SOURCE, report, httpx.MockTransport(answer))
                self.assertEqual(note["status"], expected)
                self.assertNotIn("observation", note)
                self.assertEqual([(f["code"], f["line"]) for f in report["findings"]], [("PL104", 2)])

    def test_live_reversal_is_withheld_including_after_markdown_cleanup(self):
        for sample in ("_member == None_", "`member == None`", "member == None"):
            with self.subTest(sample=sample):
                false_claim = (f"The code checks for {sample} directly, bypassing the custom "
                               "equality method defined in the class.")
                replies = []

                def answer(request):
                    replies.append(request)
                    return mock_reply(line=2, observation=false_claim)

                result = explain_findings(SOURCE, review(SOURCE), httpx.MockTransport(answer))
                self.assertEqual(len(replies), 2)
                self.assertEqual(result["explained"], 0)
                note = result["items"][0]
                self.assertEqual(note["status"], "explanation withheld")
                self.assertNotIn("observation", note)
                self.assertNotIn("defined in the class", str(note))
                self.assertIn("identity", note["rule_explanation"])
                self.assertIn("None", note["rule_test"])

    def test_unapproved_text_retries_then_uses_a_reviewed_choice(self):
        calls = []

        def answer(request):
            schema = json.loads(request.content)["format"]
            choices = schema["properties"]["observation"]["enum"]
            self.assertIn(OBSERVATION, choices)
            calls.append(choices)
            text = "The class here cannot compare values." if len(calls) == 1 else choices[0]
            return mock_reply(line=2, observation=text)

        note = suggest(SOURCE, review(SOURCE), httpx.MockTransport(answer))
        self.assertEqual(len(calls), 2)
        self.assertEqual(note["observation_source"], "ai_selected")
        self.assertEqual(note["observation"], calls[1][0])
        self.assertEqual(note["test_source"], "rule")

    def test_none_identity_bypasses_a_custom_equality_method(self):
        # Only this trusted test object is executed. PatchLens never runs the submitted file.
        class EqualToNone:
            def __eq__(self, other):
                return other is None

        value = EqualToNone()
        self.assertTrue(eq(value, None))
        self.assertIsNotNone(value)
        self.assertFalse(ne(value, None))
        self.assertEqual(len(review("if x != None: pass")["findings"]), 1)
        self.assertFalse(review("if x is not None: pass")["findings"])

    def test_preview_labels_selected_and_fallback_explanations(self):
        from unittest.mock import patch
        from lens.bot import summarize

        class PullRequest:
            def files(self, number):
                lines = SOURCE.splitlines()
                return [{"filename": "demo.py", "status": "added", "sha": "b" * 40,
                         "additions": len(lines),
                         "patch": f"@@ -0,0 +1,{len(lines)} @@\n" + "\n".join("+" + row for row in lines)}]

            def source(self, sha):
                return SOURCE

        for observation, label in [(OBSERVATION, "Selected by local AI"),
                                   ("Equality bypasses custom methods.", "Rule-based explanation")]:
            with self.subTest(label=label):
                def note(text, report):
                    transport = httpx.MockTransport(
                        lambda request: mock_reply(line=2, observation=observation))
                    return suggest(text, report, transport)

                with patch("lens.bot.suggest", side_effect=note):
                    summary = summarize(PullRequest(), 13, "a" * 40, ai=True)
                    rules_only = summarize(PullRequest(), 13, "a" * 40)
                self.assertIn(label, summary)
                self.assertIn("demo.py:2", summary)
                self.assertIn("PL104", summary)
                self.assertIn("Rule-based check", summary)
                self.assertNotIn("Equality bypasses", summary)
                self.assertNotIn(label, rules_only)
