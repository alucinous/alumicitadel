"""Cross-process execution/workspace leases on a trusted local filesystem.

Lease files are intentionally retained: unlinking a locked inode can allow a
second independent lock. Never place databases or leases on shared/NFS storage
or permit untrusted writers to the directory.
"""
from contextlib import contextmanager
from pathlib import Path
import os
import re

class ExecutionBusy(RuntimeError):
    pass

@contextmanager
def _claim_file(path):
    # Shared implementation; both the host and operator commands must use it.
    with path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise ExecutionBusy("Local lease unavailable") from exc
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise ExecutionBusy("Local lease unavailable") from exc
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

@contextmanager
def workspace_lease(database):
    """Exclusive cooperative lease for CLI host and offline snapshot commands."""
    path = Path(str(Path(database).resolve()) + ".host.lock")
    with _claim_file(path):
        yield

class ExecutionLeases:
    def __init__(self, database):
        self.directory = Path(str(Path(database).resolve()) + ".leases")
        self.directory.mkdir(mode=0o700, exist_ok=True)

    @contextmanager
    def claim(self, task_id):
        if not isinstance(task_id, str) or not re.fullmatch(r"[0-9a-f]{32}", task_id):
            raise ValueError("Invalid task ID")
        with _claim_file(self.directory / task_id):
            yield

    @contextmanager
    def model_slot(self):
        """One cooperative low-memory slot per database, shared by generation and embeddings."""
        with _claim_file(self.directory / ".model-slot"):
            yield
