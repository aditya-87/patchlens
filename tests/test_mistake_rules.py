"""PL119 to PL121: each mistake and the nearby code that is fine."""
from unittest import TestCase

import httpx

from lens.assistant import explain_findings
from lens.catalog import RULES
from lens.changes import review
from lens.rules import inspect_source


def codes(source):
    return [f.code for f in inspect_source(source)]


class MistakeRuleTests(TestCase):
    def test_collection_changed_while_looping(self):
        for body in ("items.remove(x)", "items.insert(0, x)", "items.pop()", "items.clear()", "del items[0]",
                     "if x:\n        items.remove(x)", "y = items.pop()"):
            with self.subTest(body=body):
                self.assertEqual(codes("for x in items:\n    " + body), ["PL119"])

    def test_safe_loops(self):
        for source in (
            "for x in list(items):\n    items.remove(x)",
            "for x in items:\n    other.remove(x)",
            "for x in items:\n    items.append(x)",
            "for x in items:\n    items.remove(x)\n    break",
            "for x in items:\n    if x:\n        items.remove(x)\n    break",
            "def f(items):\n    for x in items:\n        items.remove(x)\n        return x",
            "for x in items:\n    items = list(items)\n    items.remove(x)",
            "for x in items:\n    del items[:]",
        ):
            with self.subTest(source=source):
                self.assertEqual(codes(source), [])

    def test_inner_break_does_not_leave_outer_loop(self):
        source = "for x in items:\n    for y in other:\n        items.remove(x)\n        break"
        self.assertEqual(codes(source), ["PL119"])

    def test_nested_loop_reports_once(self):
        source = "for a in items:\n    for b in items:\n        items.remove(b)"
        self.assertEqual(codes(source), ["PL119"])

    def test_saved_in_place_result(self):
        for source in ("a = items.sort()", "a = items.sort(key=len, reverse=True)",
                       "def f(a): return a.sort()", "a = [2, 1]\nb = a.reverse()"):
            with self.subTest(source=source):
                self.assertEqual(codes(source), ["PL120"])

    def test_calls_that_return_values(self):
        for source in ("items.sort()", "a = sorted(items)", "a = query.reverse()",
                       "a = tensor.sort(dim=0)", "a = frame.sort('name')"):
            with self.subTest(source=source):
                self.assertEqual(codes(source), [])

    def test_raise_notimplemented(self):
        self.assertEqual(codes("raise NotImplemented"), ["PL121"])
        self.assertEqual(codes("raise NotImplemented('later')"), ["PL121"])
        self.assertEqual(codes("raise NotImplementedError"), [])
        self.assertEqual(codes("def __eq__(self, other): return NotImplemented"), [])

    def test_offline_explanation_and_test_idea(self):
        source = "for x in items:\n    items.remove(x)\na = items.sort()\nraise NotImplemented"

        def offline(request):
            return httpx.Response(500)

        notes = explain_findings(source, review(source), httpx.MockTransport(offline))["items"]
        self.assertEqual([n["code"] for n in notes], ["PL119", "PL120", "PL121"])
        for note in notes:
            self.assertEqual(note["rule_explanation"], RULES[note["code"]].reasons[0])
            self.assertTrue(note["rule_test"])
