import unittest
from unittest.mock import Mock
from alumicitadel.auth import Sessions, Principal
from alumicitadel.gateway import TaskGateway

class GatewaySecurityTests(unittest.TestCase):
    def test_invalid_token_not_logged(self):
        audit = Mock()
        gateway = TaskGateway(Mock(), Sessions(), [], audit)
        with self.assertRaises(PermissionError):
            gateway.submit("secret-invalid-token", "w", "p", "d")
        event = audit.append.call_args.args[0]
        self.assertEqual(event.actor, "anonymous")
        self.assertEqual(event.action, "authentication_denied")
        self.assertNotIn("secret-invalid-token", repr(event))

    def test_audit_failure_blocks_operation(self):
        audit = Mock()
        audit.append.side_effect = OSError("disk failure")
        manager = Mock()
        gateway = TaskGateway(manager, Sessions(), [], audit)
        with self.assertRaises(OSError):
            gateway.submit("invalid", "w", "p", "d")
        manager.submit.assert_not_called()

    def test_unknown_task_denied(self):
        sessions = Sessions()
        token = sessions.issue(Principal("w", "agent"))
        manager = Mock()
        manager.get.side_effect = KeyError("missing")
        audit = Mock()
        gateway = TaskGateway(manager, sessions, [], audit)
        with self.assertRaises(PermissionError):
            gateway.transition(token, "missing", "start")
        self.assertEqual(audit.append.call_args.args[0].action, "transition_denied")
        manager.transition.assert_not_called()
