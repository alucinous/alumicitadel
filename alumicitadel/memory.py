"""Persistent scoped memory with explicit trusted-human approval of writes."""
import sqlite3
from contextlib import closing
from .retrieval import rank_texts

class Memory:
    def __init__(self, path, sessions, approvers, organization, *, policy=None):
        self._path = str(path)
        if self._path == ":memory:":
            raise ValueError("Persistent path required")
        self._sessions = sessions
        self._approvers = frozenset(approvers)
        self._org = organization
        self._policy = policy
        with closing(sqlite3.connect(self._path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS memories (id INTEGER PRIMARY KEY, owner TEXT, body TEXT NOT NULL, approver TEXT NOT NULL)")

    def write(self, token, owner, body):
        p = self._sessions.authenticate(token)
        if self._policy is not None:
            self._policy.require(p, "memory.write")
        if p.kind != "human" or p.id not in self._approvers or p.id in self._org.agents:
            raise PermissionError("Human approval required")
        if owner is not None and owner not in self._org.agents:
            raise ValueError("Unknown owner")
        if not isinstance(body, str) or not body.strip() or len(body) > 8192:
            raise ValueError("Invalid memory")
        with closing(sqlite3.connect(self._path)) as db, db:
            db.execute("INSERT INTO memories(owner,body,approver) VALUES (?,?,?)", (owner,body,p.id))

    def _reader(self, token):
        p = self._sessions.authenticate(token)
        if self._policy is not None:
            self._policy.require(p, "memory.read")
        if p.kind != "agent" or p.id not in self._org.agents or "memory.read" not in self._org.agents[p.id].permissions:
            raise PermissionError("Memory denied")
        return p

    def read(self, token):
        p=self._reader(token)
        with closing(sqlite3.connect(self._path)) as db:
            return db.execute("SELECT owner,body FROM memories WHERE owner IS NULL OR owner=? ORDER BY id DESC LIMIT 100", (p.id,)).fetchall()



    def search(self, token, query, limit=5):
        """Search only the same visible 100 records, no implicit model injection."""
        p=self._reader(token)
        with closing(sqlite3.connect(self._path)) as db:
            rows=db.execute("SELECT id,owner,body FROM memories WHERE owner IS NULL OR owner=? ORDER BY id DESC LIMIT 100",(p.id,)).fetchall()
        ranked=rank_texts(query,((row[0],row[2]) for row in rows),limit=limit)
        visible={row[0]:(row[1],row[2]) for row in rows}
        for item in ranked:
            owner,body=visible[item["id"]]
            item.update(owner=owner,text=body[:1200],truncated=len(body)>1200)
        return {"method":"lexical sparse cosine; not semantic embeddings","candidate_count":len(rows),
                "candidate_limit":100,"results":ranked,"requires_human_review":True,
                "automatic_context_injection":False}


    def semantic_search(self, token, query, limit, mode, *, retriever):
        p = self._reader(token)
        if (self._policy is None or "memory.semantic" not in self._org.agents[p.id].permissions
                or self._org.agents[p.id].manager is None):
            raise PermissionError("Semantic memory denied")
        self._policy.require(p, "memory.semantic")
        if retriever is None:
            raise RuntimeError("Semantic memory disabled")
        from .semantic import CANDIDATE_LIMIT
        with closing(sqlite3.connect(self._path)) as db:
            rows = db.execute("SELECT id,owner,body FROM memories WHERE owner IS NULL OR owner=? ORDER BY id DESC LIMIT ?",
                              (p.id,CANDIDATE_LIMIT)).fetchall()
        return retriever.search(p.id,query,rows,limit=limit,mode=mode)
