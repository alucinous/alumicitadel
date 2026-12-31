"""Persistent authenticated mailbox. Peek and acknowledge for at-least-once delivery."""
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from .messaging import Message

@dataclass(frozen=True)
class Delivery:
    id: int
    sender: str
    recipient: str
    body: str

class DurableMailbox:
    def __init__(self, path, organization, sessions, *, policy=None):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("Persistent path required")
        self.org, self.sessions, self._policy = organization, sessions, policy
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS mail (id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT, recipient TEXT, body TEXT)")
            # Older databases used reusable IDs. Preserve queued messages and migrate.
            schema = db.execute("SELECT sql FROM sqlite_master WHERE name='mail'").fetchone()[0]
            if "AUTOINCREMENT" not in schema.upper():
                db.execute("ALTER TABLE mail RENAME TO mail_legacy")
                db.execute("CREATE TABLE mail (id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT, recipient TEXT, body TEXT)")
                db.execute("INSERT INTO mail SELECT * FROM mail_legacy")
                db.execute("DROP TABLE mail_legacy")

    def _agent(self, token, operation):
        p = self.sessions.authenticate(token)
        if self._policy is not None:
            self._policy.require(p, operation)
        if p.kind != "agent" or p.id not in self.org.agents or "message" not in self.org.agents[p.id].permissions:
            raise PermissionError("Messaging denied")
        return p

    def send(self, token, recipient, body):
        p = self._agent(token, "mail.send")
        if not (self.org.can_delegate(p.id, recipient, "message") or self.org.can_delegate(recipient, p.id, "message")):
            raise PermissionError("Messaging denied")
        if not isinstance(body, str) or not body.strip() or len(body)>8192:
            raise ValueError("Invalid message")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM mail").fetchone()[0] >= 1000:
                raise RuntimeError("Mailbox full")
            return db.execute("INSERT INTO mail(sender,recipient,body) VALUES (?,?,?)",(p.id,recipient,body)).lastrowid

    def peek(self, token, limit=100):
        p = self._agent(token, "mail.read")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Invalid limit")
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT id,sender,recipient,body FROM mail WHERE recipient=? ORDER BY id LIMIT ?",(p.id,limit)).fetchall()
        return tuple(Delivery(*row) for row in rows)

    def acknowledge(self, token, delivery_id):
        p = self._agent(token, "mail.ack")
        if type(delivery_id) is not int or not 1 <= delivery_id <= 2**63-1:
            raise ValueError("Invalid delivery")
        with closing(sqlite3.connect(self.path)) as db, db:
            if db.execute("DELETE FROM mail WHERE recipient=? AND id=?", (p.id,delivery_id)).rowcount != 1:
                raise PermissionError("Delivery unavailable")

    def receive(self, token):
        """Legacy destructive receipt; disabled in policy-controlled deployments."""
        if self._policy is not None:
            raise PermissionError("Use peek and acknowledge")
        p = self._agent(token, "mail.read")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT sender,recipient,body FROM mail WHERE recipient=? ORDER BY id",(p.id,)).fetchall()
            db.execute("DELETE FROM mail WHERE recipient=?",(p.id,))
        return tuple(Message(*row) for row in rows)
