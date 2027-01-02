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
from .semantic import OllamaEmbedder
from .process_model import ProcessMockModel
from .runtime import SecureRuntime
from .local_api import create_server
from .leases import workspace_lease
from .profile import load_profile, validate_profile, digest

def build_host(database, *, model=None, docker_image=None, organization=None, research_urls=(), budget=8192, agent_limits=None, model_overrides=None, profile=None):
    task_routes={}; resource_minimum=None; model_options={}; semantic_embedder=None
    if profile is not None:
        if organization is None or model is not None or docker_image is not None or research_urls or budget!=8192 or agent_limits or model_overrides:
            raise ValueError("Runtime profile requires explicit organization and no conflicting settings")
        profile=validate_profile(profile,organization)
        model=profile["default_model"];docker_image=profile["docker_image"]
        budget=profile["budget"];agent_limits=profile["agent_limits"];model_overrides=profile["model_overrides"]
        if profile["schema"] in (2,3):
            resource_minimum=profile["local_resource_policy"]["min_available_ram_mib"]
            model_options={"context_window":2048,"think":False,"unload_after":True,"timeout":120}
            task_routes={(agent,permission):"ollama:"+name for agent,mapping in profile["task_model_overrides"].items()
                         for permission,name in mapping.items()}
        if profile["schema"]==3:
            semantic_embedder=OllamaEmbedder(profile["semantic_memory"]["embedding_model"])
    if model is not None and docker_image is not None:
        raise ValueError("Choose one backend")
    overrides=dict(model_overrides or {})
    if overrides and not model:
        raise ValueError("Agent model overrides require explicit Ollama backend")
    if type(budget) is not int or not 1<=budget<=10**12:
        raise ValueError("Invalid budget")
    models={"local":OllamaModel(model,**model_options) if model else (DockerMockModel(docker_image) if docker_image else ProcessMockModel())}
    fetcher=SourceFetcher(research_urls) if research_urls else None
    common={"research","message","memory.read","skill.word_count","skill.verify_evidence","skill.fetch_source"}
    org=organization if organization is not None else Organization([
        Agent("lead","Team lead",permissions=common), Agent("worker","Analyst","lead",common)])
    validate_host_organization(org)
    executors={a.id for a in org.agents.values() if a.manager is not None}
    if any(a not in executors or type(v) is not int or not 1<=v<=budget for a,v in (agent_limits or {}).items()):
        raise ValueError("Invalid agent budget")
    if any(a not in executors for a in overrides):
        raise ValueError("Unknown agent model override")
    for name in sorted(set(overrides.values()) | {key.removeprefix("ollama:") for key in task_routes.values()}):
        models["ollama:"+name]=OllamaModel(name,**model_options)
    bind_host_database(database,org,profile_digest=digest(profile) if profile is not None else None)
    registry=builtin_skills(fetcher)
    grants={}
    assignments={}
    for a in org.agents.values():
        ops={"task.read","org.read","skill.catalog"}
        if any(child.manager==a.id for child in org.agents.values()):
            ops.add("task.submit")
            if "plan.manage" in a.permissions:
                ops.update({"plan.manage","plan.read"})
        if a.manager is not None:
            ops.add("task.execute")
            assignments[a.id]="ollama:"+overrides[a.id] if a.id in overrides else "local"
            ops.update(a.permissions & set(registry.names))
        if "learning.read" in a.permissions:
            ops.add("learning.read")
            if "learning.propose" in a.permissions:
                ops.add("learning.propose")
            if a.manager is not None and "learning.apply" in a.permissions:
                ops.add("learning.apply")
        if "message" in a.permissions:
            ops.update({"mail.send","mail.read","mail.ack"})
        if "memory.read" in a.permissions:
            ops.add("memory.read")
            if semantic_embedder is not None and a.manager is not None and "memory.semantic" in a.permissions:
                ops.add("memory.semantic")
        grants[a.id]=ops
    grants["reviewer"]={"task.approve","task.reject","task.recover","task.read","org.read","org.edit","budget.read","memory.write","monitor.read","history.read","plan.read","plan.review","skill.catalog","evidence.read","evidence.register","evidence.review","learning.read","learning.review","learning.publish","learning.publish_shared","learning.apply_review","learning.apply_feedback","performance.read","performance.review"}
    return SecureRuntime(org,database,grants,{"reviewer"},models=models,
                         assignments=assignments,budget=budget,agent_limits=agent_limits,skills=registry,draft_editor=True,task_routes=task_routes,min_available_ram_mib=resource_minimum,semantic_embedder=semantic_embedder)

def parse_agent_limits(values):
    caps={}
    for value in values:
        agent, sep, amount=value.partition("=")
        if not sep or not agent or agent in caps or not amount.isascii() or not amount.isdigit() or len(amount)>12:
            raise ValueError("Use unique AGENT=LIMIT values")
        caps[agent]=int(amount)
    return caps

def parse_model_overrides(values):
    overrides={}
    for value in values:
        agent, sep, model=value.partition("=")
        if not sep or not agent or agent in overrides or not model.strip() or len(model)>128:
            raise ValueError("Use unique AGENT=MODEL values")
        overrides[agent]=model
    return overrides

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",type=Path,required=True,help="Dedicated local demo database")
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--budget",type=int)
    p.add_argument("--model-for",action="append",default=[],metavar="AGENT=MODEL",help="Explicit installed Ollama override; requires --ollama")
    p.add_argument("--agent-budget",action="append",default=[],metavar="AGENT=LIMIT")
    p.add_argument("--research-url",action="append",default=[],help="Explicit public HTTPS URL allowed for approved research (repeat up to 8)")
    p.add_argument("--organization",type=Path,help="Validated organization JSON; use a new dedicated database")
    group=p.add_mutually_exclusive_group()
    group.add_argument("--ollama",metavar="MODEL")
    group.add_argument("--docker-image",metavar="IMAGE_ID")
    p.add_argument("--profile",type=Path,help="Validated offline profile; requires matching organization and a new or previously bound database")
    args=p.parse_args(argv)
    if args.profile and (not args.organization or args.budget is not None or args.ollama or args.docker_image or args.model_for or args.agent_budget or args.research_url):
        p.error("--profile requires --organization and cannot be combined with backend, budget or research overrides")
    if not sys.stdout.isatty():
        p.error("Start in a private interactive terminal (session tokens are shown once)")
    with workspace_lease(args.db):
        if (args.db.parent/"UPGRADE_INCOMPLETE").exists() or (args.db.parent/"UPGRADE_INCOMPLETE").is_symlink():
            p.error("Workspace upgrade is incomplete; keep the original and prepare another copy")
        organization=load_organization(args.organization) if args.organization else None
        profile=load_profile(args.profile,organization) if args.profile else None
        runtime=build_host(args.db,model=args.ollama,docker_image=args.docker_image,organization=organization,research_urls=args.research_url,budget=args.budget if args.budget is not None else 8192,agent_limits=parse_agent_limits(args.agent_budget),model_overrides=parse_model_overrides(args.model_for),profile=profile)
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
