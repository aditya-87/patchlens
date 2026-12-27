import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import httpx

from lens.ai_review import ai_review
from lens.rules import inspect_source
from lens.store import Queue


class V2Tests(unittest.TestCase):
    def test_requeue_after_stale(self):
        with TemporaryDirectory() as folder:
            queue = Queue(Path(folder) / "q.db")
            queue.enqueue("d1", "me/demo", 1, "a")
            queue.complete(queue.claim(), "stale")
            self.assertTrue(queue.enqueue("d2", "me/demo", 1, "a"))
            self.assertEqual(queue.claim()["attempts"], 1)

    def test_constructor_defaults(self):
        for name in ("list", "dict", "set"):
            codes = [f.code for f in inspect_source(f"def f(a={name}()): pass")]
            self.assertEqual(codes, ["PL101"])

    def test_evidence_is_checked(self):
        base = {"problem": "Divides by zero when empty.", "severity": "high",
                "test": "Pass an empty list."}
        findings = [{**base, "line": 2, "evidence": "len(x)"},
                    {**base, "line": 2, "evidence": "invented()"},
                    {**base, "line": 99, "evidence": "len(x)"}]
        reply = {"message": {"content": json.dumps({"findings": findings})}}
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json=reply))
        result = ai_review("def f(x):\n    return sum(x) / len(x)\n", [2], transport)
        self.assertEqual(len(result["findings"]), 1)
        self.assertEqual(result["rejected"], 2)
