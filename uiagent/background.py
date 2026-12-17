"""Background runs: apps run and are driven on a hidden Win32 desktop, so the user's screen, focus and mouse are
never involved (docs/background.md).

A process belongs to the desktop it was started on, its children inherit that, and UI Automation only sees the
windows of the caller's own desktop. So a background run is: start uiagent itself again on the hidden desktop (`run`)
and do the normal thing there.

    run(args, desktop=None, tied=False)     `uiagent <args>` on that desktop (default: the hidden one), same stdio,
                -> exit code                environment and folder as this process; waits for it. `tied`: it and what it
                                            starts end with this process (never for a command that starts apps)
    end_with_unpacker()                     a one-file build: end this process when the one its caller started is ended
    detach(args, desktop=None, log=None,    the same without waiting: a `Detached` (pid, poll()) that outlives this
           cwd=None, env=None)              process, holds none of its pipes and isn't one of its tracked apps
    here() / name() / hidden()              the desktop this process is on / the hidden one's name (UIAGENT_DESKTOP) /
                                            whether this process is on that one
    start(app, new_instance=False)          start a registered app on this desktop, under the already-open rule
    check_open(app, new_instance=False)     only the rule: `AlreadyOpen` when the app is open on another desktop
    open_on(app)                            {desktop: its first window} of the app, on every desktop
    coming_up(app)                          whether it runs here or has no window yet: wait for it, don't start another
    choose(app, use_open=False)             the desktop a run should be on (--use-open: where the app is open)
    track()                                 from now on remember the apps this process starts (also through launchers)
    outside()                               start a helper process that is not one of those apps
    save()                                  write down what is still running of them, for `started` / `close`
    started()                               apps uiagent started on the hidden desktop that still run
    close(pids=None, force=False)           close those, and only those
    close_from_anywhere(pids, force)        the same from any desktop (the engine's `POST /api/background/close`)
    main(argv)                              `uiagent background list | close`

The already-open rule: a window can't move between desktops, and a single-instance app may hand a second start over
to the copy that is open, on the user's screen. So an app open on another desktop is a question (exit 2) that the
flags `--use-open` and `--new-instance` answer; nothing is started.
"""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
from ctypes import wintypes as W
from pathlib import Path
from typing import Optional

USER_DESKTOP = "Default"
FLAGS = ("--use-open", "--new-instance")
WM_CLOSE = 0x0010

_u32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_ENUM_DESKTOPS = ctypes.WINFUNCTYPE(W.BOOL, W.LPWSTR, W.LPARAM)
_ENUM_WINDOWS = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)


class _StartupInfo(ctypes.Structure):
    _fields_ = [("cb", W.DWORD), ("lpReserved", W.LPWSTR), ("lpDesktop", W.LPWSTR), ("lpTitle", W.LPWSTR),
                ("dwX", W.DWORD), ("dwY", W.DWORD), ("dwXSize", W.DWORD), ("dwYSize", W.DWORD),
                ("dwXCountChars", W.DWORD), ("dwYCountChars", W.DWORD), ("dwFillAttribute", W.DWORD),
                ("dwFlags", W.DWORD), ("wShowWindow", W.WORD), ("cbReserved2", W.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", W.HANDLE), ("hStdOutput", W.HANDLE),
                ("hStdError", W.HANDLE)]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [("hProcess", W.HANDLE), ("hThread", W.HANDLE), ("dwProcessId", W.DWORD), ("dwThreadId", W.DWORD)]


class _StartupInfoEx(ctypes.Structure):
    _fields_ = [("info", _StartupInfo), ("attributes", ctypes.c_void_p)]


class SecurityAttributes(ctypes.Structure):
    _fields_ = [("length", W.DWORD), ("descriptor", ctypes.c_void_p), ("inherit", W.BOOL)]


class _JobLimits(ctypes.Structure):         # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", W.DWORD),
                ("min_set", ctypes.c_size_t), ("max_set", ctypes.c_size_t), ("processes", W.DWORD),
                ("affinity", ctypes.c_size_t), ("priority", W.DWORD), ("scheduling", W.DWORD),
                ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]


class _ProcessEntry(ctypes.Structure):
    _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD), ("pid", W.DWORD), ("heap", ctypes.c_size_t),
                ("module", W.DWORD), ("threads", W.DWORD), ("parent", W.DWORD), ("priority", W.LONG),
                ("flags", W.DWORD), ("exe", W.WCHAR * 260)]


def prototype(fn, res, *args):
    fn.restype, fn.argtypes = res, args


