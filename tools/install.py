"""Install a trusted AlumiCitadel wheel offline into a new dedicated directory."""
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import venv

PRESETS = ("corporation", "sports_club", "research_lab", "game_studio", "monarchy", "custom")
WHEEL = re.compile(r"alumicitadel-[0-9][A-Za-z0-9.]*-py3-none-any\.whl", re.ASCII)
LINE = re.compile(r"([a-fA-F0-9]{64}) [ *]([^\r\n]+)", re.ASCII)


def expected_digest(wheel, checksums):
    if not WHEEL.fullmatch(wheel.name) or not wheel.is_file():
        raise ValueError("Expected an AlumiCitadel universal wheel")
    with checksums.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("Checksum manifest too large")
    matches = []
    for line in raw.decode("ascii").splitlines():
        match = LINE.fullmatch(line)
        if not match:
            raise ValueError("Invalid checksum manifest")
        if match[2] in (wheel.name, "dist/" + wheel.name):
            matches.append(match[1].lower())
    if len(matches) != 1:
        raise ValueError("Expected exactly one checksum for this wheel")
    return matches[0]


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def install(wheel, checksums, destination, template="custom"):
    if sys.version_info < (3, 11) or template not in PRESETS:
        raise ValueError("Unsupported Python or preset")
    wheel, checksums, destination = map(Path, (wheel, checksums, destination))
    digest = expected_digest(wheel, checksums)
    if not hmac.compare_digest(sha256(wheel), digest):
        raise ValueError("Wheel checksum mismatch")
    # Do not resolve the destination before mkdir: existing symlinks, including
    # broken ones, must be refused. No overwrites, even on a failed reinstall.
    destination.mkdir(mode=0o700, parents=False, exist_ok=False)
    destination = destination.absolute()
    marker = destination / "INSTALL_INCOMPLETE"
    marker.write_text("Installation did not finish. Use a new destination to retry.\n", encoding="utf-8")
    staged = destination / wheel.name
    with wheel.open("rb") as source, staged.open("xb") as output:
        shutil.copyfileobj(source, output)
    if not hmac.compare_digest(sha256(staged), digest):
        raise ValueError("Copied wheel checksum mismatch")
    environment = destination / "venv"
    venv.EnvBuilder(with_pip=True).create(environment)
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    # Isolated Python and pip, no dependency resolution, index or cache.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PIP_", "PYTHON"))}
    env["PIP_CONFIG_FILE"] = os.devnull
    def run(*args):
        result = subprocess.run([str(python), "-I", *args], cwd=destination, env=env,
                                capture_output=True, text=True, timeout=180, check=True)
        return result.stdout
    run("-m", "pip", "--isolated", "--disable-pip-version-check", "install", "--no-index",
        "--no-deps", "--no-cache-dir", str(staged))
    validation = json.loads(run("-m", "alumicitadel", "validate"))
    if validation.get("requested_checks_passed") is not True:
        raise RuntimeError("Offline validation failed")
    workspace = destination / "workspace"
    run("-m", "alumicitadel", "init", str(workspace), "--template", template)
    receipt = {"wheel": wheel.name, "sha256": digest, "offline_validation_passed": True,
               "workspace": str(workspace), "template": template,
               "launch_argv": [str(python), "-I", "-m", "alumicitadel", "serve", str(workspace)],
               "services_started": False}
    with (destination / "installation.json").open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2)
        stream.write("\n")
    staged.unlink()
    marker.unlink()
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--checksums", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--template", choices=PRESETS, default="custom")
    args = parser.parse_args(argv)
    try:
        result = install(args.wheel, args.checksums, args.destination, args.template)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, "Installation failed: " + type(exc).__name__ +
                    ". Existing data was not replaced; inspect the destination before retrying.\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
