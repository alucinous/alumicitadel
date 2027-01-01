from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import http.client
import json
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
from alumicitadel.core import Agent,Organization
from alumicitadel.models import OllamaModel, MockModel
from alumicitadel.runtime import SecureRuntime
from alumicitadel.drafts import bind_host_database
from alumicitadel.backup import snapshot_database
from alumicitadel.budget import BudgetLedger
from alumicitadel.execution_metrics import describe_adapter
from alumicitadel.local_api import create_server

GOOD={"correctness":2,"relevance":2,"completeness":2}
PARTIAL={"correctness":1,"relevance":1,"completeness":1}


class PerformanceTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.path=Path(self.folder.name)/"performance.db"
        permissions={"research","analyze","learning.read","learning.propose","learning.apply","performance.read","performance.review","skill.word_count","plan.propose"}
        self.org=Organization([Agent("lead","Lead",permissions=permissions),Agent("a","A","lead",permissions),
                   Agent("b","B","lead",permissions)])
        self.ops={"task.read","task.execute","learning.read","learning.propose","learning.apply","performance.read","performance.review"}
        self.grants={"lead":self.ops|{"task.submit"},"a":self.ops,"b":self.ops,
            "reviewer":{"task.read","task.approve","task.reject","task.recover","learning.read","learning.review","learning.publish",
            "evidence.read","evidence.register","evidence.review","learning.apply_review","learning.apply_feedback",
            "performance.read","performance.review"}}
        self.models={"local":OllamaModel("qwen2.5:3b"),"other":OllamaModel("nemotron-3-nano:4b")}
        self.calls=[]
        def request(model,path,body=None):
            if path=="/api/tags":return {"models":[{"name":model.model}]}
            self.calls.append((model.model,json.loads(body)["prompt"]))
            return {"done":True,"response":"Synthetic output","prompt_eval_count":20,"eval_count":5}
        self.request_patch=patch.object(OllamaModel,"_request",request)
        self.request_patch.start();self.addCleanup(self.request_patch.stop)
        bind_host_database(self.path,self.org)
        self.runtime()

    def runtime(self,path=None,models=None):
        self.r=SecureRuntime(self.org,path or self.path,self.grants,{"reviewer"},models=models or self.models,
            assignments={"a":"local","b":"other"},budget=200000)
        self.p=self.r.performance;self.h=self.r.provisioner.issue_human("reviewer")
        self.tokens={a:self.r.provisioner.issue_agent(a) for a in ("lead","a","b")}

    def task(self,agent="a",description="Synthetic private input",permission="research",complete=True):
        t=self.r.gateway.submit(self.tokens["lead"],agent,permission,description)
        self.r.gateway.transition(self.h,t.id,"approve")
        if complete:self.r.executor.run(self.tokens[agent],t.id)
        return t

    def score(self,t,scores=GOOD,note="private rating"):
        head=self.p.read(self.h,t.id)["task"]["review_head"]
        return self.p.review(self.h,t.id,head,scores,note)

    def db(self,sql,params=()):
        with closing(sqlite3.connect(self.path)) as db,db:return db.execute(sql,params).fetchall()

    def test_model_identity_tokens_and_latency(self):
        t=self.task();s=self.p.read(self.h,t.id)["task"]
        self.assertEqual(s["usage"]["metadata"]["label"],"qwen2.5:3b")
        self.assertEqual(s["usage"]["reported_tokens"],25)
        self.assertEqual(s["usage"]["accounted_tokens"],25)
        self.assertGreaterEqual(s["usage"]["adapter_elapsed_ms"],0)
        self.assertGreaterEqual(s["task_elapsed_ms"],0)
        self.assertEqual(s["mode"],"ordinary")

    def test_no_auto_rating_no_model_calls_or_budget_change(self):
        t=self.task();n=len(self.calls);budget=self.r.budget.remaining
        self.assertIsNone(self.p.read(self.h,t.id)["task"]["scores"])
        self.score(t)
        result=self.p.summary(self.h)
        self.assertEqual((len(self.calls),self.r.budget.remaining),(n,budget))
        self.assertNotIn("private rating",json.dumps(result))
        self.assertNotIn("Synthetic private input",json.dumps(result))
        self.assertNotIn("Synthetic output",json.dumps(result))
        self.assertFalse(result["claims_verified"])
        self.assertEqual(result["groups"][0]["rubric_mean"],GOOD)

    def test_agent_denied_even_with_grants(self):
        t=self.task()
        for method,args in ((self.p.summary,()),(self.p.read,(t.id,)),(self.p.review,(t.id,None,GOOD,"note")),(self.p.compare,(t.id,t.id))):
            with self.assertRaises(PermissionError):method(self.tokens["a"],*args)

    def test_separate_review_permission(self):
        t=self.task();self.grants["reviewer"].remove("performance.review");self.runtime()
        self.assertEqual(self.p.read(self.h,t.id)["task"]["state"],"completed")
        with self.assertRaises(PermissionError):self.score(t)

    def test_pending_and_failed_not_scored(self):
        t=self.task(complete=False)
        with self.assertRaises(ValueError):self.p.read(self.h,t.id)
        with patch.object(OllamaModel,"generate_with_usage",side_effect=RuntimeError("synthetic")):
            with self.assertRaises(RuntimeError):self.r.executor.run(self.tokens["a"],t.id)
        s=self.p.read(self.h,t.id)["task"]
        self.assertEqual(s["state"],"failed");self.assertIsNone(s["usage"]["reported_tokens"])
        self.assertEqual(s["usage"]["state"],"failed")
        with self.assertRaises(PermissionError):self.p.review(self.h,t.id,None,GOOD,"no")
        group=self.p.summary(self.h)["groups"][0]
        self.assertEqual((group["completed"],group["failed"],group["reviewed_completed"]),(0,1,0))

    def test_budget_denial_no_usage(self):
        t=self.task(complete=False)
        self.r.budget.reserve("a","local",self.r.budget.remaining)
        with self.assertRaises(RuntimeError):self.r.executor.run(self.tokens["a"],t.id)
        s=self.p.read(self.h,t.id)["task"]
        self.assertIsNone(s["usage"]);self.assertEqual(s["state"],"failed")
        self.assertEqual(self.p.summary(self.h)["groups"][0]["missing_usage_count"],1)

    def test_estimated_usage_separate(self):
        self.runtime(models={"local":MockModel(),"other":MockModel()})
        t=self.task();g=self.p.summary(self.h)["groups"][0]
        self.assertEqual(g["reported_usage_count"],0)
        self.assertEqual(g["nonreported_usage_count"],1)
        self.assertGreater(g["nonreported_accounted_tokens"],0)
        self.assertEqual(self.p.read(self.h,t.id)["task"]["usage"]["metadata"]["backend"],"mock")

    def test_legacy_metadata_not_reconstructed(self):
        t=self.task()
        self.db("DELETE FROM model_execution_metrics")
        s=self.p.read(self.h,t.id)["task"]
        self.assertIsNone(s["usage"]["metadata"]);self.assertIsNone(s["usage"]["adapter_elapsed_ms"])
        self.assertEqual(s["usage"]["reported_tokens"],25)

    def test_old_tag_preserved_after_restart(self):
        t=self.task()
        self.models["local"]=OllamaModel("replacement:1b")
        self.runtime()
        self.assertEqual(self.p.read(self.h,t.id)["task"]["usage"]["metadata"]["label"],"qwen2.5:3b")
        self.assertEqual(self.p.read(self.h,self.task().id)["task"]["usage"]["metadata"]["label"],"replacement:1b")

    def test_revision_and_withdrawal(self):
        t=self.task();first=self.score(t);second=self.score(t,PARTIAL)
        self.assertEqual(second["reviews"][1]["previous_sha256"],first["task"]["review_head"])
        self.assertEqual(second["task"]["scores"],PARTIAL)
        withdrawn=self.score(t,None)
        self.assertEqual(withdrawn["task"]["review_status"],"withdrawn")
        self.assertIsNone(self.p.summary(self.h)["groups"][0]["rubric_mean"])
        self.assertEqual(self.score(t)["task"]["scores"],GOOD)

    def test_stale_review_head_rejected(self):
        t=self.task();self.score(t)
        with self.assertRaises(RuntimeError):self.p.review(self.h,t.id,None,GOOD,"old")

    def test_revision_bound_reserves_withdrawal(self):
        t=self.task()
        for _ in range(7):self.score(t)
        with self.assertRaises(RuntimeError):self.score(t)
        self.assertEqual(self.score(t,None)["task"]["review_count"],8)
        with self.assertRaises(RuntimeError):self.score(t)

    def test_invalid_rubric(self):
        t=self.task()
        for s in ({"correctness":2}, {**GOOD,"correctness":True},{**GOOD,"relevance":3},{**GOOD,"extra":1}):
            with self.assertRaises(ValueError):self.p.review(self.h,t.id,None,s,"note")
        with self.assertRaises(ValueError):self.p.review(self.h,t.id,None,None,"no review to withdraw")

    def test_partial_tamper_review_fail_closed(self):
        t=self.task();self.score(t)
        self.db("UPDATE performance_reviews SET body='{}' WHERE task_id=?",(t.id,))
        with self.assertRaises(ValueError):self.p.read(self.h,t.id)
        self.assertEqual(self.p.summary(self.h)["excluded_or_invalid"],1)

    def test_changed_task_snapshot_stales_score(self):
        t=self.task();self.score(t)
        self.db("UPDATE tasks SET body=json_set(body,'$.result','different') WHERE id=?",(t.id,))
        self.assertEqual(self.p.read(self.h,t.id)["task"]["review_status"],"stale")
        self.assertIsNone(self.p.summary(self.h)["groups"][0]["rubric_mean"])

    def test_invalid_approval_trace_excluded(self):
        t=self.task()
        self.db("DELETE FROM task_events WHERE task_id=? AND action='approve'",(t.id,))
        with self.assertRaises(ValueError):self.p.read(self.h,t.id)
        self.assertEqual(self.p.summary(self.h)["excluded_or_invalid"],1)

    def test_usage_metadata_tamper_excluded(self):
        t=self.task()
        self.db("UPDATE model_execution_metrics SET metadata='{}'")
        with self.assertRaises(ValueError):self.p.read(self.h,t.id)

    def test_model_pair_exact_input_and_settings(self):
        a=self.task("a");b=self.task("b");self.score(a,PARTIAL);self.score(b)
        result=self.p.compare(self.h,a.id,b.id)
        self.assertEqual(result["kind"],"model_labels")
        self.assertEqual(result["score_delta_second_minus_first"],{"correctness":1,"relevance":1,"completeness":1})
        self.assertEqual(result["reported_token_delta_second_minus_first"],0)
        self.assertFalse(result["causal_effect_established"])

    def test_pair_unrated_no_grade_delta(self):
        a=self.task("a");b=self.task("b")
        self.assertIsNone(self.p.compare(self.h,a.id,b.id)["score_delta_second_minus_first"])

    def test_pair_mismatched_inputs_permissions_and_self(self):
        a=self.task()
        for b in (a,self.task("b",description="Different"),self.task("b",permission="analyze")):
            with self.assertRaises(ValueError):self.p.compare(self.h,a.id,b.id)

    def test_pair_different_settings_rejected(self):
        a=self.task()
        self.models["other"]=OllamaModel("nemotron-3-nano:4b",context_window=2048)
        self.runtime();b=self.task("b")
        with self.assertRaises(ValueError):self.p.compare(self.h,a.id,b.id)

    def test_pair_legacy_identity_rejected(self):
        a=self.task();b=self.task("b")
        self.db("DELETE FROM model_execution_metrics")
        with self.assertRaises(ValueError):self.p.compare(self.h,a.id,b.id)

    def test_repeat_same_agent(self):
        a=self.task();b=self.task()
        self.assertEqual(self.p.compare(self.h,a.id,b.id)["kind"],"repeat")

    def matched(self,n,*,duplicate=False,contrary=False):
        for i in range(n):
            desc="Repeat" if duplicate else f"Synthetic question {i}"
            a=self.task("a",desc);b=self.task("b",desc)
            self.score(a,GOOD if contrary and i==0 else PARTIAL)
            self.score(b,PARTIAL if contrary and i==0 else GOOD)

    def test_three_distinct_inputs_candidate_only(self):
        self.matched(3)
        candidates=self.p.summary(self.h)["routing_review_candidates"]
        self.assertEqual(len(candidates),1)
        self.assertEqual(candidates[0]["candidate_label"],"nemotron-3-nano:4b")
        self.assertEqual(candidates[0]["matched_distinct_inputs"],3)
        self.assertTrue(candidates[0]["review_required"])
        self.assertEqual(self.r._router.configuration()["assignments"],{"a":"local","b":"other"})

    def test_repeated_input_and_small_sample_no_candidate(self):
        self.matched(4,duplicate=True);self.matched(1)
        self.assertEqual(self.p.summary(self.h)["routing_review_candidates"],[])

    def test_latest_unreviewed_repeat_not_replaced_by_older_score(self):
        self.matched(3)
        self.task("b","Synthetic question 0")
        self.assertEqual(self.p.summary(self.h)["routing_review_candidates"],[])

    def test_invalid_sample_suppresses_candidate(self):
        self.matched(3)
        t=self.task("a","An invalid sample")
        self.db("DELETE FROM task_events WHERE task_id=? AND action='approve'",(t.id,))
        value=self.p.summary(self.h)
        self.assertEqual(value["invalid_samples"],1)
        self.assertEqual(value["routing_review_candidates"],[])

    def test_mixed_quality_no_candidate(self):
        self.matched(3,contrary=True)
        self.assertEqual(self.p.summary(self.h)["routing_review_candidates"],[])

    def test_no_routing_preference_when_correctness_lower(self):
        for i in range(3):
            a=self.task("a",f"Case {i}");b=self.task("b",f"Case {i}")
            self.score(a,{"correctness":2,"relevance":0,"completeness":0})
            self.score(b,{"correctness":1,"relevance":2,"completeness":2})
        self.assertEqual(self.p.summary(self.h)["routing_review_candidates"],[])

    def test_learning_pair_same_agent_same_input(self):
        baseline=self.task(description="Compare supplied quotation")
        p=self.r.learning.propose(self.tokens["a"],baseline.id,"experience","personal","Quotation","Compare quote.","Check source",["Synthetic only"])
        e=self.r.evidence_ledger.register(self.h,baseline.id)
        e=self.r.evidence_ledger.review(self.h,e["record_id"],e["review_head"],"retain_reference","Reviewed",[])
        p=self.r.learning.review(self.h,p["proposal_id"],p["proposal_id"],"publish","Reviewed",e["record_id"],e["review_head"])
        assisted=self.task(description=baseline.description,complete=False)
        pack=self.r.learning_use.request(self.tokens["a"],assisted.id,[{"entry_id":p["proposal_id"],"review_head":p["review_head"]}])
        pack=self.r.learning_use.review(self.h,assisted.id,pack["review_head"],"approve","Reviewed")
        self.r.executor.run_with_learning(self.tokens["a"],assisted.id,pack["packet_id"])
        self.score(baseline,PARTIAL);self.score(assisted)
        result=self.p.compare(self.h,baseline.id,assisted.id)
        self.assertEqual(result["kind"],"learning_context")
        self.assertEqual(result["second"]["mode"],"reviewed_references")
        self.assertEqual(self.p.summary(self.h)["learning_comparisons"][0]["matched_distinct_inputs"],1)
        self.assertEqual(self.p.summary(self.h)["learning_comparisons"][0]["mean_rubric_total_delta"],3)
        self.assertEqual(self.p.summary(self.h)["routing_review_candidates"],[])

    def test_backup_restore_reviews(self):
        t=self.task();self.score(t)
        dest=Path(self.folder.name)/"restored.db";snapshot_database(self.path,dest)
        self.runtime(path=dest)
        self.assertEqual(self.p.read(self.h,t.id)["task"]["scores"],GOOD)

    def test_summary_bound(self):
        for i in range(102):self.task(description=f"Case {i}")
        s=self.p.summary(self.h)
        self.assertEqual(len(s["tasks"]),100)
        self.assertTrue(s["sample_truncated"])

    def test_concurrent_review_one_winner(self):
        t=self.task()
        def score(_):
            try:self.p.review(self.h,t.id,None,GOOD,"review");return "success"
            except RuntimeError:return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(score,range(2))),["conflict","success"])

    def test_performance_permissions_not_delegable(self):
        with self.assertRaises(PermissionError):self.r.gateway.submit(self.tokens["lead"],"a","performance.review","no")

    def test_interruption_metrics_retained(self):
        t=self.task(complete=False)
        self.r.gateway._start_execution(self.tokens["a"],t.id)
        self.r.budget.reserve("a","local",25,task_id=t.id,execution_metadata=describe_adapter(self.models["local"],None))
        self.r.executor.recover(self.h,t.id)
        s=self.p.read(self.h,t.id)["task"]
        self.assertEqual(s["usage"]["state"],"interrupted")
        self.assertIsNone(s["usage"]["adapter_elapsed_ms"])

    def test_http_routes_strict_fields_and_denials(self):
        a=self.task();b=self.task("b")
        with create_server(self.r) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            def post(path,data,token):
                conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)
                try:
                    conn.request("POST",path,json.dumps(data),{"Content-Type":"application/json","Authorization":"Bearer "+token})
                    res=conn.getresponse();return res.status,json.loads(res.read())
                finally:conn.close()
            try:
                self.assertEqual(post("/performance/summary",{},self.tokens["a"])[0],403)
                self.assertEqual(post("/performance/review",{"task_id":a.id,"expected_head":None,"scores":GOOD,"note":"review","extra":1},self.h)[0],400)
                self.assertEqual(post("/performance/review",{"task_id":a.id,"expected_head":None,"scores":GOOD,"note":"review"},self.h)[0],200)
                self.assertEqual(post("/performance/read",{"task_id":a.id},self.h)[0],200)
                self.assertEqual(post("/performance/compare",{"first_task_id":a.id,"second_task_id":b.id},self.h)[0],200)
            finally:server.shutdown();thread.join()

    def test_metadata_transaction_rollback(self):
        ledger=BudgetLedger(Path(self.folder.name)/"ledger.db",100)
        rid=ledger.reserve("a","local",10,task_id="a"*32)
        with self.assertRaises(RuntimeError):ledger.settle(rid,5,elapsed_ms=3)
        self.assertEqual(ledger.remaining,90)
        self.assertEqual(ledger.recovery_status()["open_reservations"],1)