prototype(_u32.CreateDesktopW, W.HANDLE, W.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, W.DWORD, W.DWORD, ctypes.c_void_p)
prototype(_u32.OpenDesktopW, W.HANDLE, W.LPCWSTR, W.DWORD, W.BOOL, W.DWORD)
prototype(_u32.CloseDesktop, W.BOOL, W.HANDLE)
prototype(_u32.GetThreadDesktop, W.HANDLE, W.DWORD)
prototype(_u32.SetThreadDesktop, W.BOOL, W.HANDLE)
prototype(_u32.GetProcessWindowStation, W.HANDLE)
prototype(_u32.GetUserObjectInformationW, W.BOOL, W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD, ctypes.c_void_p)
prototype(_u32.EnumDesktopsW, W.BOOL, W.HANDLE, _ENUM_DESKTOPS, W.LPARAM)
prototype(_u32.EnumDesktopWindows, W.BOOL, W.HANDLE, _ENUM_WINDOWS, W.LPARAM)
prototype(_u32.GetWindowThreadProcessId, W.DWORD, W.HWND, ctypes.POINTER(W.DWORD))
prototype(_u32.GetWindowTextW, ctypes.c_int, W.HWND, W.LPWSTR, ctypes.c_int)
prototype(_u32.IsWindowVisible, W.BOOL, W.HWND)
prototype(_u32.IsWindowEnabled, W.BOOL, W.HWND)
prototype(_u32.PostMessageW, W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
prototype(kernel32.CreateProcessW, W.BOOL, W.LPCWSTR, W.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, W.BOOL, W.DWORD,
       ctypes.c_void_p, W.LPCWSTR, ctypes.POINTER(_StartupInfo), ctypes.POINTER(_ProcessInfo))
prototype(kernel32.InitializeProcThreadAttributeList, W.BOOL, ctypes.c_void_p, W.DWORD, W.DWORD, ctypes.POINTER(ctypes.c_size_t))
prototype(kernel32.UpdateProcThreadAttribute, W.BOOL, ctypes.c_void_p, W.DWORD, ctypes.c_size_t, ctypes.c_void_p,
       ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p)
prototype(kernel32.DeleteProcThreadAttributeList, None, ctypes.c_void_p)
prototype(kernel32.SetInformationJobObject, W.BOOL, W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD)
prototype(kernel32.OpenProcess, W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
prototype(kernel32.ResumeThread, W.DWORD, W.HANDLE)
prototype(kernel32.ProcessIdToSessionId, W.BOOL, W.DWORD, ctypes.POINTER(W.DWORD))
prototype(kernel32.TerminateProcess, W.BOOL, W.HANDLE, W.UINT)
prototype(kernel32.WaitForSingleObject, W.DWORD, W.HANDLE, W.DWORD)
prototype(kernel32.GetExitCodeProcess, W.BOOL, W.HANDLE, ctypes.POINTER(W.DWORD))
prototype(kernel32.GetProcessTimes, W.BOOL, W.HANDLE, *[ctypes.POINTER(W.FILETIME)] * 4)
prototype(kernel32.QueryFullProcessImageNameW, W.BOOL, W.HANDLE, W.DWORD, W.LPWSTR, ctypes.POINTER(W.DWORD))
prototype(kernel32.CloseHandle, W.BOOL, W.HANDLE)
prototype(kernel32.GetCurrentProcess, W.HANDLE)
prototype(kernel32.GetStdHandle, W.HANDLE, W.DWORD)
prototype(kernel32.DuplicateHandle, W.BOOL, W.HANDLE, W.HANDLE, W.HANDLE, ctypes.POINTER(W.HANDLE), W.DWORD, W.BOOL, W.DWORD)
prototype(kernel32.CreateToolhelp32Snapshot, W.HANDLE, W.DWORD, W.DWORD)
prototype(kernel32.Process32FirstW, W.BOOL, W.HANDLE, ctypes.POINTER(_ProcessEntry))
prototype(kernel32.Process32NextW, W.BOOL, W.HANDLE, ctypes.POINTER(_ProcessEntry))
prototype(kernel32.CreateJobObjectW, W.HANDLE, ctypes.c_void_p, W.LPCWSTR)
prototype(kernel32.AssignProcessToJobObject, W.BOOL, W.HANDLE, W.HANDLE)
prototype(kernel32.QueryInformationJobObject, W.BOOL, W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD, ctypes.c_void_p)


class AlreadyOpen(RuntimeError):
    """The app is open on another desktop: the user is asked (exit 2), `FLAGS` are the answers. `fact`: the message
    without the answers, for a caller whose answers aren't flags (registered.py)."""

    def __init__(self, fact: str, answers: str = ""):
        super().__init__(f"{fact}. {answers}" if answers else fact)
        self.fact = fact


# ------------------------------------------------------------------ desktops

def name() -> str:
    """The hidden desktop's name. `UIAGENT_DESKTOP` gives another one (runs that must not meet)."""
    return os.environ.get("UIAGENT_DESKTOP") or "uiagent"


def here() -> str:
    """The name of the desktop this process is on."""
    buf = ctypes.create_unicode_buffer(256)
    h = _u32.GetThreadDesktop(kernel32.GetCurrentThreadId())
    return buf.value if _u32.GetUserObjectInformationW(h, 2, buf, ctypes.sizeof(buf), None) else ""   # UOI_NAME


def hidden() -> bool:
    """Whether this process is on the hidden desktop."""
    return here() == name()


def _process(pid: int, access: int = 0x1000):           # PROCESS_QUERY_LIMITED_INFORMATION
    return kernel32.OpenProcess(access, False, pid)


def process_name(pid: int) -> str:
    h = _process(pid)
    if not h:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(1024), W.DWORD(1024)
        return os.path.basename(buf.value) if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else ""
    finally:
        kernel32.CloseHandle(h)


def running_since(pid: int) -> Optional[int]:
    """When the process `pid` started (a FILETIME), or None when no such process runs."""
    h = _process(pid, 0x1000 | 0x100000)                # + SYNCHRONIZE
    if not h:
        return None
    try:
        if kernel32.WaitForSingleObject(h, 0) == 0:         # exited, kept only by someone's handle
            return None
        t = [W.FILETIME() for _ in range(4)]
        if not kernel32.GetProcessTimes(h, *[ctypes.byref(x) for x in t]):
            return None
        return t[0].dwHighDateTime << 32 | t[0].dwLowDateTime
    finally:
        kernel32.CloseHandle(h)


def windows() -> list:
    """Every top-level window on every desktop of this session: {desktop, hwnd, pid, process, title, visible,
    enabled}. Win32 only, so it sees other desktops too (UI Automation doesn't)."""
    desktops, out = [], []
    _u32.EnumDesktopsW(_u32.GetProcessWindowStation(), _ENUM_DESKTOPS(lambda d, _: desktops.append(d) or True), 0)
    for d in desktops:
        t = threading.Thread(target=_windows_on, args=(d, out))     # only a thread on a desktop can ask about its
        t.start()                                                   # windows, and a new thread can still be moved
        t.join()
    return out


def _windows_on(desktop: str, out: list) -> None:
    h = _u32.OpenDesktopW(desktop, 0, False, 0x0041)    # DESKTOP_READOBJECTS | DESKTOP_ENUMERATE
    if not h:                                           # Winlogon's and other protected desktops
        return
    home, found, names = _u32.GetThreadDesktop(kernel32.GetCurrentThreadId()), [], {}
    if _u32.SetThreadDesktop(h):
        _u32.EnumDesktopWindows(h, _ENUM_WINDOWS(lambda w, _: found.append(w) or True), 0)
    for w in found:
        pid, buf = W.DWORD(), ctypes.create_unicode_buffer(512)
        _u32.GetWindowThreadProcessId(w, ctypes.byref(pid))
        _u32.GetWindowTextW(w, buf, 512)
        if pid.value not in names:
            names[pid.value] = process_name(pid.value)
        out.append({"desktop": desktop, "hwnd": w, "pid": pid.value, "process": names[pid.value], "title": buf.value,
                    "visible": bool(_u32.IsWindowVisible(w)), "enabled": bool(_u32.IsWindowEnabled(w))})
    _u32.SetThreadDesktop(home)                         # a desktop in use can't be closed
    _u32.CloseDesktop(h)


def _std_handles() -> list:
    """Inheritable copies of this process's stdin, stdout and stderr (None where it has none)."""
    me, out = kernel32.GetCurrentProcess(), []
    for n in (-10, -11, -12):
        h, dup = kernel32.GetStdHandle(n & 0xFFFFFFFF), W.HANDLE()
        ok = h and h != W.HANDLE(-1).value and kernel32.DuplicateHandle(me, h, me, ctypes.byref(dup), 0, True, 2)
        out.append(dup if ok else None)                 # 2: DUPLICATE_SAME_ACCESS
    return out


def run(args, desktop: Optional[str] = None, tied: bool = False) -> int:
    """`uiagent <args>` on `desktop` (made when missing), with this process's stdio; returns its exit code."""
    from .frozen import self_command
    desktop = desktop or name()
    for s in (sys.stdout, sys.stderr):
        if s is not None:
            s.flush()
    hdesk = _u32.CreateDesktopW(desktop, None, None, 0, 0x10000000, None)     # GENERIC_ALL; opens an existing one
    if not hdesk:
        raise OSError(f"can't make the desktop {desktop!r}: {ctypes.WinError(ctypes.get_last_error())}")
    std, pi = _std_handles(), _ProcessInfo()
    si = _StartupInfo(cb=ctypes.sizeof(_StartupInfo), lpDesktop="WinSta0\\" + desktop, dwFlags=0x100)  # USESTDHANDLES
    si.hStdInput, si.hStdOutput, si.hStdError = std
    try:
        cmd = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(x) for x in self_command(*args)]))
        job = _ending_job() if tied else None
        # tied: CREATE_SUSPENDED, so that it starts nothing before it is in the job
        if not kernel32.CreateProcessW(None, cmd, None, None, True, 0x4 if tied else 0, None, None, ctypes.byref(si), ctypes.byref(pi)):
            raise OSError(f"can't start uiagent on the desktop {desktop!r}: "
                          f"{ctypes.WinError(ctypes.get_last_error())}")
        try:
            if tied:
                if not kernel32.AssignProcessToJobObject(job, pi.hProcess):
                    e = ctypes.WinError(ctypes.get_last_error())
                    kernel32.TerminateProcess(pi.hProcess, 1)
                    raise OSError(f"can't tie the process on the desktop {desktop!r} to this one: {e}")
                kernel32.ResumeThread(pi.hThread)
            try:
                while kernel32.WaitForSingleObject(pi.hProcess, 200) == 0x102:    # WAIT_TIMEOUT: lets Ctrl+C in
                    pass
            except KeyboardInterrupt:
                if not tied:
                    raise
                kernel32.WaitForSingleObject(pi.hProcess, 5000)                   # it got the Ctrl+C too: its last line
            code = W.DWORD()
            kernel32.GetExitCodeProcess(pi.hProcess, ctypes.byref(code))
            return ctypes.c_int32(code.value).value
        finally:
            kernel32.CloseHandle(pi.hThread)
            kernel32.CloseHandle(pi.hProcess)
            if job:
                kernel32.CloseHandle(job)
    finally:
        for h in std:
            if h is not None:
                kernel32.CloseHandle(h)
        _u32.CloseDesktop(hdesk)                        # the desktop lives on while a process is on it


