from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import http.client
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from alumicitadel.backup import snapshot_database
from alumicitadel.core import Agent, Organization
from alumicitadel.host import build_host
from alumicitadel.local_api import create_server
from alumicitadel.models import MockModel
from alumicitadel.runtime import SecureRuntime
from alumicitadel.skills import SkillRegistry

PRIVATE = "synthetic private task body — do not copy"
NOTE = "Keep as a reference, not an established fact."


class EvidenceLedgerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"workspace.sqlite3"
        common = {"research","skill.verify_evidence","skill.rank_sources","skill.fetch_source","memory.read"}
        self.org = Organization([Agent("lead","Lead",permissions=common),
                                 Agent("worker","Worker","lead",common)])
        self.r = build_host(self.path,organization=self.org)
        self._sessions()

    def _sessions(self):
        p = self.r.provisioner
        self.lead,self.worker,self.human = p.issue_agent("lead"),p.issue_agent("worker"),p.issue_human("reviewer")
        self.ledger = self.r.evidence_ledger

    def task(self, permission="research", description=PRIVATE, *, complete=True):
        task = self.r.gateway.submit(self.lead,"worker",permission,description)
        if complete:
            self.r.gateway.transition(self.human,task.id,"approve")
            self.r.executor.run(self.worker,task.id)
        return task

    def record(self):
        return self.ledger.register(self.human,self.task().id)

    def review(self, value, decision="retain_reference", questions=None, note=NOTE):
        return self.ledger.review(self.human,value["record_id"],value["review_head"],decision,note,questions or [])

    def change_db(self,sql,params=()):
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute(sql,params)

    def test_no_automatic_registration_and_no_raw_bodies(self):
        task = self.task()
        self.assertEqual(self.ledger.list(self.human)["records"],[])
        data = self.ledger.register(self.human,task.id)
        record = data["record"]
        self.assertEqual(record["kind"],"task_result")
        self.assertEqual(record["sources"],[])
        self.assertEqual(data["decision"],"unreviewed")
        self.assertFalse(data["claims_verified"])
        self.assertFalse(data["source_authenticity_verified"])
        self.assertEqual(data["integrity_scope"],"record_review_chain_and_task_link")
        self.assertEqual(record["task"]["description_sha256"],hashlib.sha256(PRIVATE.encode()).hexdigest())
        self.assertEqual(record["task"]["result_sha256"],hashlib.sha256(b"Simulated response").hexdigest())
        self.assertNotIn(PRIVATE,json.dumps(data,ensure_ascii=False))
        self.assertNotIn("Simulated response",json.dumps(data))
        self.assertEqual([e["action"] for e in record["task"]["lifecycle"]],["submitted","approve","start","complete"])
        self.assertEqual(record["task"]["lifecycle"][1]["actor"],"reviewer")

    def test_registration_and_review_do_not_generate_or_write_memory(self):
        task=self.task()
        budget=self.r.budget.remaining
        before=self.r.memory.read(self.worker)
        value=self.ledger.register(self.human,task.id)
        self.review(value,questions=["Which primary source confirms this?"])
        self.assertEqual(self.r.budget.remaining,budget)
        self.assertEqual(self.r.memory.read(self.worker),before)
        self.assertEqual(self.r.gateway.get(self.lead,task.id).state,"completed")

    def test_idempotent_registration_after_review_and_restart(self):
        task=self.task()
        first=self.ledger.register(self.human,task.id)
        value=self.review(first,questions=["Still unknown"])
        self.r=build_host(self.path,organization=self.org)
        self._sessions()
        self.assertEqual(self.ledger.register(self.human,task.id),value)
        self.assertEqual(self.ledger.read(self.human,first["record_id"]),value)
        self.assertEqual(len(self.ledger.list(self.human)["records"]),1)

    def test_immutable_review_history_and_stale_write(self):
        first=self.record()
        retained=self.review(first,questions=["Open question"])
        excluded=self.review(retained,"exclude",note="New contradictory evidence")
        self.assertEqual(excluded["decision"],"exclude")
        self.assertEqual([r["decision"] for r in excluded["reviews"]],["retain_reference","exclude"])
        self.assertEqual(excluded["reviews"][0]["previous_sha256"],first["record_id"])
        self.assertEqual(excluded["reviews"][1]["previous_sha256"],retained["review_head"])
        self.assertFalse(excluded["claims_verified"])
        with self.assertRaises(RuntimeError):
            self.review(retained,"needs_review")
        self.assertEqual(self.ledger.read(self.human,first["record_id"]),excluded)

    def test_pending_approved_failed_and_unknown_not_registerable(self):
        pending=self.task(complete=False)
        with self.assertRaises(ValueError):
            self.ledger.register(self.human,pending.id)
        self.r.gateway.transition(self.human,pending.id,"approve")
        with self.assertRaises(ValueError):
            self.ledger.register(self.human,pending.id)
        self.r.gateway._start_execution(self.worker,pending.id)
        self.r.gateway._manager.transition(pending.id,"worker","fail")
        with self.assertRaises(ValueError):
            self.ledger.register(self.human,pending.id)
        with self.assertRaises(RuntimeError):
            self.ledger.register(self.human,"0"*32)
        self.assertEqual(self.ledger.list(self.human)["records"],[])

    def test_denied_attempts_do_not_replace_independent_approval(self):
        task=self.task(complete=False)
        with self.assertRaises(PermissionError):
            self.r.executor.run(self.worker,task.id)
        self.r.gateway.transition(self.human,task.id,"approve")
        self.r.executor.run(self.worker,task.id)
        self.ledger.register(self.human,task.id)
        # Approval record removed: registration/read refuses even if task completed.
        self.change_db("DELETE FROM task_events WHERE task_id=? AND action='approve'",(task.id,))
        with self.assertRaises(ValueError):
            self.ledger.register(self.human,task.id)

    def test_reject_forged_approval_and_missing_timestamp(self):
        task=self.task()
        self.change_db("UPDATE task_events SET actor='worker' WHERE task_id=? AND action='approve'",(task.id,))
        with self.assertRaises(ValueError):
            self.ledger.register(self.human,task.id)
        self.change_db("UPDATE task_events SET actor='reviewer',created_utc=NULL WHERE task_id=? AND action='approve'",(task.id,))
        with self.assertRaises(ValueError):
            self.ledger.register(self.human,task.id)

    def test_participants_and_bad_tokens_denied(self):
        value=self.record()
        for token in (self.lead,self.worker,"invalid"):
            for action,args in [
                (self.ledger.list,()),(self.ledger.read,(value["record_id"],)),
                (self.ledger.register,(value["record"]["task"]["task_id"],)),
                (self.ledger.review,(value["record_id"],value["review_head"],"exclude",NOTE,[]))]:
                with self.subTest(action=action.__name__),self.assertRaises(PermissionError):
                    action(token,*args)

    def test_even_explicit_agent_grants_do_not_authorize_human_operations(self):
        runtime=SecureRuntime(self.org,self.path.parent/"custom.sqlite3",
            {"lead":{"task.read","evidence.read","evidence.register","evidence.review"}},
            {"reviewer"},models={"mock":MockModel()},assignments={"worker":"mock"})
        token=runtime.provisioner.issue_agent("lead")
        with self.assertRaises(PermissionError):
            runtime.evidence_ledger.list(token)

    def test_review_validation_and_bounded_history(self):
        value=self.record()
        for decision,note,questions in [("approved",NOTE,[]),("exclude"," ",[]),
                 ("exclude","é"*513,[]),("exclude",NOTE,["q"]*9),("exclude",NOTE,[1]),
                 ("exclude",NOTE,["x"*257])]:
            with self.subTest(decision=decision,note=note[:10]),self.assertRaises(ValueError):
                self.ledger.review(self.human,value["record_id"],value["review_head"],decision,note,questions)
        for _ in range(16):
            value=self.review(value,"needs_review")
        self.assertEqual(value["review_count"],16)
        with self.assertRaises(RuntimeError):
            self.review(value)

    def test_literal_source_provenance_recomputed_no_quote_or_text(self):
        source="This is a synthetic source. Private quotation."
        desc=json.dumps({"sources":[{"id":"s1","text":source,"origin":"operator supplied"}],
                         "evidence":[{"source_id":"s1","quote":"Private quotation."}]})
        value=self.ledger.register(self.human,self.task("skill.verify_evidence",desc).id)
        self.assertEqual(value["record"]["kind"],"literal_match_report")
        self.assertEqual(value["record"]["sources"][0]["sha256"],hashlib.sha256(source.encode()).hexdigest())
        self.assertNotIn("Private quotation.",json.dumps(value))
        self.assertFalse(value["claims_verified"])

    def test_rank_source_manifest_and_generic_model_output_not_source(self):
        desc=json.dumps({"query":"example","sources":[{"id":"s","text":"example source"}]})
        value=self.ledger.register(self.human,self.task("skill.rank_sources",desc).id)
        self.assertEqual(value["record"]["kind"],"source_ranking_report")
        self.assertEqual(value["record"]["sources"][0]["id"],"s")
        generic=self.record()
        self.assertEqual(generic["record"]["kind"],"task_result")
        self.assertEqual(generic["record"]["sources"],[])

    def test_custom_spoofed_report_rejected(self):
        common={"skill.verify_evidence"}
        org=Organization([Agent("lead","Lead",permissions=common),Agent("worker","Worker","lead",common)])
        runtime=SecureRuntime(org,self.path.parent/"spoof.db",{
            "lead":{"task.submit"},"worker":{"task.execute",*common},
            "reviewer":{"task.approve","task.read","evidence.read","evidence.register"}},
            {"reviewer"},models={"mock":MockModel()},assignments={"worker":"mock"},
            skills=SkillRegistry({"skill.verify_evidence":lambda _: '{"sources":[],"claims_verified":true}'}))
        p=runtime.provisioner
        lead,worker,human=p.issue_agent("lead"),p.issue_agent("worker"),p.issue_human("reviewer")
        task=runtime.gateway.submit(lead,"worker","skill.verify_evidence",
            json.dumps({"sources":[{"id":"s","text":"sample"}],"evidence":[{"source_id":"s","quote":"sample"}]}))
        runtime.gateway.transition(human,task.id,"approve")
        runtime.executor.run(worker,task.id)
        with self.assertRaises(ValueError):
            runtime.evidence_ledger.register(human,task.id)

    def test_capture_report_validated_without_refetch(self):
        text="Synthetic captured content"
        url="https://example.com/"
        report={"origin":url,"captured_utc":"2027-01-01T12:00:00+00:00","media_type":"text/plain",
                "raw_sha256":"a"*64,"text_sha256":hashlib.sha256(text.encode()).hexdigest(),
                "text":text,"truncated":False,"requires_human_review":True,"claims_verified":False,
                "source_authenticity_verified":False}
        # A deliberately synthetic transport response, not a live network test.
        with patch("alumicitadel.research.SourceFetcher.capture",return_value=json.dumps(report)) as capture:
            self.r=build_host(self.path,organization=self.org,research_urls=(url,))
            self._sessions()
            value=self.ledger.register(self.human,self.task("skill.fetch_source",url).id)
            self.assertEqual(capture.call_count,1)
            self.ledger.read(self.human,value["record_id"])
            self.assertEqual(capture.call_count,1)
            self.assertEqual(value["record"]["kind"],"source_capture_report")
            self.assertNotIn(text,json.dumps(value))
            self.assertFalse(value["source_authenticity_verified"])

    def test_capture_mismatch_refused(self):
        url="https://example.com/"
        report={"origin":url,"captured_utc":"2027-01-01T12:00:00+00:00","media_type":"text/plain",
                "raw_sha256":"a"*64,"text_sha256":"b"*64,"text":"wrong","truncated":False,
                "requires_human_review":True,"claims_verified":False,"source_authenticity_verified":False}
        with patch("alumicitadel.research.SourceFetcher.capture",return_value=json.dumps(report)):
            self.r=build_host(self.path,organization=self.org,research_urls=(url,))
            self._sessions()
            task=self.task("skill.fetch_source",url)
            with self.assertRaises(ValueError):
                self.ledger.register(self.human,task.id)

    def test_changed_task_detected_on_read_review_and_registration(self):
        value=self.record()
        task_id=value["record"]["task"]["task_id"]
        self.change_db("UPDATE tasks SET body=json_set(body,'$.result','tampered') WHERE id=?",(task_id,))
        with self.assertRaises(ValueError):
            self.ledger.read(self.human,value["record_id"])
        with self.assertRaises(ValueError):
            self.review(value)
        with self.assertRaises(ValueError):
            self.ledger.register(self.human,task_id)
        # Index explicitly does not claim to check task content.
        self.assertEqual(self.ledger.list(self.human)["integrity_scope"],"record_and_review_chain_only")

    def test_changed_record_detected_on_list_and_detail(self):
        value=self.record()
        self.change_db("UPDATE evidence_records SET body=json_set(body,'$.kind','tampered')")
        with self.assertRaises(ValueError):
            self.ledger.list(self.human)
        with self.assertRaises(ValueError):
            self.ledger.read(self.human,value["record_id"])

    def test_deleted_or_changed_review_detected(self):
        value=self.review(self.record())
        self.change_db("UPDATE evidence_reviews SET body=json_set(body,'$.note','tampered')")
        with self.assertRaises(ValueError):
            self.ledger.read(self.human,value["record_id"])
        self.change_db("DELETE FROM evidence_reviews")
        with self.assertRaises(ValueError):
            self.ledger.read(self.human,value["record_id"])

    def test_review_anchor_detects_changed_head(self):
        value=self.review(self.record())
        self.change_db("UPDATE evidence_records SET review_head=?",("b"*64,))
        with self.assertRaises(ValueError):
            self.ledger.read(self.human,value["record_id"])

    def test_concurrent_registration_deduplicated(self):
        task=self.task()
        with ThreadPoolExecutor(max_workers=2) as pool:
            values=list(pool.map(lambda _:self.ledger.register(self.human,task.id),range(2)))
        self.assertEqual(values[0],values[1])
        self.assertEqual(len(self.ledger.list(self.human)["records"]),1)

    def test_concurrent_review_only_one_head_wins(self):
        value=self.record()
        def update(decision):
            try:
                return self.review(value,decision)["decision"]
            except RuntimeError:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(update,["retain_reference","exclude"]))
        self.assertEqual(outcomes.count("conflict"),1)
        self.assertEqual(self.ledger.read(self.human,value["record_id"])["review_count"],1)

    def test_pagination_no_duplicate_and_no_detail_body(self):
        records=[self.record() for _ in range(3)]
        one=self.ledger.list(self.human,limit=2)
        two=self.ledger.list(self.human,limit=2,before=one["next_before"])
        self.assertEqual([r["record_id"] for r in one["records"]+two["records"]],
                         [r["record_id"] for r in reversed(records)])
        self.assertIsNone(two["next_before"])
        self.assertNotIn("lifecycle",json.dumps(one))
        self.assertNotIn("sources",json.dumps(one))
        for limit,before in [(26,None),(True,None),(1,-1),(1,2**63),(1,True)]:
            with self.assertRaises(ValueError):
                self.ledger.list(self.human,limit,before)

    def test_backup_restore_and_legacy_empty_schema(self):
        value=self.review(self.record())
        backup=self.path.parent/"snapshot.sqlite3"
        digest=snapshot_database(self.path,backup)["sha256"]
        restored=self.path.parent/"restored.sqlite3"
        snapshot_database(backup,restored,expected_sha256=digest)
        r=build_host(restored,organization=self.org)
        human=r.provisioner.issue_human("reviewer")
        self.assertEqual(r.evidence_ledger.read(human,value["record_id"]),value)
        # Simulate the prior schema with additive migration; leave tasks intact.
        self.change_db("DROP TABLE evidence_reviews")
        self.change_db("DROP TABLE evidence_records")
        self.r=build_host(self.path,organization=self.org)
        self._sessions()
        self.assertEqual(self.ledger.list(self.human)["records"],[])
        self.ledger.register(self.human,value["record"]["task"]["task_id"])

    def test_http_routes_schema_and_auth(self):
        task=self.task()
        with create_server(self.r) as server:
            thread=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":0.01},daemon=True)
            thread.start()
            def call(path,token,body):
                with closing(http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)) as conn:
                    conn.request("POST",path,body=json.dumps(body),headers={"Content-Type":"application/json",
                        "Authorization":"Bearer "+token})
                    response=conn.getresponse()
                    return response.status,json.loads(response.read())
            try:
                status,body=call("/evidence/register",self.human,{"task_id":task.id})
                self.assertEqual(status,200)
                value=body["data"]
                self.assertEqual(call("/evidence/read",self.worker,{"record_id":value["record_id"]})[0],403)
                self.assertEqual(call("/evidence/list",self.human,{"limit":25,"before":None,"extra":True})[0],400)
                review={"record_id":value["record_id"],"expected_head":value["review_head"],
                        "decision":"retain_reference","note":NOTE,"open_questions":[]}
                self.assertEqual(call("/evidence/review",self.human,review)[0],200)
                self.assertEqual(call("/evidence/review",self.human,review)[0],409)
                self.assertEqual(call("/evidence/list",self.human,{"limit":25,"before":None})[0],200)
            finally:
                server.shutdown()
                thread.join(2)
