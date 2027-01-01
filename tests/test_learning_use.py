from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from alumicitadel.core import Agent, Organization
from alumicitadel.runtime import SecureRuntime
from alumicitadel.models import ModelResponse
from alumicitadel.backup import snapshot_database
from alumicitadel.drafts import bind_host_database
from alumicitadel.host import build_host
from alumicitadel.local_api import create_server
import http.client
import threading

class RecordingModel:
    def __init__(self):
        self.prompts=[]
        self.fail=False
    def generate_with_usage(self,prompt):
        self.prompts.append(prompt)
        if self.fail:
            raise RuntimeError("synthetic failure")
        return ModelResponse("synthetic output",50)

class LearningUseTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path=Path(self.folder.name)/"db.sqlite3"
        common={"research","analyze","learning.read","learning.propose","learning.apply","skill.word_count","plan.propose"}
        self.org=Organization([Agent("lead","Lead",permissions=common),
              Agent("worker","Worker","lead",common),Agent("peer","Peer","lead",common),
              Agent("reader","Reader","lead",common-{"learning.apply"}),
              Agent("outsider","Outsider","lead",{"research"})])
        ops={"task.read","task.execute","learning.read","learning.propose","learning.apply"}
        self.grants={"lead":ops|{"task.submit"},"worker":ops,"peer":ops,
                     "reader":ops-{"learning.apply"},"outsider":{"task.read","task.execute"},
                     "reviewer":{"task.read","task.approve","task.reject","task.recover","learning.read",
                         "learning.review","learning.publish","learning.publish_shared","evidence.read",
                         "evidence.register","evidence.review","learning.apply_review","learning.apply_feedback","budget.read"}}
        bind_host_database(self.path,self.org)
        self.model=RecordingModel()
        self.start_runtime()

    def start_runtime(self,path=None):
        self.r=SecureRuntime(self.org,path or self.path,self.grants,{"reviewer"},models={"mock":self.model},
                    assignments={a:"mock" for a in ("worker","peer","reader","outsider")},budget=200000)
        self.tokens={a:self.r.provisioner.issue_agent(a) for a in ("lead","worker","peer","reader","outsider")}
        self.human=self.r.provisioner.issue_human("reviewer")
        self.use=self.r.learning_use

    def task(self, recipient="worker",permission="research",description="Compare supplied quotation",state="approved"):
        t=self.r.gateway.submit(self.tokens["lead"],recipient,permission,description)
        if state!="pending":
            self.r.gateway.transition(self.human,t.id,"approve")
        if state=="completed":
            self.r.executor.run(self.tokens[recipient],t.id)
        return t

    def publish(self,recipient="worker",scope="personal",permission="research",content="Compare quotation to original.",title="Quotation comparison"):
        t=self.task(recipient,permission,state="completed")
        p=self.r.learning.propose(self.tokens[recipient],t.id,"experience",scope,title,content,"Check the quotation",["Synthetic only"])
        e=self.r.evidence_ledger.register(self.human,t.id)
        e=self.r.evidence_ledger.review(self.human,e["record_id"],e["review_head"],"retain_reference","Reviewed",[])
        p=self.r.learning.review(self.human,p["proposal_id"],p["proposal_id"],"publish","private reviewer note",e["record_id"],e["review_head"])
        return {"entry_id":p["proposal_id"],"review_head":p["review_head"]},e

    def packet(self,ref=None,recipient="worker",task=None,approve=True):
        if ref is None:ref=self.publish()[0]
        task=task or self.task(recipient)
        p=self.use.request(self.tokens[recipient],task.id,[ref])
        if approve:
            p=self.use.review(self.human,task.id,p["review_head"],"approve","private packet note")
        return task,p

    def run_packet(self,t,p,recipient="worker"):
        return self.r.executor.run_with_learning(self.tokens[recipient],t.id,p["packet_id"])

    def db(self,sql,params=()):
        with closing(sqlite3.connect(self.path)) as db,db:
            return db.execute(sql,params).fetchall()

    def test_suggest_scoped_and_ranked_no_model_calls(self):
        own,_=self.publish()
        shared,_=self.publish("peer","shared")
        private,_=self.publish("peer")
        wrong,_=self.publish(permission="analyze")
        t=self.task()
        n=len(self.model.prompts);balance=self.r.budget.remaining
        v=self.use.suggest(self.tokens["worker"],t.id)
        self.assertEqual({x["entry_id"] for x in v["suggestions"]},{own["entry_id"],shared["entry_id"]})
        self.assertNotIn("private reviewer note",json.dumps(v))
        self.assertNotIn(private["entry_id"],json.dumps(v))
        self.assertNotIn(wrong["entry_id"],json.dumps(v))
        self.assertEqual((len(self.model.prompts),self.r.budget.remaining),(n,balance))

    def test_suggestion_bilingual_normalization(self):
        ref,_=self.publish(content="Comparar citação com original.",title="Citação")
        t=self.task(description="CITACAO confiável")
        self.assertEqual(self.use.suggest(self.tokens["worker"],t.id)["suggestions"][0]["entry_id"],ref["entry_id"])

    def test_requires_task_approval(self):
        ref,_=self.publish();t=self.task(state="pending")
        for method,args in ((self.use.suggest,()),(self.use.request,([ref],))):
            with self.assertRaises(ValueError):method(self.tokens["worker"],t.id,*args)

    def test_requires_task_approval_events(self):
        t=self.task()
        self.db("DELETE FROM task_events WHERE task_id=? AND action='approve'",(t.id,))
        with self.assertRaises(ValueError):self.use.suggest(self.tokens["worker"],t.id)

    def test_recipient_only_and_opt_in(self):
        ref,_=self.publish();t=self.task()
        for a in ("lead","peer","reader","outsider"):
            with self.assertRaises(PermissionError):self.use.request(self.tokens[a],t.id,[ref])
        for a in ("reader","outsider"):
            x=self.task(a)
            with self.assertRaises(PermissionError):self.use.suggest(self.tokens[a],x.id)

    def test_review_required_without_mutation(self):
        t,p=self.packet(approve=False);n=len(self.model.prompts);balance=self.r.budget.remaining
        with self.assertRaises(RuntimeError):self.run_packet(t,p)
        self.assertEqual(self.r.gateway.get(self.human,t.id).state,"approved")
        self.assertEqual(self.use.read(self.tokens["worker"],t.id)["state"],"pending")
        self.assertEqual((len(self.model.prompts),self.r.budget.remaining),(n,balance))

    def test_exact_approved_prompt_and_budget(self):
        t,p=self.packet();balance=self.r.budget.remaining
        self.assertEqual(self.run_packet(t,p),"synthetic output")
        self.assertEqual(self.model.prompts[-1],p["prompt"])
        self.assertEqual(self.r.budget.remaining,balance-50)
        self.assertEqual(self.use.read(self.tokens["worker"],t.id)["state"],"used")
        self.assertEqual(self.r.gateway.get(self.human,t.id).description,t.description)
        self.assertIsNone(self.use.read(self.human,t.id)["prompt"])
        self.assertNotIn("private packet note",json.dumps(self.use.read(self.tokens["worker"],t.id)))
        with self.assertRaises(PermissionError):self.run_packet(t,p)
        self.assertFalse(self.use.read(self.human,t.id)["model_use_confirmed"])

    def test_plain_execution_unchanged(self):
        t,p=self.packet()
        self.r.executor.run(self.tokens["worker"],t.id)
        self.assertEqual(self.model.prompts[-1],t.description)
        self.assertEqual(self.use.read(self.human,t.id)["state"],"stale")
        self.assertIsNone(self.use.read(self.human,t.id)["use"])

    def test_other_agent_private_reference_rejected(self):
        ref,_=self.publish("peer")
        with self.assertRaises(RuntimeError):self.use.request(self.tokens["worker"],self.task().id,[ref])

    def test_shared_reference_explicitly_usable(self):
        ref,_=self.publish("peer","shared")
        t,p=self.packet(ref)
        self.run_packet(t,p)
        self.assertIn("Compare quotation to original.",self.model.prompts[-1])

    def test_mismatched_permission_denied(self):
        ref,_=self.publish(permission="analyze")
        with self.assertRaises(RuntimeError):self.packet(ref)

    def test_skill_and_planning_tasks_denied(self):
        for permission in ("skill.word_count","plan.propose"):
            t=self.task(permission=permission)
            with self.assertRaises(ValueError):self.use.suggest(self.tokens["worker"],t.id)

    def test_stale_evidence_before_execution(self):
        ref,e=self.publish();t,p=self.packet(ref);n=len(self.model.prompts);budget=self.r.budget.remaining
        self.r.evidence_ledger.review(self.human,e["record_id"],e["review_head"],"retain_reference","Second review",[])
        self.assertEqual(self.use.read(self.human,t.id)["state"],"stale")
        with self.assertRaises(RuntimeError):self.run_packet(t,p)
        self.assertEqual(self.r.gateway.get(self.human,t.id).state,"approved")
        self.assertEqual((len(self.model.prompts),self.r.budget.remaining),(n,budget))
        self.assertIsNone(self.use.read(self.human,t.id)["use"])

    def test_stale_publication_before_review(self):
        ref,_=self.publish();t,p=self.packet(ref,approve=False)
        self.r.learning.review(self.human,ref["entry_id"],ref["review_head"],"revoke","Changed",None,None)
        with self.assertRaises(RuntimeError):self.use.review(self.human,t.id,p["review_head"],"approve","Reviewed")

    def test_revoke_before_start(self):
        t,p=self.packet()
        self.use.review(self.human,t.id,p["review_head"],"revoke","Withdraw")
        with self.assertRaises(RuntimeError):self.run_packet(t,p)
        self.assertEqual(self.use.read(self.human,t.id)["state"],"revoked")

    def test_reject_and_immutable_request(self):
        ref,_=self.publish();t,p=self.packet(ref,approve=False)
        duplicate=self.use.request(self.tokens["worker"],t.id,[ref])
        self.assertEqual(duplicate["packet_id"],p["packet_id"])
        other,_=self.publish()
        with self.assertRaises(RuntimeError):self.use.request(self.tokens["worker"],t.id,[other])
        self.use.review(self.human,t.id,p["review_head"],"reject","No")
        with self.assertRaises(RuntimeError):self.run_packet(t,p)

    def test_stale_review_and_agent_cannot_review(self):
        t,p=self.packet(approve=False)
        with self.assertRaises(PermissionError):self.use.review(self.tokens["worker"],t.id,p["review_head"],"approve","No")
        with self.assertRaises(RuntimeError):self.use.review(self.human,t.id,"a"*64,"approve","No")

    def test_request_bounds(self):
        ref,_=self.publish()
        t=self.task()
        for refs in ([],[ref,ref],[ref]*3,[{**ref,"prompt":"bad"}],[{"entry_id":"x","review_head":"y"}]):
            with self.assertRaises(ValueError):self.use.request(self.tokens["worker"],t.id,refs)
        large,_=self.publish(content="á"*800)
        with self.assertRaises(ValueError):self.use.request(self.tokens["worker"],t.id,[large])

    def test_two_refs_and_no_review_notes_in_prompt(self):
        a,_=self.publish();b,_=self.publish("peer","shared")
        t=self.task()
        p=self.use.request(self.tokens["worker"],t.id,[a,b])
        self.assertEqual(len(json.loads(p["prompt"].split("\n",1)[1])["prior_references"]),2)
        self.assertNotIn("private reviewer note",p["prompt"])

    def test_feedback_requires_terminal_used_task(self):
        t,p=self.packet()
        with self.assertRaises(RuntimeError):self.use.feedback(self.human,t.id,p["packet_id"],"helpful","none","Review")
        self.run_packet(t,p)
        self.use.feedback(self.human,t.id,p["packet_id"],"not_helpful","format","Private feedback")
        out=self.use.read(self.tokens["worker"],t.id)
        self.assertEqual(out["feedback_issue"],"format")
        self.assertNotIn("Private feedback",json.dumps(out))
        with self.assertRaises(RuntimeError):self.use.feedback(self.human,t.id,p["packet_id"],"helpful","none","Repeated")

    def test_human_labels_recurring_issues(self):
        ref,_=self.publish()
        for _ in range(2):
            t,p=self.packet(ref);self.run_packet(t,p)
            self.use.feedback(self.human,t.id,p["packet_id"],"not_helpful","irrelevant","Reviewer label")
        summary=self.use.summary(self.human)
        self.assertEqual(summary["reviewed"],2)
        self.assertEqual(summary["recurring_issues"],["irrelevant"])
        with self.assertRaises(PermissionError):self.use.summary(self.tokens["worker"])

    def test_failure_is_not_retried(self):
        t,p=self.packet();self.model.fail=True
        with self.assertRaises(RuntimeError):self.run_packet(t,p)
        self.assertEqual(self.r.gateway.get(self.human,t.id).state,"failed")
        self.assertEqual(self.use.read(self.human,t.id)["state"],"used")
        self.use.feedback(self.human,t.id,p["packet_id"],"inconclusive","none","No usable output")

    def test_corrupt_packet_fails_closed(self):
        t,p=self.packet()
        self.db("UPDATE learning_use SET body='{}' WHERE task_id=?",(t.id,))
        with self.assertRaises(ValueError):self.run_packet(t,p)
        self.assertEqual(self.r.gateway.get(self.human,t.id).state,"approved")

    def test_rolling_back_start_rolls_back_consumption(self):
        t,p=self.packet()
        self.db("CREATE TRIGGER block_start BEFORE UPDATE ON tasks WHEN NEW.id='"+t.id+"' BEGIN SELECT RAISE(ABORT,'synthetic'); END")
        with self.assertRaises(sqlite3.DatabaseError):self.run_packet(t,p)
        self.assertEqual(self.use.read(self.human,t.id)["state"],"approved")
        self.assertEqual(self.r.gateway.get(self.human,t.id).state,"approved")

    def test_concurrent_start_once(self):
        t,p=self.packet();n=len(self.model.prompts)
        def run():
            try:self.run_packet(t,p);return "success"
            except (RuntimeError,PermissionError,ValueError):return "denied"
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(lambda _:run(),range(2))),["denied","success"])
        self.assertEqual(len(self.model.prompts),n+1)

    def test_restart_and_backup(self):
        t,p=self.packet()
        restored=Path(self.folder.name)/"copy.sqlite3"
        snapshot_database(self.path,restored)
        self.start_runtime(restored)
        self.assertEqual(self.use.read(self.human,t.id)["packet_id"],p["packet_id"])
        self.run_packet(t,p)

    def test_no_grant_in_default_host(self):
        other=build_host(Path(self.folder.name)/"default.sqlite3")
        token=other.provisioner.issue_agent("worker")
        self.assertNotIn("learning.apply",other.gateway.describe_session(token)["operations"])

    def test_wrong_packet_and_no_memory_write(self):
        ref,_=self.publish();a,pa=self.packet(ref);b,pb=self.packet(ref)
        before=self.db("SELECT COUNT(*) FROM memories")
        with self.assertRaises(RuntimeError):self.run_packet(a,pb)
        self.run_packet(a,pa)
        self.use.feedback(self.human,a.id,pa["packet_id"],"helpful","none","Reviewed")
        self.assertEqual(self.db("SELECT COUNT(*) FROM memories"),before)

    def test_budget_denial_no_inference(self):
        t,p=self.packet();n=len(self.model.prompts)
        self.r.budget.reserve("worker","mock",self.r.budget.remaining)
        with self.assertRaises(RuntimeError):self.run_packet(t,p)
        self.assertEqual(len(self.model.prompts),n)
        self.assertEqual(self.r.gateway.get(self.human,t.id).state,"failed")
        self.assertEqual(self.use.read(self.human,t.id)["state"],"used")

    def test_feedback_summary_tamper_fails(self):
        t,p=self.packet();self.run_packet(t,p)
        self.use.feedback(self.human,t.id,p["packet_id"],"helpful","none","Reviewed")
        self.db("UPDATE learning_use SET feedback_body='{}' WHERE task_id=?",(t.id,))
        with self.assertRaises(ValueError):self.use.summary(self.human)

    def test_missing_runtime_grant_and_separate_feedback_grant(self):
        t,p=self.packet();self.run_packet(t,p)
        self.grants["reviewer"].remove("learning.apply_feedback")
        self.grants["worker"].remove("learning.apply")
        self.start_runtime()
        with self.assertRaises(PermissionError):self.use.suggest(self.tokens["worker"],self.task().id)
        with self.assertRaises(PermissionError):self.use.feedback(self.human,t.id,p["packet_id"],"helpful","none","Reviewed")
        with self.assertRaises(PermissionError):self.use.summary(self.human)

    def test_http_routes_and_strict_fields(self):
        ref,_=self.publish();t=self.task()
        with create_server(self.r) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                def post(path,body,token):
                    conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)
                    try:
                        conn.request("POST",path,json.dumps(body),{"Content-Type":"application/json","Authorization":"Bearer "+token})
                        response=conn.getresponse()
                        return response.status,json.loads(response.read())
                    finally:conn.close()
                self.assertEqual(post("/learning/use/suggest",{"task_id":t.id},self.tokens["worker"])[0],200)
                self.assertEqual(post("/learning/use/request",{"task_id":t.id,"references":[ref],"prompt":"bad"},self.tokens["worker"])[0],400)
                status,data=post("/learning/use/request",{"task_id":t.id,"references":[ref]},self.tokens["worker"])
                self.assertEqual(status,200);p=data["data"]
                self.assertEqual(post("/tasks/run-with-learning",{"task_id":t.id,"packet_id":p["packet_id"]},self.tokens["worker"])[0],409)
                self.assertEqual(post("/learning/use/review",{"task_id":t.id,"expected_head":p["review_head"],"decision":"approve","note":"Reviewed"},self.human)[0],200)
                self.assertEqual(post("/tasks/run-with-learning",{"task_id":t.id,"packet_id":p["packet_id"]},self.tokens["worker"])[0],200)
            finally:server.shutdown();thread.join()
