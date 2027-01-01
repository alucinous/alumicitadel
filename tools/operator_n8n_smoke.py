"""Run real n8n workflow acceptance on a local Windows/Linux Docker engine.

Use the verified candidate artifact and two immutable, installed image IDs.
No pulls, host networking, published ports, existing containers, or user data.
The Python host and n8n share an otherwise disconnected network namespace.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from uuid import uuid4

WORKFLOWS = {
    "submit-task.json": ("lead", "citadelSubmit001", "/tasks/submit"),
    "execute-approved-task.json": ("worker", "citadelExecute01", "/tasks/run"),
    "list-tasks.json": ("lead", "citadelList00001", "/tasks/list"),
}
PRIVATE = Path("/tmp/citadel-private")
EXCHANGE = Path("/exchange")
URL = "http://127.0.0.1:8765"
SCRIPT = "/tmp/operator_n8n_smoke.py"
IMAGE_ID = re.compile(r"sha256:[a-f0-9]{64}")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def candidate_files(root, version, staging):
    """Check the reviewed artifact's digest manifest; read exactly three templates."""
    require(bool(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:(?:a|b|rc)[0-9]+)?(?:\.dev[0-9]+)?", version)),
            "Invalid candidate version")
    prefix = f"alumicitadel-{version}"
    names = (prefix + "-py3-none-any.whl", prefix + ".tar.gz")
    with (root/"SHA256SUMS.txt").open("rb") as f:
        raw = f.read(8193)
    require(len(raw) <= 8192, "Oversized manifest")
    hashes = {}
    for line in raw.decode("ascii").splitlines():
        match = re.fullmatch(r"([a-f0-9]{64}) [ *]dist/([^/]+)", line)
        require(match is not None and match[2] in names and match[2] not in hashes, "Unexpected manifest entry")
        hashes[match[2]] = match[1]
    require(set(hashes) == set(names), "Candidate files missing from manifest")
    for name in names:
        path = root/"dist"/name
        require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 40*1024*1024,
                "Invalid candidate file")
        with path.open("rb") as f:
            require(hashlib.file_digest(f, "sha256").hexdigest()==hashes[name], "Candidate checksum mismatch")
    with tarfile.open(root/"dist"/names[1], "r:gz") as tf:
        found = set()
        scanned = 0
        for i, member in enumerate(tf, 1):
            scanned += member.size
            require(i <= 2000 and 0 <= scanned <= 40*1024*1024, "Source archive exceeds limits")
            for name in WORKFLOWS:
                if member.name == f"{prefix}/integrations/n8n/{name}":
                    require(name not in found and member.isfile() and 0 < member.size <= 65536, "Invalid workflow member")
                    with tf.extractfile(member) as f:
                        (staging/name).write_bytes(f.read())
                    found.add(name)
        require(found == set(WORKFLOWS), "Source archive missing workflow templates")
    return root/"dist"/names[0]


def patch_workflow(template, name, task_id=None):
    role, ident, route = WORKFLOWS[name]
    data = json.loads(template)
    require(data.get("active") is False and isinstance(data.get("nodes"), list) and len(data["nodes"])==2,
            "Unexpected workflow template")
    require(data["nodes"][0].get("type")=="n8n-nodes-base.manualTrigger" and
            data["nodes"][1].get("type")=="n8n-nodes-base.httpRequest", "Unexpected workflow nodes")
    node = data["nodes"][1]
    params = node["parameters"]
    require(params.get("url")==URL+route and params.get("method")=="POST" and
            params.get("genericAuthType")=="httpHeaderAuth" and
            "credentials" not in node, "Unexpected workflow transport")
    data["id"] = ident
    node["credentials"]={"httpHeaderAuth":{"id":"citadel"+role+"00001","name":"Acceptance "+role}}
    if route=="/tasks/run":
        require(isinstance(task_id,str) and re.fullmatch(r"[a-f0-9]{32}",task_id) is not None, "Invalid fixture task")
        params["jsonBody"] = json.dumps({"task_id":task_id})
    return data


