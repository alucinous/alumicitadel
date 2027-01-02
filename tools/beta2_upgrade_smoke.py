"""Verify copy-only upgrade from the actual published Beta 2 wheel.

Caller supplies the downloaded public release wheel and verified candidate.
The historical wheel is pinned to the digest recorded on its GitHub release.
All fixtures, environments and receipts are disposable.
"""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import venv

BETA2_WHEEL = "alumicitadel-0.1.0b2-py3-none-any.whl"
BETA2_SHA256 = "3333fd370bb6be9afe9dc22c0549b83ac093a50215dbdbebf44db31aa295ce41"

# Executed only in the verified historical wheel environment.
_CREATE = """
import json,sys
from pathlib import Path
from importlib.metadata import version
from alumicitadel.config import export_organization
from alumicitadel.host import build_host
from alumicitadel.presets import get_preset
from alumicitadel.profile import make_profile
assert version("alumicitadel") == "0.1.0b2"
root=Path(sys.argv[1]);root.mkdir()
org=get_preset("custom")
export_organization(org,root/"organization.json")
settings={"backend":"mock","default_model":None,"docker_image":None,
          "budget":4096,"model_overrides":{},"agent_limits":{"supervisor":2048}}
mode=sys.argv[2]
if mode=="schema2":
    settings.update(backend="ollama",default_model="qwen2.5:3b",
                    task_model_overrides={"supervisor":{"research":"qwen2.5:3b"}},
                    local_resource_policy={"min_available_ram_mib":256})
if mode!="unbound":
    profile=make_profile(org,settings)
    (root/"profile.json").write_text(json.dumps(profile),encoding="utf-8")
    r=build_host(root/"citadel.sqlite3",organization=org,profile=profile)
else:
    r=build_host(root/"citadel.sqlite3",organization=org,budget=4096,agent_limits={"supervisor":2048})
lead=r.provisioner.issue_agent("leader")
worker=r.provisioner.issue_agent("supervisor")
human=r.provisioner.issue_human("reviewer")
done=r.gateway.submit(lead,"supervisor","skill.word_count" if mode=="schema2" else "research","Synthetic task")
r.gateway.transition(human,done.id,"approve")
r.executor.run(worker,done.id)
running=r.gateway.submit(lead,"supervisor","research","Synthetic interrupted task")
r.gateway.transition(human,running.id,"approve")
r.gateway._start_execution(worker,running.id)
r.budget.reserve("supervisor","local",25,task_id=running.id)
pending=r.gateway.submit(lead,"supervisor","research","Synthetic pending task")
r.mail.send(lead,"supervisor","Synthetic message")
r.memory.write(human,"supervisor","Synthetic private memory")
r.memory.write(human,None,"Synthetic shared memory")
draft=r.read_draft(human)
r.save_draft(human,draft["revision"],draft["organization"])
print(json.dumps({"completed":done.id,"running":running.id,"pending":pending.id,"remaining":r.budget.remaining}))
"""

_CHECK = """
import json,sys
from pathlib import Path
from alumicitadel.config import load_organization
from alumicitadel.host import build_host
from alumicitadel.profile import load_profile
root=Path(sys.argv[1]);fixture=json.loads(sys.argv[2])
org=load_organization(root/"organization.json")
profile=root/"runtime-profile.json"
r=build_host(root/"citadel.sqlite3",organization=org,**(
    {"profile":load_profile(profile,org)} if profile.exists() else
    {"budget":4096,"agent_limits":{"supervisor":2048}}))
human=r.provisioner.issue_human("reviewer")
agent=r.provisioner.issue_agent("supervisor")
lead=r.provisioner.issue_agent("leader")
assert [r.gateway.get(human,fixture[k]).state for k in ("completed","running","pending")]==["completed","running","pending"]
assert r.budget.remaining==fixture["remaining"]
assert len(r.mail.peek(agent))==1 and not r.mail.peek(lead)
assert len(r.memory.read(agent))==2 and len(r.memory.read(lead))==1
assert r.read_draft(human)["revision"]==1
assert r.budget.recovery_status()["open_reservations"]==1
try: r.executor.run(agent,fixture["pending"])
except PermissionError: pass
else: raise AssertionError("Unapproved task ran")
r.executor.recover(human,fixture["running"])
assert r.budget.remaining==fixture["remaining"]
assert r.budget.recovery_status()["interrupted_estimates"]==1
assert r.gateway.get(human,fixture["running"]).state=="failed"
print(json.dumps({"retained_tasks":3,"recovery_passed":True,"remaining_preserved":True}))
"""


