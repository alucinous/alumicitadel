import http.client
from contextlib import closing
import json
from pathlib import Path
import tempfile
import threading
import unittest

from alumicitadel.core import Agent, Organization
from alumicitadel.host import build_host
from alumicitadel.local_api import create_server
from alumicitadel.operational_skills import ANALYSIS_SKILLS
from alumicitadel.skills import builtin_skills, SkillRegistry

DIGEST = "a" * 64


class AnalysisTests(unittest.TestCase):
    def run_skill(self, name, data):
        return json.loads(builtin_skills().invoke("skill." + name, json.dumps(data)))

    def test_research_gaps_and_reported_fit(self):
        row = {"id":"c","origin":None,"license":None,"evidence_sha256":None,"reported_fit":["a"]}
        result = self.run_skill("research_triage", {"requirements":["a","b"],"candidates":[row]})
        self.assertFalse(result["candidates"][0]["ready_for_review"])
        self.assertEqual(result["candidates"][0]["unaddressed_requirements"], ["b"])
        self.assertFalse(result["claims_verified"])
        row.update(origin="supplied",license="MIT",evidence_sha256=DIGEST,reported_fit=["a","b"])
        result = self.run_skill("research_triage", {"requirements":["a","b"],"candidates":[row]})
        self.assertTrue(result["candidates"][0]["ready_for_review"])
        self.assertTrue(result["requires_human_review"])
        self.assertFalse(result["claims_verified"])

    def test_research_invalid_metadata(self):
        row = {"id":"c","origin":"x","license":"MIT","evidence_sha256":DIGEST,"reported_fit":["not_expected"]}
        with self.assertRaises(ValueError):
            self.run_skill("research_triage", {"requirements":["a"],"candidates":[row]})
        row["reported_fit"]=["a"]
        with self.assertRaises(ValueError):
            self.run_skill("research_triage", {"requirements":["a"],"candidates":[row,row]})

    def test_gate_missing_failed_and_unreferenced(self):
        observations = [{"id":"a","status":"pass","evidence_sha256":None},
                        {"id":"b","status":"fail","evidence_sha256":DIGEST}]
        report = self.run_skill("verification_gate", {"expected":["a","b","c"],"observations":observations})
        self.assertFalse(report["all_reported_pass_with_reference"])
        self.assertEqual([r["status"] for r in report["checks"]], ["pass","fail","missing"])
        self.assertFalse(report["checks_executed"])
        self.assertFalse(report["evidence_verified"])

    def test_gate_complete_is_not_approval(self):
        report = self.run_skill("verification_gate", {"expected":["a"],"observations":[
            {"id":"a","status":"pass","evidence_sha256":DIGEST}]})
        self.assertTrue(report["all_reported_pass_with_reference"])
        self.assertTrue(report["requires_human_review"])
        self.assertFalse(report["evidence_verified"])

    def test_gate_rejects_unknown_duplicate_and_forged_fields(self):
        row = {"id":"a","status":"pass","evidence_sha256":DIGEST}
        for observations in ([row,row],[{**row,"id":"b"}],[{**row,"status":"approved"}],
                             [{**row,"evidence_sha256":"fake"}],[{**row,"approved":True}]):
            with self.subTest(observations=observations),self.assertRaises(ValueError):
                self.run_skill("verification_gate", {"expected":["a"],"observations":observations})

    def test_trace_complete_and_incomplete(self):
        requirements = [{"id":"r1","expected_checks":["a","b"]},{"id":"r2","expected_checks":["c"]}]
        observations = [{"id":"a","requirement_id":"r1","status":"pass","evidence_sha256":DIGEST}]
        result = self.run_skill("requirements_trace", {"requirements":requirements,"observations":observations})
        self.assertEqual([r["incomplete_checks"] for r in result["requirements"]],[["b"],["c"]])
        observations.extend([{"id":"b","requirement_id":"r1","status":"pass","evidence_sha256":DIGEST},
                             {"id":"c","requirement_id":"r2","status":"pass","evidence_sha256":DIGEST}])
        result = self.run_skill("requirements_trace", {"requirements":requirements,"observations":observations})
        self.assertTrue(result["all_reported_pass_with_reference"])
        self.assertFalse(result["evidence_verified"])
        self.assertTrue(result["requires_human_review"])

    def test_trace_rejects_misattribution_and_duplicates(self):
        requirements = [{"id":"r1","expected_checks":["a"]},{"id":"r2","expected_checks":["b"]}]
        for row in ({"id":"a","requirement_id":"r2"},{"id":"c","requirement_id":"r1"}):
            with self.assertRaises(ValueError):
                self.run_skill("requirements_trace", {"requirements":requirements,"observations":[
                    {**row,"status":"pass","evidence_sha256":DIGEST}]})
        with self.assertRaises(ValueError):
            self.run_skill("requirements_trace", {"requirements":[requirements[0],{"id":"r2","expected_checks":["a"]}],"observations":[]})

    def test_comparison_distinguishes_exact_and_lexical(self):
        result = self.run_skill("compare_texts", {"first":"Árvore azul","second":"árvore AZUL"})
        self.assertFalse(result["exact_match"])
        self.assertEqual(result["lexical_jaccard"],1.0)
        self.assertNotEqual(result["first_sha256"],result["second_sha256"])
        self.assertFalse(result["semantic_equivalence_verified"])
        self.assertIsNone(self.run_skill("compare_texts", {"first":"","second":""})["lexical_jaccard"])

    def test_numbers_and_rounding(self):
        result=self.run_skill("numeric_summary",{"values":[0.1,0.2,-0.3,4]})
        self.assertEqual(result["count"],4)
        self.assertEqual(result["total"],"4.0")
        self.assertEqual(result["median"],"0.15")
        self.assertEqual(result["mean"],"1.000000")
        self.assertEqual(self.run_skill("numeric_summary",{"values":[1,0,0]})["mean"],"0.333333")

    def test_numbers_reject_bad_values(self):
        for raw in ('[]','[true]','["1"]','[NaN]','[Infinity]','[1e999]','[1e-999999]',
                    '[1000000000001]','[0.0000001]','['+','.join(['1']*257)+']'):
            with self.subTest(raw=raw[:80]), self.assertRaises(ValueError):
                builtin_skills().invoke("skill.numeric_summary",'{"values":'+raw+'}')

    def test_csv_quotes_missing_and_formula_inert(self):
        report=self.run_skill("csv_profile",{"csv":'name,data\r\n"A, B","=1+1"\r\nC, \r\n'})
        self.assertEqual(report["rows"],2)
        self.assertEqual(report["fields"],[{"name":"name","missing":0},{"name":"data","missing":1}])
        self.assertFalse(report["formulas_executed"])
        self.assertNotIn("=1+1",json.dumps(report))

    def test_csv_rejects_malformed_and_oversized(self):
        for raw in ('a,a\n1,2','a,b\n1','a,b\n"broken','a\n'+('x\n'*257),
                    'a\n'+'x'*2049,'a, \n1,2'):
            with self.subTest(raw=raw[:80]),self.assertRaises(ValueError):
                self.run_skill("csv_profile",{"csv":raw})

    def test_strict_payloads(self):
        registry=builtin_skills()
        for raw in ('{"first":"x","first":"y","second":"z"}','{"first":"x","second":"y","extra":true}',
                    '{"first":"\\ud800","second":"y"}','{"first":"'+('é'*9000)+'","second":"x"}'):
            with self.subTest(raw=raw[:80]),self.assertRaises(ValueError):
                registry.invoke("skill.compare_texts",raw)

    def test_examples_and_registration(self):
        registry=builtin_skills()
        for name in ANALYSIS_SKILLS:
            desc=registry.describe(name)
            self.assertEqual(desc["effect"],"supplied_data")
            self.assertTrue(desc["requires_independent_approval"])
            self.assertEqual(json.loads(registry.invoke(name,desc["example"]))["schema"],1)
        self.assertNotIn("skill.fetch_source",registry.names)
        custom=SkillRegistry({"skill.numeric_summary":lambda x:x})
        self.assertEqual(custom.describe("skill.numeric_summary")["effect"],"host_defined")


class CatalogTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/"catalog.sqlite3"
        p={"skill.numeric_summary","skill.verification_gate","skill.unknown","plan.manage"}
        self.org=Organization([Agent("lead","Lead",permissions=p),
                               Agent("worker","Worker","lead",{"skill.numeric_summary","skill.unknown"}),
                               Agent("other","Other","lead",{"skill.verification_gate"})])
        self.r=build_host(self.path,organization=self.org)
        provision=self.r.provisioner
        self.lead=provision.issue_agent("lead")
        self.worker=provision.issue_agent("worker")
        self.other=provision.issue_agent("other")
        self.reviewer=provision.issue_human("reviewer")

    def test_catalog_role_scope_and_opt_in(self):
        def names(t):
            return {r["name"]:r["eligible_recipients"] for r in self.r.skill_catalog(t)}
        self.assertEqual(names(self.lead),{"skill.numeric_summary":["worker"],"skill.verification_gate":["other"]})
        self.assertEqual(names(self.worker),{"skill.numeric_summary":["worker"]})
        self.assertEqual(names(self.other),{"skill.verification_gate":["other"]})
        self.assertEqual(names(self.reviewer)["skill.csv_profile"],[])
        self.assertNotIn("skill.fetch_source",names(self.reviewer))
        self.assertNotIn("skill.unknown",names(self.reviewer))
        with self.assertRaises(PermissionError):
            names("invalid")
        self.assertNotIn("skill.csv_profile",self.r.gateway.describe_session(self.worker)["operations"])

    def test_execution_supervised_persistent_no_tokens(self):
        task=self.r.gateway.submit(self.lead,"worker","skill.numeric_summary",'{"values":[1,2,3]}')
        with self.assertRaises(PermissionError):
            self.r.executor.run(self.worker,task.id)
        with self.assertRaises(PermissionError):
            self.r.gateway.transition(self.worker,task.id,"approve")
        self.r.gateway.transition(self.reviewer,task.id,"approve")
        with self.assertRaises(PermissionError):
            self.r.executor.run(self.other,task.id)
        self.assertEqual(json.loads(self.r.executor.run(self.worker,task.id))["total"],"6")
        self.assertEqual(self.r.budget.remaining,8192)
        restarted=build_host(self.path,organization=self.org)
        token=restarted.provisioner.issue_agent("lead")
        self.assertEqual(restarted.gateway.get(token,task.id).state,"completed")
        self.assertEqual(restarted.budget.remaining,8192)

    def test_unknown_skill_never_executes(self):
        task=self.r.gateway.submit(self.lead,"worker","skill.unknown","untrusted")
        self.r.gateway.transition(self.reviewer,task.id,"approve")
        with self.assertRaises(PermissionError):
            self.r.executor.run(self.worker,task.id)
        self.assertEqual(self.r.budget.remaining,8192)

    def test_catalog_http_and_schema(self):
        with create_server(self.r) as server:
            thread=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":0.01},daemon=True)
            thread.start()
            def request(token,body):
                with closing(http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)) as con:
                    con.request("POST","/skills/catalog",body=json.dumps(body),
                                headers={"Content-Type":"application/json","Authorization":"Bearer "+token})
                    res=con.getresponse()
                    return res.status,json.loads(res.read())
            try:
                status,body=request(self.worker,{})
                self.assertEqual(status,200)
                self.assertEqual([v["name"] for v in body["data"]],["skill.numeric_summary"])
                self.assertEqual(request("invalid",{})[0],403)
                self.assertEqual(request(self.worker,{"all":True})[0],400)
            finally:
                server.shutdown()
                thread.join(2)

    def test_planner_only_offers_registered_eligible_skill(self):
        options=self.r.planning.options(self.lead)
        self.assertIn("skill.numeric_summary",json.dumps(options))
        self.assertNotIn("skill.unknown",json.dumps(options))
        self.assertNotIn("skill.csv_profile",json.dumps(options))