def _ending_job():
    """A job object whose processes Windows ends with the last handle to it, which is this process's."""
    job, limits = kernel32.CreateJobObjectW(None, None), _JobLimits(flags=0x2000)   # KILL_ON_JOB_CLOSE
    if not job or not kernel32.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        raise ctypes.WinError(ctypes.get_last_error())
    return job


def end_with_unpacker() -> None:
    """The one-file exe is two processes: the one a caller starts (and may end) only unpacks, and this one, its child,
    would go on. From now on this one ends with it. (On the hidden desktop its parent is the uiagent that started it, which
    it ends with as well.) From source and from the folder build that is released there is only one process."""
    from . import frozen
    if not frozen.ONEFILE:
        return
    h = _process(os.getppid(), 0x100000)                    # SYNCHRONIZE
    if not h:
        os._exit(1)

    def wait():
        kernel32.WaitForSingleObject(h, 0xFFFFFFFF)
        os._exit(1)
    threading.Thread(target=wait, daemon=True).start()


class Detached:
    """A process started by `detach`. From a one-file build, `pid` is its unpacker, which lives as long as uiagent."""

    def __init__(self, handle, pid: int):
        self._handle, self.pid = handle, pid

    def poll(self) -> Optional[int]:
        """Its exit code, None while it runs."""
        if kernel32.WaitForSingleObject(self._handle, 0) == 0x102:                # WAIT_TIMEOUT
            return None
        code = W.DWORD()
        kernel32.GetExitCodeProcess(self._handle, ctypes.byref(code))
        return ctypes.c_int32(code.value).value

    def __del__(self):
        kernel32.CloseHandle(self._handle)