def _run(python, root, *args):
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith(("PYTHON","PIP_"))}
    env["PIP_CONFIG_FILE"]=os.devnull
    result=subprocess.run([str(python),"-I",*args],cwd=root,env=env,
                          timeout=180,capture_output=True,text=True)
    if result.returncode:
        # Only fixed synthetic inputs. Avoid forwarding paths/tokens or arbitrary output.
        raise RuntimeError(f"Isolated {args[0]} process failed with exit code {result.returncode}")
    return result.stdout


def _environment(path,wheel,root):
    venv.EnvBuilder(with_pip=True).create(path)
    python=path/("Scripts/python.exe" if os.name=="nt" else "bin/python")
    _run(python,root,"-m","pip","--isolated","--disable-pip-version-check","install",
         "--no-index","--no-deps","--no-cache-dir",str(wheel))
    return python


def _old_rows(path):
    tables=("host_organization","host_profile","tasks","task_events","model_usage","model_budget",
            "model_agent_limits","mail","memories","organization_drafts")
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        return {t:db.execute("SELECT * FROM "+t+" ORDER BY rowid").fetchall() for t in tables
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(t,)).fetchone()}


def exercise(old_wheel, candidate_wheel):
    old_wheel,candidate_wheel=Path(old_wheel).resolve(strict=True),Path(candidate_wheel).resolve(strict=True)
    if old_wheel.name!=BETA2_WHEEL or hashlib.sha256(old_wheel.read_bytes()).hexdigest()!=BETA2_SHA256:
        raise ValueError("Historical Beta 2 wheel does not match the pinned release digest")
    if candidate_wheel.name==BETA2_WHEEL:
        raise ValueError("Expected a separate verified candidate")
    with tempfile.TemporaryDirectory(prefix="citadel-beta2-upgrade-") as folder:
        root=Path(folder)
        old=_environment(root/"old venv",old_wheel,root)
        new=_environment(root/"new venv",candidate_wheel,root)
        cases=[]
        for mode in ("unbound","schema1","schema2"):
            source=root/(mode+" source")
            dest=root/(mode+" prepared")
            fixture=json.loads(_run(old,root,"-c",_CREATE,str(source),mode))
            db=source/"citadel.sqlite3"
            before=hashlib.sha256(db.read_bytes()).hexdigest()
            rows=_old_rows(db)
            opts=[] if mode=="unbound" else ["--profile",str(source/"profile.json")]
            receipt=json.loads(_run(new,root,"-m","alumicitadel","prepare-upgrade",str(source),str(dest),*opts))
            assert receipt["prepared"] and receipt["source_database_sha256"]==before
            assert receipt["inference_requests"]==0 and not receipt["services_started"]
            assert receipt["profile_schema"]=={"unbound":None,"schema1":1,"schema2":2}[mode]
            assert _old_rows(dest/"citadel.sqlite3")==rows
            checks=json.loads(_run(new,root,"-c",_CHECK,str(dest),json.dumps(fixture)))
            assert hashlib.sha256(db.read_bytes()).hexdigest()==before and _old_rows(db)==rows
            cases.append({"mode":mode,"all_original_rows_preserved":True,"original_database_unchanged":True,**checks})
        return {"historical_version":"0.1.0b2","historical_wheel_sha256":BETA2_SHA256,
                "candidate_wheel":candidate_wheel.name,"cases":cases,"passed":len(cases)}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("old_wheel",type=Path)
    p.add_argument("candidate_wheel",type=Path)
    args=p.parse_args()
    report=exercise(args.old_wheel,args.candidate_wheel)
    print(json.dumps(report,indent=2))


if __name__=="__main__":main()
