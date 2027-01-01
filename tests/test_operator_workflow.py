import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch
from alumicitadel.backup import inspect_database, snapshot_database
from alumicitadel.budget import BudgetLedger
from alumicitadel.cli import diagnose, initialize
from alumicitadel.config import load_organization, organization_data
from alumicitadel.host import build_host, parse_agent_limits
from alumicitadel.presets import catalog, get_preset

class OperatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    def test_packaged_presets_and_json_examples_match(self):
        for row in catalog():
            org=get_preset(row["id"])
            self.assertEqual(row["agent_count"],len(org.agents))
            self.assertEqual(organization_data(org),row["organization"])
            for agent in org.agents.values():
                self.assertNotIn("skill.fetch_source",agent.permissions)
                if agent.manager:
                    self.assertTrue(org.can_delegate(agent.manager,agent.id,"message"))
            example=Path("templates")/(row["id"]+".json")
            if example.exists():
                self.assertEqual(load_organization(example).agents,org.agents)
        self.assertEqual(len(catalog()),6)

    def test_setup_never_starts_services_or_overwrites(self):
        path=self.root/"workspace"
        with patch("alumicitadel.cli.OllamaModel") as ollama:
            self.assertFalse(initialize(path,"corporation")["database_created"])
            result=diagnose(path)
            self.assertTrue(result["organization_valid"])
            self.assertEqual(result["database"],"not created")
            ollama.assert_not_called()
        self.assertFalse((path/"citadel.sqlite3").exists())
        before=(path/"organization.json").read_bytes()
        with self.assertRaises(FileExistsError):initialize(path,"monarchy")
        self.assertEqual((path/"organization.json").read_bytes(),before)
        self.assertEqual(load_organization(path/"organization.json").agents,get_preset("corporation").agents)

    def test_cli_entrypoint(self):
        result=subprocess.run([sys.executable,"-m","alumicitadel","templates"],capture_output=True,text=True,check=True)
        self.assertEqual(len(json.loads(result.stdout)),6)
        target=self.root/"new"
        cmd=[sys.executable,"-m","alumicitadel","init",str(target),"--template","sports_club"]
        self.assertEqual(subprocess.run(cmd,capture_output=True).returncode,0)
        self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)

    def test_import_saved_draft_creates_independent_workspace(self):
        source=self.root/"draft.json"
        source.write_text(json.dumps(organization_data(get_preset("research_lab"))),encoding="utf-8")
        contents=source.read_bytes()
        destination=self.root/"imported"
        result=initialize(destination,organization=source)
        self.assertIsNone(result["preset"])
        self.assertEqual(load_organization(destination/"organization.json").agents,get_preset("research_lab").agents)
        self.assertFalse((destination/"citadel.sqlite3").exists())
        self.assertEqual(source.read_bytes(),contents)
        with self.assertRaises(FileExistsError):initialize(destination,organization=source)
        with self.assertRaises(ValueError):initialize(self.root/"other","custom",organization=source)

    def test_import_invalid_reserved_identity_does_not_create_workspace(self):
        source=self.root/"invalid.json"
        source.write_text(json.dumps({"agents":[{"id":"reviewer","role":"Invalid"}]}),encoding="utf-8")
        destination=self.root/"invalid"
        with self.assertRaises(ValueError):initialize(destination,organization=source)
        self.assertFalse(destination.exists())

    def test_cli_import_and_preset_are_mutually_exclusive(self):
        source=self.root/"draft.json"
        source.write_text(json.dumps(organization_data(get_preset("custom"))),encoding="utf-8")
        destination=self.root/"imported"
        cmd=[sys.executable,"-m","alumicitadel","init",str(destination),"--organization",str(source)]
        self.assertNotEqual(subprocess.run(cmd+["--template","custom"],capture_output=True).returncode,0)
        self.assertFalse(destination.exists())
        self.assertEqual(subprocess.run(cmd,capture_output=True).returncode,0)
        self.assertFalse((destination/"citadel.sqlite3").exists())

    def test_backup_restore_preserves_state_and_requires_new_file(self):
        db=self.root/"original.db"
        r=build_host(db,agent_limits={"worker":2000})
        lead=r.provisioner.issue_agent("lead")
        worker=r.provisioner.issue_agent("worker")
        human=r.provisioner.issue_human("reviewer")
        t=r.gateway.submit(lead,"worker","research","synthetic test")
        r.gateway.transition(human,t.id,"approve")
        r.executor.run(worker,t.id)
        r.mail.send(lead,"worker","test message")
        r.memory.write(human,"worker","test memory")
        r.monitor_status(human)
        used=r.budget.remaining
        snapshot=self.root/"snapshot.db"
        restored=self.root/"restored.db"
        self.assertEqual(snapshot_database(db,snapshot)["integrity"],"ok")
        self.assertEqual(len(snapshot_database(snapshot,restored)["sha256"]),64)
        if os.name=="posix":self.assertEqual(restored.stat().st_mode & 0o077,0)
        with self.assertRaises(FileExistsError):snapshot_database(db,snapshot)
        with self.assertRaises(FileExistsError):snapshot_database(db,db)
        restarted=build_host(restored,agent_limits={"worker":2000})
        h=restarted.provisioner.issue_human("reviewer")
        w=restarted.provisioner.issue_agent("worker")
        self.assertEqual(restarted.gateway.get(h,t.id).state,"completed")
        self.assertEqual(restarted.budget.remaining,used)
        self.assertEqual(restarted.mail.peek(w)[0].body,"test message")
        self.assertTrue(restarted.memory.read(w))
        self.assertTrue(restarted.resource_history(h))
        self.assertEqual(inspect_database(restored)["running_tasks"],0)
        with self.assertRaises(PermissionError):restarted.gateway.get(human,t.id)

    def test_invalid_backup_input_does_not_leave_file(self):
        bad=self.root/"unrelated.db"
        with closing(sqlite3.connect(bad)) as db:db.execute("CREATE TABLE other (id INTEGER)")
        target=self.root/"should-not-exist.db"
        with self.assertRaises(ValueError):snapshot_database(bad,target)
        self.assertFalse(target.exists())

    def test_agent_caps_persist_and_are_independent(self):
        db=self.root/"budget.db"
        ledger=BudgetLedger(db,2000,agent_limits={"a":700,"b":1000})
        first=ledger.reserve("a","mock",600)
        with self.assertRaises(RuntimeError):ledger.reserve("a","mock",101)
        second=ledger.reserve("b","mock",700)
        ledger.settle(first,800)
        ledger.settle(second,400)
        self.assertEqual(ledger.remaining,800)
        self.assertEqual(ledger.agent_status(),[{"agent":"a","limit":700,"remaining":0},{"agent":"b","limit":1000,"remaining":600}])
        with self.assertRaises(RuntimeError):ledger.reserve("a","mock",1)
        self.assertEqual(BudgetLedger(db,2000,agent_limits={"a":700,"b":1000}).remaining,800)
        with self.assertRaises(ValueError):BudgetLedger(db,2000)
        with self.assertRaises(ValueError):BudgetLedger(db,2000,agent_limits={"a":1000,"b":1000})
        self.assertEqual(parse_agent_limits(["a=700","b=1000"]),{"a":700,"b":1000})
        with self.assertRaises(ValueError):parse_agent_limits(["a=1","a=2"])

    def test_invalid_agent_cap_rejected(self):
        with self.assertRaises(ValueError):build_host(self.root/"bad.db",agent_limits={"lead":123})
        with self.assertRaises(ValueError):build_host(self.root/"invalid.db",agent_limits={"worker":0})

    def test_samples_are_bounded_and_reviewer_only(self):
        r=build_host(self.root/"sample.db")
        h=r.provisioner.issue_human("reviewer")
        w=r.provisioner.issue_agent("worker")
        with self.assertRaises(PermissionError):r.resource_history(w)
        for _ in range(103):r.monitor_status(h)
        with closing(sqlite3.connect(self.root/"sample.db")) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM resource_samples").fetchone()[0],100)
        self.assertEqual(len(r.resource_history(h)),20)
        self.assertIn("host_process_current_rss_bytes",r.resource_history(h)[0])

    def test_linked_task_is_scoped_and_independently_approved(self):
        org=get_preset("corporation")
        path=self.root/"family.db"
        r=build_host(path,organization=org)
        tokens={a:r.provisioner.issue_agent(a) for a in org.agents}
        h=r.provisioner.issue_human("reviewer")
        parent=r.gateway.submit(tokens["leader"],"supervisor","research","parent")
        with self.assertRaises(PermissionError):
            r.gateway.submit(tokens["supervisor"],"specialist","research","child",parent_id=parent.id)
        r.gateway.transition(h,parent.id,"approve")
        with self.assertRaises(PermissionError):
            r.gateway.submit(tokens["engineering"],"developer","research","child",parent_id=parent.id)
        child=r.gateway.submit(tokens["supervisor"],"specialist","research","child",parent_id=parent.id)
        self.assertEqual(child.state,"pending")
        self.assertEqual(child.parent_id,parent.id)
        with self.assertRaises(PermissionError):r.gateway.get(tokens["specialist"],parent.id)
        with self.assertRaises(PermissionError):r.gateway.get(tokens["leader"],child.id)
        with self.assertRaises(PermissionError):r.executor.run(tokens["specialist"],child.id)
        r.gateway.transition(h,child.id,"approve")
        r.executor.run(tokens["specialist"],child.id)
        restarted=build_host(path,organization=org)
        reviewer=restarted.provisioner.issue_human("reviewer")
        self.assertEqual(restarted.gateway.get(reviewer,child.id).parent_id,parent.id)
        self.assertEqual(restarted.gateway.get(reviewer,parent.id).state,"approved")

    def test_explicit_model_overrides_route_by_assigned_agent(self):
        from alumicitadel.models import MockModel
        class Adapter(MockModel):
            def __init__(self, name):self.name=name
            def generate(self, prompt):return "Selected: "+self.name
        org=get_preset("corporation")
        with patch("alumicitadel.host.OllamaModel",Adapter):
            with self.assertRaises(ValueError):
                build_host(self.root/"disabled.db",organization=org,model_overrides={"specialist":"second"})
            r=build_host(self.root/"routing.db",organization=org,model="default",model_overrides={"specialist":"second"})
            h=r.provisioner.issue_human("reviewer")
            supervisor=r.provisioner.issue_agent("supervisor")
            specialist=r.provisioner.issue_agent("specialist")
            leader=r.provisioner.issue_agent("leader")
            a=r.gateway.submit(supervisor,"specialist","research","choose model")
            b=r.gateway.submit(leader,"supervisor","research","choose model")
            for t in (a,b):r.gateway.transition(h,t.id,"approve")
            self.assertEqual(r.executor.run(specialist,a.id),"Selected: second")
            self.assertEqual(r.executor.run(supervisor,b.id),"Selected: default")
        self.assertIn("ollama:second",str(r.budget_status(h)["usage"]))

    def test_n8n_diagnostic_is_opt_in_and_fixed_loopback(self):
        with patch("alumicitadel.cli.urllib.request.build_opener") as opener:
            diagnose()
            opener.assert_not_called()
            opener.return_value.open.return_value.__enter__.return_value.status=200
            self.assertEqual(diagnose(n8n_check=True)["n8n_readiness"],"ready")
            opener.return_value.open.assert_called_once_with("http://127.0.0.1:5678/healthz/readiness",timeout=3)
