"""`uiagent tree`: an app's whole accessibility tree as JSON, and `--watch`: a line for every change of it. Read-only.

It prints what UI Automation reports (`snapshot.windows_as_reported`): nothing shortened, merged, guessed or limited. A
password field's value is the one exception; `left_out` says so. `snapshot` is the short outline for an LLM; this is
for a program that judges what an app showed, while another uiagent process drives it.

    options(p)          the command's options
    main(a, args)       run it (`a`: parsed, `args`: the command line, for the hidden desktop)
    line(pid, process)  one read, as the object that is printed
    element(node)       one element of it
    watch(...)          print a line per change until the app closes, the time is up, or it is stopped

Every line is one JSON object with an `event`, in ASCII (other characters as \\uXXXX): the reader's code page can't damage
it. The fields are documented in AGENT_MANUAL.md (`tree`); the black-box tests depend on them.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import msvcrt
import os
import sys
import time
from ctypes import wintypes as W
from datetime import datetime
from typing import Optional

from . import background as B
from . import snapshot as S
from .model import Node

READ_SECONDS = 5.0          # how long a single read waits out a moment in which the tree can't be read


def options(p: argparse.ArgumentParser) -> None:
    def number(text: str) -> float:
        x = float(text)
        if not 0 <= x < 1e9:
            raise argparse.ArgumentTypeError("a number of seconds, 0 or more")
        return x
    p.add_argument("--pid", type=int, help="the app's process id (when the same program runs twice)")
    p.add_argument("--wait", type=number, default=5.0, metavar="SECONDS", help="wait for the app's window (default 5)")
    p.add_argument("--watch", action="store_true", help="go on: one more line for each change of the tree")
    p.add_argument("--seconds", type=number, help="--watch: stop after this time (default: when the app closes)")
    p.add_argument("--interval", type=number, default=0.2, metavar="SECONDS",
                   help="--watch: pause between two reads (default 0.2)")
    p.set_defaults(wrong=p.error)


def main(a, args) -> int:
    if not (a.window or a.process or a.pid):
        a.wrong("which app? --window, --process or --pid")
    if a.seconds is not None and not (a.watch and a.seconds):
        a.wrong("--seconds is how long --watch goes on, more than 0")
    B.end_with_unpacker()
    if a.background and not B.hidden():
        return B.run(args, tied=True)
    from .session import Session
    try:
        at = Session(learn=False).attach(window=a.window, pid=a.pid, process=a.process, timeout=a.wait)
        since = B.running_since(at["pid"])
        if a.watch:
            return watch(at["pid"], at["process"], since, a.seconds, a.interval)
        said = _settled(at["pid"], at["process"])
    except (LookupError, ValueError, *_unreadable()) as e:
        print(e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 1
    _print(said)
    return 0


def _unreadable() -> tuple:
    """What a read raises for a moment while a window opens or closes (ValueError: a NULL element)."""
    import comtypes
    return comtypes.COMError, OSError, ValueError


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def line(pid: int, process: str) -> dict:
    at, t = _now(), time.perf_counter()
    count = [0]
    windows = [element(n, count) for n in S.windows_as_reported(pid)]
    return {"event": "tree", "time": at, "read_seconds": round(time.perf_counter() - t, 3), "pid": pid,
            "process": process, "elements": count[0], "windows": windows}


def element(n: Node, count: Optional[list] = None, secret: Optional[str] = None) -> dict:
    """`secret`: the value of the password field that `n` is in ("" when UIA doesn't give it), None outside one."""
    if count is not None:
        count[0] += 1
    left_out = []
    if n.password or secret is not None:
        secret = (n.value if n.password else None) or secret or ""
        left_out = [*(["name"] if secret and secret in n.name else []), "value"]
    return {
        "role": n.role, "control_type": n.control_type, "name": None if "name" in left_out else n.name, "id": n.aid,
        "class": n.cls, "title": n.title or None,
        "value": n.value if "value" in n.patterns and not left_out else None,
        "range_value": None if left_out else n.range_value,
        "left_out": left_out,
        "states": {"enabled": n.enabled, "offscreen": n.offscreen, "focused": n.focused, "focusable": n.focusable,
                   "readonly": n.readonly, "toggle": n.toggle,
                   "expand": n.expand or ("leaf" if "expand" in n.patterns else None),
                   "selected": n.selected, "password": n.password},
        "patterns": list(n.all_patterns), "rect": list(n.rect), "hwnd": n.hwnd, "pid": n.pid,
        "children_error": n.unread or None,
        "children": [element(c, count, secret) for c in n.children],
    }


def _print(said: dict) -> None:
    sys.stdout.write(json.dumps(said, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _settled(pid: int, process: str) -> dict:
    end = time.monotonic() + READ_SECONDS
    while True:
        try:
            said, why = line(pid, process), "it has no windows (closed?)"
            if said["windows"]:
                return said
        except _unreadable() as e:
            why = f"its tree could not be read: {type(e).__name__}: {e}"
        if time.monotonic() >= end:
            raise LookupError(f"{process} (pid {pid}): {why}")
        time.sleep(0.2)


def watch(pid: int, process: str, since: Optional[int], seconds: Optional[float], interval: float) -> int:
    """`since`: when the process started (None: Windows doesn't say; it then counts as closed when it has no window)."""
    end = None if seconds is None else time.monotonic() + seconds
    last, reads, trees, unreadable, why = None, 0, 0, 0, ""
    try:
        try:
            while True:
                reads += 1
                try:
                    said = line(pid, process)
                except _unreadable() as e:
                    said, why = None, f"{type(e).__name__}: {e}"
                    unreadable += 1
                if not (said and said["windows"]) and (since is None and said or since != B.running_since(pid)):
                    reason = "closed"
                    break
                if said and said["windows"] != last:
                    _print(said)
                    last, trees = said["windows"], trees + 1
                left = None if end is None else end - time.monotonic()
                if left is not None and left <= 0:
                    reason = "time"
                    break
                if reader_gone():
                    return 0
                time.sleep(interval if left is None else min(interval, left))
        except KeyboardInterrupt:
            reason = "stopped"
        _print({"event": "end", "time": _now(), "reason": reason, "trees": trees, "reads": reads,
                "unreadable": unreadable})
    except OSError:                                     # stdout is closed: nobody reads any more
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        return 0
    if not trees:
        print(f"{process} (pid {pid}): no tree was read. {why}", file=sys.stderr)
    return 0 if trees else 1


def reader_gone() -> bool:
    """Whether stdout is a pipe whose reader has closed it. A write would tell, but an app may not change for hours."""
    class Pipe(ctypes.Structure):                       # FILE_PIPE_LOCAL_INFORMATION
        _fields_ = [(x, W.ULONG) for x in ("type", "configuration", "max", "instances", "in_quota", "readable",
                                           "out_quota", "writable", "state", "end")]
    pipe, status = Pipe(), (ctypes.c_void_p * 2)()
    try:
        h = msvcrt.get_osfhandle(sys.stdout.fileno())
    except (OSError, ValueError, AttributeError):
        return False
    ask = ctypes.WinDLL("ntdll").NtQueryInformationFile
    ask.argtypes = [W.HANDLE, ctypes.c_void_p, ctypes.c_void_p, W.ULONG, ctypes.c_int]
    return ask(h, status, ctypes.byref(pipe), ctypes.sizeof(pipe), 24) == 0 and pipe.state in (1, 4)   # disconnected, closing
