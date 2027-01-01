from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import http.client
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest

from alumicitadel.backup import snapshot_database
from alumicitadel.core import Agent, Organization
from alumicitadel.host import build_host
from alumicitadel.local_api import create_server
from alumicitadel.models import MockModel
from alumicitadel.runtime import SecureRuntime

PRIVATE_NOTE = "Private human review note, do not disclose to agents."
CONTENT = "Always compare supplied text with the original before relying on a quotation."
LIMIT = "Synthetic exercise, not a general finding."


class LearningTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/"journal.sqlite3"
        common={"research","memory.read","learning.read","learning.propose"}
        self.org=Organization([Agent("lead","Lead",permissions=common|{"plan.manage"}),
                               Agent("worker","Worker","lead",common),
                               Agent("peer","Peer","lead",common),
                               Agent("outsider","No learning grant","lead",{"research"})])
        self.r=build_host(self.path,organization=self.org)
        self.sessions()

    def sessions(self):
        p=self.r.provisioner
        self.lead,self.worker,self.peer,self.outsider,self.human=(p.issue_agent("lead"),p.issue_agent("worker"),
            p.issue_agent("peer"),p.issue_agent("outsider"),p.issue_human("reviewer"))
        self.learning=self.r.learning
        self.evidence=self.r.evidence_ledger

    def task(self, recipient="worker", complete=True):
        task=self.r.gateway.submit(self.lead,recipient,"research","Synthetic private task body")
        if complete:
            self.r.gateway.transition(self.human,task.id,"approve")
            self.r.executor.run({"worker":self.worker,"peer":self.peer,"outsider":self.outsider}[recipient],task.id)
        return task

    def propose(self, task=None, token=None, **kwargs):
        data={"task_id":(task or self.task()).id,"kind":"experience","scope":"personal",
              "title":"Synthetic lesson","content":CONTENT,"rationale":"Review compare result",
              "limitations":[LIMIT]}
        data.update(kwargs)
        return self.learning.propose(token or self.worker,**data)

    def retain(self, task_id):
        evidence=self.evidence.register(self.human,task_id)
        return self.evidence.review(self.human,evidence["record_id"],evidence["review_head"],
                                    "retain_reference","Inspected synthetic result",[])

    def reviewer_view(self, value):
        return self.learning.read(self.human,value["proposal_id"])

    def review(self,value,decision="publish",ev=None,note=PRIVATE_NOTE):
        full=self.reviewer_view(value)
        if decision=="publish":
            ev=ev or full["candidate_evidence"]
            return self.learning.review(self.human,full["proposal_id"],full["review_head"],decision,note,
                                        ev["record_id"],ev["review_head"])
        return self.learning.review(self.human,full["proposal_id"],full["review_head"],decision,note,None,None)

    def publish(self, scope="personal", kind="experience", **kw):
        task=self.task()
        value=self.propose(task,scope=scope,kind=kind,**kw)
        self.retain(task.id)
        return self.review(value)

    def change(self,sql,params=()):
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute(sql,params)

    def test_proposal_no_model_or_memory_writes_and_no_auto_publication(self):
        task=self.task()
        budget=self.r.budget.remaining
        memory=self.r.memory.read(self.worker)
        value=self.propose(task)
        self.assertEqual(value["state"],"pending")
        self.assertEqual(self.learning.journal(self.worker)["entries"],[])
        self.assertEqual(self.r.memory.read(self.worker),memory)
        self.assertEqual(self.r.budget.remaining,budget)
        self.assertNotIn("Synthetic private task body",json.dumps(value))
        self.assertFalse(value["claims_verified"])
        self.assertFalse(value["automatic_context_injection"])

    def test_require_completed_independently_approved_task(self):
        task=self.task(complete=False)
        with self.assertRaises(ValueError):
            self.propose(task)
        self.r.gateway.transition(self.human,task.id,"approve")
        with self.assertRaises(ValueError):
            self.propose(task)
        self.r.executor.run(self.worker,task.id)
        self.change("DELETE FROM task_events WHERE task_id=? AND action='approve'",(task.id,))
        with self.assertRaises(ValueError):
            self.propose(task)

    def test_nonparticipant_and_ungranted_agent_denied(self):
        task=self.task()
        with self.assertRaises(PermissionError):self.propose(task,self.peer)
        with self.assertRaises(PermissionError):self.propose(task,self.outsider)
        for action in (self.learning.proposals,self.learning.journal):
            with self.assertRaises(PermissionError):action(self.outsider)
        with self.assertRaises(PermissionError):self.propose(task,self.human)

    def test_agents_cannot_review_even_with_explicit_runtime_grants(self):
        value=self.propose()
        reviewer=self.reviewer_view(value)
        with self.assertRaises(PermissionError):
            self.learning.review(self.worker,value["proposal_id"],reviewer["review_head"],"reject",PRIVATE_NOTE,None,None)
        p={"task.read","learning.read","learning.review","learning.publish","learning.publish_shared"}
        rt=SecureRuntime(self.org,self.path,{"worker":p},{"reviewer"},models={"mock":MockModel()},assignments={"worker":"mock"})
        token=rt.provisioner.issue_agent("worker")
        with self.assertRaises(PermissionError):
            rt.learning.review(token,value["proposal_id"],reviewer["review_head"],"reject",PRIVATE_NOTE,None,None)

    def test_agent_needs_organization_grant_not_only_runtime_policy(self):
        runtime=SecureRuntime(self.org,self.path,{"outsider":{"task.read","learning.read","learning.propose"}},
                     {"reviewer"},models={"mock":MockModel()},assignments={"outsider":"mock"})
        token=runtime.provisioner.issue_agent("outsider")
        with self.assertRaises(PermissionError):
            runtime.learning.journal(token)

    def test_pending_shared_proposal_private_until_publication(self):
        task=self.task()
        value=self.propose(task,scope="shared",kind="decision")
        self.assertEqual(self.learning.proposals(self.peer)["proposals"],[])
        with self.assertRaises(PermissionError):
            self.learning.read(self.peer,value["proposal_id"])
        self.assertEqual(self.learning.journal(self.peer)["entries"],[])
        self.retain(task.id)
        self.assertEqual(self.learning.journal(self.peer)["entries"],[])
        published=self.review(value)
        self.assertEqual(published["state"],"published")
        journal=self.learning.journal(self.peer)["entries"]
        self.assertEqual([e["kind"] for e in journal],["decision"])
        self.assertEqual(journal[0]["content"],CONTENT)
        dump=json.dumps(journal)
        self.assertNotIn(PRIVATE_NOTE,dump)
        self.assertNotIn(task.id,dump)
        self.assertNotIn(published["candidate_evidence"]["record_id"],dump)
        self.assertNotIn("author",journal[0])
        self.assertFalse(journal[0]["claims_verified"])
        with self.assertRaises(PermissionError):
            self.learning.read(self.peer,value["proposal_id"])

    def test_personal_entry_scoped_and_private_review_note(self):
        value=self.publish()
        self.assertEqual(len(self.learning.journal(self.worker)["entries"]),1)
        self.assertEqual(self.learning.journal(self.lead)["entries"],[])
        self.assertEqual(self.learning.journal(self.peer)["entries"],[])
        author_view=self.learning.read(self.worker,value["proposal_id"])
        self.assertEqual(author_view["state"],"published")
        self.assertNotIn(PRIVATE_NOTE,json.dumps(author_view))
        self.assertNotIn("reviews",author_view)
        self.assertNotIn("candidate_evidence",author_view)
        self.assertTrue(self.reviewer_view(value)["reviews"])

    def test_shared_publication_requires_distinct_reviewer_grant(self):
        task=self.task()
        value=self.propose(task,scope="shared")
        ev=self.retain(task.id)
        full=self.reviewer_view(value)
        runtime=SecureRuntime(self.org,self.path,{"reviewer":{"task.read","learning.read","learning.review",
                        "learning.publish","evidence.read"}},
                        {"reviewer"},models={"mock":MockModel()},assignments={"worker":"mock"})
        token=runtime.provisioner.issue_human("reviewer")
        with self.assertRaises(PermissionError):
            runtime.learning.review(token,value["proposal_id"],full["review_head"],"publish",PRIVATE_NOTE,
                                    ev["record_id"],ev["review_head"])
        self.assertEqual(self.learning.read(self.worker,value["proposal_id"])["state"],"pending")

    def test_publication_requires_retained_exact_same_task_evidence(self):
        task=self.task()
        value=self.propose(task)
        full=self.reviewer_view(value)
        wrong=self.retain(self.task().id)
        with self.assertRaises(RuntimeError):
            self.learning.review(self.human,value["proposal_id"],full["review_head"],"publish",PRIVATE_NOTE,
                                  wrong["record_id"],wrong["review_head"])
        evidence=self.evidence.register(self.human,task.id)
        with self.assertRaises(RuntimeError):
            self.learning.review(self.human,value["proposal_id"],full["review_head"],"publish",PRIVATE_NOTE,
                                  evidence["record_id"],evidence["review_head"])
        retained=self.evidence.review(self.human,evidence["record_id"],evidence["review_head"],
                                     "retain_reference","Reviewed",[])
        with self.assertRaises(RuntimeError):
            self.learning.review(self.human,value["proposal_id"],full["review_head"],"publish",PRIVATE_NOTE,
                                  evidence["record_id"],evidence["review_head"])
        self.assertEqual(self.review(value,ev=retained)["state"],"published")

    def test_changed_evidence_head_suspends_until_new_review(self):
        value=self.publish("shared")
        ev=value["candidate_evidence"]
        excluded=self.evidence.review(self.human,ev["record_id"],ev["review_head"],"exclude","Contradiction",[])
        self.assertEqual(self.learning.journal(self.peer)["entries"],[])
        self.assertEqual(self.learning.read(self.worker,value["proposal_id"])["state"],"suspended")
        retained=self.evidence.review(self.human,ev["record_id"],excluded["review_head"],"retain_reference","Reassessed",[])
        self.assertEqual(self.learning.journal(self.peer)["entries"],[])
        self.assertEqual(self.review(value,ev=retained)["state"],"published")
        self.assertEqual(len(self.learning.journal(self.peer)["entries"]),1)

    def test_changed_task_or_evidence_integrity_suppresses_publication(self):
        value=self.publish("shared")
        task_id=value["proposal"]["task"]["task_id"]
        self.change("UPDATE tasks SET body=json_set(body,'$.result','tampered') WHERE id=?",(task_id,))
        self.assertEqual(self.learning.journal(self.peer)["entries"],[])
        self.assertEqual(self.learning.read(self.worker,value["proposal_id"])["state"],"suspended")
        # A human may still revoke a suspended publication, even if evidence is unavailable.
        self.assertEqual(self.review(value,"revoke")["state"],"revoked")

    def test_changed_evidence_record_suppresses_publication(self):
        value=self.publish("shared")
        self.change("UPDATE evidence_records SET body=json_set(body,'$.kind','tampered')")
        self.assertEqual(self.learning.journal(self.peer)["entries"],[])
        self.assertEqual(self.learning.read(self.worker,value["proposal_id"])["state"],"suspended")

    def test_rejection_revision_revocation_are_append_only(self):
        task=self.task()
        proposal=self.propose(task)
        with self.assertRaises(ValueError):self.review(proposal,"revoke")
        revised=self.review(proposal,"needs_revision")
        self.assertEqual(revised["state"],"needs_revision")
        rejected=self.review(revised,"reject")
        self.assertEqual(rejected["state"],"rejected")
        self.retain(task.id)
        published=self.review(rejected)
        revoked=self.review(published,"revoke")
        self.assertEqual([r["decision"] for r in revoked["reviews"]],["needs_revision","reject","publish","revoke"])
        self.assertEqual(self.learning.journal(self.worker)["entries"],[])

    def test_stale_and_concurrent_reviews(self):
        task=self.task()
        value=self.propose(task)
        ev=self.retain(task.id)
        full=self.reviewer_view(value)
        def attempt(decision):
            try:
                return self.learning.review(self.human,value["proposal_id"],full["review_head"],decision,PRIVATE_NOTE,
                      ev["record_id"] if decision=="publish" else None,ev["review_head"] if decision=="publish" else None)["state"]
            except RuntimeError:return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(attempt,["publish","reject"]))
        self.assertEqual(outcomes.count("conflict"),1)
        self.assertEqual(self.reviewer_view(value)["review_count"],1)
        with self.assertRaises(RuntimeError):
            self.learning.review(self.human,value["proposal_id"],full["review_head"],"reject",PRIVATE_NOTE,None,None)

    def test_exact_proposal_retry_deduplicates_concurrently_and_restart(self):
        task=self.task()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:self.propose(task),range(2)))
        self.assertEqual(results[0],results[1])
        self.r=build_host(self.path,organization=self.org)
        self.sessions()
        self.assertEqual(self.propose(task),results[0])
        self.assertEqual(len(self.learning.proposals(self.worker)["proposals"]),1)

    def test_bounds_and_proposal_limit(self):
        task=self.task()
        for kwargs in ({"kind":"policy"},{"scope":"all"},{"title":"é"*65},{"content":" "},
                       {"rationale":" "},{"limitations":[]},{"limitations":["x"]*9},{"limitations":["é"*129]}):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):self.propose(task,**kwargs)
        for i in range(8):self.propose(task,title="Lesson "+str(i))
        with self.assertRaises(RuntimeError):self.propose(task,title="Ninth")
        self.assertEqual(len(self.learning.proposals(self.worker)["proposals"]),8)

    def test_review_bounds_last_slot_reserved_against_unrevokeable_publication(self):
        task=self.task()
        value=self.propose(task)
        self.retain(task.id)
        for _ in range(14):value=self.review(value,"needs_revision")
        value=self.review(value)
        with self.assertRaises(RuntimeError):self.review(value)
        revoked=self.review(value,"revoke")
        self.assertEqual(revoked["review_count"],16)
        with self.assertRaises(RuntimeError):self.review(revoked,"reject")

    def test_journal_pagination_skips_stale_candidates_with_cursor(self):
        older=self.publish("shared",title="Older lesson")
        newer=self.publish("shared",title="Newer lesson")
        ev=newer["candidate_evidence"]
        self.evidence.review(self.human,ev["record_id"],ev["review_head"],"exclude","Changed",[])
        page=self.learning.journal(self.peer,limit=1)
        self.assertEqual(page["entries"],[])
        self.assertIsNotNone(page["next_before"])
        page=self.learning.journal(self.peer,limit=1,before=page["next_before"])
        self.assertEqual(page["entries"][0]["entry_id"],older["proposal_id"])
        self.assertIsNone(page["next_before"])

    def test_proposal_corruption_detected(self):
        value=self.publish()
        self.change("UPDATE learning_proposals SET body=json_set(body,'$.title','tampered')")
        with self.assertRaises(ValueError):self.learning.journal(self.worker)
        with self.assertRaises(ValueError):self.learning.read(self.human,value["proposal_id"])

    def test_denormalized_privacy_scope_corruption_detected(self):
        self.publish("personal")
        self.change("UPDATE learning_proposals SET scope='shared'")
        with self.assertRaises(ValueError):self.learning.journal(self.peer)

    def test_review_corruption_and_deleted_tail_detected(self):
        value=self.publish()
        self.change("UPDATE learning_reviews SET body=json_set(body,'$.note','tampered')")
        with self.assertRaises(ValueError):self.learning.read(self.human,value["proposal_id"])
        self.change("DELETE FROM learning_reviews")
        with self.assertRaises(ValueError):self.learning.journal(self.worker)

    def test_learning_controls_not_delegable_or_executable_as_tasks(self):
        with self.assertRaises(PermissionError):
            self.r.gateway.submit(self.lead,"worker","learning.propose","Do not execute")
        options=self.r.planning.options(self.lead)
        self.assertNotIn("learning.propose",json.dumps(options))
        task=self.r.gateway._manager.submit("lead","worker","learning.read","Legacy control task")
        self.r.gateway.transition(self.human,task.id,"approve")
        with self.assertRaises(PermissionError):self.r.executor.run(self.worker,task.id)

    def test_publication_no_model_or_regular_memory_write(self):
        task=self.task()
        before=self.r.memory.read(self.worker)
        budget=self.r.budget.remaining
        value=self.propose(task)
        self.retain(task.id)
        self.review(value)
        self.assertEqual(self.r.memory.read(self.worker),before)
        self.assertEqual(self.r.budget.remaining,budget)
        self.assertEqual(self.r.gateway.get(self.worker,task.id).state,"completed")

    def test_backup_restore_and_additive_migration(self):
        value=self.publish("shared")
        snapshot=self.path.parent/"backup.sqlite3"
        manifest=snapshot_database(self.path,snapshot)
        restored=self.path.parent/"restored.sqlite3"
        snapshot_database(snapshot,restored,expected_sha256=manifest["sha256"])
        runtime=build_host(restored,organization=self.org)
        self.assertEqual(runtime.learning.read(runtime.provisioner.issue_human("reviewer"),value["proposal_id"]),value)
        self.assertEqual(len(runtime.learning.journal(runtime.provisioner.issue_agent("peer"))["entries"]),1)
        self.change("DROP TABLE learning_reviews")
        self.change("DROP TABLE learning_proposals")
        self.r=build_host(self.path,organization=self.org)
        self.sessions()
        self.assertEqual(self.learning.proposals(self.human)["proposals"],[])
        self.assertIsNotNone(self.evidence.read(self.human,value["candidate_evidence"]["record_id"]))

    def test_http_permissions_and_schema(self):
        value=self.publish()
        with create_server(self.r) as server:
            thread=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":0.01},daemon=True)
            thread.start()
            def call(path,token,body):
                with closing(http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)) as conn:
                    conn.request("POST",path,body=json.dumps(body),headers={"Content-Type":"application/json","Authorization":"Bearer "+token})
                    response=conn.getresponse()
                    return response.status,json.loads(response.read())
            try:
                self.assertEqual(call("/learning/read",self.peer,{"proposal_id":value["proposal_id"]})[0],403)
                self.assertEqual(call("/learning/journal",self.human,{"limit":25,"before":None})[0],403)
                self.assertEqual(call("/learning/journal",self.worker,{"limit":25,"before":None,"all":True})[0],400)
                self.assertEqual(len(call("/learning/journal",self.worker,{"limit":25,"before":None})[1]["data"]["entries"]),1)
                self.assertEqual(call("/learning/review",self.worker,{"proposal_id":value["proposal_id"],"expected_head":value["review_head"],
                    "decision":"revoke","note":PRIVATE_NOTE,"evidence_id":None,"evidence_head":None})[0],403)
            finally:
                server.shutdown()
                thread.join(2)
