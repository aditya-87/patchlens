import contextlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from tests.local_client import LocalClient

from lens.bot import run_job, summarize
from lens.hooks import create_app
from lens.store import Queue
from tests.test_hooks import event, send, SECRET, REPO
from tests.test_github import FakeGitHub


def simulate(lost=False, stale=False):
    with TemporaryDirectory() as temp:
        now = [100]
        queue = Queue(Path(temp) / "review.db", clock=lambda: now[0])
        client = LocalClient(create_app(REPO, SECRET, queue))
        events = [send(client, event()).json()["status"] for _ in range(2)]
        fake = FakeGitHub()
        fake.lose_response = lost
        if stale:
            fake.sha = "d" * 40
        states = [run_job(queue, fake.client)]
        now[0] += 120
        states.append(run_job(queue, fake.client))
        return events, states, queue.counts(), fake


class PipelineTests(unittest.TestCase):
    def test_full_flow(self):
        events, states, counts, fake = simulate()
        self.assertEqual(events, ["queued", "duplicate"])
        self.assertEqual(states, ["done", "idle"])
        self.assertEqual(counts, {"done": 1})
        self.assertEqual(fake.writes, ["POST"])
        self.assertIn("PL103", fake.comments[0]["body"])
        self.assertNotIn("PL104", fake.comments[0]["body"])

    def test_lost_reply(self):
        _, states, counts, fake = simulate(lost=True)
        self.assertEqual(states, ["retry", "done"])
        self.assertEqual(counts, {"done": 1})
        self.assertEqual(fake.writes, ["POST"])

    def test_new_commit(self):
        _, states, _, fake = simulate(stale=True)
        self.assertEqual(states, ["stale", "idle"])
        self.assertFalse(fake.writes)

    def test_incomplete(self):
        fake = FakeGitHub()
        fake.files[0]["additions"] = 99
        with contextlib.closing(fake.client()) as api:
            self.assertIn("Partial review", summarize(api, 7, fake.sha))

    def test_untrusted_path(self):
        fake = FakeGitHub()
        fake.files[0]["filename"] = "foo`\n@user.py"
        with contextlib.closing(fake.client()) as api:
            self.assertNotIn("@user", summarize(api, 7, fake.sha))


if __name__ == "__main__":
    events, states, counts, fake = simulate(lost=True)
    print("OFFLINE SIMULATION | No real GitHub calls")
    print("Deliveries:", events, "| Worker:", states, "| Job states:", counts)
    print("Comment writes:", len(fake.writes))
    print(fake.comments[0]["body"])
