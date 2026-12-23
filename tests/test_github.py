import json
import unittest

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from lens.github import ApiError, GitHub, MARKER, Stale, check_response


class FakeGitHub:
    """In-memory GitHub responses, including a response lost after a successful write."""
    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.sha = "a" * 40
        self.comments = []
        self.writes = []
        self.lose_response = False
        self.files = [{"filename": "pricing.py", "status": "modified", "sha": "b"*40,
                       "additions": 1, "patch": "@@ -1 +1,2 @@\n existing = v == None\n+total = 30 / 0"}]

    def client(self, write=True):
        return GitHub("student/demo", "123", self.key, write, httpx.MockTransport(self.respond))

    def respond(self, request):
        assert request.url.host == "api.github.com"
        path = request.url.path
        token = request.headers["Authorization"].split(" ")[1]
        if path.endswith("/installation") or path.endswith("/access_tokens"):
            claims = jwt.decode(token, self.key.public_key(), algorithms=["RS256"])
            assert claims["iss"] == "123"
            if path.endswith("/installation"):
                return httpx.Response(200, json={"app_slug": "patch-lens-test", "id": 21})
            self.scope = json.loads(request.content)
            return httpx.Response(201, json={"token": "local-demo"})
        assert token == "local-demo"
        if path.endswith("/pulls/7"):
            return httpx.Response(200, json={"head": {"sha": self.sha, "repo": {"full_name": "student/demo"}},
                                            "state": "open", "changed_files": len(self.files)})
        if path.endswith("/files"):
            return httpx.Response(200, json=self.files)
        if "/git/blobs/" in path:
            return httpx.Response(200, content=b"existing = v == None\ntotal = 30 / 0\n")
        if path.endswith("/comments") and request.method == "GET":
            return httpx.Response(200, json=self.comments)
        if "/issues/" in path and request.method in ("PATCH", "POST"):
            body = json.loads(request.content)["body"]
            self.writes.append(request.method)
            if request.method == "POST":
                self.comments.append({"user": {"login": "patch-lens-test[bot]", "type": "Bot"},
                                      "id": 2, "body": body})
            else:
                assert path.endswith("/comments/2")
                self.comments[-1]["body"] = body
            if self.lose_response:
                self.lose_response = False
                raise httpx.ReadTimeout("simulated lost response")
            return httpx.Response(201, json={"ok": True})
        raise AssertionError(path)


class GitHubTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGitHub()
        self.api = self.fake.client()
        self.addCleanup(self.api.close)

    def test_read_scope(self):
        read = self.fake.client(False)
        self.addCleanup(read.close)
        self.assertEqual(self.fake.scope["permissions"]["pull_requests"], "read")
        self.assertEqual(self.fake.scope["repositories"], ["demo"])
        with self.assertRaises(ApiError):
            read.publish(7, self.fake.sha, "test")

    def test_reconcile(self):
        self.fake.comments.append({"user": {"login": "stranger", "type": "User"}, "body": MARKER, "id": 4})
        for text, expected in [("first", "created"), ("first", "unchanged"), ("next", "updated")]:
            self.assertEqual(self.api.publish(7, self.fake.sha, MARKER + text), expected)
        self.assertEqual(self.fake.writes, ["POST", "PATCH"])

    def test_stale(self):
        with self.assertRaises(Stale):
            self.api.publish(7, "c"*40, "body")
        self.assertFalse(self.fake.writes)

    def test_fetch(self):
        changed = self.api.files(7)[0]
        self.assertIn("30 / 0", self.api.source(changed["sha"]))

    def test_rate_limit(self):
        with self.assertRaises(ApiError) as ctx:
            check_response(httpx.Response(429, headers={"Retry-After": "91"}))
        self.assertTrue(ctx.exception.transient)
        self.assertEqual(ctx.exception.delay, 91)

    def test_denied(self):
        with self.assertRaises(ApiError) as ctx:
            check_response(httpx.Response(403))
        self.assertFalse(ctx.exception.transient)

    def test_service_unavailable_is_retryable(self):
        with self.assertRaises(ApiError) as ctx:
            check_response(httpx.Response(503))
        self.assertTrue(ctx.exception.transient)
