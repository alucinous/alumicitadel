"""Run a disposable supervised workflow: python -m alumicitadel.demo."""
import argparse
import json
import tempfile
from pathlib import Path
from .core import Agent, Organization
from .container_model import DockerMockModel
from .models import OllamaModel
from .process_model import ProcessMockModel
from .runtime import SecureRuntime

def run_demo(model=None, *, docker_image=None):
    if model is not None and docker_image is not None:
        raise ValueError("Choose one model backend")
    adapter = DockerMockModel(docker_image) if docker_image is not None else (ProcessMockModel() if model is None else OllamaModel(model))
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
            models={"local": adapter},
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
        return {"mode":"docker-mock" if docker_image is not None else ("mock" if model is None else "ollama"), "state":result.state,
                "result":result.result, "budget_remaining":runtime.budget.remaining,
                "usage":runtime.budget.summary(), "unacknowledged_messages":len(runtime.mail.peek(worker)),
                "memory_records":len(runtime.memory.read(worker))}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--ollama", metavar="MODEL", help="Opt in to local inference using an already installed model")
    group.add_argument("--ollama-check", metavar="MODEL", help="Read local installed model inventory only; no inference")
    group.add_argument("--docker-image", metavar="IMAGE_ID", help="Use an already installed trusted Python image ID; never pulls")
    args = parser.parse_args()
    if args.ollama_check is not None:
        try:
            installed = OllamaModel(args.ollama_check,timeout=5).check_installed()
            print(json.dumps({"ollama_available":True,"installed":installed,"model":args.ollama_check}))
            return 0 if installed else 1
        except (OSError,ValueError):
            print(json.dumps({"ollama_available":False,"installed":False,"model":args.ollama_check}))
            return 1
    print(json.dumps(run_demo(args.ollama, docker_image=args.docker_image),ensure_ascii=False,indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
