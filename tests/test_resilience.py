import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from alumicitadel.budget import BudgetLedger
from alumicitadel.leases import ExecutionBusy, ExecutionLeases
from alumicitadel.models import ModelResponse
from alumicitadel.resilience import resilience_check
from alumicitadel.runtime import SecureRuntime
from alumicitadel.core import Agent, Organization


class Adapter:
    def __init__(self):
        self.calls = 0

    def generate_with_usage(self, prompt):
        self.calls += 1
        return ModelResponse("Synthetic", 11)


class Embedder:
    model = "synthetic:local"

    def __init__(self):
        self.calls = 0

    def embed(self, texts):
        self.calls += 1
        return [[1, 0] for _ in texts], 7


class OperationalResilienceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "resilience.db"
        self.adapter = Adapter()
        self.embedder = Embedder()
        permissions = {"research", "memory.read", "memory.semantic"}
        self.org = Organization([Agent("lead", "Lead", permissions=permissions),
                                 Agent("worker", "Worker", "lead", permissions)])
        self.grants = {"lead": {"task.submit", "task.read"},
                       "worker": {"task.execute", "task.read", "memory.read", "memory.semantic"},
                       "human": {"task.approve", "task.read", "task.recover", "budget.read", "memory.write"}}

    def runtime(self):
        return SecureRuntime(self.org, self.db, self.grants, {"human"},
                             models={"local": self.adapter}, assignments={"worker": "local"},
                             min_available_ram_mib=256, semantic_embedder=self.embedder)

    def approved(self, r):
        lead, worker, human = (r.provisioner.issue_agent("lead"), r.provisioner.issue_agent("worker"),
                               r.provisioner.issue_human("human"))
        task = r.gateway.submit(lead, "worker", "research", "Synthetic task")
        r.gateway.transition(human, task.id, "approve")
        return task, worker, human

    def test_resilience_scenarios(self):
        result = resilience_check()
        self.assertTrue(result["requested_checks_passed"], result)
        self.assertEqual((result["passed"], result["total"]), (10, 10))
        self.assertEqual(result["network_requests"], 0)
        self.assertEqual(result["cases"][0]["metrics"]["observed_parallel_adapters"], 4)

    def test_cli_report(self):
        result = subprocess.run([sys.executable, "-m", "alumicitadel", "resilience-check"],
                                capture_output=True, text=True, timeout=90)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["passed"], 10)

    @patch("alumicitadel.router.memory_snapshot", return_value={"status": "ok", "available_bytes": 2**30})
    def test_generation_and_embeddings_share_slot_across_runtimes(self, _):
        first, second = self.runtime(), self.runtime()
        task, worker, human = self.approved(second)
        second.memory.write(human, None, "Synthetic shared memory")
        with first._router.local_model_slot():
            with self.assertRaises(ExecutionBusy):
                second.semantic_search(worker, "memory", 1, "semantic")
            with self.assertRaises(ExecutionBusy):
                second.executor.run(worker, task.id)
            self.assertEqual(second.gateway.get(human, task.id).state, "failed")
            self.assertEqual((self.adapter.calls, self.embedder.calls), (0, 0))
            self.assertEqual(second.budget.remaining, 8192)
        task, worker, human = self.approved(second)
        self.assertEqual(second.executor.run(worker, task.id), "Synthetic")
        self.assertEqual(second.semantic_search(worker, "memory", 1, "semantic")["reported_tokens"], 7)
        self.assertEqual(second.budget.remaining, 8192 - 18)

    def test_model_slot_cross_process_and_release_after_crash(self):
        # Child attempts a nonblocking claim while parent holds the same DB slot.
        code = """import sys,os
from alumicitadel.leases import ExecutionLeases,ExecutionBusy
try:
    with ExecutionLeases(sys.argv[1]).model_slot(): os._exit(77)
except ExecutionBusy: os._exit(78)
"""
        self.runtime()
        cmd = [sys.executable, "-c", code, str(self.db)]
        with ExecutionLeases(self.db).model_slot():
            self.assertEqual(subprocess.run(cmd,capture_output=True,timeout=15).returncode, 78)
        self.assertEqual(subprocess.run(cmd,capture_output=True,timeout=15).returncode, 77)
        with ExecutionLeases(self.db).model_slot():
            pass

    @patch("alumicitadel.router.memory_snapshot", return_value={"status": "ok", "available_bytes": 2**30})
    def test_failed_settlement_retains_charge_and_closes_linked_reservation(self, _):
        r = self.runtime()
        task, worker, human = self.approved(r)
        unlinked = r.budget.reserve("worker", "local", 10)
        with patch.object(r.budget,"settle",side_effect=sqlite3.OperationalError("synthetic failure")):
            with self.assertRaises(sqlite3.OperationalError):
                r.executor.run(worker,task.id)
        self.assertEqual(r.gateway.get(human,task.id).state,"failed")
        self.assertEqual(r.budget.remaining,8192-10-len("Synthetic task")-512)
        self.assertEqual(r.budget.recovery_status(),{"open_reservations":1,"unlinked_open_reservations":1,"interrupted_estimates":1})
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT state,actual FROM model_usage WHERE task_id=?",(task.id,)).fetchone(),("interrupted",None))
            linked = db.execute("SELECT id FROM model_usage WHERE task_id=?",(task.id,)).fetchone()[0]
        with self.assertRaises(RuntimeError):
            r.budget.settle(linked,0)
        with self.assertRaises(PermissionError):
            r.executor.run(worker,task.id)
        r.budget.settle(unlinked,10)

    def test_budget_snapshot_consistency_under_concurrent_commit(self):
        ledger = BudgetLedger(self.db,1000,agent_limits={"worker":800})
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("PRAGMA journal_mode=WAL")
        original = ledger._remaining
        def interleave(db):
            value = original(db)
            ledger.reserve("worker","local",600)
            return value
        with patch.object(ledger,"_remaining",side_effect=interleave):
            snapshot = ledger.snapshot()
        self.assertEqual(snapshot,{"remaining":1000,"usage":[],
            "agent_limits":[{"agent":"worker","limit":800,"remaining":800}],
            "recovery":{"open_reservations":0,"unlinked_open_reservations":0,"interrupted_estimates":0}})
        current=ledger.snapshot()
        self.assertEqual(current["remaining"],400)
        self.assertEqual(current["agent_limits"][0]["remaining"],200)
        self.assertEqual(current["recovery"]["open_reservations"],1)

    @patch("alumicitadel.router.memory_snapshot", return_value={"status": "ok", "available_bytes": 0})
    def test_ram_preflight_releases_shared_slot_without_reservation(self, _):
        r = self.runtime()
        task, worker, human = self.approved(r)
        with self.assertRaisesRegex(RuntimeError,"memory below"):
            r.executor.run(worker,task.id)
        self.assertEqual(r.budget.remaining,8192)
        self.assertEqual(self.adapter.calls,0)
        with ExecutionLeases(self.db).model_slot():
            pass
