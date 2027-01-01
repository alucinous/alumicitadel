"""Advisory system-wide RAM snapshots without subprocesses or network access."""
import platform


def _linux_memory():
    found = {}
    with open("/proc/meminfo", encoding="ascii") as stream:
        for line in stream:
            key, _, value = line.partition(":")
            if key in ("MemTotal", "MemAvailable"):
                parts = value.split()
                if len(parts) != 2 or parts[1] != "kB":
                    raise ValueError("Invalid memory unit")
                found[key] = int(parts[0]) * 1024
    return found["MemTotal"], found["MemAvailable"]


def _windows_memory():
    import ctypes
    from ctypes import wintypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
            (name, ctypes.c_ulonglong) for name in
            ("total", "available", "page_total", "page_available",
             "virtual_total", "virtual_available", "extended_available")
        ]

    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    fn = ctypes.WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx
    fn.argtypes = [ctypes.POINTER(MemoryStatus)]
    fn.restype = wintypes.BOOL
    if not fn(ctypes.byref(status)):
        raise OSError("Memory status unavailable")
    return status.total, status.available


def memory_snapshot():
    try:
        system = platform.system()
        if system == "Windows":
            total, available = _windows_memory()
        elif system == "Linux":
            total, available = _linux_memory()
        else:
            return {"status": "unsupported"}
        if type(total) is not int or type(available) is not int or not 0 <= available <= total <= 2**63-1 or total == 0:
            raise ValueError("Invalid memory counts")
        return {"status": "ok", "total_bytes": total, "available_bytes": available}
    except (OSError, ValueError, KeyError, AttributeError, OverflowError):
        return {"status": "unavailable"}
