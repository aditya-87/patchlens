"""Keep local edits, GitHub patches, Python positions and quoted evidence aligned."""
from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import httpx

from lens.ai_review import ai_review
from lens.assistant import suggest
from lens.bot import summarize
from lens.changes import added_lines, review
from lens.source import MAX_BYTES, MAX_LINES, read_source, source_lines
from lens.web import app
from tests.local_client import LocalClient
from tests.test_discovery import ITEM, reply
from tests.test_github import FakeGitHub


class SourceLines(TestCase):
    def test_physical_lines(self):
        self.assertEqual(source_lines(""), [])
        self.assertEqual(source_lines("a\rb\r\nc\n\n"), ["a", "b", "c", ""])
        for separator in ("\f", "\v", "\x85", "\u2028", "\u2029"):
            with self.subTest(separator=repr(separator)):
                before = f'title = "A{separator}B"\nvalue = 1 / 2'
                result = review(before[:-1] + "0", before)
                self.assertEqual(result["changed"], [2])
                self.assertEqual(result["findings"][0]["line"], 2)

    def test_mixed_endings_do_not_create_changes(self):
        self.assertEqual(review("x = 1\ry = 1/0\r", "x = 1\r\ny = 1/0\n")["changed"], [])

    def test_model_uses_same_lines_as_parser(self):
        source = 'title = "a\u2028b"\ndef area(w, h):\n    return w + h'
        def model(request):
            prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
            self.assertEqual(prompt["code"], "2: def area(w, h):\n3:     return w + h")
            return reply(dict(ITEM, line=3))

        result = ai_review(source, [3], httpx.MockTransport(model))
        self.assertEqual(result["findings"], [dict(ITEM, line=3)])

    def test_explanation_uses_actual_line(self):
        source = 'title = "a\fb"\nvalue = 1 / 0'
        def model(request):
            prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
            self.assertEqual(prompt["changed_lines"], {"2": "value = 1 / 0"})
            return httpx.Response(503)

        result = suggest(source, review(source, changed={2}), httpx.MockTransport(model))
        self.assertEqual(result["status"], "unavailable")

    def test_bom_never_truncates_an_oversized_file(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "source.py"
            raw = b"\xef\xbb\xbf" + b"#" * MAX_BYTES
            path.write_bytes(raw)
            self.assertEqual(len(read_source(path)), MAX_BYTES)
            path.write_bytes(raw + b"x")
            with self.assertRaises(ValueError):
                read_source(path)

    def test_limits_apply_to_both_files(self):
        client = LocalClient(app)
        for text in ("#\n" * (MAX_LINES + 1), "é" * (MAX_BYTES // 2 + 1)):
            for key in ("source", "before"):
                data = {"source": "x = 1", key: text}
                self.assertEqual(client.post("/api/review", json=data).status_code, 422)


class LocalDiff(TestCase):
    def test_repeated_warnings_stay_hidden(self):
        old = "x = 1 / 0\n" * 250
        result = review(old.replace("/ 0", "/ 2", 1), old)
        self.assertEqual(result["changed"], [1])
        self.assertEqual(result["filtered"], 249)
        self.assertEqual(result["findings"], [])

    def test_repeated_middle_with_two_edits(self):
        old = "x = 1 / 0\n" * 250
        new = "x = 2\n" + "x = 1 / 0\n" * 248 + "x = 3\n"
        self.assertEqual(review(new, old)["changed"], [1, 250])

    def test_alternating_replacements(self):
        result = review("pass\nx=2\n" * 150, "pass\nx=1\n" * 150)
        self.assertEqual(result["changed"], list(range(2, 301, 2)))

    def test_blank_original_is_a_full_file(self):
        self.assertEqual(review("\nx=1\n\ny=2", "\n\n")["changed"], [1, 2, 3, 4])

    def test_delete_only_local(self):
        self.assertEqual(review("x=1\ny=2", "x=1\nx=1/0\ny=2")["changed"], [])


class PatchMapping(TestCase):
    def test_truncated_hunk_and_bad_ranges(self):
        for patch in ("@@ -1,2 +1,3 @@\n+new", "@@ -1 +1 @@\n-old\n+new\n+extra",
                      "@@ -0,0 +0 @@\n+new", "@@ -1 +1 @@\n same\n@@ -1 +1 @@\n same",
                      "@@ -1 +1 @@\n-old\n@@ -2 +2 @@\n x"):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                added_lines(patch)

    def test_check_context_and_added_text(self):
        patch = "@@ -1 +1,2 @@ def f():\n x=1\n+y=2"
        for source in ("x=1\ny=3", "x=2\ny=2", "x=1"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                added_lines(patch, source=source)

    def test_crlf_and_missing_final_newline(self):
        patch = "@@ -1 +1,2 @@\n x=1\r\n+y=2\n\\ No newline at end of file\n"
        self.assertEqual(added_lines(patch, source="x=1\r\ny=2"), {2})

    def test_pr_is_partial_when_blob_differs(self):
        fake = FakeGitHub()
        fake.files[0]["patch"] = fake.files[0]["patch"].replace("30 / 0", "30 / 2")
        with closing(fake.client(False)) as api:
            body = summarize(api, 7, fake.sha)
        self.assertIn("Partial review", body)
        self.assertNotIn("PL103", body)
        self.assertFalse(fake.writes)
