import json
import io
from contextlib import redirect_stderr
from pathlib import Path
import sqlite3
from contextlib import closing
import tempfile
import unittest
from unittest.mock import patch
from dataclasses import replace
from alumicitadel.config import export_organization
from alumicitadel.core import Organization
from alumicitadel.host import build_host, main as host_main
from alumicitadel.leases import ExecutionBusy, workspace_lease
from alumicitadel.presets import get_preset
from alumicitadel.profile import make_profile
from alumicitadel.upgrade import prepare_upgrade, MARKER


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "old workspace"
        self.source.mkdir()
        self.db = self.source / "citadel.sqlite3"
        self.dest = self.root / "new workspace"
        self.org = get_preset("custom")
        export_organization(self.org,self.source/"organization.json")
        self.settings = {"backend":"mock","default_model":None,"docker_image":None,
                         "model_overrides":{},"budget":4096,"agent_limits":{"supervisor":2048}}
        self.profile = make_profile(self.org,self.settings)
        self.profile_path = self.root/"original-profile.json"
        self.profile_path.write_text(json.dumps(self.profile),encoding="utf-8")

    def fixture(self, bound=True):
        opts = {"profile":self.profile} if bound else {"budget":4096,"agent_limits":{"supervisor":2048}}
        r = build_host(self.db,organization=self.org,**opts)
        lead,worker,human = (r.provisioner.issue_agent("leader"),r.provisioner.issue_agent("supervisor"),
                             r.provisioner.issue_human("reviewer"))
        complete = r.gateway.submit(lead,"supervisor","research","Synthetic completed")
        r.gateway.transition(human,complete.id,"approve")
        r.executor.run(worker,complete.id)
        running = r.gateway.submit(lead,"supervisor","research","Synthetic running")
        r.gateway.transition(human,running.id,"approve")
        r.gateway._start_execution(worker,running.id)
        r.budget.reserve("supervisor","local",25,task_id=running.id)
        pending = r.gateway.submit(lead,"supervisor","research","Synthetic pending")
        r.mail.send(lead,"supervisor","Synthetic message")
        r.memory.write(human,"supervisor","Synthetic private")
        r.memory.write(human,None,"Synthetic shared")
        draft = r.read_draft(human)
        r.save_draft(human,draft["revision"],draft["organization"])
        return r,(complete.id,running.id,pending.id),lead,worker,human

    def rows(self,path):
        tables=("tasks","task_events","model_usage","mail","memories","organization_drafts",
                "host_organization","host_profile","model_budget","model_agent_limits")
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
            return {t:db.execute("SELECT * FROM "+t+" ORDER BY rowid").fetchall() for t in tables
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(t,)).fetchone()}

    def test_bound_copy_retains_every_original_row_and_recovery(self):
        r,ids,lead,worker,human = self.fixture()
        before = self.db.read_bytes()
        rows = self.rows(self.db)
        report = prepare_upgrade(self.source,self.dest,profile_path=self.profile_path)
        self.assertTrue(report["prepared"])
        self.assertEqual(report["database"]["running_tasks"],1)
        self.assertEqual(report["database"]["open_budget_reservations"],1)
        self.assertFalse(report["services_started"])
        self.assertFalse(report["automatic_recovery"])
        self.assertEqual(self.db.read_bytes(),before)
        self.assertEqual(self.rows(self.dest/"citadel.sqlite3"),rows)
        self.assertEqual(json.loads((self.dest/"upgrade.json").read_text()),report)
        self.assertFalse((self.dest/MARKER).exists())
        restored = build_host(self.dest/"citadel.sqlite3",organization=self.org,profile=self.profile)
        h = restored.provisioner.issue_human("reviewer")
        with self.assertRaises(PermissionError):restored.gateway.get(human,ids[0])
        self.assertEqual([restored.gateway.get(h,i).state for i in ids],["completed","running","pending"])
        budget=restored.budget.remaining
        restored.executor.recover(h,ids[1])
        self.assertEqual(restored.budget.remaining,budget)
        self.assertEqual(r.gateway.get(human,ids[1]).state,"running")
        self.assertEqual(self.db.read_bytes(),before)

    def test_unbound_copy_preserves_caps_without_creating_profile(self):
        r,*_=self.fixture(bound=False)
        report=prepare_upgrade(self.source,self.dest)
        self.assertTrue(report["original_launch_settings_required"])
        self.assertFalse(report["profile_bound"])
        self.assertFalse((self.dest/"runtime-profile.json").exists())
        self.assertEqual(report["agent_limits"],{"supervisor":2048})
        self.assertEqual(self.rows(self.db),self.rows(self.dest/"citadel.sqlite3"))

    def test_wrong_or_missing_profile_refused_before_destination(self):
        self.fixture()
        with self.assertRaises(ValueError):prepare_upgrade(self.source,self.dest)
        self.profile_path.write_text(json.dumps(make_profile(self.org,{**self.settings,"budget":5000})))
        with self.assertRaises(ValueError):prepare_upgrade(self.source,self.dest,profile_path=self.profile_path)
        self.assertFalse(self.dest.exists())

    def test_unbound_workspace_cannot_gain_a_profile(self):
        self.fixture(bound=False)
        with self.assertRaises(ValueError):prepare_upgrade(self.source,self.dest,profile_path=self.profile_path)
        self.assertFalse(self.dest.exists())

    def test_wrong_organization_refused(self):
        self.fixture()
        (self.source/"organization.json").unlink()
        export_organization(get_preset("corporation"),self.source/"organization.json")
        with self.assertRaises(ValueError):prepare_upgrade(self.source,self.dest)
        self.assertFalse(self.dest.exists())

    def test_busy_source_and_sidecar_refused(self):
        self.fixture()
        with workspace_lease(self.db):
            with self.assertRaises(ExecutionBusy):prepare_upgrade(self.source,self.dest,profile_path=self.profile_path)
        sidecar=Path(str(self.db)+"-wal")
        sidecar.touch()
        with self.assertRaises(ValueError):prepare_upgrade(self.source,self.dest,profile_path=self.profile_path)
        self.assertFalse(self.dest.exists())

    def test_destination_existing_or_inside_source_refused(self):
        self.fixture()
        self.dest.mkdir()
        sentinel=self.dest/"keep.txt";sentinel.write_text("keep")
        with self.assertRaises(FileExistsError):prepare_upgrade(self.source,self.dest,profile_path=self.profile_path)
        with self.assertRaises(ValueError):prepare_upgrade(self.source,self.source/"nested",profile_path=self.profile_path)
        self.assertEqual(list(self.dest.iterdir()),[sentinel])

    def test_failure_keeps_marker_and_host_refuses_partial_copy(self):
        self.fixture()
        before=self.db.read_bytes()
        with patch("alumicitadel.upgrade.build_host",side_effect=RuntimeError("synthetic")):
            with self.assertRaises(RuntimeError):prepare_upgrade(self.source,self.dest,profile_path=self.profile_path)
        self.assertTrue((self.dest/MARKER).exists())
        self.assertFalse((self.dest/"upgrade.json").exists())
        self.assertEqual(self.db.read_bytes(),before)
        with patch("alumicitadel.host.sys.stdout.isatty",return_value=True),patch("alumicitadel.host.build_host") as host:
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):host_main(["--db",str(self.dest/"citadel.sqlite3")])
            host.assert_not_called()

    def test_semantic_profile_copy_without_services(self):
        (self.source/"organization.json").unlink()
        org=Organization(replace(a,permissions=a.permissions|{"memory.semantic"}) if a.id=="supervisor" else a for a in self.org.agents.values())
        export_organization(org,self.source/"organization.json")
        profile=make_profile(org,{**self.settings,"backend":"ollama","default_model":"qwen2.5:3b",
            "task_model_overrides":{"supervisor":{"research":"nemotron-3-nano:4b"}},
            "local_resource_policy":{"min_available_ram_mib":256},"semantic_memory":{"embedding_model":"bge-m3:567m"}})
        build_host(self.db,organization=org,profile=profile)
        self.profile_path.write_text(json.dumps(profile),encoding="utf-8")
        with patch("alumicitadel.models.OllamaModel._request",side_effect=AssertionError("network")) as req:
            result=prepare_upgrade(self.source,self.dest,profile_path=self.profile_path)
        req.assert_not_called()
        self.assertEqual(result["profile_schema"],3)
        self.assertEqual(json.loads((self.dest/"runtime-profile.json").read_text()),profile)