def _detached_env(extra: Optional[dict]) -> dict:
    from . import frozen
    env = {**os.environ, **{k.upper(): str(v) for k, v in (extra or {}).items()}}
    for k in ("UIAGENT_STUDIO_DIR", "UIAGENT_DOCS_ROOT", "UIAGENT_MODEL_DIR", "UIAGENT_WORKSPACE"):
        if env.get(k):
            env[k] = os.path.abspath(env[k])            # it may run in another folder
    if frozen.ONEFILE:
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"      # unpack its own files: this process's are deleted when it ends
    elif not frozen.FROZEN:
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(Path(__file__).resolve().parents[1]),
                                                          env.get("PYTHONPATH")]))
    return env


def detach(args, desktop: Optional[str] = None, log=None, cwd=None, env: Optional[dict] = None) -> Detached:
    """Start `uiagent <args>` on `desktop` (default: the hidden one, made when missing) and don't wait. It has no
    console; its output goes to the file `log` (overwritten), else nowhere. `env`: variables on top of this
    process's. Give it a `cwd` of its own, or it keeps this process's folder in use."""
    import msvcrt
    from .frozen import self_command
    desktop = desktop or name()
    inherit = SecurityAttributes(ctypes.sizeof(SecurityAttributes), None, True)
    hdesk, pi = None, _ProcessInfo()
    with open(os.devnull, "rb") as nothing, open(log or os.devnull, "wb") as out:
        try:
            handles = [msvcrt.get_osfhandle(f.fileno()) for f in (nothing, out)]
            for h in handles:
                os.set_handle_inheritable(h, True)
            x = _StartupInfoEx()
            si = x.info
            si.cb, si.dwFlags = ctypes.sizeof(x), 0x100                       # USESTDHANDLES
            si.hStdInput, si.hStdOutput, si.hStdError = handles[0], handles[1], handles[1]
            if desktop != here():
                # it gets this handle too: the desktop must not vanish when this process ends before it has a window
                hdesk = _u32.CreateDesktopW(desktop, None, None, 0, 0x10000000, ctypes.byref(inherit))
                if not hdesk:
                    raise OSError(f"can't make the desktop {desktop!r}: {ctypes.WinError(ctypes.get_last_error())}")
                handles.append(hdesk)
                si.lpDesktop = "WinSta0\\" + desktop
            size = ctypes.c_size_t()
            kernel32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
            attributes, only = ctypes.create_string_buffer(size.value), (W.HANDLE * len(handles))(*handles)
            x.attributes = ctypes.addressof(attributes)
            if not (kernel32.InitializeProcThreadAttributeList(attributes, 1, 0, ctypes.byref(size))
                    and kernel32.UpdateProcThreadAttribute(attributes, 0, 0x20002, only, ctypes.sizeof(only), None, None)):
                raise ctypes.WinError(ctypes.get_last_error())                # 0x20002: inherit these handles only
            block = ctypes.create_unicode_buffer(
                "".join(f"{k}={v}\0" for k, v in sorted(_detached_env(env).items())) + "\0")
            # CREATE_NO_WINDOW, CREATE_NEW_PROCESS_GROUP, EXTENDED_STARTUPINFO_PRESENT, CREATE_UNICODE_ENVIRONMENT
            flags = 0x08000000 | 0x200 | 0x80000 | 0x400

            def start(extra: int) -> bool:
                cmd = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(a) for a in self_command(*args)]))
                return kernel32.CreateProcessW(None, cmd, None, None, True, flags | extra, block,
                                           str(cwd) if cwd else None,
                                           ctypes.cast(ctypes.byref(x), ctypes.POINTER(_StartupInfo)), ctypes.byref(pi))
            try:
                # CREATE_BREAKAWAY_FROM_JOB: whoever ends this process's job must not take it along; 5: the job forbids it.
                # Counted with the `outside()` helpers: another thread may be starting one at the same moment.
                with outside():
                    if not start(0x01000000) and not (ctypes.get_last_error() == 5 and start(0)):
                        raise OSError(f"can't start uiagent on the desktop {desktop!r}: "
                                      f"{ctypes.WinError(ctypes.get_last_error())}")
            finally:
                kernel32.DeleteProcThreadAttributeList(attributes)
        finally:
            if hdesk:
                _u32.CloseDesktop(hdesk)
    kernel32.CloseHandle(pi.hThread)
    return Detached(pi.hProcess, pi.dwProcessId)


