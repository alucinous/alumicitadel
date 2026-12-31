import tempfile
import unittest
from pathlib import Path
from alumicitadel import Agent, Organization
from alumicitadel.runtime import SecureRuntime
from alumicitadel.audit import AuditStore

class RuntimeTests(unittest.TestCase):
    def test_integrated_policy_and_audit(self):
        org = Organization([Agent("r","Root",permissions={"p"}), Agent("w","Worker","r",{"p"})])
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "runtime.db"
            runtime = SecureRuntime(org, db, {"r":{"task.submit"}, "admin":{"task.approve"}, "w":{"task.start"}}, {"admin"})
            root = runtime.provisioner.issue_agent("r")
            worker = runtime.provisioner.issue_agent("w")
            admin = runtime.provisioner.issue_human("admin")
            task = runtime.gateway.submit(root,"w","p","Study")
            with self.assertRaises(PermissionError):
                runtime.gateway.transition(root,task.id,"approve")
            runtime.gateway.transition(admin,task.id,"approve")
            runtime.gateway.transition(worker,task.id,"start")
            with self.assertRaises(PermissionError):
                runtime.gateway.transition(worker,task.id,"complete")
            self.assertEqual([row[-1] for row in AuditStore(db).read()], ["policy_denied","policy_denied"])

    def test_policy_required(self):
        with self.assertRaises(ValueError):
            SecureRuntime(None, None, None, [])
