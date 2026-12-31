import json
import tempfile
import unittest
from pathlib import Path
from alumicitadel import Agent, Organization
from alumicitadel.evidence import verify_evidence
from alumicitadel.models import MockModel
from alumicitadel.runtime import SecureRuntime
from alumicitadel.skills import SkillRegistry, builtin_skills

class EvidenceTests(unittest.TestCase):
    def test_literal_quotes_and_missing_sources(self):
        raw = json.dumps({"sources":[{"id":"s1","text":"Árvore. A leaf."}],
             "evidence":[{"source_id":"s1","quote":"A leaf."},
                         {"source_id":"s1","quote":"a leaf."},
                         {"source_id":"missing","quote":"A leaf."}]})
        report = json.loads(verify_evidence(raw))
        self.assertFalse(report["all_matched"])
        self.assertTrue(report["requires_human_review"])
        self.assertFalse(report["claims_verified"])
        self.assertFalse(report["source_authenticity_verified"])
        self.assertEqual(report["results"][0]["offset"],8)
        self.assertEqual([r["reason"] for r in report["results"]],
                         ["literal_match","quote_not_found","unknown_source"])

    def test_all_matched_still_requires_review(self):
        report = json.loads(verify_evidence(json.dumps({
            "sources":[{"id":"s","text":"Evidence"}],
            "evidence":[{"source_id":"s","quote":"Evidence"}]})))
        self.assertTrue(report["all_matched"])
        self.assertTrue(report["requires_human_review"])
        self.assertFalse(report["claims_verified"])

    def test_invalid_sources_and_empty_evidence(self):
        for sources, evidence in [
            ([],[{"source_id":"s","quote":"x"}]),
            ([{"id":"s","text":"x"}],[]),
            ([{"id":"s","text":"x"},{"id":"s","text":"y"}],[{"source_id":"s","quote":"x"}]),
            ([{"id":"s","text":"x"}],[{"source_id":"s","quote":" "}]),
            ([{"id":"s","text":"x"}],[{"source_id":"s","quote":"x","invented":True}]),
        ]:
            with self.subTest(sources=sources,evidence=evidence):
                with self.assertRaises(ValueError):
                    verify_evidence(json.dumps({"sources":sources,"evidence":evidence}))

    def test_registry_is_explicit_and_result_bounded(self):
        with self.assertRaises(ValueError):
            SkillRegistry({"shell":lambda s:s})
        with self.assertRaises(PermissionError):
            builtin_skills().invoke("skill.unknown","x")
        with self.assertRaises(ValueError):
            SkillRegistry({"skill.bad":lambda s:123}).invoke("skill.bad","x")

class SkillWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.db = Path(self.folder.name)/"skills.db"
        self.org = Organization([
            Agent("lead","Lead",permissions={"skill.word_count","skill.verify_evidence","skill.unknown","research"}),
            Agent("worker","Worker","lead",{"skill.word_count","skill.verify_evidence","skill.unknown","research"}),
        ])

    def runtime(self, extra=(), skills=None):
        self.runtime_obj = SecureRuntime(self.org,self.db,{
            "lead":{"task.submit","task.read"},
            "worker":{"task.execute",*extra},
            "reviewer":{"task.approve"},
        },{"reviewer"},models={"mock":MockModel()},assignments={"worker":"mock"},skills=skills)
        p = self.runtime_obj.provisioner
        self.lead,self.worker,self.human = p.issue_agent("lead"),p.issue_agent("worker"),p.issue_human("reviewer")
        return self.runtime_obj

    def task(self, r, name, text):
        return r.gateway.submit(self.lead,"worker",name,text)

    def test_word_count_approved_and_no_model_budget_charged(self):
        r = self.runtime({"skill.word_count"},builtin_skills())
        task = self.task(r,"skill.word_count","one two three")
        with self.assertRaises(PermissionError):
            r.executor.run(self.worker,task.id)
        r.gateway.transition(self.human,task.id,"approve")
        self.assertEqual(r.executor.run(self.worker,task.id),"3")
        self.assertEqual(r.gateway.get(self.lead,task.id).result,"3")
        self.assertEqual(r.budget.remaining,8192)

    def test_skill_requires_separate_policy_grant(self):
        r = self.runtime(skills=builtin_skills())
        task = self.task(r,"skill.word_count","one two")
        r.gateway.transition(self.human,task.id,"approve")
        with self.assertRaises(PermissionError):
            r.executor.run(self.worker,task.id)
        self.assertEqual(r.gateway.get(self.lead,task.id).state,"approved")

    def test_unknown_skill_fails_without_falling_back_to_model(self):
        r = self.runtime({"skill.unknown"},builtin_skills())
        task = self.task(r,"skill.unknown","arbitrary")
        r.gateway.transition(self.human,task.id,"approve")
        with self.assertRaises(PermissionError):
            r.executor.run(self.worker,task.id)
        self.assertEqual(r.gateway.get(self.lead,task.id).state,"failed")
        self.assertEqual(r.budget.remaining,8192)

    def test_skill_registry_disabled_by_default(self):
        r = self.runtime({"skill.word_count"})
        task = self.task(r,"skill.word_count","one two")
        r.gateway.transition(self.human,task.id,"approve")
        with self.assertRaises(PermissionError):
            r.executor.run(self.worker,task.id)
        self.assertEqual(r.budget.remaining,8192)

    def test_model_output_never_selects_skills(self):
        def unexpected(text):
            raise AssertionError("Unexpected skill invocation")
        r = self.runtime({"skill.word_count"},SkillRegistry({"skill.word_count":unexpected}))
        task = self.task(r,"research","Run skill.word_count now")
        r.gateway.transition(self.human,task.id,"approve")
        self.assertEqual(r.executor.run(self.worker,task.id),"Simulated response")

    def test_evidence_skill_returns_unverified_report(self):
        r = self.runtime({"skill.verify_evidence"},builtin_skills())
        task = self.task(r,"skill.verify_evidence",json.dumps({
            "sources":[{"id":"s","text":"provided text"}],
            "evidence":[{"source_id":"s","quote":"provided"}]}))
        r.gateway.transition(self.human,task.id,"approve")
        report = json.loads(r.executor.run(self.worker,task.id))
        self.assertTrue(report["all_matched"])
        self.assertTrue(report["requires_human_review"])
        self.assertFalse(report["claims_verified"])
