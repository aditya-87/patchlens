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

    def test_deferred_bodies_and_loop_target_rebinding(self):
        for source in (
            "for x in items:\n    f = lambda: items.pop()",
            "for x in items:\n    g = (items.pop() for y in ys)",
            "for i, items in items:\n    items.pop()",
        ):
            self.assertEqual(codes(source), [])
        source = "for x in items:\n    def inner():\n        items = []\n    items.pop()"
        self.assertEqual(codes(source), ["PL119"])

    def test_continue_can_bypass_break(self):
        body = "for x in items:\n    items.remove(x)\n    if ok: continue\n    break"
        self.assertEqual(codes(body), ["PL119"])
        self.assertEqual(codes(body.replace("continue", "break")), [])

    def test_receiver_evidence_for_in_place_calls(self):
        self.assertEqual(codes("x = list(values)\ny = x.reverse()"), ["PL120"])
        self.assertEqual(codes("def f(xs: list): return xs.reverse()"), ["PL120"])
        self.assertEqual(codes("def f(xs: list):\n    xs = custom()\n    return xs.reverse()"), [])
        self.assertEqual(codes("class A:\n    def sort(self): return 1\nx = A().sort()"), [])

    def test_inner_exit_followed_by_outer_exit(self):
        for jump in ("break", "continue"):
            loop = f"for x in items:\n    for y in other:\n        items.remove(x)\n        {jump}"
            self.assertEqual(codes(loop), ["PL119"])
            self.assertEqual(codes(loop + "\n    break"), [])

    def test_unrelated_parameter_names_do_not_hide_typed_lists(self):
        source = "def f(xs: list): return xs.reverse()\ndef g(xs): return xs.reverse()"
        self.assertEqual(codes(source), ["PL120"])

    def test_unknown_notimplemented_binding(self):
        self.assertEqual(codes("from plugin import *\nraise NotImplemented"), [])
        self.assertEqual(codes("def f(NotImplemented): raise NotImplemented"), [])

    def test_separate_diff_cases(self):
        import json
        from pathlib import Path
        from lens.benchmark import measure

        cases = json.loads(Path("examples/mistake_diffs.json").read_text(encoding="utf8"))
        self.assertEqual(len({case["id"] for case in cases}), 28)
        self.assertEqual(len({(c["before"], c["source"]) for c in cases}), 28)
        self.assertEqual({c["split"] for c in cases}, {"mistakes"})
        self.assertEqual({code for c in cases for _, code in c["expected"]}, {"PL119", "PL120", "PL121"})
        for case in cases:
            self.assertTrue(review(case["source"], case["before"])["changed"])
        output = measure(cases)
        self.assertEqual(output["mismatches"], [])
        self.assertEqual((output["tp"], output["fp"], output["fn"]), (14, 0, 0))
