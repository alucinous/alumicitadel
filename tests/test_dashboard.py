import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from alumicitadel.host import build_host
from alumicitadel.local_api import create_server

class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.runtime=build_host(Path(self.folder.name)/"dashboard.db")
        self.lead=self.runtime.provisioner.issue_agent("lead")
        self.worker=self.runtime.provisioner.issue_agent("worker")
        self.reviewer=self.runtime.provisioner.issue_human("reviewer")
        self.server=create_server(self.runtime)
        self.addCleanup(self.server.server_close)
        self.thread=threading.Thread(target=self.server.serve_forever,kwargs={"poll_interval":0.01},daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join,2)
        self.addCleanup(self.server.shutdown)

    def request(self,path,token=None,data=None,origin=None,*,empty_body=False):
        con=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=10)
        try:
            headers={}
            if token is not None:
                headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"}
            if origin: headers["Origin"]=origin
            con.request("POST" if token is not None else "GET",path,
                        body=b"" if empty_body else (json.dumps(data or {}) if token else None),headers=headers)
            response=con.getresponse()
            body=response.read()
            return response.status,dict(response.getheaders()),body
        finally:
            con.close()

    def post(self,path,token,data=None):
        status,headers,body=self.request(path,token,data,origin=f"http://127.0.0.1:{self.server.server_port}")
        return status,json.loads(body)

    def test_assets_and_security_headers(self):
        for path,mime in [("/","text/html"),("/dashboard.css","text/css"),("/dashboard.js","text/javascript")]:
            status,headers,body=self.request(path)
            self.assertEqual(status,200)
            self.assertTrue(headers["Content-Type"].startswith(mime))
            self.assertIn("default-src 'none'",headers["Content-Security-Policy"])
            self.assertEqual(headers["X-Frame-Options"],"DENY")
            self.assertEqual(headers["Cross-Origin-Resource-Policy"],"same-origin")
            self.assertNotIn(self.lead.encode(),body)
        self.assertEqual(self.request("/../../pyproject.toml")[0],404)

    def test_dashboard_entry_query_is_ignored_without_relaxing_api_routes(self):
        status, headers, expected = self.request("/")
        self.assertEqual(status, 200)
        query = "/?navigation=synthetic-only-marker"
        status, actual_headers, body = self.request(query)
        self.assertEqual((status, body), (200, expected))
        self.assertEqual(actual_headers["Content-Security-Policy"], headers["Content-Security-Policy"])
        self.assertNotIn(b"synthetic-only-marker", body)
        self.assertEqual(self.request("/?" + "x"*2046)[0], 200)
        for invalid in ("/?" + "x"*2047, "/dashboard.js?x=1", "/health?x=1",
                        "/unknown?x=1", "/%3Fx=1"):
            self.assertEqual(self.request(invalid)[0], 404)
        self.assertEqual(self.request(query, origin="https://example.invalid")[0], 403)
        # Unknown routes are rejected before reading a body. A client that
        # sends an unused body can race the early close on Windows, so verify
        # exact routing with a body-free authenticated POST.
        self.assertEqual(self.request("/session?x=1", self.lead, empty_body=True)[0], 404)
        self.assertEqual(self.request(query, self.lead, empty_body=True)[0], 404)
        self.assertEqual(self.post("/session", self.lead)[0], 200)

    def test_dashboard_contract_with_independent_credentials(self):
        status,session=self.post("/session",self.lead)
        self.assertEqual((status,session["data"]["id"]),(200,"lead"))
        self.assertGreater(session["data"]["expires_in_ms"],0)
        self.assertEqual(self.post("/organization/list",self.lead)[0],200)
        self.assertEqual(self.post("/budget/status",self.lead)[0],403)
        status,task=self.post("/tasks/submit",self.lead,{"recipient":"worker","permission":"research","description":"<script>not executable</script>"})
        self.assertEqual(status,200)
        taskid={"task_id":task["data"]["id"]}
        self.assertEqual(self.post("/tasks/run",self.worker,taskid)[0],403)
        self.assertEqual(self.post("/tasks/approve",self.worker,taskid)[0],403)
        self.assertEqual(self.post("/tasks/approve",self.reviewer,taskid)[0],200)
        self.assertEqual(self.post("/tasks/run",self.worker,taskid)[0],200)
        status,result=self.post("/tasks/read",self.reviewer,taskid)
        self.assertEqual((status,result["data"]["state"]),(200,"completed"))
        self.assertEqual(result["data"]["description"],"<script>not executable</script>")
        self.assertEqual(self.post("/tasks/list",self.reviewer)[1]["data"][0]["state"],"completed")
        self.assertLess(self.post("/budget/status",self.reviewer)[1]["data"]["remaining"],8192)

    def test_reviewer_task_trace_is_scoped_and_contains_no_task_body(self):
        _, task = self.post("/tasks/submit", self.lead, {"recipient":"worker","permission":"research","description":"private synthetic detail"})
        task_id = task["data"]["id"]
        _, other = self.post("/tasks/submit", self.lead, {"recipient":"worker","permission":"research","description":"other synthetic task"})
        body = {"task_id":task_id}
        self.assertEqual(self.post("/history/task", self.lead, body)[0], 403)
        self.assertEqual(self.post("/history/task", self.worker, body)[0], 403)
        self.assertEqual(self.post("/history/task", self.reviewer, {"task_id":"absent"})[0], 403)
        self.assertEqual(self.post("/tasks/approve", self.reviewer, body)[0], 200)
        self.assertEqual(self.post("/tasks/run", self.worker, body)[0], 200)
        status, response = self.post("/history/task", self.reviewer, body)
        self.assertEqual(status, 200)
        trace = response["data"]
        self.assertEqual(trace["task_id"], task_id)
        self.assertFalse(trace["truncated"])
        self.assertEqual([event["action"] for event in trace["events"]], ["submitted","approve","start","complete"])
        self.assertEqual([event["seq"] for event in trace["events"]], sorted(event["seq"] for event in trace["events"]))
        self.assertEqual(trace["events"][1]["actor"], "reviewer")
        self.assertTrue(all(event["created_utc"] for event in trace["events"]))
        self.assertNotIn(other["data"]["id"], str(trace))
        self.assertNotIn("private synthetic detail", str(trace))
        self.assertNotIn("Simulated response", str(trace))
        self.assertNotIn(self.reviewer, str(trace))
        self.assertEqual(self.post("/history/task", self.reviewer, {**body,"limit":1000})[0], 400)

    def test_workflows_are_inactive_and_backend_compatible(self):
        # Use the committed JSON bodies through the real HTTP API. This does
        # not substitute for importing/running them inside an n8n installation.
        base=Path("integrations/n8n")
        def payload(filename):
            data=json.loads((base/filename).read_text())
            self.assertFalse(data["active"])
            node=data["nodes"][1]["parameters"]
            self.assertEqual(node["genericAuthType"],"httpHeaderAuth")
            self.assertNotIn("credentials",data["nodes"][1])
            self.assertNotIn("Authorization",node)
            return node["url"].split(":8765",1)[1],json.loads(node["jsonBody"])
        route,body=payload("submit-task.json")
        code,task=self.post(route,self.lead,body)
        self.assertEqual(code,200)
        taskid={"task_id":task["data"]["id"]}
        route,_=payload("execute-approved-task.json")
        self.assertEqual(self.post(route,self.worker,taskid)[0],403)
        self.assertEqual(self.post("/tasks/approve",self.reviewer,taskid)[0],200)
        self.assertEqual(self.post(route,self.worker,taskid)[0],200)
        route,body=payload("list-tasks.json")
        self.assertEqual(self.post(route,self.lead,body)[1]["data"][0]["state"],"completed")

    def test_profile_preview_http_authorization_and_revision(self):
        settings={"backend":"mock","budget":4096,"default_model":None,"docker_image":None,
                  "model_overrides":{},"agent_limits":{"worker":2000}}
        request={"revision":0,"settings":settings}
        self.assertEqual(self.post("/organization/profile/preview",self.lead,request)[0],403)
        self.assertEqual(self.post("/organization/profile/preview",self.worker,request)[0],403)
        code,body=self.post("/organization/profile/preview",self.reviewer,request)
        self.assertEqual(code,200)
        self.assertEqual(body["data"]["budget"],4096)
        self.assertEqual(body["data"]["agent_limits"],{"worker":2000})
        self.assertEqual(self.post("/budget/status",self.reviewer)[1]["data"]["remaining"],8192)
        self.assertEqual(self.post("/organization/profile/preview",self.reviewer,{"revision":99,"settings":settings})[0],409)
        self.assertEqual(self.post("/organization/profile/preview",self.reviewer,{"revision":0,"settings":{**settings,"budget":True}})[0],400)

    def test_presets_messages_and_samples_require_correct_roles(self):
        self.assertEqual(self.post("/organization/presets",self.lead)[0],403)
        status,presets=self.post("/organization/presets",self.reviewer)
        self.assertEqual((status,len(presets["data"])),(200,6))
        self.assertEqual(self.post("/mail/send",self.lead,{"recipient":"worker","body":"synthetic"} )[0],200)
        self.assertEqual(self.post("/mail/peek",self.lead)[1]["data"],[])
        msg=self.post("/mail/peek",self.worker)[1]["data"][0]
        self.assertEqual(self.post("/mail/ack",self.lead,{"delivery_id":msg["id"]})[0],403)
        self.assertEqual(self.post("/mail/ack",self.worker,{"delivery_id":msg["id"]})[0],200)
        self.assertEqual(self.post("/monitor/samples",self.worker)[0],403)
        self.assertEqual(self.post("/monitor/status",self.reviewer)[0],200)
        self.assertEqual(len(self.post("/monitor/samples",self.reviewer)[1]["data"]),1)
        self.assertEqual(self.post("/tasks/delegate",self.lead,{"recipient":"worker","permission":"research","description":"synthetic","parent_id":"unknown"})[0],403)

    def test_reviewer_recovery_endpoint_and_budget_counts(self):
        code,body=self.post("/tasks/submit",self.lead,{"recipient":"worker","permission":"research","description":"synthetic"})
        self.assertEqual(code,200)
        task_id=body["data"]["id"]
        self.assertEqual(self.post("/tasks/approve",self.reviewer,{"task_id":task_id})[0],200)
        self.runtime.gateway._start_execution(self.worker,task_id)
        self.runtime.budget.reserve("worker","mock",20,task_id=task_id)
        self.assertEqual(self.post("/tasks/running",self.worker)[0],403)
        self.assertEqual(self.post("/tasks/running",self.lead)[0],403)
        code,body=self.post("/tasks/running",self.reviewer)
        self.assertEqual(code,200)
        self.assertEqual([row["id"] for row in body["data"]],[task_id])
        self.assertEqual(self.post("/tasks/recover",self.reviewer,{"task_id":task_id})[0],200)
        self.assertEqual(self.post("/tasks/running",self.reviewer)[1]["data"],[])
        budget=self.post("/budget/status",self.reviewer)[1]["data"]
        self.assertEqual(budget["remaining"],8172)
        self.assertEqual(budget["recovery"]["interrupted_estimates"],1)
