"""Opt-in Docker isolation for one fixed mock worker, never arbitrary code.

Uses a trusted locally available image ID and the local engine only. No pull,
mounts, network, inherited container credentials, or in-process fallback.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from uuid import uuid4

class DockerUnavailable(RuntimeError):
    pass

class DockerMockModel:
    def __init__(self, image, timeout=30):
        if not isinstance(image,str) or not re.fullmatch(r"sha256:[a-f0-9]{64}",image):
            raise ValueError("Use a trusted locally installed image ID (sha256:...)")
        if type(timeout) is not int or not 1 <= timeout <= 120:
            raise ValueError("Invalid timeout")
        self.image, self.timeout = image, timeout

    def generate(self,prompt):
        if not isinstance(prompt,str) or not 1<=len(prompt)<=16384:
            raise ValueError("Invalid prompt")
        docker=shutil.which("docker")
        if docker is None:
            raise DockerUnavailable("Docker CLI is unavailable")
        # Select the local engine explicitly; never reuse a remote Docker context.
        host="npipe:////./pipe/docker_engine" if os.name=="nt" else "unix:///var/run/docker.sock"
        env={key:os.environ[key] for key in ("PATH","SYSTEMROOT","WINDIR","HOME","USERPROFILE","TEMP","TMP") if key in os.environ}
        name="alumicitadel-"+uuid4().hex
        with tempfile.TemporaryDirectory() as directory:
            prefix=[str(Path(docker).resolve()),"--config",directory,"--host",host]
            command=prefix+[
                "run","--rm","--name",name,"--pull","never","--network","none",
                "--read-only","--cap-drop","ALL","--security-opt","no-new-privileges",
                "--pids-limit","32","--memory","128m","--cpus","0.5",
                "--user","65534:65534","--tmpfs","/tmp:rw,noexec,nosuid,size=16m",
                "--log-driver","none","--entrypoint","python","-i",self.image,
                "-I","-c","import sys; sys.stdin.buffer.read(65537); print('Simulated response')",
            ]
            try:
                result=subprocess.run(command,input=prompt.encode("utf-8"),capture_output=True,
                    timeout=self.timeout,check=True,shell=False,env=env,cwd=directory)
                if result.stdout.strip()!=b"Simulated response":
                    raise DockerUnavailable("Unexpected worker response")
            except (OSError,subprocess.SubprocessError,DockerUnavailable) as exc:
                # A timed-out CLI can leave a container running. Remove only our
                # unique container name and never fall back to the host worker.
                try:
                    subprocess.run(prefix+["rm","-f",name],capture_output=True,
                        timeout=10,check=False,shell=False,env=env,cwd=directory)
                except (OSError,subprocess.SubprocessError):
                    pass
                raise DockerUnavailable("Isolated worker failed; check local engine and container cleanup") from exc
            return "Simulated response"
