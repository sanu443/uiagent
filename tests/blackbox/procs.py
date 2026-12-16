"""Processes by pid, for cleaning up: the process table, creation times, and ending only a process whose pid *and*
creation time were recorded when the suite started it (a reused pid is never ended). Win32 through ctypes: the suite
may not import uiagent, and it ends nothing by name."""
import ctypes
from ctypes import wintypes

_k = ctypes.WinDLL("kernel32", use_last_error=True)
_k.OpenProcess.restype = wintypes.HANDLE
_k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_QUERY, _TERMINATE, _SYNCHRONIZE = 0x1000, 0x0001, 0x00100000
_SNAPPROCESS = 0x2
_INVALID = wintypes.HANDLE(-1).value


class _Entry(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


def table() -> dict:
    """{pid: (parent pid, exe name)} of every process now."""
    snap = _k.CreateToolhelp32Snapshot(_SNAPPROCESS, 0)
    if snap in (None, _INVALID):
        raise ctypes.WinError(ctypes.get_last_error())
    out, e = {}, _Entry()
    e.dwSize = ctypes.sizeof(_Entry)
    try:
        ok = _k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile)
            ok = _k.Process32NextW(snap, ctypes.byref(e))
    finally:
        _k.CloseHandle(snap)
    return out


def created(pid: int):
    """The process's creation time (100 ns ticks), or None when it no longer runs or can't be opened."""
    h = _k.OpenProcess(_QUERY, False, pid)
    if not h:
        return None
    try:
        c, x, k, u = (wintypes.FILETIME() for _ in range(4))
        if not _k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(x), ctypes.byref(k), ctypes.byref(u)):
            return None
        code = wintypes.DWORD()
        if _k.GetExitCodeProcess(h, ctypes.byref(code)) and code.value != 259:     # STILL_ACTIVE
            return None
        return (c.dwHighDateTime << 32) | c.dwLowDateTime
    finally:
        _k.CloseHandle(h)


def alive(proc) -> bool:
    """`proc` is (pid, creation time) as recorded: the same process still runs."""
    pid, when = proc
    return when is not None and created(pid) == when


def record(pid: int):
    return (pid, created(pid))


def descendants(procs) -> list:
    """The recorded processes and every process started by one of them, also later ones: (pid, creation time) each. A
    child is one whose parent pid is in the family and that was created after that parent (pids are reused)."""
    family = {p: w for p, w in procs if w is not None and created(p) == w}
    rows = table()
    while True:
        more = {}
        for pid, (parent, _) in rows.items():
            if parent in family and pid not in family:
                w = created(pid)
                if w is not None and w >= family[parent]:
                    more[pid] = w
        if not more:
            return sorted(family.items())
        family.update(more)


def end(proc, wait: float = 10) -> bool:
    """End a recorded process if it is still the one recorded. True when it is gone."""
    pid, when = proc
    if not alive(proc):
        return True
    h = _k.OpenProcess(_TERMINATE | _SYNCHRONIZE | _QUERY, False, pid)
    if not h:
        return not alive(proc)
    try:
        if created(pid) == when:
            _k.TerminateProcess(h, 1)
            _k.WaitForSingleObject(h, int(wait * 1000))
    finally:
        _k.CloseHandle(h)
    return not alive(proc)


def end_all(procs) -> list:
    """End the recorded processes and all they started, children first. Returns those still running."""
    family = descendants(procs)
    for proc in reversed(family):
        end(proc)
    return [p for p in family if alive(p)]


def name(pid: int) -> str:
    return table().get(pid, (0, ""))[1]
