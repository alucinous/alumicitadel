"""Persistent reservation and usage ledger; estimates are not hard token caps."""
import sqlite3
from contextlib import closing

class BudgetLedger:
    def __init__(self, path, limit, *, agent_limits=None):
        if type(limit) is not int or not 1 <= limit <= 10**12:
            raise ValueError("Invalid budget")
        caps = dict(agent_limits or {})
        if any(not isinstance(a,str) or not a or type(v) is not int or not 1<=v<=limit for a,v in caps.items()):
            raise ValueError("Invalid agent budget")
        self._path = str(path)
        if self._path == ":memory:":
            raise ValueError("Persistent path required")
        with closing(sqlite3.connect(self._path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS model_budget (id INTEGER PRIMARY KEY CHECK(id=1), ceiling INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS model_usage (id INTEGER PRIMARY KEY, agent TEXT NOT NULL, model TEXT NOT NULL, reserved INTEGER NOT NULL, actual INTEGER, state TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO model_budget VALUES (1,?)", (limit,))
            if db.execute("SELECT ceiling FROM model_budget WHERE id=1").fetchone()[0] != limit:
                raise ValueError("Existing database has a different budget")
            existing = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='model_agent_limits'").fetchone()
            db.execute("CREATE TABLE IF NOT EXISTS model_agent_limits (agent TEXT PRIMARY KEY, ceiling INTEGER NOT NULL)")
            if not existing:
                db.executemany("INSERT INTO model_agent_limits VALUES (?,?)",caps.items())
            if dict(db.execute("SELECT agent,ceiling FROM model_agent_limits")) != caps:
                raise ValueError("Existing database has different agent budgets")

    @staticmethod
    def _used(db):
        return db.execute("SELECT COALESCE(SUM(COALESCE(actual,reserved)),0) FROM model_usage").fetchone()[0]

    @staticmethod
    def _agent_used(db,agent):
        return db.execute("SELECT COALESCE(SUM(COALESCE(actual,reserved)),0) FROM model_usage WHERE agent=?",(agent,)).fetchone()[0]

    def agent_status(self):
        with closing(sqlite3.connect(self._path)) as db:
            return [{"agent":a,"limit":v,"remaining":max(0,v-self._agent_used(db,a))}
                    for a,v in db.execute("SELECT agent,ceiling FROM model_agent_limits ORDER BY agent")]

    @property
    def remaining(self):
        with closing(sqlite3.connect(self._path)) as db:
            limit = db.execute("SELECT ceiling FROM model_budget WHERE id=1").fetchone()[0]
            return max(0, limit - self._used(db))

    def reserve(self, agent, model, amount):
        if type(amount) is not int or not 1 <= amount <= 10**12:
            raise ValueError("Invalid reservation")
        with closing(sqlite3.connect(self._path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            limit = db.execute("SELECT ceiling FROM model_budget WHERE id=1").fetchone()[0]
            if amount > limit - self._used(db):
                raise RuntimeError("Budget exhausted")
            cap = db.execute("SELECT ceiling FROM model_agent_limits WHERE agent=?",(agent,)).fetchone()
            if cap is not None and amount > cap[0]-self._agent_used(db,agent):
                raise RuntimeError("Agent budget exhausted")
            return db.execute("INSERT INTO model_usage(agent,model,reserved,state) VALUES (?,?,?,'reserved')",
                              (agent,model,amount)).lastrowid

    def settle(self, reservation, actual=None, *, failed=False):
        if actual is not None and (type(actual) is not int or not 0 <= actual <= 10**9):
            raise ValueError("Invalid reported usage")
        state = "failed" if failed else ("estimated" if actual is None else "reported")
        with closing(sqlite3.connect(self._path)) as db, db:
            if db.execute("UPDATE model_usage SET actual=?,state=? WHERE id=? AND state='reserved'",
                          (actual,state,reservation)).rowcount != 1:
                raise RuntimeError("Reservation already settled or missing")

    def summary(self):
        """Host-only accounting; never contains prompts, responses or tokens for authentication."""
        with closing(sqlite3.connect(self._path)) as db:
            return db.execute("SELECT agent,model,COUNT(*),SUM(COALESCE(actual,reserved)),SUM(CASE WHEN actual IS NOT NULL THEN actual ELSE 0 END) FROM model_usage GROUP BY agent,model ORDER BY agent,model").fetchall()
