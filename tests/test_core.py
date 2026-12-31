import unittest
from alumicitadel import Agent, Organization

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.org = Organization([
            Agent("root", "Director", permissions={"research"}),
            Agent("worker", "Analyst", "root", {"research", "write"}),
            Agent("junior", "Assistant", "worker", {"research"}),
        ])

    def test_allowed(self):
        self.assertTrue(self.org.can_delegate("root", "worker", "research"))

    def test_no_escalation(self):
        self.assertFalse(self.org.can_delegate("root", "worker", "write"))

    def test_no_skip(self):
        self.assertFalse(self.org.can_delegate("root", "junior", "research"))

    def test_no_upward(self):
        self.assertFalse(self.org.can_delegate("worker", "root", "research"))

    def test_unknown(self):
        self.assertFalse(self.org.can_delegate("root", "unknown", "research"))

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            Organization([Agent("a", "Root"), Agent("a", "Worker", "a")])

    def test_cycle(self):
        with self.assertRaises(ValueError):
            Organization([Agent("r", "Root"), Agent("a", "A", "b"), Agent("b", "B", "a")])

    def test_missing_manager(self):
        with self.assertRaises(ValueError):
            Organization([Agent("r", "Root"), Agent("a", "A", "missing")])

    def test_multiple_roots(self):
        with self.assertRaises(ValueError):
            Organization([Agent("a", "A"), Agent("b", "B")])
