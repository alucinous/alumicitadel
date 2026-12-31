"""Supervised real local inference; caller prepares a trusted local Ollama daemon."""
import argparse
import json
import tempfile
from pathlib import Path
from alumicitadel.host import build_host
from alumicitadel.models import OllamaModel

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",required=True)
    args=p.parse_args()
    if not OllamaModel(args.model).check_installed():
        raise RuntimeError("Expected model is not installed")
    with tempfile.TemporaryDirectory() as folder:
        r=build_host(Path(folder)/"smoke.db",model=args.model)
        lead=r.provisioner.issue_agent("lead")
        worker=r.provisioner.issue_agent("worker")
        reviewer=r.provisioner.issue_human("reviewer")
        task=r.gateway.submit(lead,"worker","research","Reply with one short sentence about a tree.")
        try:r.executor.run(worker,task.id)
        except PermissionError:pass
        else:raise AssertionError("Unapproved execution succeeded")
        r.gateway.transition(reviewer,task.id,"approve")
        output=r.executor.run(worker,task.id)
        usage=r.budget.summary()
        if not output.strip() or r.gateway.get(lead,task.id).state!="completed":
            raise AssertionError("Real inference returned no result")
        if len(usage)!=1 or usage[0][4]<=0:
            raise AssertionError("Provider did not report positive usage")
        print(json.dumps({"model":args.model,"completed":True,"reported_tokens":usage[0][4],
                          "budget_remaining":r.budget.remaining,"output_characters":len(output)}))
if __name__=="__main__":main()