# ------------------------------------------------------------------ the already-open rule

def _is_app(app: dict, w: dict) -> bool:
    exe = (app.get("exe") or "").strip('" ')
    uri = bool(re.match(r"[\w.+-]{2,}:", exe))
    names = (app.get("process"), None if uri else os.path.basename(exe))
    known = {x.lower() for x in names if x and not x.lower().endswith((".cmd", ".bat", ".lnk"))}     # never a process's name
    if known and not uri:
        return w["process"].lower() in known
    if known and w["process"].lower() not in known:
        return False
    return bool(app.get("window") and re.search(app["window"], w["title"], re.I))


def open_on(app: dict) -> dict:
    """{desktop: its first window (a visible one first)} of the running app."""
    out = {}
    for w in sorted((w for w in windows() if _is_app(app, w)), key=lambda w: not (w["visible"] and w["title"])):
        out.setdefault(w["desktop"], w)
    return out


def choose(app: dict, use_open: bool = False) -> str:
    """The desktop a background run of `app` should be on: the hidden one, or with `use_open` (the user's answer
    `--use-open`) the one the app is open on, unless it is on the hidden one already."""
    found = open_on(app) if use_open else {}
    return name() if not found or name() in found else (USER_DESKTOP if USER_DESKTOP in found else next(iter(found)))


