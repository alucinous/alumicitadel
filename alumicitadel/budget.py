"""Persistent reservation and usage ledger; estimates are not hard token caps."""
import sqlite3
from contextlib import closing

class BudgetLedger:
    def __init__(self, path, limit):
        if type(limit) is not int or not 1 <= limit <= 10**12:
            raise ValueError("Invalid budget")
        self._path = str(path)
        if self._path == ":memory:":
            raise ValueError("Persistent path required")
        with closing(sqlite3.connect(self._path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS model_budget (id INTEGER PRIMARY KEY CHECK(id=1), ceiling INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS model_usage (id INTEGER PRIMARY KEY, agent TEXT NOT NULL, model TEXT NOT NULL, reserved INTEGER NOT NULL, actual INTEGER, state TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO model_budget VALUES (1,?)", (limit,))
            if db.execute("SELECT ceiling FROM model_budget WHERE id=1").fetchone()[0] != limit:
                raise ValueError("Existing database has a different budget")

    @staticmethod
    def _used(db):
        return db.execute("SELECT COALESCE(SUM(COALESCE(actual,reserved)),0) FROM model_usage").fetchone()[0]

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
