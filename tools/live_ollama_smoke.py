"""Supervised real local inference; caller prepares a trusted local Ollama daemon."""
import argparse
import json
import tempfile
from pathlib import Path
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
        organization=get_preset("custom")
        profile=make_profile(organization,{"backend":"ollama","default_model":args.model,
                            "docker_image":None,"budget":8192,"model_overrides":{},"agent_limits":{"supervisor":4096},
                            "task_model_overrides":{"supervisor":{"research":args.model}},
                            "local_resource_policy":{"min_available_ram_mib":256}})
        r=build_host(Path(folder)/"smoke.db",organization=organization,profile=profile)
        lead=r.provisioner.issue_agent("leader")
        worker=r.provisioner.issue_agent("supervisor")
        reviewer=r.provisioner.issue_human("reviewer")
        task=r.gateway.submit(lead,"supervisor","research","Reply with one short sentence about a tree.")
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
        print(json.dumps({"model":args.model,"completed":True,"reported_tokens":usage[0][4],
                          "profile_bound":True,"profile_schema":2,"budget_remaining":r.budget.remaining,"output_characters":len(output)}))
if __name__=="__main__":main()