def open_elsewhere(app: dict, found: dict, how: str = "in the background") -> str:
    """The already-open fact every caller gives (`check_open`, a background file run, an Exploration): the desktop of
    `found` (`open_on`), the process and its pid. The user's own copy is the one to say when it is among them."""
    d = USER_DESKTOP if USER_DESKTOP in found else next(iter(found))
    w = found[d]
    where = "your desktop" if d == USER_DESKTOP else f"the desktop {d!r}"
    return f"{app.get('name') or w['process']} is already open on {where} ({w['process']}, pid {w['pid']}), so it " \
           f"was not started {how}"


def check_open(app: dict, new_instance: bool = False, restart: bool = False) -> None:
    """Raise `AlreadyOpen` when the app runs on another desktop and not on this one (`restart`: or on both, since the copy
    here is about to be started anew)."""
    found = open_on(app)
    if restart:
        found.pop(here(), None)
    if new_instance or not found or here() in found:
        return
    raise AlreadyOpen(open_elsewhere(app, found, "in the background" if hidden() else "here"),
                      "Close it, or answer with a flag: "
                      f"--use-open works in the open one, where it is; --new-instance starts a second one in the "
                      "background (an app that allows only one may hand that start over to the open one)")


def start(app: dict, new_instance: bool = False, command: Optional[list] = None) -> None:
    """Start a registered app (app.json / Studio's entry) on this desktop, or raise: `AlreadyOpen`, or RuntimeError
    when it can't start. `new_instance`: the user's answer; the app's profile.json `new_instance` is then the command
    line, when there is one. `command`: the command line that starts it on a Project. With neither, the profile's
    own-settings command line (`runs.own_settings`) when there is one: an app started in the background never takes
    the user's settings when the profile says how not to (Notepad++ rewrites its config.xml when it ends)."""
    from .studio import runs
    from .studio.store import is_uri
    if hidden() and is_uri(app.get("exe") or ""):
        raise RuntimeError(f"{app.get('name') or 'the app'} starts through the Windows shell ({app['exe']}), which "
                           "opens it on your desktop: it can't run in the background")
    check_open(app, new_instance)

    if not command:
        command = runs.new_instance_command(app) if new_instance else runs.own_settings(app)
    runs.launch(app, command)
    save()


def close_here(app: dict) -> None:
    """End the copies of `app` on this desktop (Studio restarts it on another Project), never the user's own one."""
    def open_here() -> set:
        return {w["pid"] for w in windows() if w["desktop"] == here() and _is_app(app, w)}
    if open_here():
        alive = _alive()
        ours = {_app_of(p, alive) for p in open_here() if p in alive}       # `close` knows an app by its launcher
        if ours:
            close(ours, force=True, timeout=3)
        if open_here():                                 # one that uiagent did not start
            raise RuntimeError(f"could not close {app.get('name') or 'the app'} in the background")


# ------------------------------------------------------------------ what uiagent started there

_job = None             # the job object this process is in since `track`: its children are, whoever starts them
_helpers = 0            # `outside()` blocks in progress, on any thread
_HELPERS = threading.Lock()


def _records() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "uiagent" / "background" / name()


def track() -> None:
    """From now on every process this one starts, directly or through a launcher that exits, is known to `save`."""
    global _job
    if _job:
        return
    job = kernel32.CreateJobObjectW(None, None)             # no limits: the apps outlive this process
    if not job or not kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess()):
        raise OSError(f"can't track the apps started in the background: {ctypes.WinError(ctypes.get_last_error())}")
    _job = job


def _let_leave(allowed: bool) -> None:
    """Whether a process this one starts may leave its job (`detach`'s does; an app must not get away from `save`)."""
    if _job:
        limits = _JobLimits(flags=0x800 if allowed else 0)      # JOB_OBJECT_LIMIT_BREAKAWAY_OK
        kernel32.SetInformationJobObject(_job, 9, ctypes.byref(limits), ctypes.sizeof(limits))


@contextlib.contextmanager
def outside():
    """`with outside() as flags: Popen(…, creationflags=flags)`: a helper (a provider CLI), not an app, so `save` doesn't
    record it and `close` never ends it."""
    global _helpers
    with _HELPERS:
        _helpers += 1
        _let_leave(True)
    try:
        yield 0x01000000 if _job else 0                 # CREATE_BREAKAWAY_FROM_JOB
    finally:
        with _HELPERS:                                  # not while another thread is still starting one
            _helpers -= 1
            _let_leave(_helpers > 0)


def _children() -> list:
    """The running processes started since `track`."""
    if not _job:
        return []

    class Ids(ctypes.Structure):
        _fields_ = [("assigned", W.DWORD), ("count", W.DWORD), ("ids", ctypes.c_size_t * 4096)]
    ids = Ids()
    kernel32.QueryInformationJobObject(_job, 3, ctypes.byref(ids), ctypes.sizeof(ids), None)   # BasicProcessIdList
    return [int(p) for p in ids.ids[:ids.count] if p != os.getpid()]


