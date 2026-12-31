"""Explicit local audit storage; not a tamper-proof security boundary."""
import sqlite3
from datetime import datetime, timezone
from contextlib import closing

class AuditStore:
    def __init__(self, path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("Persistent path required")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS audit (
                seq INTEGER PRIMARY KEY, timestamp TEXT NOT NULL,
                task_id TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL)""")

    def append(self, event):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO audit(timestamp, task_id, actor, action) VALUES (?, ?, ?, ?)",
                       (datetime.now(timezone.utc).isoformat(), event.task_id, event.actor, event.action))

    def read(self, limit=100):
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("Limit must be 1..1000")
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT seq, timestamp, task_id, actor, action FROM audit ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
