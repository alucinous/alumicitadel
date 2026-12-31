"""Separate trusted mock worker process, not an OS security sandbox."""
import os
import tempfile
import subprocess
import sys

class ProcessMockModel:
    def generate(self, prompt):
        if not isinstance(prompt,str) or not 1 <= len(prompt) <= 16384:
            raise ValueError("Invalid prompt")
        # Fixed trusted worker, minimal environment, fresh working directory.
        # This reduces accidental exposure; it does NOT restrict OS permissions.
        env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, "-I", "-c",
                "import sys; sys.stdin.buffer.read(65537); print('Simulated response')"],
                input=prompt.encode("utf-8"), capture_output=True, timeout=10,
                check=True, shell=False, cwd=directory, env=env)
        return result.stdout.decode("utf-8").strip()

