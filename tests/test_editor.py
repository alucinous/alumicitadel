import unittest
from alumicitadel import Agent, Organization
from alumicitadel.editor import add_agent, remove_agent, reassign_agent

class EditorTests(unittest.TestCase):
    def setUp(self):
        self.org = Organization([Agent("r", "Root"), Agent("a", "A", "r"), Agent("b", "B", "a")])

    def test_add_immutable(self):
        updated = add_agent(self.org, Agent("c", "C", "r"))
        self.assertIn("c", updated.agents)
        self.assertNotIn("c", self.org.agents)

    def test_remove_leaf(self):
        self.assertNotIn("b", remove_agent(self.org, "b").agents)

    def test_remove_manager_denied(self):
        with self.assertRaises(ValueError):
            remove_agent(self.org, "a")

    def test_reassign(self):
        self.assertEqual(reassign_agent(self.org, "b", "r").agents["b"].manager, "r")

    def test_cycle_denied(self):
        with self.assertRaises(ValueError):
            reassign_agent(self.org, "a", "b")

    def test_root_denied(self):
        with self.assertRaises(ValueError):
            reassign_agent(self.org, "r", "a")
