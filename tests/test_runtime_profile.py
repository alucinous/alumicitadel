import json
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest
from unittest.mock import patch
from alumicitadel.config import organization_data, parse_organization
from alumicitadel.host import build_host
from alumicitadel.profile import make_profile, load_profile, validate_profile
from alumicitadel.presets import get_preset
from alumicitadel.backup import inspect_database, snapshot_database
from alumicitadel.models import MockModel


def settings(**changes):
    return {"backend":"mock","default_model":None,"docker_image":None,"budget":8192,
            "model_overrides":{},"agent_limits":{},**changes}


class ProfileTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.org=get_preset("corporation")

    def test_canonical_binding_independent_of_agent_order(self):
        data=organization_data(self.org)
        data["agents"].reverse()
        profile=make_profile(self.org,settings(agent_limits={"supervisor":1000}))
        self.assertEqual(validate_profile(profile,parse_organization(data)),profile)
        with self.assertRaises(ValueError):validate_profile(profile,get_preset("monarchy"))

    def test_strict_validation_and_executor_only_caps(self):
        cases=[settings(budget=True),settings(budget=0),settings(agent_limits={"leader":1}),
               settings(agent_limits={"missing":1}),settings(agent_limits={"supervisor":8193}),
               settings(model_overrides={"supervisor":"x"}),settings(default_model="x"),
               settings(backend="remote"),settings(backend="ollama",default_model="bad model"),
               settings(backend="ollama",default_model="test",model_overrides={"leader":"test"}),
               settings(backend="docker-mock",docker_image="python:latest"),
               settings(backend="docker-mock",docker_image="sha256:"+"a"*64,model_overrides={"supervisor":"test"}),
               settings(api_key="not permitted")]
        for item in cases:
            with self.subTest(item=item):
                with self.assertRaises(ValueError):make_profile(self.org,item)

    def test_file_rejects_duplicates_oversize_and_wrong_schema(self):
        profile=make_profile(self.org,settings())
        path=self.root/"profile.json"
        path.write_text(json.dumps(profile),encoding="utf-8")
        self.assertEqual(load_profile(path,self.org),profile)
        for raw in ('{"schema":1,'+json.dumps(profile)[1:],json.dumps({**profile,"schema":True}),"x"*65537):
            path.write_text(raw,encoding="utf-8")
            with self.assertRaises(ValueError):load_profile(path,self.org)

    def test_preview_requires_independent_reviewer_and_saved_revision(self):
        r=build_host(self.root/"active.db")
        human=r.provisioner.issue_human("reviewer");agent=r.provisioner.issue_agent("lead")
        draft=r.read_draft(human)
        with self.assertRaises(PermissionError):r.preview_profile(agent,draft["revision"],settings())
        with self.assertRaises(RuntimeError):r.preview_profile(human,99,settings())
        with patch("alumicitadel.host.OllamaModel") as model:
            profile=r.preview_profile(human,draft["revision"],settings(backend="ollama",default_model="qwen2.5:3b"))
            model.assert_not_called()
        self.assertEqual(profile["backend"],"ollama")
        self.assertEqual(r.budget_status(human)["remaining"],8192)
        self.assertEqual(r.read_draft(human),draft)

    def test_profile_bound_database_restarts_and_rejects_reconfiguration(self):
        db=self.root/"new.db"
        profile=make_profile(self.org,settings(budget=3000,agent_limits={"supervisor":1000}))
        r=build_host(db,organization=self.org,profile=profile)
        self.assertEqual(r.budget.remaining,3000)
        self.assertTrue(inspect_database(db)["profile_bound"])
        for other in (None,make_profile(self.org,settings(budget=4000)),make_profile(self.org,settings(budget=3000,agent_limits={"specialist":1000}))):
            with self.assertRaises(ValueError):build_host(db,organization=self.org,profile=other)
        self.assertEqual(build_host(db,organization=self.org,profile=profile).budget.remaining,3000)

    def test_existing_unprofiled_database_rejects_profile(self):
        db=self.root/"old.db"
        build_host(db,organization=self.org)
        with self.assertRaises(ValueError):build_host(db,organization=self.org,profile=make_profile(self.org,settings()))
        self.assertFalse(inspect_database(db)["profile_bound"])
        self.assertEqual(build_host(db,organization=self.org).budget.remaining,8192)

    def test_profile_backup_preserves_binding(self):
        db=self.root/"new.db";copy=self.root/"copy.db"
        profile=make_profile(self.org,settings())
        build_host(db,organization=self.org,profile=profile)
        snapshot_database(db,copy)
        self.assertTrue(inspect_database(copy)["profile_bound"])
        with self.assertRaises(ValueError):build_host(copy,organization=self.org)
        build_host(copy,organization=self.org,profile=profile)

    def test_ollama_overrides_are_applied_without_network_on_construction(self):
        profile=make_profile(self.org,settings(backend="ollama",default_model="model-a",
            model_overrides={"specialist":"model-b"},agent_limits={"specialist":2000}))
        class Adapter(MockModel):
            def __init__(self,name):self.name=name
            def generate(self,prompt):return "Selected: "+self.name
        with patch("alumicitadel.host.OllamaModel",Adapter):
            runtime=build_host(self.root/"ollama.db",organization=self.org,profile=profile)
            lead=runtime.provisioner.issue_agent("supervisor");worker=runtime.provisioner.issue_agent("specialist")
            reviewer=runtime.provisioner.issue_human("reviewer")
            task=runtime.gateway.submit(lead,"specialist","research","synthetic task")
            runtime.gateway.transition(reviewer,task.id,"approve")
            self.assertEqual(runtime.executor.run(worker,task.id),"Selected: model-b")
        self.assertIn("ollama:model-b",str(runtime.budget_status(reviewer)["usage"]))

    def test_cli_profile_check_is_offline_and_rejects_mismatch(self):
        workspace=self.root/"workspace";workspace.mkdir()
        (workspace/"organization.json").write_text(json.dumps(organization_data(self.org)),encoding="utf-8")
        file=self.root/"profile.json";file.write_text(json.dumps(make_profile(self.org,settings())),encoding="utf-8")
        cmd=[sys.executable,"-m","alumicitadel","profile-check",str(workspace),str(file)]
        result=subprocess.run(cmd,capture_output=True,text=True,check=True,timeout=10)
        self.assertTrue(json.loads(result.stdout)["valid"])
        self.assertFalse((workspace/"citadel.sqlite3").exists())
        file.write_text(json.dumps(make_profile(get_preset("monarchy"),settings())),encoding="utf-8")
        self.assertNotEqual(subprocess.run(cmd,capture_output=True,timeout=10).returncode,0)
        self.assertFalse((workspace/"citadel.sqlite3").exists())

    def test_conflicting_options_are_rejected_before_database(self):
        profile=make_profile(self.org,settings())
        db=self.root/"invalid.db"
        for opts in ({"model":"x"},{"docker_image":"sha256:"+"a"*64},{"research_urls":["https://example.com/"]},{"budget":42}):
            with self.assertRaises(ValueError):build_host(db,organization=self.org,profile=profile,**opts)
            self.assertFalse(db.exists())

    def test_recovery_diagnostic_never_releases_reservations(self):
        db=self.root/"host.db"
        r=build_host(db)
        r.budget.reserve("worker","local",128)
        report=inspect_database(db)
        self.assertEqual(report["open_budget_reservations"],1)
        self.assertEqual(report["failed_tasks"],0)
        self.assertEqual(r.budget.remaining,8192-128)
