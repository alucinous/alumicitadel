"""Cross-platform smoke test for an independently built wheel and its checksum."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    artifact = Path(sys.argv[1]).absolute()
    wheels = list((artifact/"dist").glob("alumicitadel-*.whl"))
    if len(wheels)!=1:
        raise RuntimeError("Expected one built wheel")
    installer=Path(__file__).with_name("install.py").absolute()
    with tempfile.TemporaryDirectory(prefix="citadel-install-") as folder:
        root=Path(folder)
        destination=root/"installation with spaces"
        cmd=[sys.executable,str(installer),"--wheel",str(wheels[0]),"--checksums",
             str(artifact/"SHA256SUMS.txt"),"--destination",str(destination),"--template","sports_club"]
        report=json.loads(subprocess.run(cmd,check=True,capture_output=True,text=True,timeout=240).stdout)
        assert report["offline_validation_passed"] is True and report["services_started"] is False
        assert report==json.loads((destination/"installation.json").read_text(encoding="utf-8"))
        assert not (destination/"INSTALL_INCOMPLETE").exists()
        workspace=destination/"workspace"
        assert (workspace/"organization.json").is_file()
        assert not (workspace/"citadel.sqlite3").exists()
        python=report["launch_argv"][0]
        assert Path(python).is_file()
        doctor=json.loads(subprocess.run([python,"-I","-m","alumicitadel","doctor","--workspace",str(workspace)],
                          check=True,capture_output=True,text=True,timeout=30,cwd=root).stdout)
        assert doctor["organization_valid"] is True and doctor["database"]=="not created" and doctor["agents"]==6
        evaluation=json.loads(subprocess.run([python,"-I","-m","alumicitadel","evaluate"],
                              check=True,capture_output=True,text=True,timeout=60,cwd=root).stdout)
        assert evaluation["requested_checks_passed"] is True
        assert evaluation["governance"]["passed"]==evaluation["governance"]["total"]==6
        assert evaluation["model_checks"]["status"]=="not requested"
        resilience=json.loads(subprocess.run([python,"-I","-m","alumicitadel","resilience-check"],
                              check=True,capture_output=True,text=True,timeout=90,cwd=root).stdout)
        assert resilience["requested_checks_passed"] is True and resilience["passed"]==resilience["total"]==10
        assert resilience["model_inference"]=="simulated" and resilience["network_requests"]==0
        profile=root/"runtime-profile.json"
        # Construct the profile using the installed wheel, never the source checkout.
        subprocess.run([python,"-I","-c",
            "import json,sys; from pathlib import Path; from alumicitadel.config import load_organization; from alumicitadel.profile import make_profile; Path(sys.argv[2]).write_text(json.dumps(make_profile(load_organization(sys.argv[1]), {'backend':'mock','default_model':None,'docker_image':None,'budget':4096,'model_overrides':{},'agent_limits':{}})),encoding='utf-8')",
            str(workspace/"organization.json"),str(profile)],check=True,capture_output=True,timeout=30,cwd=root)
        checked=json.loads(subprocess.run([python,"-I","-m","alumicitadel","profile-check",str(workspace),str(profile)],
                          check=True,capture_output=True,text=True,timeout=30,cwd=root).stdout)
        assert checked=={"valid":True,"backend":"mock","budget":4096,"services_started":False}
        assert not (workspace/"citadel.sqlite3").exists()
        before=(workspace/"organization.json").read_bytes()
        assert subprocess.run(cmd,capture_output=True,timeout=30).returncode!=0
        assert (workspace/"organization.json").read_bytes()==before
        print("Verified offline wheel installation, independent interpreter, six-agent preset, no service start and no overwrite.")


if __name__=="__main__":
    main()
