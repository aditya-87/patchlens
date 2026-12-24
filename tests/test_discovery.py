"""Offline checks for model discovery, queue recovery and publication boundaries."""
from contextlib import closing, redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx

from lens import bot
from lens.ai_review import ai_review, blocks
from lens.assistant import model_options
from lens.benchmark import measure
from lens.hooks import create_app
from lens.store import Queue
from lens.web import app
from tests.local_client import LocalClient
from tests.test_github import FakeGitHub
from tests.test_hooks import REPO, SECRET, event, send

SOURCE = "def area(w, h):\n    return w + h"
ITEM = {"line": 2, "evidence": "w + h", "problem": "Rectangle area requires multiplication.",
        "severity": "medium", "test": "Expect area six for width two and height three."}


def reply(*items):
    raw = json.dumps({"findings":list(items)})
    return httpx.Response(200, json={"done": True, "message": {"content": raw}})


class DiscoveryTests(TestCase):
    def test_real_quote_and_changed_line_required(self):
        items = [ITEM, ITEM, dict(ITEM, line=1, evidence="def area"), dict(ITEM, evidence="w - h"),
                 dict(ITEM, evidence="   ")]
        result = ai_review(SOURCE, [2], httpx.MockTransport(lambda req: reply(*items)))
        self.assertEqual(result["findings"], [ITEM])
        self.assertEqual(result["rejected"], 4)

    def test_unchanged_and_comment_only_need_no_model(self):
        for changed in ([], [3], [99]):
            result = ai_review(SOURCE+"\n# comment", changed, httpx.MockTransport(lambda req: self.fail()))
            self.assertEqual(result["status"], "no changes")

    def test_imports_and_method_grouping(self):
        text = ("from math import (\n    pi,\n)\nclass C:\n    def a(self):\n        return pi\n"
                "    def b(self):\n        return 2")
        groups = list(blocks(text, [6, 8]))
        self.assertEqual(groups, [([1,2,3,4,5,6], {6}), ([1,2,3,4,7,8], {8})])

    def test_configured_model_and_prompt(self):
        def answer(request):
            payload = json.loads(request.content)
            self.assertEqual(payload["model"], "qwen3.5:9b")
            self.assertFalse(payload["think"])
            self.assertEqual(payload["options"]["num_ctx"], 8192)
            self.assertEqual(payload["options"]["num_predict"], 800)
            self.assertEqual(request.url.host, "127.0.0.1")
            self.assertEqual(json.loads(payload["messages"][1]["content"])["changed_lines"], [2])
            return reply(ITEM)

        with patch.dict(os.environ, {"PATCHLENS_MODEL":"qwen3.5:9b"}):
            result = ai_review(SOURCE, [2], httpx.MockTransport(answer))
            self.assertEqual(result["findings"], [ITEM])
        with patch.dict(os.environ, {"PATCHLENS_MODEL":""}), patch(
                "lens.assistant.dotenv_values", return_value={"PATCHLENS_MODEL":"qwen2.5-coder:7b"}):
            self.assertNotIn("think", model_options())
            self.assertEqual(model_options()["model"], "qwen2.5-coder:7b")

    def test_shared_budget_and_connection_failure(self):
        calls = []
        def offline(request):
            calls.append(request)
            raise httpx.ConnectError("offline")
        text = SOURCE+"\nprint(area(2, 3))"
        result = ai_review(text, [2,3], httpx.MockTransport(offline))
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["failed_blocks"], 2)
        self.assertEqual(result["status"], "unavailable")
        result = ai_review(text, [2,3], httpx.MockTransport(offline), deadline=0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["problems"], ["timed out"])

    def test_oversized_or_truncated(self):
        result = ai_review("s = '"+("x"*17000)+"'", [1], httpx.MockTransport(lambda req: self.fail()))
        self.assertEqual(result["failed_blocks"], 1)
        def truncated(req):
            return httpx.Response(200, json={**reply(ITEM).json(), "done_reason":"length"})
        result = ai_review(SOURCE, [2], httpx.MockTransport(truncated))
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["failed_blocks"], 1)

    def test_web_scan_finds_suggestion_with_zero_rules(self):
        client = LocalClient(app)
        body = {"source":SOURCE, "before":SOURCE.replace("w + h", "w * h"), "scan":True}
        def preview(text, changed, **opts):
            self.assertEqual(changed, [2])
            return ai_review(text, changed, httpx.MockTransport(lambda req: reply(ITEM)), **opts)
        with patch("lens.web.ai_review", side_effect=preview):
            result = client.post("/api/review", json=body).json()
            self.assertEqual(result["findings"], [])
            self.assertEqual(result["suggestions"]["findings"], [ITEM])
            self.assertEqual(client.post("/api/review", json={**body, "ai":True}).status_code, 422)

    def test_preview_does_not_publish(self):
        fake = FakeGitHub()
        # Use one rule finding and a separate candidate on an unflagged line.
        fake.files[0].update(additions=2, patch="@@ -1 +1,3 @@\n def area(w, h):\n+    return w + h\n+total = 30 / 0")
        def scan(text, changed, **opts):
            self.assertEqual(opts["rule_lines"], {3})
            return ai_review(text, changed, httpx.MockTransport(lambda req: reply(ITEM)), **opts)
        with closing(fake.client(False)) as api, patch("lens.bot.ai_review", side_effect=scan):
            with patch.object(api, "source", return_value=SOURCE+"\ntotal = 30 / 0"):
                body = bot.summarize(api, 7, fake.sha, scan=True)
                self.assertIn("preview only", body)
                self.assertIn("w + h", body)
                self.assertIn("PL103", body)
                self.assertNotIn("preview only", bot.summarize(api, 7, fake.sha))
        self.assertFalse(fake.writes)

    def test_cli_blocks_ai_for_both_writers(self):
        for action in ("worker", "post"):
            for flag in ("--ai", "--scan"):
                output = StringIO()
                with patch.object(sys, "argv", ["lens.bot", action, flag]), redirect_stderr(output):
                    with self.assertRaises(SystemExit):
                        bot.main()
                self.assertIn("preview-only", output.getvalue())

    def test_model_metrics_keep_misses(self):
        cases = [dict(id="area", source=SOURCE, before=SOURCE.replace("+","*"), expected=[[2,"formula"]])]
        results = measure(cases, scan=True, transport=httpx.MockTransport(lambda req: reply(ITEM)))
        self.assertEqual((results["tp"],results["incomplete"]),(1,0))
        results = measure(cases, scan=True, transport=httpx.MockTransport(lambda req: httpx.Response(503)))
        self.assertEqual((results["fn"],results["incomplete"]),(1,1))


