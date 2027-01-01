import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from alumicitadel import Agent, Organization
from alumicitadel.local_api import create_server
from alumicitadel.models import MockModel
from alumicitadel.runtime import SecureRuntime

class LocalAPITests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        org = Organization([Agent("lead","Lead",permissions={"research"}),
                            Agent("worker","Worker","lead",{"research"})])
        self.runtime = SecureRuntime(org,Path(self.folder.name)/"db",{
            "lead":{"task.submit","task.read"},
            "worker":{"task.execute"},
            "reviewer":{"task.approve"},
        },{"reviewer"},models={"mock":MockModel()},assignments={"worker":"mock"})
        self.lead = self.runtime.provisioner.issue_agent("lead")
        self.worker = self.runtime.provisioner.issue_agent("worker")
        self.human = self.runtime.provisioner.issue_human("reviewer")
        self.server = create_server(self.runtime)
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever,kwargs={"poll_interval":0.01},daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join,2)
        self.addCleanup(self.server.shutdown)

    def request(self, path, token=None, body=None, extra=None, method="POST"):
        headers = {"Content-Type":"application/json"}
        if token is not None:
            headers["Authorization"]="Bearer "+token
        if extra:
            headers.update(extra)
        con = http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=10)
        try:
            con.request(method,path,body=json.dumps(body) if isinstance(body,dict) else body,headers=headers)
            response = con.getresponse()
            return response.status,json.loads(response.read())
        finally:
            con.close()

    def test_supervised_http_workflow(self):
        status, payload = self.request("/tasks/submit",self.lead,
            {"recipient":"worker","permission":"research","description":"Review"})
        self.assertEqual(status,200)
        task = {"task_id":payload["data"]["id"]}
        self.assertEqual(self.request("/tasks/run",self.worker,task)[0],403)
        self.assertEqual(self.request("/tasks/approve",self.worker,task)[0],403)
        self.assertEqual(self.request("/tasks/approve",self.human,task)[0],200)
        self.assertEqual(self.request("/tasks/run",self.worker,task),
                         (200,{"data":{"result":"Simulated response"}}))
        status,payload = self.request("/tasks/read",self.lead,task)
        self.assertEqual((status,payload["data"]["state"]),(200,"completed"))

    def test_authentication_strict_schema_and_no_provisioning(self):
        # Missing authorization and unknown routes are rejected before the
        # request body is read. Send no unused payload in these header/route
        # checks: Windows can reset a connection on early close with unread
        # data. A well-formed body with an invalid token is still rejected.
        self.assertEqual(self.request("/tasks/read",None)[0],403)
        self.assertEqual(self.request("/tasks/read","wrong",{"task_id":"unknown"})[0],403)
        self.assertEqual(self.request("/tasks/read",self.lead,{"task_id":"x","extra":"y"})[0],400)
        self.assertEqual(self.request("/tasks/read",self.lead,'{"task_id":"a","task_id":"b"}')[0],400)
        self.assertEqual(self.request("/sessions/issue",self.lead)[0],404)

    def test_host_origin_and_body_limit(self):
        self.assertEqual(self.server.server_address[0],"127.0.0.1")
        self.assertEqual(self.request("/health",method="GET"),(200,{"status":"ok"}))
        self.assertEqual(self.request("/health",extra={"Host":"example.test"},method="GET")[0],403)
        self.assertEqual(self.request("/health",extra={"Origin":"https://example.test"},method="GET")[0],403)
        self.assertEqual(self.request("/tasks/read",self.lead,extra={"Content-Length":"66000"})[0],413)

    def test_strict_json_nonfinite_and_invalid_unicode(self):
        for raw in ('NaN','Infinity','-Infinity','1e999','"\\ud800"'):
            with self.subTest(raw=raw):
                body='{"recipient":"worker","permission":"research","description":'+raw+'}'
                self.assertEqual(self.request("/tasks/submit",self.lead,body)[0],400)
        self.assertEqual(self.runtime.gateway.list_tasks(self.lead),())
