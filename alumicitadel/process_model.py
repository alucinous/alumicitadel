"""Separate trusted mock worker process, not an OS security sandbox."""
import subprocess
import sys

class ProcessMockModel:
    def generate(self, prompt):
        if not isinstance(prompt,str) or not 1 <= len(prompt) <= 16384:
            raise ValueError("Invalid prompt")
        result = subprocess.run([sys.executable, "-I", "-c",
            "import sys; sys.stdin.buffer.read(65537); print('Simulated response')"],
            input=prompt.encode("utf-8"), capture_output=True, timeout=10,
            check=True, shell=False)
        return result.stdout.decode("utf-8").strip()
