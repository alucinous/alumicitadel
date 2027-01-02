"""Local-first setup, diagnostics and operator backup commands."""
import argparse
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import urllib.request
from .backup import inspect_database, snapshot_database
from .config import export_organization, load_organization
from .drafts import validate_host_organization
from .models import OllamaModel, _NoRedirect
from .presets import catalog, get_preset, preset_names
from .host import main as host_main
from .validation import validate_operator
from .profile import load_profile
from .container_model import inspect_local_docker
from .upgrade import UpgradeRefused

def initialize(path, preset=None, *, organization=None):
    path = Path(path)
    if organization is not None and preset is not None:
        raise ValueError("Choose a preset or a configuration")
    org = validate_host_organization(load_organization(organization)) if organization is not None else get_preset(preset or "custom")
    path.mkdir(mode=0o700, parents=False, exist_ok=False)
    export_organization(org, path/"organization.json")
    return {"workspace": str(path), "preset": None if organization is not None else (preset or "custom"), "agents": len(org.agents),
            "database_created": False}

def diagnose(path=None, model=None, *, n8n_check=False, docker_check=False, docker_image=None):
    result = {"python_supported": sys.version_info >= (3,11),
              "docker_cli_found": shutil.which("docker") is not None,
              "ollama_cli_found": shutil.which("ollama") is not None,
              "network_check": "not requested"}
    if path is not None:
        path = Path(path)
        org = validate_host_organization(load_organization(path/"organization.json"))
        result.update(organization_valid=True, agents=len(org.agents),
                      disk_free_bytes=shutil.disk_usage(path).free,
                      database=inspect_database(path/"citadel.sqlite3") if (path/"citadel.sqlite3").exists() else "not created")
    if model is not None:
        try:
            result["network_check"] = "model installed" if OllamaModel(model,timeout=3).check_installed() else "model not installed"
        except (OSError, ValueError, RuntimeError):
            result["network_check"] = "local Ollama unavailable or invalid response"
    if n8n_check:
        try:
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),_NoRedirect())
            with opener.open("http://127.0.0.1:5678/healthz/readiness",timeout=3) as response:
                result["n8n_readiness"]="ready" if response.status==200 else "not ready"
        except (OSError, ValueError):
            result["n8n_readiness"]="local n8n unavailable or not ready"
    if docker_check or docker_image is not None:
        result["docker"]=inspect_local_docker(docker_image)
    return result

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="command", required=True)
    commands.add_parser("templates",help="List bundled generic organization presets")
    init = commands.add_parser("init",help="Create a new local workspace without starting services")
    init.add_argument("workspace",type=Path)
    init_source = init.add_mutually_exclusive_group()
    init_source.add_argument("--template",choices=preset_names())
    init_source.add_argument("--organization",type=Path,help="Import validated draft JSON into a new workspace; no database is copied")
    doctor = commands.add_parser("doctor",help="Read-only diagnostic; optional local Ollama inventory")
    doctor.add_argument("--workspace",type=Path); doctor.add_argument("--ollama-model"); doctor.add_argument("--n8n-check",action="store_true")
    doctor.add_argument("--docker-check",action="store_true");doctor.add_argument("--docker-image")
    validate = commands.add_parser("validate",help="Synthetic local smoke checks; external service checks strictly opt-in")
    validate.add_argument("--ollama-model"); validate.add_argument("--run-ollama",action="store_true"); validate.add_argument("--n8n-check",action="store_true")
    validate.add_argument("--docker-check",action="store_true");validate.add_argument("--docker-image");validate.add_argument("--run-docker",action="store_true")
    evaluation = commands.add_parser("evaluate",help="Run disposable synthetic governance scenarios; optional local model smoke checks")
    evaluation.add_argument("--ollama-model",help="Explicit installed local model for three fixed synthetic checks")
    commands.add_parser("resilience-check",help="Run fixed offline multi-agent operational acceptance in disposable databases")
    audit = commands.add_parser("audit-models",help="Compare one or two explicit installed Ollama models with bounded English and Portuguese synthetic checks")
    audit.add_argument("--ollama-model",action="append",required=True,help="Repeat at most twice; no model downloads")
    audit.add_argument("--extended",action="store_true",help="Add Portuguese grounding/strict JSON fixtures and advisory local telemetry")
    trial = commands.add_parser("nvidia-trial",help="One synthetic hosted NVIDIA Ultra trial request; never routes workspace tasks")
    trial.add_argument("--confirm-trial",action="store_true",help="Confirm you checked trial eligibility, terms, potential costs and external processing")
    serve = commands.add_parser("serve",help="Start the loopback dashboard in a private terminal")
    serve.add_argument("workspace",type=Path); serve.add_argument("--port",type=int,default=8765)
    serve.add_argument("--research-url",action="append",default=[])
    serve.add_argument("--budget",type=int)
    serve.add_argument("--profile",type=Path,help="Validated profile for matching workspace organization")
    upgrade = commands.add_parser("prepare-upgrade",help="Prepare an independent copy of a stopped trusted workspace; never migrate the source")
    upgrade.add_argument("source",type=Path); upgrade.add_argument("destination",type=Path)
    upgrade.add_argument("--profile",type=Path,help="Required original profile for a profile-bound database")
    profile_check=commands.add_parser("profile-check",help="Validate a profile against a workspace without starting services")
    profile_check.add_argument("workspace",type=Path);profile_check.add_argument("profile",type=Path)
    serve.add_argument("--model-for",action="append",default=[],metavar="AGENT=MODEL")
    serve.add_argument("--agent-budget",action="append",default=[],metavar="AGENT=LIMIT")
    model = serve.add_mutually_exclusive_group()
    model.add_argument("--ollama"); model.add_argument("--docker-image")
    for name in ("backup","restore"):
        cmd = commands.add_parser(name,help="Copy an existing managed database to a new file; stop the host first")
        cmd.add_argument("source",type=Path); cmd.add_argument("destination",type=Path)
        if name=="restore":cmd.add_argument("--sha256",metavar="DIGEST",help="Verify the closed source snapshot against an independently retained digest")
    args = p.parse_args(argv)
    try:
        if args.command=="templates":
            result = [{k:v for k,v in row.items() if k!="organization"} for row in catalog()]
        elif args.command=="init":
            result = initialize(args.workspace,args.template,organization=args.organization)
        elif args.command=="doctor":
            result = diagnose(args.workspace,args.ollama_model,n8n_check=args.n8n_check,docker_check=args.docker_check,docker_image=args.docker_image)
        elif args.command=="validate":
            result=validate_operator(model=args.ollama_model,run_ollama=args.run_ollama,n8n_check=args.n8n_check,docker_check=args.docker_check,docker_image=args.docker_image,run_docker=args.run_docker)
        elif args.command=="evaluate":
            from .evaluation import evaluate
            result=evaluate(ollama_model=args.ollama_model)
        elif args.command=="resilience-check":
            from .resilience import resilience_check
            result=resilience_check()
        elif args.command=="audit-models":
            from .evaluation import audit_local_models
            result=audit_local_models(args.ollama_model,extended=args.extended)
        elif args.command=="nvidia-trial":
            from .nvidia_trial import probe_ultra
            result=probe_ultra(confirmed=args.confirm_trial)
        elif args.command=="prepare-upgrade":
            from .upgrade import prepare_upgrade
            result=prepare_upgrade(args.source,args.destination,profile_path=args.profile)
        elif args.command=="profile-check":
            profile=load_profile(args.profile,load_organization(args.workspace/"organization.json"))
            result={"valid":True,"backend":profile["backend"],"budget":profile["budget"],"services_started":False}
        elif args.command=="serve":
            opts=["--db",str(args.workspace/"citadel.sqlite3"),"--organization",str(args.workspace/"organization.json"),"--port",str(args.port)]
            if args.budget is not None:opts.extend(["--budget",str(args.budget)])
            if args.profile:opts.extend(["--profile",str(args.profile)])
            for key in ("ollama","docker_image"):
                if getattr(args,key):opts.extend(["--"+key.replace("_","-"),getattr(args,key)])
            for override in args.model_for:opts.extend(["--model-for",override])
            for cap in args.agent_budget:opts.extend(["--agent-budget",cap])
            for url in args.research_url:opts.extend(["--research-url",url])
            return host_main(opts)
        else:
            result = snapshot_database(args.source,args.destination,expected_sha256=getattr(args,"sha256",None))
        print(json.dumps(result,indent=2))
        if args.command in ("validate","evaluate","resilience-check","audit-models","nvidia-trial") and not result["requested_checks_passed"]:
            p.exit(1)
    except UpgradeRefused as exc:
        p.exit(1,f"Upgrade refused: {exc}\n")
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        # No database contents, credentials or request bodies in diagnostic output.
        p.exit(1,f"Operation failed: {type(exc).__name__}\n")

if __name__=="__main__":main()
