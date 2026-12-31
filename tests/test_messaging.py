import unittest
from alumicitadel import Agent, Organization
from alumicitadel.auth import Sessions
from alumicitadel.provisioning import Provisioner
from alumicitadel.messaging import Mailbox

class MessagingTests(unittest.TestCase):
    def setUp(self):
        self.org = Organization([Agent("r","Root",permissions={"message"}), Agent("w","Worker","r",{"message"}), Agent("x","Other","r",{"message"})])
        self.sessions = Sessions()
        self.p = Provisioner(self.org,self.sessions,{"admin"})
        self.r = self.p.issue_agent("r")
        self.w = self.p.issue_agent("w")
        self.x = self.p.issue_agent("x")
        self.box = Mailbox(self.org,self.sessions,1)

    def test_delivery_and_capacity(self):
        self.box.send(self.r,"w","hello")
        with self.assertRaises(RuntimeError):
            self.box.send(self.r,"w","again")
        self.assertEqual(self.box.receive(self.x),())
        self.assertEqual(self.box.receive(self.w)[0].body,"hello")
        self.assertEqual(self.box.receive(self.w),())
        self.box.send(self.w,"r","reply")
        self.assertEqual(self.box.receive(self.r)[0].sender,"w")

    def test_denials(self):
        with self.assertRaises(PermissionError):
            self.box.send(self.w,"x","hello")
        with self.assertRaises(PermissionError):
            self.box.send(self.p.issue_human("admin"),"w","hello")
        with self.assertRaises(PermissionError):
            self.p.issue_agent("unknown")
        with self.assertRaises(PermissionError):
            self.p.issue_human("w")
        with self.assertRaises(ValueError):
            Provisioner(self.org,self.sessions,{"w"})
        self.sessions.revoke(self.w)
        with self.assertRaises(PermissionError):
            self.box.receive(self.w)
