"""Verify a local AlumiCitadel release candidate without extraction or publishing."""

import argparse
import base64
import csv
from email.parser import BytesParser
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import stat
import tarfile
import tomllib
import zipfile

MAX_FILES = 2000
MAX_BYTES = 40 * 1024 * 1024
REQUIRED_RUNTIME = {"alumicitadel/__init__.py", "alumicitadel/cli.py",
                    "alumicitadel/web/index.html", "alumicitadel/web/dashboard.css",
                    "alumicitadel/web/dashboard.js"}
REQUIRED_SOURCE = {"pyproject.toml", "LICENSE", "README.md", "CHANGELOG.md",
                   "SECURITY.md", "PKG-INFO"}


def safe_name(name):
    parts = name.split("/")
    if (not name or "\\" in name or any(p in ("", ".", "..") for p in parts)
            or ":" in name or any(ord(c) < 32 or ord(c) == 127 for c in name)):
        raise ValueError("Unsafe archive member path")
    return PurePosixPath(name).as_posix()


def archive_files(path):
    """Read bounded regular files only; do not extract any archive."""
    result, seen = {}, set()
    total = 0

    def add(name, size, read):
        nonlocal total
        name = safe_name(name)
        if name.casefold() in seen or len(seen) >= MAX_FILES:
            raise ValueError("Duplicate or excessive archive members")
        seen.add(name.casefold())
        if size < 0 or total + size > MAX_BYTES:
            raise ValueError("Archive expands beyond candidate limit")
        total += size
        content = read()
        if len(content) != size:
            raise ValueError("Truncated archive member")
        result[name] = content

    if path.name.endswith(".whl"):
        with zipfile.ZipFile(path) as archive:
            for count, item in enumerate(archive.infolist(),1):
                if count > MAX_FILES:
                    raise ValueError("Excessive archive members")
                mode = stat.S_IFMT(item.external_attr >> 16)
                if item.is_dir():
                    if mode not in (0, stat.S_IFDIR) or item.file_size:
                        raise ValueError("Unsupported wheel directory")
                    safe_name(item.filename.rstrip("/"))
                    continue
                if mode not in (0, stat.S_IFREG) or item.flag_bits & 1:
                    raise ValueError("Unsupported wheel member")
                add(item.filename, item.file_size, lambda: archive.read(item))
    else:
        with tarfile.open(path, "r:gz") as archive:
            for count, item in enumerate(archive,1):
                if count > MAX_FILES:
                    raise ValueError("Excessive archive members")
                if item.isdir():
                    if item.size:
                        raise ValueError("Unexpected directory payload")
                    safe_name(item.name.rstrip("/"))
                    continue
                if not item.isfile():
                    raise ValueError("Unsupported source archive member")
                def read():
                    with archive.extractfile(item) as stream:
                        return stream.read(item.size + 1)
                add(item.name, item.size, read)
    if not result:
        raise ValueError("Empty distribution")
    return result


def metadata(content, version):
    data = BytesParser().parsebytes(content)
    expected = {"Name": "alumicitadel", "Version": version,
                "Requires-Python": ">=3.11", "License-Expression": "MIT"}
    for key, value in expected.items():
        if data.get_all(key) != [value]:
            raise ValueError("Unexpected distribution metadata: " + key)
    if data.get_all("Requires-Dist"):
        raise ValueError("Unexpected runtime dependency")
    return data


def verify_record(files, record_path):
    rows = list(csv.reader(io.StringIO(files[record_path].decode("utf-8"), newline="")))
    covered = set()
    for row in rows:
        if len(row) != 3:
            raise ValueError("Malformed wheel RECORD")
        name, digest, size = row
        if name in covered or name not in files:
            raise ValueError("Unexpected wheel RECORD entry")
        covered.add(name)
        if name == record_path:
            if digest or size:
                raise ValueError("Invalid RECORD self-entry")
        else:
            body = files[name]
            expected = "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(body).digest()).decode("ascii").rstrip("=")
            if digest != expected or size != str(len(body)):
                raise ValueError("Wheel RECORD content mismatch")
    if covered != set(files):
        raise ValueError("Wheel RECORD omits files")


def verify(root, version):
    root = Path(root)
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:(?:a|b|rc)[0-9]+)?(?:\.dev[0-9]+)?", version):
        raise ValueError("Unsupported candidate version")
    names = {f"alumicitadel-{version}-py3-none-any.whl", f"alumicitadel-{version}.tar.gz"}
    dist = root / "dist"
    if {p.name for p in dist.iterdir()} != names:
        raise ValueError("Expected exactly one version-matched wheel and source archive")
    manifest = root / "SHA256SUMS.txt"
    with manifest.open("rb") as stream:
        raw = stream.read(8193)
    if len(raw) > 8192:
        raise ValueError("Checksum manifest exceeds limit")
    hashes = {}
    for line in raw.decode("ascii").splitlines():
        match = re.fullmatch(r"([a-f0-9]{64}) [ *]dist/([^/]+)", line)
        if not match or match[2] not in names or match[2] in hashes:
            raise ValueError("Unexpected checksum manifest entry")
        hashes[match[2]] = match[1]
    if set(hashes) != names:
        raise ValueError("Checksum manifest does not cover both distributions")
    for name, expected in hashes.items():
        path = dist / name
        if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_BYTES:
            raise ValueError("Unexpected distribution file")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError("Distribution checksum mismatch")
    wheel = archive_files(dist / next(n for n in names if n.endswith(".whl")))
    tar = archive_files(dist / next(n for n in names if n.endswith(".tar.gz")))
    info = f"alumicitadel-{version}.dist-info/"
    prefix = f"alumicitadel-{version}/"
    if any(not n.startswith(prefix) for n in tar):
        raise ValueError("Unexpected source archive root")
    source = {n[len(prefix):]: body for n, body in tar.items()}
    if not REQUIRED_SOURCE <= source.keys():
        raise ValueError("Source distribution is missing required metadata or documentation")
    for n in wheel:
        if not n.startswith(("alumicitadel/", info)):
            raise ValueError("Unexpected wheel member")
    metadata(wheel[info+"METADATA"], version)
    metadata(source["PKG-INFO"], version)
    project = tomllib.loads(source["pyproject.toml"].decode("utf-8"))["project"]
    if project["name"] != "alumicitadel" or project["version"] != version or project["dependencies"]:
        raise ValueError("Source project configuration mismatch")
    verify_record(wheel, info+"RECORD")
    runtime = {n: body for n, body in wheel.items() if n.startswith("alumicitadel/")}
    source_runtime = {n: body for n, body in source.items() if n.startswith("alumicitadel/")}
    if not REQUIRED_RUNTIME <= runtime.keys() or runtime != source_runtime:
        raise ValueError("Wheel/source runtime files differ or required assets are missing")
    if any(not n.endswith((".py", ".html", ".css", ".js")) for n in runtime):
        raise ValueError("Unexpected runtime file type")
    return {"version": version, "sha256": dict(sorted(hashes.items())),
            "runtime_files": len(runtime), "runtime_content_matches": True,
            "wheel_record_valid": True, "published": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.candidate, args.version), indent=2))
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"Candidate rejected: {type(exc).__name__}\n")


if __name__ == "__main__":
    main()
