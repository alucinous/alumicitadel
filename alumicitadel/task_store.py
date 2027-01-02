"""SQLite task snapshots with optimistic concurrency and atomic event storage."""
import sqlite3
from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timezone
import json
from .tasks import Task

class TaskStore:
    def __init__(self, path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("Persistent path required")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, body TEXT NOT NULL, revision INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS task_events (seq INTEGER PRIMARY KEY, task_id TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, created_utc TEXT)")
            if "created_utc" not in {row[1] for row in db.execute("PRAGMA table_info(task_events)")}:
                db.execute("ALTER TABLE task_events ADD COLUMN created_utc TEXT")
            db.execute("CREATE INDEX IF NOT EXISTS task_events_task_seq ON task_events(task_id,seq)")

    @staticmethod
    def insert_new(db, task, event):
        """Insert a pending task and its event on the caller's transaction."""
        if (event.task_id != task.id or task.state != "pending" or task.result is not None
                or event.action != "submitted" or event.actor != task.sender):
            raise ValueError("Invalid initial task event")
        db.execute("INSERT INTO tasks VALUES (?, ?, 0)", (task.id,json.dumps(asdict(task))))
        db.execute("INSERT INTO task_events(task_id,actor,action,created_utc) VALUES (?,?,?,?)",
                   (event.task_id,event.actor,event.action,datetime.now(timezone.utc).isoformat()))

    def save(self, task, event, expected_revision=None, *, before_save=None):
        if event.task_id != task.id:
            raise ValueError("Event does not match task")
        body = json.dumps(asdict(task))
        with closing(sqlite3.connect(self.path)) as db, db:
            if before_save is not None:
                if event.action!="start" or expected_revision is None:
                    raise ValueError("Start callback requires a persisted transition")
                db.execute("BEGIN IMMEDIATE")
                before_save(db)
            if expected_revision is None:
                db.execute("INSERT INTO tasks VALUES (?, ?, 0)", (task.id, body))
                revision = 0
            else:
                revision = expected_revision + 1
                cursor = db.execute("UPDATE tasks SET body=?, revision=? WHERE id=? AND revision=?",
                                    (body, revision, task.id, expected_revision))
                if cursor.rowcount != 1:
                    raise RuntimeError("Task revision conflict")
            db.execute("INSERT INTO task_events(task_id, actor, action, created_utc) VALUES (?, ?, ?, ?)",
                       (event.task_id, event.actor, event.action, datetime.now(timezone.utc).isoformat()))
            # Recovery or a terminal execution failure and any still-open linked
            # conservative charge become durable together. A failed settlement
            # must not strand a reservation on an unrecoverable terminal task.
            # Legacy unlinked reservations are deliberately left unchanged.
            if event.action in ("interrupted","fail") and "task_id" in {row[1] for row in db.execute("PRAGMA table_info(model_usage)")}:
                db.execute("UPDATE model_usage SET state='interrupted' WHERE task_id=? AND agent=? AND state='reserved' AND actual IS NULL",
                           (task.id,task.recipient))
        return revision

    def load(self, task_id):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT body, revision FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            raise KeyError(task_id)
        return Task(**json.loads(row[0])), row[1]

    def list_tasks(self, actor, limit, *, running_only=False):
        # Return only small metadata; do not load result bodies into the response.
        query = """SELECT id, json_extract(body,'$.sender'), json_extract(body,'$.recipient'),
                          json_extract(body,'$.permission'), json_extract(body,'$.state'), json_extract(body,'$.parent_id')
                   FROM tasks"""
        params = ()
        conditions=[]
        if actor is not None:
            conditions.append("(json_extract(body,'$.sender')=? OR json_extract(body,'$.recipient')=?)")
            params = (actor, actor)
        if running_only:
            conditions.append("json_extract(body,'$.state')='running'")
        if conditions:query += " WHERE "+" AND ".join(conditions)
        query += " ORDER BY rowid "+("ASC" if running_only else "DESC")+" LIMIT ?"
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(query, (*params,limit)).fetchall()
        return tuple(dict(zip(("id","sender","recipient","permission","state","parent_id"),row)) for row in rows)

    def append_event(self, event):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO task_events(task_id, actor, action, created_utc) VALUES (?, ?, ?, ?)",
                       (event.task_id, event.actor, event.action, datetime.now(timezone.utc).isoformat()))

    def read_events(self, task_id):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT actor, action FROM task_events WHERE task_id=? ORDER BY seq", (task_id,)).fetchall()


    def trace(self, task_id, limit=100):
        """Most recent events for one task, returned chronologically, with an explicit bound."""
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Trace limit must be 1..100")
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                "SELECT seq,actor,action,created_utc FROM task_events "
                "WHERE task_id=? ORDER BY seq DESC LIMIT ?", (task_id, limit + 1)
            ).fetchall()
        return {"events": [dict(zip(("seq","actor","action","created_utc"),row))
                           for row in reversed(rows[:limit])],
                "truncated": len(rows) > limit}

    def history(self,limit=100):
        if type(limit) is not int or not 1<=limit<=100:
            raise ValueError("Limit must be 1..100")
        with closing(sqlite3.connect(self.path)) as db:
            rows=db.execute("SELECT seq,task_id,actor,action,created_utc FROM task_events ORDER BY seq DESC LIMIT ?",(limit,)).fetchall()
        return [dict(zip(("seq","task_id","actor","action","created_utc"),row)) for row in rows]
