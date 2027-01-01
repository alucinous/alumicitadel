import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from alumicitadel import Agent, Organization
from alumicitadel.budget import BudgetLedger
from alumicitadel.models import MockModel, ModelResponse, OllamaModel
from alumicitadel.runtime import SecureRuntime
from alumicitadel.task_store import TaskStore

class ReportedModel:
    def __init__(self, tokens=11):
        self.tokens = tokens
        self.calls = 0

    def generate_with_usage(self, prompt):
        self.calls += 1
        return ModelResponse("test output", self.tokens)

class BrokenModel:
    def generate(self, prompt):
        raise RuntimeError("model failed")

class IntegratedRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.db = Path(self.folder.name) / "runtime.db"
        self.org = Organization([
            Agent("lead", "Lead", permissions={"research","message","memory.read"}),
            Agent("worker", "Worker", "lead", {"research","message","memory.read"}),
            Agent("other", "Other", "lead", {"research","message","memory.read"}),
        ])
        self.grants = {
            "lead": {"task.submit","task.read","mail.send","mail.read","mail.ack","memory.read"},
            "worker": {"task.execute","task.read","mail.read","mail.ack","memory.read",
                       "task.start","task.complete","task.fail"},
            "other": {"task.execute","task.read","mail.read","mail.ack"},
            "human": {"task.approve","task.reject","task.read","memory.write"},
        }
        self.model = ReportedModel()

    def runtime(self, model=None, budget=1000):
        return SecureRuntime(self.org,self.db,self.grants,{"human"},
            models={"report": self.model if model is None else model, "mock": MockModel()},
            assignments={"worker":"report","other":"mock"},budget=budget)

    def tokens(self, r):
        p = r.provisioner
        return p.issue_agent("lead"), p.issue_agent("worker"), p.issue_agent("other"), p.issue_human("human")

    def approved(self, r, tokens, recipient="worker"):
        lead, worker, other, human = tokens
        task = r.gateway.submit(lead,recipient,"research","study")
        r.gateway.transition(human,task.id,"approve")
        return task

    def test_complete_result_and_usage_survive_restart(self):
        r = self.runtime()
        tokens = self.tokens(r)
        task = self.approved(r,tokens)
        self.assertEqual(r.executor.run(tokens[1],task.id),"test output")
        self.assertEqual(r.budget.remaining,989)
        r = self.runtime()
        lead, worker, other, human = self.tokens(r)
        result = r.gateway.get(lead,task.id)
        self.assertEqual((result.state,result.result),("completed","test output"))
        self.assertEqual(r.budget.summary(),[("worker","report",1,11,11)])
        self.assertEqual(r.budget.remaining,989)
        with self.assertRaises(PermissionError):
            r.gateway.get(other,task.id)
        self.assertEqual(TaskStore(self.db).read_events(task.id),
                         [("lead","submitted"),("human","approve"),("worker","start"),("worker","complete")])

    def test_no_inference_without_approval_or_for_other_agent(self):
        r = self.runtime()
        lead, worker, other, human = self.tokens(r)
        task = r.gateway.submit(lead,"worker","research","study")
        with self.assertRaises(PermissionError):
            r.executor.run(worker, task.id)
        with self.assertRaises(PermissionError):
            r.gateway.transition(worker,task.id,"approve")
        r.gateway.transition(human,task.id,"approve")
        with self.assertRaises(PermissionError):
            r.executor.run(other,task.id)
        self.assertEqual(self.model.calls,0)

    def test_manual_state_bypass_denied_even_with_legacy_grants(self):
        r = self.runtime()
        tokens = self.tokens(r)
        task = self.approved(r,tokens)
        for action in ("start","complete","fail"):
            with self.assertRaises(PermissionError):
                r.gateway.transition(tokens[1],task.id,action)
        self.assertEqual(r.gateway.get(tokens[1],task.id).state,"approved")

    def test_missing_execution_grant_denies_before_start(self):
        self.grants["worker"].remove("task.execute")
        r = self.runtime()
        tokens = self.tokens(r)
        task = self.approved(r,tokens)
        with self.assertRaises(PermissionError):
            r.executor.run(tokens[1],task.id)
        self.assertEqual(r.gateway.get(tokens[0],task.id).state,"approved")
        self.assertEqual(self.model.calls,0)

    def test_session_revoked_during_inference_host_finalizes(self):
        r = self.runtime()
        tokens = self.tokens(r)
        task = self.approved(r,tokens)
        def model(prompt):
            # Test only: revoke the actual session while trusted inference is running.
            r.provisioner._sessions.revoke(tokens[1])
            return ModelResponse("done",7)
        self.model.generate_with_usage = model
        self.assertEqual(r.executor.run(tokens[1],task.id),"done")
        self.assertEqual(r.gateway.get(tokens[0],task.id).state,"completed")

    def test_failure_keeps_reservation_and_does_not_retry(self):
        r = self.runtime(BrokenModel())
        tokens = self.tokens(r)
        task = self.approved(r,tokens)
        with self.assertRaises(RuntimeError):
            r.executor.run(tokens[1],task.id)
        self.assertEqual(r.gateway.get(tokens[0],task.id).state,"failed")
        self.assertEqual(r.budget.remaining,483)
        with self.assertRaises(PermissionError):
            r.executor.run(tokens[1],task.id)

    def test_route_selected_by_recipient(self):
        r = self.runtime()
        tokens = self.tokens(r)
        task = self.approved(r,tokens,"other")
        self.assertEqual(r.executor.run(tokens[2],task.id),"Simulated response")
        self.assertEqual(self.model.calls,0)

    def test_memory_policy_and_scoping(self):
        r = self.runtime()
        lead, worker, other, human = self.tokens(r)
        r.memory.write(human,"worker","private")
        r.memory.write(human,None,"shared")
        with self.assertRaises(PermissionError):
            r.memory.read(other)
        with self.assertRaises(PermissionError):
            r.memory.write(worker,None,"no")
        self.assertEqual(r.memory.read(lead),[(None,"shared")])
        self.assertEqual(r.memory.read(worker),[(None,"shared"),("worker","private")])
        self.grants["human"].remove("memory.write")
        r = self.runtime()
        with self.assertRaises(PermissionError):
            r.memory.write(self.tokens(r)[3],None,"no")

    def test_mail_redelivery_and_ack_isolation(self):
        r = self.runtime()
        lead, worker, other, human = self.tokens(r)
        message = r.mail.send(lead,"worker","hello")
        self.assertEqual(r.mail.peek(other),())
        with self.assertRaises(PermissionError):
            r.mail.acknowledge(other,message)
        with self.assertRaises(PermissionError):
            r.mail.receive(worker)
        with self.assertRaises(PermissionError):
            r.mail.send(worker,"lead","no grant")
        r = self.runtime()
        lead, worker, other, human = self.tokens(r)
        self.assertEqual(r.mail.peek(worker)[0].id,message)
        self.assertEqual(r.mail.peek(worker)[0].body,"hello")
        r.mail.acknowledge(worker,message)
        self.assertEqual(r.mail.peek(worker),())
        new_id = r.mail.send(lead,"worker","new")
        self.assertGreater(new_id,message)
        with self.assertRaises(PermissionError):
            r.mail.acknowledge(worker,message)

    def test_legacy_mail_migration(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE mail (id INTEGER PRIMARY KEY,sender TEXT,recipient TEXT,body TEXT)")
            db.execute("INSERT INTO mail VALUES (9,'lead','worker','legacy')")
        r = self.runtime()
        lead, worker, other, human = self.tokens(r)
        self.assertEqual(r.mail.peek(worker)[0].body,"legacy")
        r.mail.acknowledge(worker,9)
        self.assertGreater(r.mail.send(lead,"worker","new"),9)

    def test_concurrent_budget_reservation_is_atomic(self):
        ledger = BudgetLedger(self.db,1000)
        def reserve(_):
            try:
                BudgetLedger(self.db,1000).reserve("worker","model",600)
                return True
            except RuntimeError:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(reserve,range(2))),1)
        self.assertEqual(ledger.remaining,400)
        with self.assertRaises(ValueError):
            BudgetLedger(self.db,2000)

    def test_reported_overrun_blocks_future_calls(self):
        r = self.runtime(ReportedModel(1200))
        tokens = self.tokens(r)
        task = self.approved(r,tokens)
        r.executor.run(tokens[1],task.id)
        self.assertEqual(r.budget.remaining,0)
        next_task = self.approved(r,tokens)
        with self.assertRaises(RuntimeError):
            r.executor.run(tokens[1],next_task.id)
        self.assertEqual(r.gateway.get(tokens[0],next_task.id).state,"failed")

    def test_ollama_usage_parsing(self):
        with patch("alumicitadel.models.urllib.request.build_opener") as build:
            response = build.return_value.open.return_value.__enter__.return_value
            response.read.side_effect = [
                b'{"models":[{"name":"local"}]}',
                b'{"done":true,"response":"hello","prompt_eval_count":8,"eval_count":3}']
            self.assertEqual(OllamaModel("local").generate_with_usage("study"),ModelResponse("hello",11))
            response.read.side_effect = [
                b'{"models":[{"name":"local"}]}',
                b'{"done":true,"response":"hello","prompt_eval_count":true,"eval_count":3}']
            self.assertIsNone(OllamaModel("local").generate_with_usage("study").tokens)
