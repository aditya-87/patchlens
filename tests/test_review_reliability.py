"""Guard, example and queue regressions with no live model or GitHub requests."""
import ast
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx

from lens.ai_review import ai_review
from lens.bot import run_job
from lens.github import ApiError
from lens.predictions import check_example
from lens.rules import inspect_source
from lens.store import LEASE, Queue
from tests.test_discovery import ITEM, reply
from tests.test_github import FakeGitHub


class LengthGuards(TestCase):
    def warnings(self, code):
        return [f.code for f in inspect_source(code) if f.code == "PL105"]

    def test_guards_in_both_orders(self):
        for guard in ("len(xs) > 1", "2 <= len(xs)", "0 < len(xs)", "len(xs) == 3"):
            source = f"def avg(xs):\n    return sum(xs)/len(xs) if {guard} else 0"
            with self.subTest(guard=guard):
                self.assertFalse(self.warnings(source))

    def test_reversed_early_return(self):
        for guard in ("0 == len(xs)", "1 > len(xs)", "len(xs) < 3"):
            source = f"def avg(xs):\n    if {guard}: return 0\n    return sum(xs)/len(xs)"
            self.assertFalse(self.warnings(source))

    def test_zero_still_possible(self):
        for guard in ("len(xs) >= 0", "1 != len(xs)", "0 <= len(xs)", "len(xs) < 2"):
            source = f"def avg(xs):\n    return sum(xs)/len(xs) if {guard} else 0"
            self.assertEqual(self.warnings(source), ["PL105"])

    def test_mutation_after_condition(self):
        for change in ("xs.clear()", "xs.pop()", "del xs[:]", "xs[:] = []", "x = xs.pop()"):
            source = f"def avg(xs):\n    if xs:\n        {change}\n        return sum(xs)/len(xs)\n    return 0"
            self.assertEqual(self.warnings(source), ["PL105"])

    def test_unrelated_change_keeps_guard(self):
        source = "def avg(xs, ys):\n    if xs:\n        ys.clear()\n        return sum(xs)/len(xs)\n    return 0"
        self.assertFalse(self.warnings(source))


BRANCH = "def rate(x):\n    if x < 0:\n        return 0\n    return x"


class ExamplePath(TestCase):
    def test_input_skips_quoted_return(self):
        item = dict(ITEM, line=3, evidence="return 0", test="rate(5) Expected: 0 Got: 5")
        result = ai_review(BRANCH, [3], httpx.MockTransport(lambda request: reply(item)))
        note, = result["findings"]
        self.assertEqual(note["prediction_check"], "off_path")
        self.assertNotIn("rate(5)", note["test"])
        self.assertEqual(note["problem"], item["problem"])

    def test_early_exit_skips_later_return(self):
        self.assertEqual(check_example(ast.parse(BRANCH), 4, "rate(-1) Expected: 2 Got: 0"),
                         ("off_path", None))

    def test_condition_was_reached(self):
        self.assertEqual(check_example(ast.parse(BRANCH), 2, "rate(5) Expected: 2 Got: 5"),
                         ("consistent", 5))

    def test_ambiguous_function(self):
        for suffix in ("\ndef rate(x): return x + 1", "\nrate = other"):
            self.assertEqual(check_example(ast.parse(BRANCH + suffix), 4, "rate(5) Expected: 2 Got: 5"),
                             (None, None))

    def test_boolean_label_case(self):
        tree = ast.parse("def odd(x): return x % 2 == 1")
        self.assertEqual(check_example(tree, 1, "odd(2) Expected: true Got: FALSE"),
                         ("consistent", False))
        self.assertEqual(check_example(tree, 1, "odd(2) Expected: false Got: TRUE"),
                         ("conflict", False))


class WorkerStatus(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.now = 100
        self.q = Queue(Path(folder.name) / "queue.db", clock=lambda: self.now)
        self.fake = FakeGitHub()
        self.q.enqueue("d", "student/demo", 7, self.fake.sha)

    def test_last_attempt_reports_failure(self):
        def unavailable():
            raise ApiError("Temporary error", transient=True)

        for state in ("retry", "retry", "failed"):
            self.assertEqual(run_job(self.q, unavailable), state)
            self.now += 30
        self.assertEqual(self.q.counts(), {"failed": 1})

    def test_lost_lease_prevents_publish(self):
        def slow_review(*args):
            self.now += LEASE
            self.next_job = self.q.claim()
            return "obsolete"

        with patch("lens.bot.summarize", side_effect=slow_review):
            self.assertEqual(run_job(self.q, self.fake.client), "lease lost")
        self.assertFalse(self.fake.writes)
        self.assertEqual(self.next_job["attempts"], 2)
        self.assertEqual(self.q.counts(), {"running": 1})

    def test_only_live_lease_renews(self):
        job = self.q.claim()
        self.now += LEASE - 1
        self.assertTrue(self.q.renew(job))
        self.now += 2
        self.assertIsNone(self.q.claim())
        self.now += LEASE
        self.assertFalse(self.q.renew(job))
        self.assertIsNotNone(self.q.claim())
