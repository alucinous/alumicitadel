import unittest
from alumicitadel import Agent, Organization
from alumicitadel.auth import Principal, Sessions
from alumicitadel.tasks import TaskManager
from alumicitadel.gateway import TaskGateway

class GatewayTests(unittest.TestCase):
    def setUp(self):
        org = Organization([Agent("r", "Root", permissions={"p"}), Agent("w", "Worker", "r", {"p"})])
        self.manager = TaskManager(org)
        self.sessions = Sessions()
        self.gateway = TaskGateway(self.manager, self.sessions, {"admin"})
        self.root = self.sessions.issue(Principal("r", "agent"))
        self.worker = self.sessions.issue(Principal("w", "agent"))
        self.admin = self.sessions.issue(Principal("admin", "human"))
        self.task = self.gateway.submit(self.root, "w", "p", "Study")

    def test_lifecycle(self):
        self.gateway.transition(self.admin, self.task.id, "approve")
        self.assertEqual(self.manager.events[-1].actor, "admin")
        self.gateway.transition(self.worker, self.task.id, "start")
        self.assertEqual(self.gateway.transition(self.worker, self.task.id, "complete").state, "completed")

    def test_agent_cannot_approve(self):
        for token in (self.root, self.worker, self.sessions.issue(Principal("admin", "agent"))):
            with self.assertRaises(PermissionError):
                self.gateway.transition(token, self.task.id, "approve")

    def test_untrusted_human_and_revoked_session(self):
        with self.assertRaises(PermissionError):
            self.gateway.transition(self.sessions.issue(Principal("other", "human")), self.task.id, "approve")
        self.sessions.revoke(self.admin)
        with self.assertRaises(PermissionError):
            self.gateway.transition(self.admin, self.task.id, "approve")

    def test_wrong_executor(self):
        self.gateway.transition(self.admin, self.task.id, "approve")
        with self.assertRaises(PermissionError):
            self.gateway.transition(self.root, self.task.id, "start")
