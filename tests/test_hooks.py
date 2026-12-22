from hashlib import sha256
import hmac
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from tests.local_client import LocalClient
from lens.store import Queue
from lens.hooks import create_app

SECRET = "only-a-synthetic-test-fixture"
REPO = "student/demo"
SHA = "a" * 40


def event():
    return {"repository": {"full_name": REPO}, "number": 7, "action": "opened",
            "pull_request": {"state": "open", "draft": False,
                             "head": {"repo": {"full_name": REPO}, "sha": SHA}}}


def send(client, data, key=SECRET, delivery="abc"):
    body = json.dumps(data).encode()
    headers = {"X-Hub-Signature-256": "sha256=" + hmac.new(key.encode(), body, sha256).hexdigest(),
               "X-GitHub-Delivery": delivery, "X-GitHub-Event": "pull_request"}
    return client.post("/webhooks/github", content=body, headers=headers)


class HookTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.jobs = Queue(Path(folder.name) / "test.db")
        self.client = LocalClient(create_app(REPO, SECRET, self.jobs))

    def test_replay(self):
        self.assertEqual(send(self.client, event()).json()["status"], "queued")
        self.assertEqual(send(self.client, event()).json()["status"], "duplicate")
        self.assertEqual(send(self.client, event(), delivery="xyz").json()["status"], "duplicate")

    def test_bad_signature(self):
        self.assertEqual(send(self.client, event(), key="wrong").status_code, 401)
        self.assertEqual(self.jobs.counts(), {})

    def test_skip_fork(self):
        data = event()
        data["pull_request"]["head"]["repo"]["full_name"] = "other/fork"
        self.assertEqual(send(self.client, data).json()["status"], "ignored")

    def test_invalid_payload(self):
        self.assertEqual(send(self.client, {}).status_code, 400)

    def test_routes_are_separate(self):
        self.assertEqual(self.client.get("/").status_code, 404)
        self.assertEqual(self.client.get("/docs").status_code, 404)

    def test_draft_then_ready(self):
        data = event()
        data["pull_request"]["draft"] = True
        response = send(self.client, data, delivery="draft")
        self.assertEqual(response.json()["status"], "ignored")
        self.assertEqual(self.jobs.counts(), {})

        data["action"] = "ready_for_review"
        data["pull_request"]["draft"] = False
        response = send(self.client, data, delivery="ready")
        self.assertEqual(response.json()["status"], "queued")
        self.assertEqual(self.jobs.counts(), {"pending": 1})