def write_private(path, obj):
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"w",encoding="utf-8") as f:
        json.dump(obj,f)


def workflow_file(name, task_id=None):
    path = PRIVATE/name
    data = patch_workflow(path.read_text(encoding="utf-8"),name,task_id)
    write_private(EXCHANGE/name,data)


def host_main():
    from alumicitadel.host import build_host
    from alumicitadel.local_api import create_server
    root = PRIVATE
    root.mkdir(mode=0o700,exist_ok=True)
    runtime = build_host(root/"runtime.sqlite3")
    tokens = {"lead": runtime.provisioner.issue_agent("lead",ttl=900),
              "worker": runtime.provisioner.issue_agent("worker",ttl=900),
              "reviewer": runtime.provisioner.issue_human("reviewer",ttl=900)}
    write_private(root/"sessions.json",tokens)
    creds=[{"id":"citadel"+role+"00001","name":"Acceptance "+role,"type":"httpHeaderAuth",
            "data":{"name":"Authorization","value":"Bearer "+tokens[role]}} for role in ("lead","worker")]
    write_private(EXCHANGE/"credentials.json",creds)
    workflow_file("submit-task.json")
    workflow_file("list-tasks.json")
    with create_server(runtime,port=8765) as server:
        base = server.RequestHandlerClass
        class AcceptanceHandler(base):
            def _reply(self,status,payload):
                # Record only fixture route/status, never request headers or bodies.
                if self.path in ("/tasks/run", "/tasks/list"):
                    with (root/"http-status.log").open("a",encoding="ascii") as f:
                        f.write(f"{self.path} {status}\n")
                super()._reply(status,payload)
        server.RequestHandlerClass = AcceptanceHandler
        server.serve_forever()


def api(route, token, body=None):
    req=urllib.request.Request(URL+route, data=json.dumps(body or {}).encode(),
                               headers={"Content-Type":"application/json","Authorization":"Bearer "+token})
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req,timeout=8) as response:
        data=json.load(response)
    return data["data"]


def host_control(action):
    tokens=json.loads((PRIVATE/"sessions.json").read_text(encoding="utf-8"))
    if action=="ready":
        # Health and prepared credentials are both checked; no task list visit.
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(URL+"/health",timeout=3) as response:
            require(response.status==200,"Host readiness failed")
        require((EXCHANGE/"credentials.json").is_file(),"Credential fixture not ready")
        return
    if action=="clean-creds":
        (EXCHANGE/"credentials.json").unlink()
        return
    if action in ("arm-list","listed"):
        # Do not perform another list request that would pollute this evidence.
        statuses=(PRIVATE/"http-status.log").read_text().splitlines()
        count=statuses.count("/tasks/list 200")
        marker=PRIVATE/"list-baseline.json"
        if action=="arm-list":
            write_private(marker,count)
        else:
            require(count==json.loads(marker.read_text())+1 and statuses[-1]=="/tasks/list 200",
                    "Exactly one additional n8n list request was not observed")
        return
    rows=api("/tasks/list",tokens["reviewer"])
    require(len(rows)==1,"Expected one synthetic task")
    row=rows[0]
    if action=="prepare-execution":
        require(row["state"]=="pending","Submission not pending")
        workflow_file("execute-approved-task.json",row["id"])
    elif action=="approve-after-denial":
        require(row["state"]=="pending","Task ran without approval")
        statuses=(PRIVATE/"http-status.log").read_text().splitlines()
        require("/tasks/run 403" in statuses,"Actual HTTP denial was not observed")
        approved=api("/tasks/approve",tokens["reviewer"],{"task_id":row["id"]})
        require(approved["state"]=="approved","Independent approval failed")
    elif action=="completed":
        require(row["state"]=="completed","Approved task did not complete")
        statuses=(PRIVATE/"http-status.log").read_text().splitlines()
        require("/tasks/run 200" in statuses,"Successful execution was not observed")
    else:
        raise RuntimeError("Unknown fixture control")


