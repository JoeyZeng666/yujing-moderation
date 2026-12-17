"""Optional process restrictions for repeatable inference measurements."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes as wt


def limit_windows_memory(gib: int):
    """Keep an anonymous Windows Job handle until the benchmark process exits."""
    if sys.platform != "win32" or ctypes.sizeof(ctypes.c_void_p) != 8:
        raise RuntimeError("Use an external memory cgroup on this platform")
    ptr = ctypes.c_size_t

    class Basic(ctypes.Structure):
        _fields_ = [
            ("per_process_time", ctypes.c_int64),
            ("per_job_time", ctypes.c_int64),
            ("flags", wt.DWORD),
            ("min_ws", ptr),
            ("max_ws", ptr),
            ("processes", wt.DWORD),
            ("affinity", ptr),
            ("priority", wt.DWORD),
            ("scheduling", wt.DWORD),
        ]

    class Extended(ctypes.Structure):
        _fields_ = [
            ("basic", Basic),
            ("io_counters", ctypes.c_uint64 * 6),
            ("process_limit", ptr),
            ("job_limit", ptr),
            ("process_peak", ptr),
            ("job_peak", ptr),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [wt.LPVOID, wt.LPCWSTR]
    kernel.CreateJobObjectW.restype = wt.HANDLE
    kernel.SetInformationJobObject.argtypes = [wt.HANDLE, wt.DWORD, wt.LPVOID, wt.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
    kernel.GetCurrentProcess.restype = wt.HANDLE
    handle = kernel.CreateJobObjectW(None, None)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    info = Extended()
    info.basic.flags = 0x100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY (commit bytes)
    info.process_limit = gib * 1024**3
    if not kernel.SetInformationJobObject(handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not kernel.AssignProcessToJobObject(handle, kernel.GetCurrentProcess()):
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


def apply_limits(threads, placement, memory_gib):
    import psutil

    process = psutil.Process()
    if placement != "none":
        cpus = sorted(process.cpu_affinity())
        cpus = (cpus[::2] if placement == "spread" else cpus)[:threads]
        if len(cpus) != threads:
            raise ValueError("Not enough available CPUs")
        process.cpu_affinity(cpus)
        if set(process.cpu_affinity()) != set(cpus):
            raise RuntimeError("CPU affinity setting failed")
    if memory_gib:
        limit_windows_memory(memory_gib)
    return {
        "placement": placement,
        "logical_cpus": threads if placement != "none" else None,
        "process_commit_limit_gib": memory_gib or None,
    }