class RecoveryTests(TestCase):
    def test_closed_then_reopened(self):
        with TemporaryDirectory() as folder:
            queue = Queue(Path(folder)/"test.db")
            client = LocalClient(create_app(REPO, SECRET, queue))
            fake = FakeGitHub()
            self.assertEqual(send(client, event()).json()["status"], "queued")
            def closed(request):
                if request.url.path.endswith("/pulls/7"):
                    return httpx.Response(200, json={**original(request).json(), "state":"closed"})
                return original(request)
            original = fake.respond
            with patch.object(fake, "respond", side_effect=closed):
                self.assertEqual(bot.run_job(queue, fake.client), "stale")
            self.assertFalse(fake.writes)
            reopened = {**event(), "action":"reopened"}
            self.assertEqual(send(client, reopened, delivery="new").json()["status"], "queued")
            self.assertEqual(bot.run_job(queue, fake.client), "done")
            self.assertEqual(fake.writes, ["POST"])
            self.assertEqual(send(client, reopened, delivery="again").json()["status"], "duplicate")

    def test_failed_retry_ignores_replay_and_running_jobs(self):
        with TemporaryDirectory() as folder:
            queue = Queue(Path(folder)/"test.db")
            queue.enqueue("first", REPO, 7, "a")
            old = queue.claim()
            self.assertFalse(queue.enqueue("other", REPO, 7, "a"))
            queue.complete(old, "failed", "temporary setup")
            self.assertFalse(queue.enqueue("first", REPO, 7, "a"))
            self.assertTrue(queue.enqueue("new", REPO, 7, "a"))
            new = queue.claim()
            self.assertEqual(new["attempts"], 1)
            self.assertIsNone(new["reason"])
            self.assertFalse(queue.complete(old, "done"))
            self.assertTrue(queue.complete(new, "done"))
