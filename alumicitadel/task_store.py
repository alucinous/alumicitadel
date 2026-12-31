"""SQLite task snapshots with optimistic concurrency and atomic event storage."""
import sqlite3
from contextlib import closing
from dataclasses import asdict
import json
from .tasks import Task

class TaskStore:
    def __init__(self, path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("Persistent path required")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, body TEXT NOT NULL, revision INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS task_events (seq INTEGER PRIMARY KEY, task_id TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL)")

    def save(self, task, event, expected_revision=None):
        if event.task_id != task.id:
            raise ValueError("Event does not match task")
        body = json.dumps(asdict(task))
        with closing(sqlite3.connect(self.path)) as db, db:
            if expected_revision is None:
                db.execute("INSERT INTO tasks VALUES (?, ?, 0)", (task.id, body))
                revision = 0
            else:
                revision = expected_revision + 1
                cursor = db.execute("UPDATE tasks SET body=?, revision=? WHERE id=? AND revision=?",
                                    (body, revision, task.id, expected_revision))
                if cursor.rowcount != 1:
                    raise RuntimeError("Task revision conflict")
            db.execute("INSERT INTO task_events(task_id, actor, action) VALUES (?, ?, ?)",
                       (event.task_id, event.actor, event.action))
        return revision

    def load(self, task_id):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT body, revision FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            raise KeyError(task_id)
        return Task(**json.loads(row[0])), row[1]

    def list_tasks(self, actor, limit):
        # Return only small metadata; do not load result bodies into the response.
        query = """SELECT id, json_extract(body,'$.sender'), json_extract(body,'$.recipient'),
                          json_extract(body,'$.permission'), json_extract(body,'$.state')
                   FROM tasks"""
        params = ()
        if actor is not None:
            query += " WHERE json_extract(body,'$.sender')=? OR json_extract(body,'$.recipient')=?"
            params = (actor, actor)
        query += " ORDER BY rowid DESC LIMIT ?"
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(query, (*params,limit)).fetchall()
        return tuple(dict(zip(("id","sender","recipient","permission","state"),row)) for row in rows)

    def append_event(self, event):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO task_events(task_id, actor, action) VALUES (?, ?, ?)",
                       (event.task_id, event.actor, event.action))

    def read_events(self, task_id):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT actor, action FROM task_events WHERE task_id=? ORDER BY seq", (task_id,)).fetchall()