def processes() -> list:
    """(pid, the pid that started it, its program's file name) of every process (one that is ending has no threads left)."""
    out, e = [], _ProcessEntry(dwSize=ctypes.sizeof(_ProcessEntry))
    h = kernel32.CreateToolhelp32Snapshot(0x2, 0)           # TH32CS_SNAPPROCESS
    more = kernel32.Process32FirstW(h, ctypes.byref(e))
    while more:
        if e.threads:
            out.append((e.pid, e.parent, e.exe))
        more = kernel32.Process32NextW(h, ctypes.byref(e))
    kernel32.CloseHandle(h)
    return out


def parents() -> dict:
    """{pid: the pid that started it} of every process."""
    return {pid: parent for pid, parent, _ in processes()}


def same_session(pid: int) -> bool:
    """Whether `pid` belongs to this Windows sign-in session (False too when Windows doesn't say: another user's)."""
    mine, its = W.DWORD(), W.DWORD()
    return bool(kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(mine))
                and kernel32.ProcessIdToSessionId(pid, ctypes.byref(its)) and its.value == mine.value)


def coming_up(app: dict) -> bool:
    """The app runs but may not be ready: it has a window on this desktop, or a process of it has no window on any
    desktop yet (starting, or between two windows). Then an attach is worth waiting for; a second start would be wrong."""
    ws = windows()
    if any(w["desktop"] == here() and _is_app(app, w) for w in ws):
        return True
    shown = {w["pid"] for w in ws}
    return any(pid not in shown and _is_app(app, {"process": exe, "title": ""}) for pid, _, exe in processes())


def save() -> None:
    """Write down the apps this process started that still run (one file per process: no locking between runs)."""
    if not _job:
        return
    parent = parents()
    apps = [{"pid": p, "since": running_since(p), "process": process_name(p), "parent": parent.get(p)}
            for p in _children()]
    apps = [a for a in apps if a["since"] and a["process"].lower() != "conhost.exe"]
    f = _records() / f"{os.getpid()}-{running_since(os.getpid())}.json"
    if apps:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(apps), encoding="utf-8")
    else:
        f.unlink(missing_ok=True)


def _alive() -> dict:
    """{pid: its record} of every recorded process that still runs."""
    alive = {}
    for f in sorted(_records().glob("*.json")):
        try:
            apps = [a for a in json.loads(f.read_text(encoding="utf-8")) if running_since(a["pid"]) == a["since"]]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not apps:
            f.unlink(missing_ok=True)
        alive.update({a["pid"]: a for a in apps})
    return alive


def _app_of(pid: int, alive: dict) -> int:
    """The recorded process at the top of `pid`'s parents: the app itself, or the launcher that waits for it."""
    seen = set()
    while alive[pid].get("parent") in alive and pid not in seen:        # seen: pids can be reused, so no endless loop
        seen.add(pid)
        pid = alive[pid]["parent"]
    return pid


def started() -> list:
    """Apps uiagent started on the hidden desktop that still run: {pid, process, windows: [titles]}. The processes an
    app started (Eclipse's WebView2, the program behind a .cmd) count as it, and are listed only once it is gone."""
    alive, shown = _alive(), {}
    apps = {p: a["process"] for p, a in alive.items() if a.get("parent") not in alive}
    if apps:
        for w in windows():
            if w["desktop"] == name() and w["visible"] and w["title"] and w["pid"] in alive:
                shown.setdefault(_app_of(w["pid"], alive), []).append(w["title"])
    return [{"pid": p, "process": proc, "windows": shown.get(p, [])} for p, proc in apps.items()]


def _windows_of(pids) -> list:
    """Their visible windows on this desktop."""
    return [w for w in windows() if w["pid"] in pids and w["desktop"] == here() and w["visible"]]


def _ask_to_close(hwnd: int) -> None:
    _u32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def ask_to_close(pids):
    """Ask each visible window that these processes have on this desktop now to close, once, as a click on X does. One that a
    dialog blocks is asked when that dialog is gone: call the returned function while waiting. A question that comes up
    because of it ("Save?") is new, and stays for the user."""
    to_ask = {w["hwnd"] for w in _windows_of(pids)}

    def ask():
        for w in _windows_of(pids):
            if w["hwnd"] in to_ask and w["enabled"]:
                to_ask.discard(w["hwnd"])
                _ask_to_close(w["hwnd"])
    ask()
    return ask


def _is_hung(hwnd: int) -> bool:
    return bool(_u32.IsHungAppWindow(hwnd))


