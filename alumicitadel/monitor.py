"""Bounded local operator metrics; no prompts, tokens, credentials or paths."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import os
import shutil
import sqlite3
import sys
import time
from .resources import memory_snapshot

def _rss_bytes(peak):
    try:
        if os.name=="nt":
            import ctypes
            from ctypes import wintypes
            class Counters(ctypes.Structure):
                _fields_=[("cb",wintypes.DWORD),("PageFaultCount",wintypes.DWORD),
                          ("PeakWorkingSetSize",ctypes.c_size_t),("WorkingSetSize",ctypes.c_size_t),
                          ("QuotaPeakPagedPoolUsage",ctypes.c_size_t),("QuotaPagedPoolUsage",ctypes.c_size_t),
                          ("QuotaPeakNonPagedPoolUsage",ctypes.c_size_t),("QuotaNonPagedPoolUsage",ctypes.c_size_t),
                          ("PagefileUsage",ctypes.c_size_t),("PeakPagefileUsage",ctypes.c_size_t)]
            get_process=ctypes.windll.kernel32.GetCurrentProcess
            get_process.restype=wintypes.HANDLE
            get_memory=ctypes.windll.psapi.GetProcessMemoryInfo
            get_memory.argtypes=[wintypes.HANDLE,ctypes.POINTER(Counters),wintypes.DWORD]
            get_memory.restype=wintypes.BOOL
            c=Counters()
            c.cb=ctypes.sizeof(c)
            return int(c.PeakWorkingSetSize if peak else c.WorkingSetSize) if get_memory(get_process(),ctypes.byref(c),c.cb) else None
        if not peak:
            if sys.platform.startswith("linux"):
                return int(Path("/proc/self/statm").read_text().split()[1])*os.sysconf("SC_PAGE_SIZE")
            return None
        import resource
        rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform.startswith("linux"):return int(rss)*1024
        if sys.platform=="darwin":return int(rss)
    except (ImportError,AttributeError,OSError,ValueError,IndexError):
        pass
    return None

def peak_rss_bytes():
    return _rss_bytes(True)

def current_rss_bytes():
    return _rss_bytes(False)

class ResourceMonitor:
    def __init__(self,path):
        self._path=Path(path)
        self._started=time.monotonic()
        self._cpu_start=time.process_time()
        with closing(sqlite3.connect(str(self._path))) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS resource_samples (seq INTEGER PRIMARY KEY, created_utc TEXT NOT NULL, body TEXT NOT NULL)")
    def snapshot(self):
        disk=shutil.disk_usage(self._path.parent)
        storage=0
        for suffix in ("","-wal","-shm","-journal"):
            try:storage+=Path(str(self._path)+suffix).stat().st_size
            except FileNotFoundError:pass
        with closing(sqlite3.connect(str(self._path))) as db:
            db.execute("BEGIN")
            states=dict(db.execute("SELECT json_extract(body,'$.state'),COUNT(*) FROM tasks GROUP BY json_extract(body,'$.state')"))
            mail=db.execute("SELECT COUNT(*) FROM mail").fetchone()[0]
            memories=db.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        result={"runtime_uptime_seconds":round(time.monotonic()-self._started,3),
                "host_process_cpu_seconds_since_start":round(time.process_time()-self._cpu_start,3),
                "host_process_peak_rss_bytes":peak_rss_bytes(),
                "host_process_current_rss_bytes":current_rss_bytes(),
                "system_memory":memory_snapshot(),
                "database_bytes":storage,"volume_free_bytes":disk.free,
                "task_counts":states,"mail_pending":mail,"memory_records":memories,
                "scope":"trusted host process; excludes child processes and model server"}
        stamp=datetime.now(timezone.utc).isoformat()
        with closing(sqlite3.connect(str(self._path))) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO resource_samples(created_utc,body) VALUES (?,?)",(stamp,json.dumps(result)))
            db.execute("DELETE FROM resource_samples WHERE seq NOT IN (SELECT seq FROM resource_samples ORDER BY seq DESC LIMIT 100)")
        return result

    def history(self,limit=20):
        if type(limit) is not int or not 1<=limit<=100:
            raise ValueError("Invalid sample limit")
        with closing(sqlite3.connect(str(self._path))) as db:
            return [{"created_utc":stamp,**json.loads(body)} for stamp,body in
                    db.execute("SELECT created_utc,body FROM resource_samples ORDER BY seq DESC LIMIT ?",(limit,))]
