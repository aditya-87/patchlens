"""Durable local queue. SQLite serializes claims, while reviews run outside transactions."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import time
import uuid

LEASE = 600
ATTEMPTS = 3


class Queue:
    def __init__(self, path="local/jobs.sqlite3", clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self.path.parent.mkdir(exist_ok=True, parents=True)
        with self.transaction() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
              id INTEGER PRIMARY KEY, repo TEXT NOT NULL, pr INTEGER NOT NULL, sha TEXT NOT NULL,
              state TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
              due REAL NOT NULL, lease TEXT, reason TEXT, UNIQUE(repo,pr,sha)
            );
            CREATE INDEX IF NOT EXISTS by_status ON jobs(state,due);
            CREATE TABLE IF NOT EXISTS deliveries (delivery TEXT PRIMARY KEY);
            """)

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=4)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def enqueue(self, delivery, repo, pr, sha):
        with self.transaction() as db:
            if not db.execute("INSERT OR IGNORE INTO deliveries VALUES (?)", (delivery,)).rowcount:
                return False
            # A new delivery revives a stale or failed commit, for example after reopening.
            return bool(db.execute(
                """INSERT INTO jobs(repo,pr,sha,due) VALUES(?,?,?,?)
                ON CONFLICT(repo,pr,sha) DO UPDATE
                SET state='pending', attempts=0, due=excluded.due, lease=NULL, reason=NULL
                WHERE jobs.state IN ('stale','failed')""",
                (repo.lower(), pr, sha, self.clock())).rowcount)

    def claim(self):
        with self.transaction() as db:
            now = self.clock()
            db.execute("""UPDATE jobs SET state='failed', reason='worker lost', lease=NULL
                       WHERE state='running' AND due<=? AND attempts>=?""", (now, ATTEMPTS))
            job = db.execute("""SELECT * FROM jobs WHERE state IN ('pending','running')
                             AND due<=? ORDER BY due,id LIMIT 1""", (now,)).fetchone()
            if not job:
                return None
            lease = uuid.uuid4().hex
            db.execute("""UPDATE jobs SET state='running',lease=?,due=?,attempts=attempts+1
                       WHERE id=?""", (lease, now + LEASE, job["id"]))
            return dict(db.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone())

    def renew(self, job):
        """Extend only a live lease, immediately before starting publication."""
        with self.transaction() as db:
            now = self.clock()
            return bool(db.execute(
                """UPDATE jobs SET due=? WHERE id=? AND lease=? AND state='running' AND due>?""",
                (now + LEASE, job["id"], job["lease"], now)).rowcount)

    def complete(self, job, state, reason="", retry_after=0):
        if state not in {"done", "stale", "failed", "retry"}:
            raise ValueError("Invalid job state")
        delay = 0
        if state == "retry":
            state = "pending" if job["attempts"] < ATTEMPTS else "failed"
            delay = max(5 * 2 ** (job["attempts"] - 1), retry_after)
        with self.transaction() as db:
            return bool(db.execute("""UPDATE jobs SET state=?,reason=?,lease=NULL,due=?
                            WHERE id=? AND lease=? AND state='running'""",
                            (state, reason[:100], self.clock() + delay, job["id"], job["lease"])).rowcount)

    def counts(self):
        with self.transaction() as db:
            return dict(db.execute("SELECT state,count(*) FROM jobs GROUP BY state").fetchall())
