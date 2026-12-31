import unittest
from alumicitadel import Agent, Organization
from alumicitadel.tasks import TaskManager

class TaskTests(unittest.TestCase):
    def setUp(self):
        self.manager = TaskManager(Organization([
            Agent("a", "Lead", permissions={"read"}),
            Agent("b", "Worker", "a", {"read"}),
        ]))
        self.task = self.manager.submit("a", "b", "read", "Review notes")

    def test_lifecycle(self):
        for actor, action in [("a", "approve"), ("b", "start"), ("b", "complete")]:
            result = self.manager.transition(self.task.id, actor, action)
        self.assertEqual(result.state, "completed")
        self.assertEqual(len(self.manager.events), 4)

    def test_no_self_approval(self):
        with self.assertRaises(PermissionError):
            self.manager.transition(self.task.id, "b", "approve")
        self.assertEqual(self.manager.events[-1].action, "denied")

    def test_no_early_start(self):
        with self.assertRaises(PermissionError):
            self.manager.transition(self.task.id, "b", "start")

    def test_denied_submission(self):
        with self.assertRaises(PermissionError):
            self.manager.submit("a", "b", "write", "Modify notes")

    def test_rejected_terminal(self):
        self.manager.transition(self.task.id, "a", "reject")
        with self.assertRaises(PermissionError):
            self.manager.transition(self.task.id, "a", "approve")
