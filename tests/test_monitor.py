from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path
from alumicitadel.host import build_host
from alumicitadel.task_store import TaskStore

class MonitoringTests(unittest.TestCase):
    def test_reviewer_only_and_no_task_text(self):
        with tempfile.TemporaryDirectory() as folder:
            r=build_host(Path(folder)/"host.db")
            l=r.provisioner.issue_agent("lead")
            w=r.provisioner.issue_agent("worker")
            h=r.provisioner.issue_human("reviewer")
            task=r.gateway.submit(l,"worker","research","private example content")
            r.gateway.transition(h,task.id,"approve")
            r.executor.run(w,task.id)
            with self.assertRaises(PermissionError):r.monitor_status(w)
            with self.assertRaises(PermissionError):r.operational_history(l)
            metrics=r.monitor_status(h)
            self.assertEqual(metrics["task_counts"]["completed"],1)
            self.assertGreater(metrics["database_bytes"],0)
            self.assertGreater(metrics["volume_free_bytes"],0)
            history=r.operational_history(h)
            self.assertEqual(history["tasks"][0]["action"],"complete")
            self.assertTrue(history["tasks"][0]["created_utc"])
            self.assertTrue(history["security"])
            self.assertNotIn("private example content",str(history))
            self.assertNotIn(l,str(history))
    def test_bounded_trace_preserves_order_and_missing_timestamps(self):
        from alumicitadel.tasks import Event
        with tempfile.TemporaryDirectory() as folder:
            store=TaskStore(Path(folder)/"trace.db")
            for i in range(105):
                store.append_event(Event("task","actor","event"+str(i)))
            store.append_event(Event("other","other","excluded"))
            trace=store.trace("task")
            self.assertTrue(trace["truncated"])
            self.assertEqual(len(trace["events"]),100)
            self.assertEqual(trace["events"][0]["action"],"event5")
            self.assertEqual(trace["events"][-1]["action"],"event104")
            with self.assertRaises(ValueError):store.trace("task",101)

    def test_migration_does_not_invent_timestamps(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"legacy.db"
            with closing(sqlite3.connect(path)) as db,db:
                db.execute("CREATE TABLE task_events (seq INTEGER PRIMARY KEY,task_id TEXT NOT NULL,actor TEXT NOT NULL,action TEXT NOT NULL)")
                db.execute("INSERT INTO task_events(task_id,actor,action) VALUES ('legacy','lead','submitted')")
            store=TaskStore(path)
            self.assertIsNone(store.history()[0]["created_utc"])
            self.assertIsNone(store.trace("legacy")["events"][0]["created_utc"])
