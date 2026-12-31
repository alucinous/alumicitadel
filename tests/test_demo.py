import unittest
from alumicitadel.demo import run_demo

class DemoTests(unittest.TestCase):
    def test_offline_workflow(self):
        report = run_demo()
        self.assertEqual(report["mode"], "mock")
        self.assertEqual(report["state"], "completed")
        self.assertEqual(report["result"], "Simulated response")
        self.assertEqual(report["unacknowledged_messages"], 0)
        self.assertEqual(report["memory_records"], 1)
        self.assertLess(report["budget_remaining"], 8192)
