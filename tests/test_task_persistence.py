import tempfile
import unittest
from pathlib import Path
from alumicitadel import Agent, Organization
from alumicitadel.tasks import TaskManager
from alumicitadel.task_store import TaskStore

class PersistenceTests(unittest.TestCase):
    def test_restart(self):
        org = Organization([Agent("r", "Root", permissions={"p"}), Agent("w", "Worker", "r", {"p"})])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tasks.db"
            first = TaskManager(org, task_store=TaskStore(path))
            task = first.submit("r", "w", "p", "Study")
            first.transition(task.id, "r", "approve")
            second = TaskManager(org, task_store=TaskStore(path))
            self.assertEqual(second.get(task.id).state, "approved")
            with self.assertRaises(PermissionError):
                second.transition(task.id, "r", "start")
            second.transition(task.id, "w", "start")
            second.transition(task.id, "w", "complete")
            self.assertEqual(first.get(task.id).state, "completed")
            self.assertEqual([a for _, a in TaskStore(path).read_events(task.id)],
                             ["submitted", "approve", "denied", "start", "complete"])

    def test_conflicting_backends(self):
        with self.assertRaises(ValueError):
            TaskManager(None, audit_store=object(), task_store=object())
