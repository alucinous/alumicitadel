import json
import sqlite3
from contextlib import closing
from alumicitadel.budget import BudgetLedger
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from alumicitadel import Agent, Organization
from alumicitadel.leases import ExecutionBusy, ExecutionLeases
from alumicitadel.models import MockModel
from alumicitadel.runtime import SecureRuntime
from alumicitadel.task_store import TaskStore

def make_runtime(db, model=None):
    org = Organization([
        Agent("lead","Lead",permissions={"research"}),
        Agent("worker","Worker","lead",{"research"}),
        Agent("other","Other","lead",{"research"}),
    ])
    return SecureRuntime(org,db,{
        "lead":{"task.submit","task.read"},
        "worker":{"task.execute","task.read","task.recover"},
        "other":{"task.read"},
        "reviewer":{"task.approve","task.read","task.recover"},
        "reader":{"task.read"},
    },{"reviewer","reader"}, models={"mock":model or MockModel()},
        assignments={"worker":"mock"},budget=8192)

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.db = Path(self.folder.name)/"demo.db"
        self.runtime = make_runtime(self.db)
        p = self.runtime.provisioner
        self.lead = p.issue_agent("lead")
        self.worker = p.issue_agent("worker")
        self.other = p.issue_agent("other")
        self.reviewer = p.issue_human("reviewer")
        self.reader = p.issue_human("reader")

    def approved(self):
        task=self.runtime.gateway.submit(self.lead,"worker","research","study")
        self.runtime.gateway.transition(self.reviewer,task.id,"approve")
        return task

    def test_list_is_scoped_and_metadata_only(self):
        task=self.approved()
        self.runtime.gateway.submit(self.lead,"other","research","unrelated")
        self.runtime.executor.run(self.worker,task.id)
        rows=self.runtime.gateway.list_tasks(self.worker)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["state"],"completed")
        self.assertNotIn("description",rows[0])
        self.assertNotIn("result",rows[0])
        self.assertEqual(len(self.runtime.gateway.list_tasks(self.reviewer)),2)
        self.assertEqual(len(self.runtime.gateway.list_tasks(self.other)),1)
        with self.assertRaises(ValueError):
            self.runtime.gateway.list_tasks(self.lead,101)

    def test_recovery_requires_human_grant_and_running_state(self):
        task=self.approved()
        for token in (self.worker,self.reader,self.lead):
            with self.assertRaises(PermissionError):
                self.runtime.executor.recover(token,task.id)
        with self.assertRaises(PermissionError):
            self.runtime.executor.recover(self.reviewer,task.id)
        self.assertEqual(self.runtime.gateway.get(self.lead,task.id).state,"approved")

    def test_lease_blocks_recovery_and_duplicate_execution(self):
        entered, release = threading.Event(), threading.Event()
        class Waiting:
            def generate(self,prompt):
                entered.set()
                if not release.wait(5):
                    raise RuntimeError("test timeout")
                return "done"
        r=make_runtime(self.db,Waiting())
        w=r.provisioner.issue_agent("worker")
        task=self.approved()
        errors=[]
        def run():
            try:
                r.executor.run(w,task.id)
            except Exception as exc:
                errors.append(exc)
        thread=threading.Thread(target=run)
        thread.start()
        try:
            self.assertTrue(entered.wait(5))
            with self.assertRaises(ExecutionBusy):
                self.runtime.executor.recover(self.reviewer,task.id)
            with self.assertRaises(ExecutionBusy):
                self.runtime.executor.run(self.worker,task.id)
        finally:
            release.set()
            thread.join(5)
        self.assertFalse(errors)
        self.assertEqual(self.runtime.gateway.get(self.lead,task.id).state,"completed")

    def test_crashed_process_releases_lock_and_never_retries(self):
        task=self.approved()
        script="""import os,sys
from tests.test_recovery import make_runtime
class Crash:
    def generate(self,prompt): os._exit(77)
r=make_runtime(sys.argv[1],Crash())
r.executor.run(r.provisioner.issue_agent('worker'),sys.argv[2])
"""
        # Avoid namespace/package collisions by importing the fixture explicitly.
        script=script.replace("from tests.test_recovery import make_runtime",
                              "import runpy; make_runtime=runpy.run_path('tests/test_recovery.py')['make_runtime']")
        result=subprocess.run([sys.executable,"-c",script,str(self.db),task.id],capture_output=True,timeout=15)
        self.assertEqual(result.returncode,77,result.stderr.decode(errors="replace"))
        self.assertEqual(self.runtime.gateway.get(self.lead,task.id).state,"running")
        self.assertEqual(self.runtime.budget.recovery_status(), {"open_reservations":1,"unlinked_open_reservations":0,"interrupted_estimates":0})
        old=self.runtime.budget.reserve("worker","mock",10)
        before=self.runtime.budget.remaining
        self.assertLess(before,8192)
        updated=self.runtime.executor.recover(self.reviewer,task.id)
        self.assertEqual(updated.state,"failed")
        self.assertEqual(self.runtime.budget.remaining,before)
        self.assertEqual(self.runtime.budget.recovery_status(), {"open_reservations":1,"unlinked_open_reservations":1,"interrupted_estimates":1})
        with closing(sqlite3.connect(self.db)) as db, db:
            row=db.execute("SELECT id,state,actual FROM model_usage WHERE task_id=?",(task.id,)).fetchone()
        self.assertEqual(row[1:],("interrupted",None))
        with self.assertRaises(RuntimeError):
            self.runtime.budget.settle(row[0],0)
        self.runtime.budget.settle(old,10)
        self.assertEqual(TaskStore(self.db).read_events(task.id)[-1],("reviewer","interrupted"))
        with self.assertRaises(PermissionError):
            self.runtime.executor.run(self.worker,task.id)

    def test_lease_rejects_path_traversal(self):
        with self.assertRaises(ValueError):
            with ExecutionLeases(self.db).claim("../outside"):
                self.fail("unexpected lease")

    def test_oldest_running_queue_independent_of_recent_list(self):
        task=self.approved()
        self.runtime.gateway._start_execution(self.worker,task.id)
        for i in range(101):
            self.runtime.gateway.submit(self.lead,"worker","research",f"pending {i}")
        self.assertNotIn(task.id,[row["id"] for row in self.runtime.gateway.list_tasks(self.reviewer)])
        rows=self.runtime.gateway.list_running(self.reviewer,1)
        self.assertEqual([row["id"] for row in rows],[task.id])
        self.assertNotIn("description",rows[0])
        for token in (self.lead,self.worker,self.reader):
            with self.assertRaises(PermissionError):
                self.runtime.gateway.list_running(token)
        for limit in (0,101,True):
            with self.assertRaises(ValueError):
                self.runtime.gateway.list_running(self.reviewer,limit)

    def test_legacy_usage_additive_migration(self):
        legacy=Path(self.folder.name)/"legacy.sqlite3"
        with closing(sqlite3.connect(legacy)) as db, db:
            db.execute("CREATE TABLE model_usage(id INTEGER PRIMARY KEY, agent TEXT NOT NULL, model TEXT NOT NULL, reserved INTEGER NOT NULL, actual INTEGER, state TEXT NOT NULL)")
            db.execute("INSERT INTO model_usage VALUES (1,'worker','mock',17,NULL,'reserved')")
        ledger=BudgetLedger(legacy,100)
        self.assertEqual(ledger.remaining,83)
        self.assertEqual(ledger.recovery_status(),{"open_reservations":1,"unlinked_open_reservations":1,"interrupted_estimates":0})
        with closing(sqlite3.connect(legacy)) as db, db:
            self.assertEqual(db.execute("SELECT task_id,state FROM model_usage").fetchone(),(None,"reserved"))
        task_id="a"*32
        ledger.reserve("worker","mock",10,task_id=task_id)
        with self.assertRaises(sqlite3.IntegrityError):
            ledger.reserve("worker","mock",10,task_id=task_id)
        self.assertEqual(ledger.remaining,73)
