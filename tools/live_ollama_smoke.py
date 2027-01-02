"""Supervised real local inference; caller prepares a trusted local Ollama daemon."""
import argparse
import json
import tempfile
from pathlib import Path
from dataclasses import replace
from alumicitadel.core import Organization
from alumicitadel.host import build_host
from alumicitadel.models import OllamaModel
from alumicitadel.presets import get_preset
from alumicitadel.profile import make_profile

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",required=True)
    args=p.parse_args()
    if not OllamaModel(args.model).check_installed():
        raise RuntimeError("Expected model is not installed")
    with tempfile.TemporaryDirectory() as folder:
        base=get_preset("custom")
        organization=Organization([replace(a,permissions=a.permissions|{"learning.read","learning.propose","learning.apply"}) if a.id=="supervisor" else a for a in base.agents.values()])
        profile=make_profile(organization,{"backend":"ollama","default_model":args.model,
                            "docker_image":None,"budget":8192,"model_overrides":{},"agent_limits":{"supervisor":4096},
                            "task_model_overrides":{"supervisor":{"research":args.model}},
                            "local_resource_policy":{"min_available_ram_mib":256}})
        r=build_host(Path(folder)/"smoke.db",organization=organization,profile=profile)
        # Fixed test-only sampling settings, preserving exact model labels and
        # existing profile binding. No automatic retries; incomplete output fails.
        for alias,adapter in r._router._models.items():
            if type(adapter) is OllamaModel:
                adapter.deterministic=True
        lead=r.provisioner.issue_agent("leader")
        worker=r.provisioner.issue_agent("supervisor")
        reviewer=r.provisioner.issue_human("reviewer")
        task=r.gateway.submit(lead,"supervisor","research","Reply with exactly the lowercase word cedar. No other text.")
        try:r.executor.run(worker,task.id)
        except PermissionError:pass
        else:raise AssertionError("Unapproved execution succeeded")
        r.gateway.transition(reviewer,task.id,"approve")
        output=r.executor.run(worker,task.id)
        usage=r.budget.summary()
        if not output.strip() or r.gateway.get(lead,task.id).state!="completed":
            raise AssertionError("Real inference returned no result")
        if len(usage)!=1 or usage[0][4]<=0 or usage[0][1]!="ollama:"+args.model:
            raise AssertionError("Provider did not report positive usage")
        # Same trusted, cloud-disabled local model; synthetic references only.
        lesson=r.learning.propose(worker,task.id,"experience","personal","Tree reference",
                    "Cedar is a tree.","Synthetic lesson",["Test only"])
        evidence=r.evidence_ledger.register(reviewer,task.id)
        evidence=r.evidence_ledger.review(reviewer,evidence["record_id"],evidence["review_head"],"retain_reference","Synthetic fixture",[])
        lesson=r.learning.review(reviewer,lesson["proposal_id"],lesson["proposal_id"],"publish","Synthetic review",
                                  evidence["record_id"],evidence["review_head"])
        follow=r.gateway.submit(lead,"supervisor","research",task.description)
        r.gateway.transition(reviewer,follow.id,"approve")
        packet=r.learning_use.request(worker,follow.id,[{"entry_id":lesson["proposal_id"],"review_head":lesson["review_head"]}])
        before=r.budget.remaining
        try:r.executor.run_with_learning(worker,follow.id,packet["packet_id"])
        except RuntimeError:pass
        else:raise AssertionError("Unreviewed context executed")
        if r.budget.remaining!=before or r.gateway.get(lead,follow.id).state!="approved":
            raise AssertionError("Denied context consumed budget or changed task")
        packet=r.learning_use.review(reviewer,follow.id,packet["review_head"],"approve","Synthetic context approved")
        follow_output=r.executor.run_with_learning(worker,follow.id,packet["packet_id"])
        if not follow_output.strip() or r.gateway.get(lead,follow.id).state!="completed":
            raise AssertionError("Reviewed context returned no result")
        r.learning_use.feedback(reviewer,follow.id,packet["packet_id"],"inconclusive","none","Transport smoke, not quality evaluation")
        second_usage=r.budget.summary()
        if len(second_usage)!=1 or second_usage[0][2]!=2 or second_usage[0][1]!="ollama:"+args.model or second_usage[0][4]<=usage[0][4]:
            raise AssertionError("Reviewed inference did not record usage")
        # Exercise persistent historical metadata and the paired comparison with
        # deliberately synthetic rubric labels; never claim real model accuracy.
        for item in (task,follow):
            sample=r.performance.read(reviewer,item.id)["task"]
            if (sample["usage"]["metadata"]["label"]!=args.model
                    or sample["usage"]["reported_tokens"]<=0 or sample["usage"]["adapter_elapsed_ms"] is None):
                raise AssertionError("Historical execution metadata missing")
            r.performance.review(reviewer,item.id,None,{"correctness":1,"relevance":1,"completeness":1},
                                 "Synthetic rubric fixture only")
        comparison=r.performance.compare(reviewer,task.id,follow.id)
        if comparison["kind"]!="learning_context" or comparison["causal_effect_established"]:
            raise AssertionError("Matched comparison contract failed")
        summary=r.performance.summary(reviewer)
        if len(summary["learning_comparisons"])!=1 or summary["routing_review_candidates"]:
            raise AssertionError("Unexpected comparison summary")
        print(json.dumps({"model":args.model,"deterministic_sampling_requested":True,"completed":True,"reported_tokens":usage[0][4],
                          "reviewed_learning_inference":True,"reviewed_learning_reported_tokens":sum(row[4] for row in second_usage)-usage[0][4],
                          "historical_performance_pair":True,"profile_bound":True,"profile_schema":2,"budget_remaining":r.budget.remaining,"output_characters":len(output)}))
if __name__=="__main__":main()
