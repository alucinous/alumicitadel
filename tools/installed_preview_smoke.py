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
        before=(workspace/"organization.json").read_bytes()
        assert subprocess.run(cmd,capture_output=True,timeout=30).returncode!=0
        assert (workspace/"organization.json").read_bytes()==before
        print("Verified offline wheel installation, independent interpreter, six-agent preset, no service start and no overwrite.")


if __name__=="__main__":
    main()
