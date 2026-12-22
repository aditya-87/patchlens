from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lens.store import Queue, LEASE


class StoreTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.now = 10
        self.queue = Queue(Path(folder.name) / "test.db", clock=lambda: self.now)
        self.assertTrue(self.queue.enqueue("d1", "me/demo", 1, "a"))

    def test_two_keys(self):
        self.assertFalse(self.queue.enqueue("d1", "me/demo", 1, "b"))
        self.assertFalse(self.queue.enqueue("d2", "me/demo", 1, "a"))
        self.assertTrue(self.queue.enqueue("d3", "me/demo", 1, "b"))

    def test_concurrent_claim(self):
        with ThreadPoolExecutor(max_workers=5) as pool:
            jobs = list(pool.map(lambda i: self.queue.claim(), range(5)))
        self.assertEqual(sum(j is not None for j in jobs), 1)

    def test_crash_recovery(self):
        first = self.queue.claim()
        self.now += LEASE + 1
        second = self.queue.claim()
        self.assertFalse(self.queue.complete(first, "done"))
        self.assertTrue(self.queue.complete(second, "done"))
        self.assertEqual(self.queue.counts(), {"done": 1})

    def test_retry_limit(self):
        for _ in range(3):
            job = self.queue.claim()
            self.queue.complete(job, "retry", retry_after=30)
            self.now += 29
            self.assertIsNone(self.queue.claim())
            self.now += 1
        self.assertEqual(self.queue.counts(), {"failed": 1})

    def test_durable(self):
        self.assertEqual(Queue(self.queue.path).counts(), {"pending": 1})