def hung(pids) -> list:
    """The pids among `pids` with a window that handles no message (Windows' "not responding": busy on its own thread,
    such as a flash, or hung). Closing one now may break what it is doing."""
    return sorted({w["pid"] for w in windows() if w["pid"] in set(pids) and _is_hung(w["hwnd"])})


def kill(pid: int) -> None:
    h = _process(pid, 0x0001)                           # PROCESS_TERMINATE
    if h:
        kernel32.TerminateProcess(h, 1)
        kernel32.CloseHandle(h)


def close(pids=None, force: bool = False, timeout: float = 20.0) -> tuple:
    """(closed, still open) of `started()` (`pids`: only these), each as a person's click on X would; `force` ends
    the ones still running after `timeout`. Runs on the hidden desktop: window messages don't cross desktops."""
    apps = [a for a in started() if not pids or a["pid"] in pids]
    alive, pids_ = _alive(), {a["pid"] for a in apps}
    family = {p: alive[p]["since"] for p in alive if _app_of(p, alive) in pids_}     # with what they started
    ask = ask_to_close(family)

    def left():
        run_ = {a["pid"]: a for a in started()}
        return [run_[a["pid"]] for a in apps if a["pid"] in run_]

    def wait(seconds):
        end = time.monotonic() + seconds
        while left() and time.monotonic() < end:
            time.sleep(0.25)
            ask()
    wait(timeout)
    if force and left():
        for p in (p for p, since in family.items() if running_since(p) == since):
            kill(p)
        wait(5)
    still = left()
    gone = {a["pid"] for a in still}
    return [a for a in apps if a["pid"] not in gone], still


def not_started(pids) -> list:
    """The pids among `pids` that are not apps uiagent started on the hidden desktop (or that closed already)."""
    known = {a["pid"] for a in started()}
    return [p for p in pids or [] if p not in known]


def close_from_anywhere(pids=None, force: bool = False, timeout: float = 20.0) -> tuple:
    """`close` for a caller on any desktop (the engine's `POST /api/background/close`): here when this process is on the
    hidden desktop, else by `uiagent background close --json` started there, whose answer it returns."""
    if hidden() or not started():
        return close(pids, force, timeout)
    import tempfile
    with tempfile.TemporaryDirectory(prefix="uiagent-close-") as folder:
        out = Path(folder) / "closed.json"
        args = ["background", "close", "--json", "--timeout", f"{timeout:g}", *(["--force"] if force else []),
                *map(str, pids or [])]
        p = detach(args, log=out, cwd=folder)
        end = time.monotonic() + timeout + 60
        while p.poll() is None and time.monotonic() < end:
            time.sleep(0.1)
        try:
            data = json.loads(out.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise RuntimeError("closing on the hidden desktop gave no answer"
                               + ("" if p.poll() is not None else " in time")) from None
    return data["closed"], data["open"]


# ------------------------------------------------------------------ the command

def line(a: dict) -> str:
    return f"{a['process']} (pid {a['pid']})" + (": " + " | ".join(a["windows"]) if a["windows"] else "")


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="uiagent background", description="Apps uiagent started on the hidden desktop.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list", help="the ones still running")
    cl = sub.add_parser("close", help="close them, and nothing else (exit 2: one is still open, e.g. asking to save)")
    cl.add_argument("pid", nargs="*", type=int, help="only these (default: all)")
    cl.add_argument("--force", action="store_true", help="end the ones that don't close; unsaved work is lost")
    cl.add_argument("--timeout", type=float, default=20.0, help="seconds to wait for them (default 20)")
    for p in (ls, cl):
        p.add_argument("--json", action="store_true")
    return ap


def main(argv) -> int:
    a = parser().parse_args(argv)
    apps = started()
    if a.cmd == "list":
        print(json.dumps(apps, ensure_ascii=False) if a.json else
              "\n".join(line(x) for x in apps) or "nothing is running in the background")
        return 0
    other = [p for p in a.pid if p not in {x["pid"] for x in apps}]
    if other:
        print(f"not started in the background by uiagent (or already closed): {', '.join(map(str, other))}",
              file=sys.stderr)
        return 1
    if apps and not hidden():
        return run(["background", *argv])
    closed, still = close(a.pid, a.force, a.timeout)
    if a.json:
        print(json.dumps({"closed": closed, "open": still}, ensure_ascii=False))
    else:
        print("\n".join([f"closed {line(x)}" for x in closed] + [f"still open: {line(x)}" for x in still])
              or "nothing is running in the background")
    if still and not a.json:
        print("still open after the wait: it may be asking something. --force ends it; unsaved work is lost",
              file=sys.stderr)
    return 2 if still else 0
