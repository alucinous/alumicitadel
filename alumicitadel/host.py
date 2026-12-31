"""Start an experimental dashboard with three independently scoped local sessions."""
import argparse
from pathlib import Path
import sys
from .core import Agent,Organization
from .container_model import DockerMockModel
from .models import OllamaModel
from .process_model import ProcessMockModel
from .runtime import SecureRuntime
from .local_api import create_server

def build_host(database, *, model=None, docker_image=None):
    if model is not None and docker_image is not None:
        raise ValueError("Choose one backend")
    backend=OllamaModel(model) if model else (DockerMockModel(docker_image) if docker_image else ProcessMockModel())
    org=Organization([Agent("lead","Team lead",permissions={"research","message","memory.read"}),
                      Agent("worker","Analyst","lead",{"research","message","memory.read"})])
    return SecureRuntime(org,database,{
        "lead":{"task.submit","task.read","org.read","mail.send","memory.read"},
        "worker":{"task.execute","task.read","org.read","mail.read","mail.ack","memory.read"},
        "reviewer":{"task.approve","task.reject","task.recover","task.read","org.read","budget.read","memory.write"},
    },{"reviewer"},models={"local":backend},assignments={"worker":"local"})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",type=Path,required=True,help="Dedicated local demo database")
    p.add_argument("--port",type=int,default=8765)
    group=p.add_mutually_exclusive_group()
    group.add_argument("--ollama",metavar="MODEL")
    group.add_argument("--docker-image",metavar="IMAGE_ID")
    args=p.parse_args()
    if not sys.stdout.isatty():
        p.error("Start in a private interactive terminal (session tokens are shown once)")
    runtime=build_host(args.db,model=args.ollama,docker_image=args.docker_image)
    with create_server(runtime,args.port) as server:
        print(f"Local dashboard: http://127.0.0.1:{server.server_port}/")
        print("Private, independent sessions (expire after 60 minutes; do not share or commit):")
        for agent in ("lead","worker"):
            print(f"{agent}: {runtime.provisioner.issue_agent(agent,ttl=3600)}")
        print(f"reviewer: {runtime.provisioner.issue_human('reviewer',ttl=3600)}")
        print("Ctrl+C to stop. Restart to issue new sessions.")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__=="__main__":
    main()
