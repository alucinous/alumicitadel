import unittest
from alumicitadel.auth import Principal
from alumicitadel.policy import Policy

class PolicyTests(unittest.TestCase):
    def test_default_deny(self):
        policy = Policy({"w": {"task.start"}})
        policy.require(Principal("w","agent"), "task.start")
        for identity, action in [("w","task.approve"),("x","task.start")]:
            with self.assertRaises(PermissionError):
                policy.require(Principal(identity,"agent"), action)

    def test_no_mutation(self):
        grants = {"w": {"task.start"}}
        policy = Policy(grants)
        grants["w"].add("task.approve")
        with self.assertRaises(PermissionError):
            policy.require(Principal("w","agent"), "task.approve")
