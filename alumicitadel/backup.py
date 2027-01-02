"""Explicit operator-only SQLite snapshots. Never overwrite or merge a database."""
from contextlib import closing
from pathlib import Path
import hashlib
import os
import sqlite3
import time
import re
import hmac
from .leases import workspace_lease

_REQUIRED = {"host_organization", "tasks", "task_events", "mail", "memories", "model_budget", "model_usage"}

def _validate(db):
    # Read-only inspection: no triggers or extension loading.
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view') LIMIT 1").fetchone():
        raise ValueError("Unexpected database schema objects")
    if not _REQUIRED <= tables:
        raise ValueError("Not a supported managed AlumiCitadel database")
    if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite integrity check failed")

def inspect_database(path):
    path = Path(path).resolve(strict=True)
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=5)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        _validate(db)
        linked="task_id" in {row[1] for row in db.execute("PRAGMA table_info(model_usage)")}
        return {"integrity": "ok", "bytes": path.stat().st_size,
                "running_tasks": db.execute("SELECT COUNT(*) FROM tasks WHERE json_extract(body,'$.state')='running'").fetchone()[0],
                "failed_tasks": db.execute("SELECT COUNT(*) FROM tasks WHERE json_extract(body,'$.state')='failed'").fetchone()[0],
                "open_budget_reservations": db.execute("SELECT COUNT(*) FROM model_usage WHERE state='reserved'").fetchone()[0],
                "unlinked_open_budget_reservations": db.execute("SELECT COUNT(*) FROM model_usage WHERE state='reserved'"+(" AND task_id IS NULL" if linked else "")).fetchone()[0],
                "interrupted_budget_estimates": db.execute("SELECT COUNT(*) FROM model_usage WHERE state='interrupted'").fetchone()[0],
                "profile_bound": db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='host_profile'").fetchone() is not None,
                "recovery_policy": "reviewer only; no automatic retry or budget release"}

def _file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def snapshot_database(source, destination, *, expected_sha256=None):
    """Copy consistently using SQLite backup, into a new private file only.

    Intended for a stopped local host. A running task is preserved, not retried.
    The organization fingerprint and all reservations are preserved verbatim.
    """
    source = Path(source).resolve(strict=True)
    destination = Path(destination)
    if not destination.parent.is_dir():
        raise ValueError("Destination parent must exist")
    if destination.exists() or destination.is_symlink() or source == destination.resolve():
        raise FileExistsError("Destination already exists")
    if expected_sha256 is not None and (not isinstance(expected_sha256,str) or not re.fullmatch(r"[0-9a-fA-F]{64}",expected_sha256)):
        raise ValueError("Invalid expected SHA-256")
    # Cooperating current-version hosts cannot run against either file.
    # O_EXCL inside the lease remains the final no-overwrite guard.
    with workspace_lease(source), workspace_lease(destination):
        if expected_sha256 is not None:
            # Verified snapshot input must be a closed, self-contained file.
            if any(Path(str(source)+suffix).exists() for suffix in ("-wal","-shm","-journal")):
                raise ValueError("Expected a closed snapshot without SQLite sidecars")
            if not hmac.compare_digest(_file_sha256(source),expected_sha256.lower()):
                raise ValueError("Snapshot SHA-256 mismatch")
        return _snapshot_locked(source,destination)

def _snapshot_locked(source, destination):
    # Exclusive creation refuses existing files, links, and accidental same path.
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    created = True
    try:
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro", uri=True, timeout=5)) as src:
            src.execute("PRAGMA trusted_schema=OFF")
            _validate(src)
            with closing(sqlite3.connect(destination, timeout=5)) as dst:
                deadline = time.monotonic()+60
                def progress(status, remaining, total):
                    if time.monotonic()>deadline:
                        raise TimeoutError("Snapshot time limit exceeded")
                src.backup(dst,pages=128,progress=progress,sleep=0.05)
                dst.execute("PRAGMA trusted_schema=OFF")
                _validate(dst)
        report = {"sha256": _file_sha256(destination), **inspect_database(destination)}
        created = False
        return report
    finally:
        if created:
            destination.unlink(missing_ok=True)
