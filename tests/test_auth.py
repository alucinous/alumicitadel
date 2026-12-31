import unittest
from unittest.mock import patch
from alumicitadel.auth import Principal, Sessions

class AuthTests(unittest.TestCase):
    def test_identity_and_revocation(self):
        sessions = Sessions()
        principal = Principal("worker", "agent")
        token = sessions.issue(principal)
        self.assertEqual(sessions.authenticate(token), principal)
        sessions.revoke(token)
        with self.assertRaises(PermissionError):
            sessions.authenticate(token)

    def test_expiration(self):
        sessions = Sessions()
        with patch("alumicitadel.auth.time.monotonic", return_value=100):
            token = sessions.issue(Principal("admin", "human"), ttl=1)
        with patch("alumicitadel.auth.time.monotonic", return_value=101):
            with self.assertRaises(PermissionError):
                sessions.authenticate(token)

    def test_invalid(self):
        sessions = Sessions()
        with self.assertRaises(ValueError):
            sessions.issue(Principal("x", "unknown"))
        with self.assertRaises(ValueError):
            sessions.issue(Principal("x", "agent"), ttl=0)
        with self.assertRaises(PermissionError):
            sessions.authenticate("unknown")
