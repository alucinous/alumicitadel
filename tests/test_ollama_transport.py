from http.server import BaseHTTPRequestHandler,HTTPServer
import json
import tempfile
import threading
import unittest
from pathlib import Path
from alumicitadel import Agent,Organization
from alumicitadel.models import OllamaModel
from alumicitadel.runtime import SecureRuntime

class OllamaTransportTests(unittest.TestCase):
    def setUp(self):
        self.requests=[]
        outer=self
        class Fixture(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_GET(self):
                outer.requests.append((self.path,None))
                self.reply({"models":[{"name":"fixture:1"}]})
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path,body))
                self.reply({"done":True,"response":"fixture result","prompt_eval_count":9,"eval_count":4})
            def reply(self,payload):
                raw=json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Length",str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
        self.server=HTTPServer(("127.0.0.1",0),Fixture)
        self.addCleanup(self.server.server_close)
        self.thread=threading.Thread(target=self.server.serve_forever,kwargs={"poll_interval":0.01},daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join,2)
        self.addCleanup(self.server.shutdown)
        self.model=OllamaModel("fixture:1",port=self.server.server_port)

    def test_inventory_does_not_generate(self):
        self.assertTrue(self.model.check_installed())
        self.assertFalse(OllamaModel("missing",port=self.server.server_port).check_installed())
        self.assertEqual(self.requests,[("/api/tags",None),("/api/tags",None)])

    def test_actual_http_supervised_inference_contract(self):
        with tempfile.TemporaryDirectory() as folder:
            org=Organization([Agent("lead","Lead",permissions={"research"}),Agent("worker","Worker","lead",{"research"})])
            runtime=SecureRuntime(org,Path(folder)/"fixture.db",{
                "lead":{"task.submit","task.read"},"worker":{"task.execute"},"human":{"task.approve"}
            },{"human"},models={"local":self.model},assignments={"worker":"local"})
            task=runtime.gateway.submit(runtime.provisioner.issue_agent("lead"),"worker","research","study")
            token=runtime.provisioner.issue_agent("worker")
            with self.assertRaises(PermissionError):
                runtime.executor.run(token,task.id)
            self.assertEqual(self.requests,[])
            runtime.gateway.transition(runtime.provisioner.issue_human("human"),task.id,"approve")
            self.assertEqual(runtime.executor.run(token,task.id),"fixture result")
            self.assertEqual(runtime.budget.remaining,8192-13)
            path,body=self.requests[0]
            self.assertEqual(path,"/api/generate")
            self.assertEqual(body["model"],"fixture:1")
            self.assertEqual(body["options"]["num_predict"],512)
            self.assertFalse(body["stream"])
