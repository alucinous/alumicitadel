"""Persistent reservation and usage ledger; estimates are not hard token caps."""
import sqlite3
import re
from contextlib import closing
from .execution_metrics import pack_descriptor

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
            if "task_id" not in {row[1] for row in db.execute("PRAGMA table_info(model_usage)")}:
                db.execute("ALTER TABLE model_usage ADD COLUMN task_id TEXT")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS model_usage_task ON model_usage(task_id) WHERE task_id IS NOT NULL")
            db.execute("CREATE TABLE IF NOT EXISTS model_execution_metrics (usage_id INTEGER PRIMARY KEY, metadata TEXT NOT NULL, metadata_sha256 TEXT NOT NULL, elapsed_ms INTEGER)")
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
            db.execute("BEGIN")
            return self._agent_status(db)

    def _agent_status(self,db):
        return [{"agent":a,"limit":v,"remaining":max(0,v-self._agent_used(db,a))}
                for a,v in db.execute("SELECT agent,ceiling FROM model_agent_limits ORDER BY agent")]

    @property
    def remaining(self):
        with closing(sqlite3.connect(self._path)) as db:
            db.execute("BEGIN")
            return self._remaining(db)

    def _remaining(self,db):
        limit = db.execute("SELECT ceiling FROM model_budget WHERE id=1").fetchone()[0]
        return max(0, limit - self._used(db))

    def reserve(self, agent, model, amount, *, task_id=None, execution_metadata=None):
        if type(amount) is not int or not 1 <= amount <= 10**12:
            raise ValueError("Invalid reservation")
        if task_id is not None and (not isinstance(task_id,str) or not re.fullmatch(r"[a-f0-9]{32}",task_id)):
            raise ValueError("Invalid task association")
        packed=None
        if execution_metadata is not None:
            if task_id is None:
                raise ValueError("Execution metadata requires task association")
            packed=pack_descriptor(execution_metadata)
        with closing(sqlite3.connect(self._path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            limit = db.execute("SELECT ceiling FROM model_budget WHERE id=1").fetchone()[0]
            if amount > limit - self._used(db):
                raise RuntimeError("Budget exhausted")
            cap = db.execute("SELECT ceiling FROM model_agent_limits WHERE agent=?",(agent,)).fetchone()
            if cap is not None and amount > cap[0]-self._agent_used(db,agent):
                raise RuntimeError("Agent budget exhausted")
            reservation=db.execute("INSERT INTO model_usage(agent,model,reserved,state,task_id) VALUES (?,?,?,'reserved',?)",
                              (agent,model,amount,task_id)).lastrowid
            if packed is not None:
                db.execute("INSERT INTO model_execution_metrics(usage_id,metadata,metadata_sha256) VALUES (?,?,?)",(reservation,*packed))
            return reservation

    def settle(self, reservation, actual=None, *, failed=False, elapsed_ms=None):
        if actual is not None and (type(actual) is not int or not 0 <= actual <= 10**9):
            raise ValueError("Invalid reported usage")
        if elapsed_ms is not None and (type(elapsed_ms) is not int or not 0<=elapsed_ms<=2**53-1):
            raise ValueError("Invalid execution duration")
        state = "failed" if failed else ("estimated" if actual is None else "reported")
        with closing(sqlite3.connect(self._path)) as db, db:
            if db.execute("UPDATE model_usage SET actual=?,state=? WHERE id=? AND state='reserved'",
                          (actual,state,reservation)).rowcount != 1:
                raise RuntimeError("Reservation already settled or missing")
            if elapsed_ms is not None and db.execute("UPDATE model_execution_metrics SET elapsed_ms=? WHERE usage_id=? AND elapsed_ms IS NULL",(elapsed_ms,reservation)).rowcount!=1:
                raise RuntimeError("Execution metadata unavailable")

    def recovery_status(self):
        """Count estimates without exposing task text or assuming old rows are orphaned."""
        with closing(sqlite3.connect(self._path)) as db:
            return self._recovery_status(db)

    @staticmethod
    def _recovery_status(db):
        opened,unlinked,interrupted=db.execute(
            "SELECT COUNT(CASE WHEN state='reserved' THEN 1 END), "
            "COUNT(CASE WHEN state='reserved' AND task_id IS NULL THEN 1 END), "
            "COUNT(CASE WHEN state='interrupted' THEN 1 END) FROM model_usage").fetchone()
        return {"open_reservations":opened,"unlinked_open_reservations":unlinked,"interrupted_estimates":interrupted}

    def summary(self):
        """Host-only accounting; never contains prompts, responses or tokens for authentication."""
        with closing(sqlite3.connect(self._path)) as db:
            return self._summary(db)

    @staticmethod
    def _summary(db):
        return db.execute("SELECT agent,model,COUNT(*),SUM(COALESCE(actual,reserved)),SUM(CASE WHEN actual IS NOT NULL THEN actual ELSE 0 END) FROM model_usage GROUP BY agent,model ORDER BY agent,model").fetchall()

    def snapshot(self):
        """One SQLite read snapshot for remaining, totals, caps and recovery."""
        with closing(sqlite3.connect(self._path)) as db:
            db.execute("BEGIN")
            return {"remaining":self._remaining(db),"usage":self._summary(db),
                    "agent_limits":self._agent_status(db),"recovery":self._recovery_status(db)}
