"""Bounded local operator metrics; no prompts, tokens, credentials or paths."""
from contextlib import closing
from pathlib import Path
import os
import shutil
import sqlite3
import sys
import time

def peak_rss_bytes():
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
            return int(c.PeakWorkingSetSize) if get_memory(get_process(),ctypes.byref(c),c.cb) else None
        import resource
        rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform.startswith("linux"):return int(rss)*1024
        if sys.platform=="darwin":return int(rss)
    except (ImportError,AttributeError,OSError,ValueError):
        pass
    return None

class ResourceMonitor:
    def __init__(self,path):
        self._path=Path(path)
        self._started=time.monotonic()
        self._cpu_start=time.process_time()
    def snapshot(self):
        disk=shutil.disk_usage(self._path.parent)
        storage=0
        for suffix in ("","-wal","-shm","-journal"):
            try:storage+=Path(str(self._path)+suffix).stat().st_size
            except FileNotFoundError:pass
        with closing(sqlite3.connect(str(self._path))) as db:
            states=dict(db.execute("SELECT json_extract(body,'$.state'),COUNT(*) FROM tasks GROUP BY json_extract(body,'$.state')"))
            mail=db.execute("SELECT COUNT(*) FROM mail").fetchone()[0]
            memories=db.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        return {"runtime_uptime_seconds":round(time.monotonic()-self._started,3),
                "host_process_cpu_seconds_since_start":round(time.process_time()-self._cpu_start,3),
                "host_process_peak_rss_bytes":peak_rss_bytes(),
                "database_bytes":storage,"volume_free_bytes":disk.free,
                "task_counts":states,"mail_pending":mail,"memory_records":memories,
                "scope":"trusted host process; excludes child processes and model server"}
