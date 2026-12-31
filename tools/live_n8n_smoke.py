"""Disposable Linux CI n8n CLI integration against an authenticated loopback host.

No human reviewer token is provided to n8n. Only synthetic task text and
short-lived role tokens enter a temporary bind mount. No workflow activation.
"""
import json
import os
import secrets
import socket
import time
import urllib.request
from uuid import uuid4
from pathlib import Path
import subprocess
import tempfile
import threading
from alumicitadel.host import build_host
from alumicitadel.local_api import create_server

IMAGE=os.environ.get("N8N_TEST_IMAGE","docker.n8n.io/n8nio/n8n:latest")
BASE=Path("integrations/n8n")
def main():
    if os.name!="posix":
        raise RuntimeError("This integration smoke requires disposable Linux host networking")
    with tempfile.TemporaryDirectory() as folder:
        work=Path(folder)
        r=build_host(work/"runtime.sqlite3")
        l=r.provisioner.issue_agent("lead",ttl=900)
        w=r.provisioner.issue_agent("worker",ttl=900)
        h=r.provisioner.issue_human("reviewer",ttl=900)
        # Only mount this child directory; do not mount the AlumiCitadel database.
        exchange=work/"n8n"
        exchange.mkdir(mode=0o700)
        creds=[]
        for identity,token in (("lead",l),("worker",w)):
            creds.append({"id":"citadel"+identity+"00001","name":"CI "+identity,
                          "type":"httpHeaderAuth","data":{"name":"Authorization","value":"Bearer "+token}})
        (exchange/"credentials.json").write_text(json.dumps(creds))
        (exchange/"credentials.json").chmod(0o600)
        # Fresh instance encryption settings are generated specifically for this
        # disposable run and never passed on a command line or committed.
        envfile=exchange/"instance.env"
        envfile.write_text("N8N_ENCRYPTION_KEY="+secrets.token_hex(32)+"\n")
        envfile.chmod(0o600)
        with create_server(r) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                base=["docker","run","--rm","--network","host","--user",f"{os.getuid()}:{os.getgid()}","--env-file",str(envfile),
                      "--volume",f"{exchange}:/work","--env","HOME=/work",
                      "--env","N8N_USER_FOLDER=/work/state","--env","N8N_DIAGNOSTICS_ENABLED=false",
                      "--env","N8N_VERSION_NOTIFICATIONS_ENABLED=false","--env","N8N_TEMPLATES_ENABLED=false",
                      "--env","N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS=true","--entrypoint","n8n",IMAGE]
                def cli(*args,check=True):
                    result=subprocess.run(base+list(args),capture_output=True,text=True,timeout=120)
                    if check and result.returncode:
                        # Redact ephemeral tokens even if the external CLI echoes a header.
                        detail=(result.stdout+result.stderr).replace(l,"[redacted]").replace(w,"[redacted]")[-2000:]
                        raise RuntimeError(f"n8n {args[0]} failed: {detail}")
                    return result.returncode
                def workflow(filename,role,ident,task_id=None):
                    data=json.loads((BASE/filename).read_text())
                    data["id"]=ident
                    node=data["nodes"][1]
                    node["parameters"]["url"]=node["parameters"]["url"].replace("127.0.0.1:8765",f"127.0.0.1:{server.server_port}")
                    node["credentials"]={"httpHeaderAuth":{"id":"citadel"+role+"00001","name":"CI "+role}}
                    if task_id:
                        node["parameters"]["jsonBody"]=json.dumps({"task_id":task_id})
                    name=filename
                    (exchange/name).write_text(json.dumps(data))
                    cli("import:workflow","--input=/work/"+name)
                # Recent n8n versions initialize data-encryption keys on server
                # startup, not on the first CLI credential import.
                with socket.socket() as sock:
                    sock.bind(("127.0.0.1",0))
                    init_port=sock.getsockname()[1]
                name="citadel-n8n-init-"+uuid4().hex
                boot=base[:-3]+["-d","--name",name,"--env","N8N_LISTEN_ADDRESS=127.0.0.1",
                                  "--env",f"N8N_PORT={init_port}","--entrypoint","n8n",IMAGE,"start"]
                # base[-3:] is --entrypoint, n8n, IMAGE
                started=subprocess.run(boot,capture_output=True,text=True,timeout=45)
                if started.returncode:
                    raise RuntimeError("Unable to initialize n8n instance")
                try:
                    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                    deadline=time.monotonic()+90
                    while time.monotonic()<deadline:
                        try:
                            with opener.open(f"http://127.0.0.1:{init_port}/healthz/readiness",timeout=2) as response:
                                if response.status==200:break
                        except OSError:pass
                        time.sleep(1)
                    else:raise RuntimeError("n8n database readiness timed out")
                finally:
                    subprocess.run(["docker","stop","-t","10",name],capture_output=True,timeout=25,check=True)
                if not any(exchange.rglob("database.sqlite")):
                    raise RuntimeError("n8n database was not persisted in the disposable mount")
                cli("import:credentials","--input=/work/credentials.json")
                (exchange/"credentials.json").unlink()
                workflow("submit-task.json","lead","citadelSubmit001")
                cli("execute","--id=citadelSubmit001")
                pending=r.gateway.list_tasks(l)
                if len(pending)!=1 or pending[0]["state"]!="pending":
                    raise AssertionError("n8n submission did not create one pending task")
                task_id=pending[0]["id"]
                workflow("execute-approved-task.json","worker","citadelExecute01",task_id)
                cli("execute","--id=citadelExecute01",check=False)
                if r.gateway.get(l,task_id).state!="pending":
                    raise AssertionError("n8n executed without approval")
                r.gateway.transition(h,task_id,"approve")
                cli("execute","--id=citadelExecute01")
                if r.gateway.get(l,task_id).state!="completed":
                    raise AssertionError("n8n failed to execute approved task")
                workflow("list-tasks.json","lead","citadelList00001")
                cli("execute","--id=citadelList00001")
                print("Real n8n CLI: imported credentials and all three workflows; submitted, denied before review, approved separately, executed, listed.")
            finally:
                server.shutdown()
                thread.join(5)
if __name__=="__main__":main()
