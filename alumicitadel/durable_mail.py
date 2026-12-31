"""Persistent authenticated mailbox, with transactional destructive receipt."""
import sqlite3
from contextlib import closing
from .messaging import Message

class DurableMailbox:
    def __init__(self, path, organization, sessions):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("Persistent path required")
        self.org, self.sessions = organization, sessions
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS mail (id INTEGER PRIMARY KEY, sender TEXT, recipient TEXT, body TEXT)")

    def send(self, token, recipient, body):
        p = self.sessions.authenticate(token)
        if p.kind != "agent" or not (self.org.can_delegate(p.id, recipient, "message") or self.org.can_delegate(recipient, p.id, "message")):
            raise PermissionError("Messaging denied")
        if not isinstance(body,str) or not body.strip() or len(body)>8192:
            raise ValueError("Invalid message")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM mail").fetchone()[0] >= 1000:
                raise RuntimeError("Mailbox full")
            db.execute("INSERT INTO mail(sender,recipient,body) VALUES (?,?,?)",(p.id,recipient,body))

    def receive(self, token):
        p = self.sessions.authenticate(token)
        if p.kind != "agent" or p.id not in self.org.agents:
            raise PermissionError("Messaging denied")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT sender,recipient,body FROM mail WHERE recipient=? ORDER BY id",(p.id,)).fetchall()
            db.execute("DELETE FROM mail WHERE recipient=?",(p.id,))
        return tuple(Message(*row) for row in rows)