class Docker:
    def __init__(self, directory):
        binary=shutil.which("docker")
        require(binary is not None,"Docker CLI not found")
        endpoint="npipe:////./pipe/docker_engine" if os.name=="nt" else "unix:///var/run/docker.sock"
        self.prefix=[str(Path(binary).resolve()),"--config",str(directory),"--host",endpoint]
        self.env={k:os.environ[k] for k in ("PATH","SYSTEMROOT","WINDIR","HOME","USERPROFILE","TEMP","TMP") if k in os.environ}
        self.directory=directory

    def run(self,*args,timeout=180,check=True):
        result=subprocess.run(self.prefix+list(map(str,args)),env=self.env,cwd=self.directory,
                              capture_output=True,text=True,encoding="utf-8",errors="replace",
                              timeout=timeout,check=False,shell=False)
        if check and result.returncode:
            # Raw n8n stdout/stderr may contain ephemeral credentials.
            raise RuntimeError("Docker step failed: "+str(args[0]))
        return result

    def owns(self,kind,name,label):
        args=["container","ls","-a"] if kind=="container" else ["volume","ls"]
        field="{{.Names}}" if kind=="container" else "{{.Name}}"
        result=self.run(*args,"--filter","label=alumicitadel.acceptance="+label,"--format",field,timeout=15)
        return name in result.stdout.splitlines()

    def cleanup(self,kind,name,label):
        if not self.owns(kind,name,label):
            return True
        args=("rm","-f",name) if kind=="container" else ("rm",name)
        return self.run(kind,*args,check=False,timeout=30).returncode==0 and not self.owns(kind,name,label)


