import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from alumicitadel.tasks import Task, Event
from alumicitadel.task_store import TaskStore

class TaskStoreTests(unittest.TestCase):
    def test_recovery_and_conflict(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tasks.db"
            task = Task("t", "root", "worker", "research", "Study")
            store = TaskStore(path)
            self.assertEqual(store.save(task, Event("t", "root", "submitted")), 0)
            restored, rev = TaskStore(path).load("t")
            self.assertEqual(restored, task)
            updated = replace(task, state="approved")
            self.assertEqual(store.save(updated, Event("t", "root", "approve"), rev), 1)
            with self.assertRaises(RuntimeError):
                store.save(task, Event("t", "root", "stale"), rev)
            self.assertEqual(store.load("t"), (updated, 1))

    def test_missing_and_mismatch(self):
        with tempfile.TemporaryDirectory() as folder:
            store = TaskStore(Path(folder) / "tasks.db")
            with self.assertRaises(KeyError):
                store.load("missing")
            with self.assertRaises(ValueError):
                store.save(Task("t", "r", "w", "p", "d"), Event("other", "r", "submitted"))
