"""Explicit operator-only SQLite snapshots. Never overwrite or merge a database."""
from contextlib import closing
from pathlib import Path
import hashlib
import os
import sqlite3
import time

_REQUIRED = {"host_organization", "tasks", "task_events", "mail", "memories", "model_budget", "model_usage"}

def _validate(db):
    # Read-only inspection: no triggers or extension loading.
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not _REQUIRED <= tables:
        raise ValueError("Not a supported managed AlumiCitadel database")
    if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite integrity check failed")

def inspect_database(path):
    path = Path(path).resolve(strict=True)
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=5)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        _validate(db)
        return {"integrity": "ok", "bytes": path.stat().st_size,
                "running_tasks": db.execute("SELECT COUNT(*) FROM tasks WHERE json_extract(body,'$.state')='running'").fetchone()[0]}

def snapshot_database(source, destination):
    """Copy consistently using SQLite backup, into a new private file only.

    Intended for a stopped local host. A running task is preserved, not retried.
    The organization fingerprint and all reservations are preserved verbatim.
    """
    source = Path(source).resolve(strict=True)
    destination = Path(destination)
    if not destination.parent.is_dir():
        raise ValueError("Destination parent must exist")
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
        digest = hashlib.sha256()
        with destination.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024*1024), b""):
                digest.update(chunk)
        report = {"sha256": digest.hexdigest(), **inspect_database(destination)}
        created = False
        return report
    finally:
        if created:
            destination.unlink(missing_ok=True)