def acceptance(root, version, python_image, n8n_image):
    require(all(IMAGE_ID.fullmatch(x) for x in (python_image,n8n_image)), "Use exact installed image IDs")
    run_id=uuid4().hex
    host="citadel-accept-host-"+run_id
    boot="citadel-accept-init-"+run_id
    cli_name="citadel-accept-cli-"+run_id
    volume="citadel-accept-data-"+run_id
    label="alumicitadel.acceptance="+run_id
    stage="preflight"
    cleaned=False
    with tempfile.TemporaryDirectory(prefix="citadel-accept-") as path:
        staging=Path(path)
        wheel=candidate_files(root,version,staging)
        d=Docker(staging)
        require(d.run("version","--format","{{.Server.Os}}",timeout=15).stdout.strip()=="linux",
                "Local Linux Docker engine required")
        for image in (python_image,n8n_image):
            require(d.run("image","inspect","--format","{{.Id}}",image,timeout=15).stdout.strip()==image,
                    "Trusted image is not installed")
        def step(name):
            nonlocal stage
            stage=name
            print("Acceptance:",name,flush=True)
        def control(action,check=True):
            return d.run("exec","--user","1000:1000",host,"python",SCRIPT,"_control",action,check=check,timeout=20)
        def wait(probe,seconds=90):
            deadline=time.monotonic()+seconds
            while time.monotonic()<deadline:
                if probe().returncode==0:
                    return
                time.sleep(1)
            raise RuntimeError("Readiness timed out")
        common=["--pull","never","--label",label,"--cap-drop","ALL","--security-opt","no-new-privileges",
                "--mount",f"type=volume,source={volume},target=/exchange"]
        n8n=["--network","container:"+host,"--user","1000:1000","--memory","1g","--cpus","1.5","--pids-limit","256",
             "--env","HOME=/exchange","--env","N8N_USER_FOLDER=/exchange/state",
             "--env","N8N_DIAGNOSTICS_ENABLED=false","--env","N8N_VERSION_NOTIFICATIONS_ENABLED=false",
             "--env","N8N_TEMPLATES_ENABLED=false","--env","N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS=true",
             "--env","N8N_LISTEN_ADDRESS=127.0.0.1","--env","N8N_PORT=5678","--entrypoint","n8n"]
        def cli(*args,check=True):
            return d.run("run","--rm","--name",cli_name,*common,*n8n,n8n_image,*args,check=check)
        try:
            step("create isolated fixtures")
            d.run("volume","create","--label",label,volume)
            d.run("run","-d","--name",host,*common,"--network","none","--memory","256m","--cpus","1","--pids-limit","128",
                  "--user","0:0","--entrypoint","python",python_image,"-c","import time; time.sleep(1800)")
            # Set permissions before any credentials exist. Only the test UID writes the volume.
            d.run("exec","--user","0:0",host,"python","-c","import os; os.chmod('/exchange',0o1777)")
            d.run("exec","--user","1000:1000",host,"python","-c","import os; os.mkdir('/tmp/citadel-private',0o700)")
            d.run("cp",str(wheel),host+":/tmp/"+wheel.name)
            d.run("cp",str(Path(__file__).resolve()),host+":"+SCRIPT)
            for filename in WORKFLOWS:
                d.run("cp",str(staging/filename),host+":/tmp/citadel-private/"+filename)
            d.run("exec","--user","0:0",host,"python","-m","pip","--isolated","--disable-pip-version-check","install",
                  "--no-index","--no-deps","--no-cache-dir","/tmp/"+wheel.name)
            d.run("exec","-d","--user","1000:1000",host,"python",SCRIPT,"_host")
            wait(lambda:control("ready",check=False),seconds=30)
            step("initialize fresh n8n database")
            d.run("run","-d","--name",boot,*common,*n8n,n8n_image,"start")
            wait(lambda:d.run("exec",host,"python","-c",
                "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5678/healthz/readiness',timeout=2).close()",
                check=False,timeout=8))
            d.run("stop","-t","10",boot,timeout=25)
            require(d.cleanup("container",boot,run_id),"Failed to remove initialization container")
            step("import temporary credentials and submission workflow")
            cli("import:credentials","--input=/exchange/credentials.json")
            control("clean-creds")
            cli("import:workflow","--input=/exchange/submit-task.json")
            cli("execute","--id=citadelSubmit001")
            control("prepare-execution")
            step("deny execution before independent approval")
            cli("import:workflow","--input=/exchange/execute-approved-task.json")
            cli("execute","--id=citadelExecute01",check=False)
            control("approve-after-denial")
            step("execute approved task and list via n8n")
            cli("execute","--id=citadelExecute01")
            control("completed")
            cli("import:workflow","--input=/exchange/list-tasks.json")
            control("arm-list")
            cli("execute","--id=citadelList00001")
            control("listed")
        except (OSError,RuntimeError,subprocess.SubprocessError) as exc:
            raise RuntimeError("Acceptance failed at "+stage+" ("+type(exc).__name__+")") from None
        finally:
            outcomes=[]
            for name in (cli_name,boot,host):
                try:outcomes.append(d.cleanup("container",name,run_id))
                except (OSError,RuntimeError,subprocess.SubprocessError):outcomes.append(False)
            try:outcomes.append(d.cleanup("volume",volume,run_id))
            except (OSError,RuntimeError,subprocess.SubprocessError):outcomes.append(False)
            cleaned=all(outcomes)
            if not cleaned:
                print("Cleanup incomplete for acceptance resources only:",run_id,file=sys.stderr)
        require(cleaned,"Acceptance cleanup incomplete")
    return {"candidate":version,"n8n_workflows":"passed","synthetic_submission":"passed",
            "denied_before_approval":"passed","independent_approval":"passed",
            "approved_execution":"passed","list_workflow":"passed","isolated_network":"none + shared namespace",
            "existing_containers_used":False,"cleanup":"passed"}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--candidate-root",required=True,type=Path)
    p.add_argument("--version",required=True)
    p.add_argument("--python-image",required=True)
    p.add_argument("--n8n-image",required=True)
    args=p.parse_args()
    try:
        print(json.dumps(acceptance(args.candidate_root.resolve(),args.version,args.python_image,args.n8n_image),indent=2))
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError,tarfile.TarError) as exc:
        p.exit(1,"Acceptance not completed: "+(str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__)+"\n")


if __name__=="__main__":
    # These internal modes run only in the disposable Python fixture.
    if sys.argv[1:]==["_host"]:
        host_main()
    elif len(sys.argv)==3 and sys.argv[1]=="_control":
        host_control(sys.argv[2])
    else:
        main()
