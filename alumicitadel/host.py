"""Start an experimental dashboard with three independently scoped local sessions."""
import argparse
from pathlib import Path
import sys
from .core import Agent,Organization
from .config import load_organization
from .drafts import bind_host_database, validate_host_organization
from .skills import builtin_skills
from .research import SourceFetcher
from .container_model import DockerMockModel
from .models import OllamaModel
from .process_model import ProcessMockModel
from .runtime import SecureRuntime
from .local_api import create_server

def build_host(database, *, model=None, docker_image=None, organization=None, research_urls=()):
    if model is not None and docker_image is not None:
        raise ValueError("Choose one backend")
    backend=OllamaModel(model) if model else (DockerMockModel(docker_image) if docker_image else ProcessMockModel())
    fetcher=SourceFetcher(research_urls) if research_urls else None
    common={"research","message","memory.read","skill.word_count","skill.verify_evidence","skill.fetch_source"}
    org=organization if organization is not None else Organization([
        Agent("lead","Team lead",permissions=common), Agent("worker","Analyst","lead",common)])
    validate_host_organization(org)
    bind_host_database(database,org,allow_legacy=organization is None)
    grants={}
    assignments={}
    for a in org.agents.values():
        ops={"task.read","org.read"}
        if any(child.manager==a.id for child in org.agents.values()):
            ops.add("task.submit")
        if a.manager is not None:
            ops.add("task.execute")
            assignments[a.id]="local"
            ops.update(a.permissions & {"skill.word_count","skill.verify_evidence"})
            if fetcher is not None and "skill.fetch_source" in a.permissions:
                ops.add("skill.fetch_source")
        if "message" in a.permissions:
            ops.update({"mail.send","mail.read","mail.ack"})
        if "memory.read" in a.permissions:
            ops.add("memory.read")
        grants[a.id]=ops
    grants["reviewer"]={"task.approve","task.reject","task.recover","task.read","org.read","org.edit","budget.read","memory.write","monitor.read","history.read"}
    return SecureRuntime(org,database,grants,{"reviewer"},models={"local":backend},
                         assignments=assignments,skills=builtin_skills(fetcher),draft_editor=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",type=Path,required=True,help="Dedicated local demo database")
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--research-url",action="append",default=[],help="Explicit public HTTPS URL allowed for approved research (repeat up to 8)")
    p.add_argument("--organization",type=Path,help="Validated organization JSON; use a new dedicated database")
    group=p.add_mutually_exclusive_group()
    group.add_argument("--ollama",metavar="MODEL")
    group.add_argument("--docker-image",metavar="IMAGE_ID")
    args=p.parse_args()
    if not sys.stdout.isatty():
        p.error("Start in a private interactive terminal (session tokens are shown once)")
    runtime=build_host(args.db,model=args.ollama,docker_image=args.docker_image,organization=load_organization(args.organization) if args.organization else None,research_urls=args.research_url)
    with create_server(runtime,args.port) as server:
        print(f"Local dashboard: http://127.0.0.1:{server.server_port}/")
        print("Private, independent sessions (expire after 60 minutes; do not share or commit):")
        for agent in runtime.gateway._manager.organization.agents:
            print(f"{agent}: {runtime.provisioner.issue_agent(agent,ttl=3600)}")
        print(f"reviewer: {runtime.provisioner.issue_human('reviewer',ttl=3600)}")
        print("Ctrl+C to stop. Restart to issue new sessions.")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__=="__main__":
    main()
