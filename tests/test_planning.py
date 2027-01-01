"""Supervised DAG acceptance, malformed model output, scope and atomicity."""
from contextlib import closing
import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib import request, error

from alumicitadel.core import Agent, Organization
from alumicitadel.host import build_host
from alumicitadel.local_api import create_server
from alumicitadel.models import ModelResponse, OllamaModel
from alumicitadel.planning import parse_proposal, validate_steps

COMMON={"research","skill.word_count","skill.fetch_source","memory.read","plan.propose"}
CHOICES=[{"recipient":"worker","permission":"research"},{"recipient":"analyst","permission":"research"}]

def org():
    return Organization([
        Agent("lead","Lead",permissions=COMMON|{"plan.manage"}),
        Agent("worker","Worker","lead",COMMON),
        Agent("analyst","Analyst","lead",COMMON|{"plan.manage"}),
        Agent("other","Other","analyst",COMMON),
    ])

def step(identifier="collect",recipient="worker",permission="research",description="Collect synthetic sources",deps=()):
    return {"id":identifier,"recipient":recipient,"permission":permission,
            "description":description,"depends_on":list(deps)}

def graph():
    return [step(),step("review","analyst",description="Review synthetic findings",deps=("collect",))]

def proposed(identifier="collect",assignment="A1",description="Collect synthetic sources",deps=()):
    return {"id":identifier,"assignment":assignment,"description":description,"depends_on":list(deps)}

class FixtureModel:
    def __init__(self): self.output=json.dumps({"steps":[proposed(),proposed("review","A2","Review synthetic findings",("collect",))]});self.calls=[]
    def generate_with_usage(self,prompt):
        self.calls.append(prompt)
        return ModelResponse(self.output,23)

class PlanningTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Path(tmp.name)/"plan.db"
        self.org=org();self.r=build_host(self.db,organization=self.org,budget=65536)
        self.adapter=FixtureModel()
        self.r._router._models["local"]=self.adapter
        self.issue()
    def issue(self):
        self.p=self.r.planning
        self.lead=self.r.provisioner.issue_agent("lead")
        self.worker=self.r.provisioner.issue_agent("worker")
        self.analyst=self.r.provisioner.issue_agent("analyst")
        self.other=self.r.provisioner.issue_agent("other")
        self.human=self.r.provisioner.issue_human("reviewer")
    def approve(self,plan):
        return self.p.review(self.human,plan["id"],"approve")
    def run_task(self,task,token):
        self.r.gateway.transition(self.human,task["id"],"approve")
        self.r.executor.run(token,task["id"])
    def create(self,steps=None):
        return self.p.create(self.lead,"Synthetic objective",graph() if steps is None else steps)
    def request(self):
        return self.p.request(self.lead,"Synthetic objective","worker",CHOICES)

    def test_manual_full_dag_with_separate_approvals(self):
        plan=self.create();pid=plan["id"]
        self.assertEqual(plan["state"],"pending")
        self.assertEqual(self.r.gateway.list_tasks(self.human),())
        with self.assertRaises(RuntimeError):self.p.submit_step(self.lead,pid,"collect")
        with self.assertRaises(PermissionError):self.p.review(self.lead,pid,"approve")
        plan=self.approve(plan)
        self.assertTrue(plan["steps"][0]["ready"])
        self.assertFalse(plan["steps"][1]["ready"])
        with self.assertRaises(RuntimeError):self.p.submit_step(self.lead,pid,"review")
        first=self.p.submit_step(self.lead,pid,"collect")
        self.assertEqual(first["state"],"pending")
        with self.assertRaises(PermissionError):self.r.executor.run(self.worker,first["id"])
        self.assertEqual(self.adapter.calls,[])
        with self.assertRaises(RuntimeError):self.p.submit_step(self.lead,pid,"collect")
        self.run_task(first,self.worker)
        self.assertTrue(self.p.read(self.lead,pid)["steps"][1]["ready"])
        second=self.p.submit_step(self.lead,pid,"review")
        self.assertEqual(second["state"],"pending")
        self.assertNotIn("Collect synthetic",second["description"])
        self.run_task(second,self.analyst)
        final=self.p.read(self.human,pid)
        self.assertEqual(final["progress"],"completed")
        self.assertEqual(final["reviewer"],"reviewer")
        self.assertEqual([e["action"] for e in final["events"]],["submitted","approve","step_submitted","step_submitted"])
        self.assertEqual(self.r.budget.remaining,65536-46)

    def test_model_proposal_independent_review_and_import_no_automatic_actions(self):
        before=self.r.budget.remaining;plan=self.request();pid=plan["id"];sid=plan["source_task_id"]
        self.assertEqual(plan["state"],"drafting")
        self.assertEqual(plan["steps"],[])
        self.assertEqual(self.adapter.calls,[])
        self.assertEqual(self.r.gateway.get(self.human,sid).state,"pending")
        with self.assertRaises(RuntimeError):self.p.import_proposal(self.lead,pid)
        with self.assertRaises(PermissionError):self.r.executor.run(self.worker,sid)
        self.assertEqual(self.r.budget.remaining,before)
        self.run_task({"id":sid},self.worker)
        self.assertEqual(self.r.budget.remaining,before-23)
        self.assertEqual(self.p.read(self.lead,pid)["steps"],[])
        self.assertEqual(len(self.r.gateway.list_tasks(self.human)),1)
        imported=self.p.import_proposal(self.lead,pid)
        self.assertEqual(imported["state"],"pending")
        self.assertEqual(len(imported["steps"]),2)
        with self.assertRaises(RuntimeError):self.p.import_proposal(self.lead,pid)
        with self.assertRaises(RuntimeError):self.p.submit_step(self.lead,pid,"collect")
        self.approve(imported)
        self.assertEqual(len(self.r.gateway.list_tasks(self.human)),1)

    def test_scope_and_independent_roles(self):
        plan=self.create();pid=plan["id"]
        for token in [self.worker,self.analyst,self.other,"invalid"]:
            with self.assertRaises(PermissionError):self.p.read(token,pid)
        self.assertEqual(self.p.list(self.analyst),[])
        self.assertEqual(len(self.p.list(self.human)),1)
        with self.assertRaises(PermissionError):self.p.create(self.human,"x",graph())
        with self.assertRaises(PermissionError):self.p.submit_step(self.analyst,pid,"collect")
        with self.assertRaises(PermissionError):self.p.create(self.worker,"x",graph())
        opts=self.p.options(self.lead)
        self.assertNotIn("other",str(opts))
        self.assertNotIn("skill.fetch_source",str(opts))
        self.assertNotIn("memory.read",str(opts))
        self.assertIn("worker",opts["planners"])

    def test_cycle_unknown_duplicate_invalid_and_outside_hierarchy(self):
        bad=[[],[step("bad",deps=("bad",))],
             [step("a",deps=("b",)),step("b",deps=("a",))],
             [step("a",deps=("missing",))],[step(),step()],
             [step("a",description="á"*601)], [step("a",deps=("x","x"))],
             [dict(step(),command="anything")],[step(str(i)) for i in range(9)]]
        for steps in bad:
            with self.subTest(steps=steps),self.assertRaises(ValueError):self.create(steps)
        for s in (step(recipient="other"),step(permission="plan.propose"),
                  step(permission="memory.read"),step(permission="skill.fetch_source")):
            with self.assertRaises(PermissionError):self.create([s])
        self.assertEqual(self.p.list(self.human),[])

    def test_invalid_model_results_fail_closed(self):
        for output in ('{"steps":[],"steps":[]}',"Sorry",json.dumps({"steps":[step(recipient="other")]}),
                       json.dumps({"steps":[proposed(assignment="A3")]}),
                       json.dumps({"steps":[proposed(),proposed("review","A2",deps=("review",))]}),
                       json.dumps({"steps":[proposed("a"),proposed("b"),proposed("c"),proposed("d")]})):
            plan=self.request();self.adapter.output=output
            self.run_task({"id":plan["source_task_id"]},self.worker)
            with self.assertRaises((ValueError,PermissionError)):self.p.import_proposal(self.lead,plan["id"])
            self.assertEqual(self.p.read(self.lead,plan["id"])["state"],"drafting")
        self.assertEqual(len(self.r.gateway.list_tasks(self.human)),6)

    def test_reject_and_failed_prerequisite_block_dependents(self):
        rejected=self.create()
        self.p.review(self.human,rejected["id"],"reject")
        with self.assertRaises(RuntimeError):self.approve(rejected)
        with self.assertRaises(RuntimeError):self.p.submit_step(self.lead,rejected["id"],"collect")
        plan=self.approve(self.create());first=self.p.submit_step(self.lead,plan["id"],"collect")
        self.r.gateway.transition(self.human,first["id"],"reject")
        self.assertEqual(self.p.read(self.lead,plan["id"])["progress"],"blocked")
        with self.assertRaises(RuntimeError):self.p.submit_step(self.lead,plan["id"],"review")

    def test_discard_draft_does_not_modify_source_task(self):
        plan=self.request();pid=plan["id"]
        self.p.discard(self.lead,pid)
        self.assertEqual(self.p.read(self.lead,pid)["state"],"discarded")
        self.assertEqual(self.r.gateway.get(self.human,plan["source_task_id"]).state,"pending")
        self.run_task({"id":plan["source_task_id"]},self.worker)
        with self.assertRaises(RuntimeError):self.p.import_proposal(self.lead,pid)
        pending=self.create()
        with self.assertRaises(RuntimeError):self.p.discard(self.lead,pending["id"])

    def test_restart_and_duplicate_atomic_concurrent_submission(self):
        pid=self.approve(self.create())["id"]
        self.r=build_host(self.db,organization=self.org,budget=65536);self.issue()
        result=[];failures=[];barrier=threading.Barrier(2)
        def submit():
            barrier.wait()
            try:result.append(self.p.submit_step(self.lead,pid,"collect"))
            except RuntimeError as e:failures.append(str(e))
        threads=[threading.Thread(target=submit) for _ in range(2)]
        for thread in threads:thread.start()
        for thread in threads:thread.join(5)
        self.assertEqual(len(result),1);self.assertEqual(len(failures),1)
        self.assertEqual(len(self.r.gateway.list_tasks(self.human)),1)
        self.assertEqual(self.p.read(self.human,pid)["steps"][0]["task_id"],result[0]["id"])
        self.assertEqual(self.r._task_store.read_events(result[0]["id"]),[("lead","submitted")])

    def test_transaction_rolls_back_if_step_link_insertion_fails(self):
        pid=self.approve(self.create())["id"]
        with patch.object(self.p,"_event",side_effect=RuntimeError("fixture failure")):
            with self.assertRaises(RuntimeError):self.p.submit_step(self.lead,pid,"collect")
        self.assertEqual(self.r.gateway.list_tasks(self.human),())
        self.assertIsNone(self.p.read(self.human,pid)["steps"][0]["task_id"])
        self.p.submit_step(self.lead,pid,"collect")

    def test_unapproved_dependency_cannot_unlock_even_if_completed_row(self):
        plan=self.approve(self.create());first=self.p.submit_step(self.lead,plan["id"],"collect")
        self.run_task(first,self.worker)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM task_events WHERE task_id=? AND action='approve'",(first["id"],))
        self.assertFalse(self.p.read(self.human,plan["id"])["steps"][1]["ready"])
        with self.assertRaises(RuntimeError):self.p.submit_step(self.lead,plan["id"],"review")

    def test_budget_guard_applies_to_planning_inference(self):
        plan=self.request();tid=plan["source_task_id"]
        self.r.budget.reserve("worker","fixture",65536)
        self.r.gateway.transition(self.human,tid,"approve")
        with self.assertRaises(RuntimeError):self.r.executor.run(self.worker,tid)
        self.assertEqual(self.adapter.calls,[])
        self.assertEqual(self.r.gateway.get(self.human,tid).state,"failed")
        with self.assertRaises(RuntimeError):self.p.import_proposal(self.lead,plan["id"])

    def test_model_request_allowlist_and_prompt_size(self):
        for planner,choices in (("other",CHOICES),("worker",[{"recipient":"other","permission":"research"}]),
                                ("worker",[CHOICES[0],CHOICES[0]]),("worker",[{"recipient":"worker","permission":"plan.propose"}])):
            with self.assertRaises(PermissionError):self.p.request(self.lead,"x",planner,choices)
        # Unicode bytes are bounded, and no task or reservation survives invalid input.
        with self.assertRaises(ValueError):self.p.request(self.lead,"é"*257,"worker",CHOICES)
        self.assertEqual(self.p.list(self.human),[])
        self.assertEqual(self.r.gateway.list_tasks(self.human),())
        self.assertEqual(self.r.budget.remaining,65536)

    def test_unlinked_or_unapproved_model_output_cannot_be_imported(self):
        plan=self.request();tid=plan["source_task_id"]
        self.run_task({"id":tid},self.worker)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM task_events WHERE task_id=? AND action='approve'",(tid,))
        with self.assertRaises(RuntimeError):self.p.import_proposal(self.lead,plan["id"])
        self.assertEqual(self.p.read(self.lead,plan["id"])["steps"],[])
        with self.assertRaises(PermissionError):self.p.import_proposal(self.lead,tid)

    def test_legacy_org_has_no_manager_plan_grant(self):
        runtime=build_host(self.db.parent/"legacy.db")
        token=runtime.provisioner.issue_agent("lead")
        self.assertNotIn("plan.manage",runtime.gateway.describe_session(token)["operations"])
        with self.assertRaises(PermissionError):runtime.planning.options(token)

    def test_http_routes_strict_fields_and_no_cross_scope_access(self):
        with create_server(self.r) as server:
            th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
            def post(path,token,payload):
                req=request.Request(f"http://127.0.0.1:{server.server_port}"+path,data=json.dumps(payload).encode(),
                         headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
                with request.urlopen(req,timeout=5) as response:return json.load(response)["data"]
            try:
                plan=post("/plans/create",self.lead,{"objective":"Test","steps":graph()})
                pid=plan["id"]
                for route,token,body,status in (
                    ("/plans/read",self.analyst,{"plan_id":pid},403),
                    ("/plans/review",self.lead,{"plan_id":pid,"action":"approve"},403),
                    ("/plans/create",self.lead,{"objective":"Test","steps":graph(),"owner":"other"},400),
                    ("/plans/submit-step",self.lead,{"plan_id":pid,"step_id":"collect"},409)):
                    with self.assertRaises(error.HTTPError) as ctx:post(route,token,body)
                    self.assertEqual(ctx.exception.code,status)
                self.assertEqual(post("/plans/review",self.human,{"plan_id":pid,"action":"approve"})["state"],"approved")
            finally:
                server.shutdown();th.join(5)


class StructuredPlanningTransportTests(unittest.TestCase):
    def test_ollama_plan_schema_specific_to_planning(self):
        adapter=OllamaModel("qwen2.5:3b")
        response={"done":True,"response":'{"steps":[]}',"prompt_eval_count":21,"eval_count":6}
        with patch.object(adapter,"check_installed",return_value=True),patch.object(adapter,"_request",return_value=response) as call:
            adapter.generate_plan_with_usage("synthetic")
            payload=json.loads(call.call_args.args[1])
            self.assertEqual(payload["options"]["temperature"],0)
            self.assertEqual(payload["format"]["properties"]["steps"]["maxItems"],3)
            self.assertEqual(len(payload["format"]["properties"]["steps"]["items"]["properties"]["assignment"]["enum"]),16)
            adapter.generate_with_usage("ordinary")
            payload=json.loads(call.call_args.args[1])
            self.assertNotIn("format",payload)
            self.assertNotIn("temperature",payload)

    def test_proposal_aliases_are_resolved_not_trusted(self):
        data=json.dumps({"steps":[proposed("first","A2")]})
        result=parse_proposal(data,[("worker","research"),("analyst","skill.word_count")])
        self.assertEqual(result[0]["recipient"],"analyst")
        self.assertEqual(result[0]["permission"],"skill.word_count")
        with self.assertRaises(PermissionError):parse_proposal(data,[("worker","research")])
