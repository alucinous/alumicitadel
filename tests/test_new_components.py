import tempfile
import unittest
from pathlib import Path
from alumicitadel import Agent, Organization
from alumicitadel.auth import Sessions
from alumicitadel.provisioning import Provisioner
from alumicitadel.models import MockModel
from alumicitadel.router import ModelRouter
from alumicitadel.execution import Executor
from alumicitadel.tasks import TaskManager
from alumicitadel.gateway import TaskGateway
from alumicitadel.memory import Memory
from alumicitadel.durable_mail import DurableMailbox
from alumicitadel.process_model import ProcessMockModel

class ComponentTests(unittest.TestCase):
    def setUp(self):
        self.org = Organization([Agent("r","Root",permissions={"p","message","memory.read"}),Agent("w","Worker","r",{"p","message","memory.read"})])
        self.sessions = Sessions()
        p = Provisioner(self.org,self.sessions,{"admin"})
        self.r,self.w,self.admin = p.issue_agent("r"),p.issue_agent("w"),p.issue_human("admin")

    def test_router(self):
        router = ModelRouter({"mock":MockModel()},{"w":"mock"},513)
        self.assertEqual(router.generate("w","a"),"Simulated response")
        self.assertEqual(router.remaining,0)
        with self.assertRaises(RuntimeError):
            router.generate("w","a")
        with self.assertRaises(PermissionError):
            router.generate("r","a")

    def test_execution(self):
        manager = TaskManager(self.org)
        gateway = TaskGateway(manager,self.sessions,{"admin"})
        task = gateway.submit(self.r,"w","p","Study")
        executor = Executor(manager,gateway,self.sessions,ModelRouter({"mock":MockModel()},{"w":"mock"}))
        with self.assertRaises(PermissionError):
            executor.run(self.w,task.id)
        gateway.transition(self.admin,task.id,"approve")
        self.assertEqual(executor.run(self.w,task.id),"Simulated response")
        self.assertEqual(manager.get(task.id).state,"completed")

    def test_memory(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"db"
            m = Memory(path,self.sessions,{"admin"},self.org)
            m.write(self.admin,"w","private")
            m.write(self.admin,None,"shared")
            with self.assertRaises(PermissionError):
                m.write(self.w,None,"unauthorized")
            m = Memory(path,self.sessions,{"admin"},self.org)
            self.assertEqual(m.read(self.r),[(None,"shared")])
            self.assertEqual(m.read(self.w),[(None,"shared"),("w","private")])

    def test_mail_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"db"
            DurableMailbox(path,self.org,self.sessions).send(self.r,"w","hello")
            box = DurableMailbox(path,self.org,self.sessions)
            self.assertEqual(box.receive(self.r),())
            self.assertEqual(box.receive(self.w)[0].body,"hello")
            self.assertEqual(box.receive(self.w),())

    def test_process(self):
        self.assertEqual(ProcessMockModel().generate("hello"),"Simulated response")
