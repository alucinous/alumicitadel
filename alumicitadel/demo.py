"""Run a disposable supervised workflow: python -m alumicitadel.demo."""
import argparse
import json
import tempfile
from pathlib import Path
from .core import Agent, Organization
from .models import OllamaModel
from .process_model import ProcessMockModel
from .runtime import SecureRuntime

def run_demo(model=None):
    org = Organization([
        Agent("lead", "Team lead", permissions={"research","message","memory.read"}),
        Agent("worker", "Analyst", "lead", {"research","message","memory.read"}),
    ])
    grants = {
        "lead": {"task.submit","task.read","mail.send","memory.read"},
        "worker": {"task.execute","task.read","mail.read","mail.ack","memory.read"},
        "reviewer": {"task.approve","memory.write"},
    }
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "demo.sqlite3"
        runtime = SecureRuntime(org, db, grants, {"reviewer"},
            models={"local": ProcessMockModel() if model is None else OllamaModel(model)},
            assignments={"worker":"local"}, budget=8192)
        lead = runtime.provisioner.issue_agent("lead")
        worker = runtime.provisioner.issue_agent("worker")
        reviewer = runtime.provisioner.issue_human("reviewer")
        task = runtime.gateway.submit(lead,"worker","research","Explain what a tree hierarchy is in one sentence.")
        runtime.mail.send(lead,"worker","Review the assigned task.")
        for delivery in runtime.mail.peek(worker):
            runtime.mail.acknowledge(worker, delivery.id)
        runtime.memory.write(reviewer,None,"Use concise explanations.")
        runtime.gateway.transition(reviewer,task.id,"approve")
        runtime.executor.run(worker,task.id)
        result = runtime.gateway.get(lead,task.id)
        return {"mode":"mock" if model is None else "ollama", "state":result.state,
                "result":result.result, "budget_remaining":runtime.budget.remaining,
                "usage":runtime.budget.summary(), "unacknowledged_messages":len(runtime.mail.peek(worker)),
                "memory_records":len(runtime.memory.read(worker))}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ollama", metavar="MODEL", help="Opt in to local inference using an already installed model")
    args = parser.parse_args()
    print(json.dumps(run_demo(args.ollama),ensure_ascii=False,indent=2))

if __name__ == "__main__":
    main()
