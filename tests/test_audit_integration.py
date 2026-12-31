import tempfile
import unittest
from pathlib import Path
from alumicitadel import Agent, Organization
from alumicitadel.audit import AuditStore
from alumicitadel.tasks import TaskManager

class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.org = Organization([
            Agent("root", "Root", permissions={"research"}),
            Agent("worker", "Worker", "root", {"research"}),
        ])

    def test_lifecycle_persisted(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "audit.db"
            manager = TaskManager(self.org, AuditStore(path))
            task = manager.submit("root", "worker", "research", "Study")
            with self.assertRaises(PermissionError):
                manager.transition(task.id, "worker", "approve")
            manager.transition(task.id, "root", "approve")
            manager.transition(task.id, "worker", "start")
            manager.transition(task.id, "worker", "complete")
            self.assertEqual([r[4] for r in AuditStore(path).read()],
                             ["complete", "start", "approve", "denied", "submitted"])

    def test_failed_audit_blocks_transition(self):
        class Store:
            fail = False
            def append(self, event):
                if self.fail:
                    raise OSError("Audit unavailable")
        store = Store()
        manager = TaskManager(self.org, store)
        task = manager.submit("root", "worker", "research", "Study")
        store.fail = True
        with self.assertRaises(OSError):
            manager.transition(task.id, "root", "approve")
        self.assertEqual(len(manager.events), 1)
        store.fail = False
        self.assertEqual(manager.transition(task.id, "root", "approve").state, "approved")
