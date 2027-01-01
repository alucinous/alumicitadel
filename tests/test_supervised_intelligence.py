"""Regression tests for opt-in cooperative agent and retrieval features."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from alumicitadel.core import Agent, Organization
from alumicitadel.evidence import rank_sources
from alumicitadel.host import build_host
from alumicitadel.models import ModelResponse
from alumicitadel.profile import make_profile
from alumicitadel.router import ModelRouter
from alumicitadel.retrieval import rank_texts
from alumicitadel.runtime import SecureRuntime

RAM_OK={"status":"ok","available_bytes":4*1024**3,"total_bytes":16*1024**3}


def organization():
    common={"research","summarize","memory.read","skill.rank_sources"}
    return Organization([Agent("lead","Lead",permissions=common),
        Agent("first","First","lead",common),Agent("second","Second","lead",common)])


def settings(**changes):
    return {"backend":"ollama","default_model":"qwen:3b","docker_image":None,"budget":8192,
            "model_overrides":{},"agent_limits":{},"task_model_overrides":{"first":{"summarize":"nano:4b"}},
            "local_resource_policy":{"min_available_ram_mib":1024},**changes}


class Adapter:
    def __init__(self,name,**kwargs):
        self.name=name
        self.options=kwargs
    def generate_with_usage(self,prompt):
        return ModelResponse("Result from "+self.name,20)


class IntelligenceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=Path(tmp.name)/"fixture.db"
        self.org=organization()

    def test_profile_rejects_cloud_skill_unknown_and_non_delegable_routes(self):
        for changes in (
            {"default_model":"model:cloud"},
            {"task_model_overrides":{"first":{"summarize":"model:large-cloud"}}},
            {"task_model_overrides":{"first":{"skill.rank_sources":"test"}}},
            {"task_model_overrides":{"lead":{"research":"test"}}},
            {"task_model_overrides":{"first":{"nope":"test"}}},
            {"local_resource_policy":{"min_available_ram_mib":True}},
            {"local_resource_policy":{"min_available_ram_mib":0}},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                make_profile(self.org,settings(**changes))

    @patch("alumicitadel.router.memory_snapshot",return_value=RAM_OK)
    @patch("alumicitadel.host.OllamaModel",Adapter)
    def test_profile_task_route_precedes_default_and_records_actual_route(self,ram):
        profile=make_profile(self.org,settings())
        runtime=build_host(self.db,organization=self.org,profile=profile)
        lead=runtime.provisioner.issue_agent("lead");first=runtime.provisioner.issue_agent("first")
        reviewer=runtime.provisioner.issue_human("reviewer")
        for permission,expected in (("research","qwen:3b"),("summarize","nano:4b")):
            task=runtime.gateway.submit(lead,"first",permission,"Synthetic prompt")
            with self.assertRaises(PermissionError):
                runtime.executor.run(first,task.id)
            runtime.gateway.transition(reviewer,task.id,"approve")
            self.assertEqual(runtime.executor.run(first,task.id),"Result from "+expected)
        report=runtime.routing_status(reviewer)
        self.assertEqual(report["task_routes"],[{"agent":"first","permission":"summarize","model":"ollama:nano:4b"}])
        self.assertFalse(report["automatic_fallback"])
        self.assertIn("ollama:nano:4b",str(runtime.budget_status(reviewer)["usage"]))
        with self.assertRaises(PermissionError):runtime.routing_status(first)
        with self.assertRaises(ValueError):build_host(self.db,organization=self.org,profile=make_profile(self.org,settings(task_model_overrides={})))

    @patch("alumicitadel.router.memory_snapshot",return_value={"status":"unavailable"})
    def test_memory_guard_denies_before_charge_and_releases_slot(self,ram):
        adapter=Adapter("fixture")
        r=ModelRouter({"m":adapter},{"first":"m"},min_available_ram_mib=1024)
        with self.assertRaises(RuntimeError):r.generate("first","test")
        self.assertEqual(r.remaining,8192)
        ram.return_value=RAM_OK
        with self.assertRaises(ValueError):r.generate("first","é"*601)
        self.assertEqual(r.remaining,8192)
        self.assertEqual(r.generate("first","test"),"Result from fixture")
        self.assertEqual(r.remaining,8172)

    @patch("alumicitadel.router.memory_snapshot",return_value=RAM_OK)
    def test_concurrent_request_never_starts_or_falls_back(self,ram):
        entered=threading.Event();release=threading.Event();results=[]
        class Blocking:
            def generate(self,prompt):
                entered.set()
                if not release.wait(5):raise RuntimeError("fixture timeout")
                return "ok"
        r=ModelRouter({"m":Blocking()},{"first":"m","second":"m"},min_available_ram_mib=256)
        thread=threading.Thread(target=lambda:results.append(r.generate("first","test")))
        thread.start()
        try:
            self.assertTrue(entered.wait(5))
            before=r.remaining
            with self.assertRaises(RuntimeError):r.generate("second","test")
            self.assertEqual(r.remaining,before)
        finally:
            release.set();thread.join(5)
        self.assertEqual(results,["ok"])

    def test_memory_scope_and_no_secret_candidates(self):
        runtime=build_host(self.db,organization=self.org)
        human=runtime.provisioner.issue_human("reviewer")
        first=runtime.provisioner.issue_agent("first")
        second=runtime.provisioner.issue_agent("second")
        runtime.memory.write(human,None,"Pesquisa sobre café")
        runtime.memory.write(human,"first","Café da manhã")
        runtime.memory.write(human,"second","cafe senha fixture")
        report=runtime.memory.search(first,"CAFE",5)
        self.assertEqual(report["candidate_count"],2)
        self.assertEqual(len(report["results"]),2)
        self.assertNotIn("senha",str(report))
        self.assertFalse(report["automatic_context_injection"])
        self.assertEqual(runtime.memory.search(second,"senha",5)["results"][0]["owner"],"second")
        with self.assertRaises(PermissionError):runtime.memory.search(human,"cafe")
        with self.assertRaises(ValueError):runtime.memory.search(first,"cafe",21)

    def test_ranking_rejects_digest_tamper_and_reports_duplicate_content(self):
        fixture={"query":"café","sources":[{"id":"a","text":"Café café"},{"id":"b","text":"Café café"},{"id":"c","text":"Outro documento"}]}
        result=json.loads(rank_sources(json.dumps(fixture)))
        self.assertEqual([x["id"] for x in result["ranked"]],["a","b"])
        self.assertEqual(result["duplicate_text_groups"],[["a","b"]])
        self.assertFalse(result["claims_verified"])
        fixture["sources"][0]["expected_sha256"]="0"*64
        with self.assertRaises(ValueError):rank_sources(json.dumps(fixture))
        self.assertEqual(rank_texts("irrelevant",[(1,"some text")]),[])
        for query in (" ","!"*5,"a"*513):
            with self.assertRaises(ValueError):rank_texts(query,[])

    def test_rank_skill_requires_explicit_approval_and_grant(self):
        r=build_host(self.db,organization=self.org)
        lead=r.provisioner.issue_agent("lead");first=r.provisioner.issue_agent("first");human=r.provisioner.issue_human("reviewer")
        task=r.gateway.submit(lead,"first","skill.rank_sources",json.dumps({"query":"paper","sources":[{"id":"a","text":"paper"}]}))
        with self.assertRaises(PermissionError):r.executor.run(first,task.id)
        r.gateway.transition(human,task.id,"approve")
        self.assertEqual(json.loads(r.executor.run(first,task.id))["ranked"][0]["id"],"a")
        self.assertEqual(r.budget.remaining,8192)

    def test_independent_agents_comparison_never_changes_state(self):
        r=build_host(self.db,organization=self.org)
        lead=r.provisioner.issue_agent("lead");human=r.provisioner.issue_human("reviewer")
        first=r.provisioner.issue_agent("first");second=r.provisioner.issue_agent("second")
        a=r.gateway.submit(lead,"first","research","Same input")
        b=r.gateway.submit(lead,"second","research","Same input")
        r.gateway.transition(human,a.id,"approve");r.executor.run(first,a.id)
        with self.assertRaises(ValueError):r.compare_completed_tasks(human,a.id,b.id)
        r.gateway.transition(human,b.id,"approve");r.executor.run(second,b.id)
        result=r.compare_completed_tasks(human,a.id,b.id)
        self.assertTrue(result["exact_agreement"])
        self.assertFalse(result["claims_verified"])
        self.assertNotIn("Simulated response",str(result))
        self.assertEqual(r.gateway.get(human,a.id).state,"completed")
        with self.assertRaises(PermissionError):r.compare_completed_tasks(first,a.id,b.id)
        with self.assertRaises(ValueError):r.compare_completed_tasks(human,a.id,a.id)
