"""Helpers for the Scripts in this workspace: open an app, read its UI Automation tree, find controls, act.

A Script imports this file (it puts the workspace folder on sys.path itself) and uses uiagent's Script
helpers re-exported here: `params` (defaults < `<script>.params.json` < UIAGENT_PARAMS < `--param k=v`)
and `step` (prints `::step ok|fail <s> <text>`, which Studio shows as progress).

    import uiwork as W
    P = W.params({"name": "Demo"})
    with W.step("Open the app"):
        hwnd = W.open_app("my-app")
    with W.Window(hwnd) as win, W.step("Read the title"):
        print(win.read(win.one(role="text", aid="Title")))

Backends: `UIAGENT_BACKEND=pywinauto|bridge` forces one; by default the native client (pywinauto) is tried
first and the .NET bridge second, because on some boots the native client returns empty trees
(uiagent ASSUMPTIONS.md, A9). Nothing here moves the mouse or types: actions are UIA patterns.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parent
UIAGENT_REPO = Path(os.environ.get("UIAGENT_REPO") or WORKSPACE.parent)   # the uiagent code (this repo)
if str(UIAGENT_REPO) not in sys.path:
    sys.path.insert(0, str(UIAGENT_REPO))

from uiagent.script import params, step  # noqa: E402,F401  (re-exported for Scripts)
from uiagent.model import Node, render  # noqa: E402

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


# ------------------------------------------------------------------ apps

def app_info(app_id: str) -> dict:
    """`apps/<app_id>/app.json`: {id, name, exe (path or URI such as ms-settings:), process, window}."""
    return json.loads((WORKSPACE / "apps" / app_id / "app.json").read_text(encoding="utf-8"))


def windows(title: str = "") -> list:
    """Visible top-level windows [(hwnd, pid, title)] whose title matches the regex `title` (Win32 only, so it
    works even when UI Automation does not)."""
    out = []

    def cb(h, _):
        if _user32.IsWindowVisible(h):
            buf = ctypes.create_unicode_buffer(512)
            _user32.GetWindowTextW(h, buf, 512)
            if buf.value and (not title or re.search(title, buf.value, re.I)):
                pid = wintypes.DWORD()
                _user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
                out.append((int(h), pid.value, buf.value))
        return True
    _user32.EnumWindows(_ENUM(cb), 0)
    return out


def open_app(app, target: str = "", timeout: float = 30.0) -> int:
    """The hwnd of the app's main window. `app` is an app id or its app.json dict. `target` (a URI or a
    command line) is always opened, so it can also navigate (`ms-settings:display`); without it the app is
    started from its `exe` only when no window matches `window` (a regex on the title)."""
    a = app_info(app) if isinstance(app, str) else app
    pattern = a["window"]
    found = windows(pattern)
    if target or not found:
        what = target or a["exe"]
        if re.match(r"^[A-Za-z][A-Za-z0-9+.-]+:(?![\\/])", what):   # a URI, not C:\...
            os.startfile(what)
        else:
            subprocess.Popen(what)
    deadline = time.time() + timeout
    while time.time() < deadline:
        found = windows(pattern)
        if found:
            return found[0][0]
        time.sleep(0.3)
    raise RuntimeError(f"no window matching {a['window']!r} appeared within {timeout:.0f}s")


# ------------------------------------------------------------------ the tree

def walk(n: Node):
    yield n
    for c in n.children:
        yield from walk(c)


def _norm(s) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("&", "")).strip().rstrip(":").lower()


def matches(n: Node, role=None, name=None, aid=None, contains=None) -> bool:
    """role: exact; name: equal (case, `&`, trailing `:` ignored) to name or label; aid: exact or a regex
    when it starts with `~`; contains: substring of name or label."""
    if role and n.role != role:
        return False
    if name is not None and _norm(name) not in (_norm(n.name), _norm(n.label)):
        return False
    if aid is not None and not (re.search(aid[1:], n.aid or "") if aid.startswith("~") else n.aid == aid):
        return False
    if contains and _norm(contains) not in _norm(n.name) + " " + _norm(n.label):
        return False
    return True


class Window:
    """One top-level window read through UI Automation. `min_nodes`: a tree smaller than this counts as not
    loaded yet (or unreadable by this backend), so the next backend is tried and then polled until `timeout`."""

    def __init__(self, hwnd: int, min_nodes: int = 5, timeout: float = 15.0):
        self.hwnd = hwnd
        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        self.pid = pid.value
        forced = os.environ.get("UIAGENT_BACKEND", "").lower()
        kinds = [forced] if forced else ["pywinauto", "bridge"]
        deadline = time.time() + timeout
        self.backend, tried = None, []
        while True:
            for kind in kinds:
                b = None
                try:
                    b = _backend(kind, self.pid)
                    root = self._window(b)
                    size = sum(1 for _ in walk(root)) if root else 0
                except Exception as e:          # a broken backend: try the next one
                    root, size = None, f"error {type(e).__name__}: {e}"
                if root is not None and isinstance(size, int) and size >= min_nodes:
                    self.backend, self.kind = b, kind
                    return
                tried.append(f"{kind}: {size}")
                _close(b)
            if time.time() >= deadline:
                raise RuntimeError(
                    f"the window (hwnd {hwnd}) shows no content to UI Automation from this process "
                    f"(nodes per backend: {', '.join(tried[-len(kinds):])}). Run from a normal terminal, or "
                    f"see uiagent ASSUMPTIONS.md A9.")
            time.sleep(0.5)

    def _window(self, b=None):
        root = (b or self.backend).snapshot()
        for w in root.children:
            if w.hwnd == self.hwnd:
                return w
        return None

    def tree(self) -> Node:
        """A fresh snapshot of this window."""
        w = self._window()
        if w is None:
            raise RuntimeError("the window is gone")
        return w

    def outline(self, interactive_only: bool = False, max_nodes: int = 600) -> str:
        return render(self.tree(), max_nodes=max_nodes, interactive_only=interactive_only)

    def find(self, **how) -> list:
        return [n for n in walk(self.tree()) if matches(n, **how)]

    def one(self, timeout: float = 10.0, **how) -> Node:
        """The first control matching `how`, waiting up to `timeout`; LookupError names near misses."""
        deadline = time.time() + timeout
        while True:
            hits = self.find(**how)
            if hits:
                return hits[0]
            if time.time() >= deadline:
                word = _norm(how.get("name") or how.get("contains") or how.get("aid") or "")
                near = [f"{n.role} {n.name!r} aid={n.aid!r}" for n in walk(self.tree())
                        if word and word.split()[0] in _norm(n.name) + _norm(n.aid)][:8]
                raise LookupError(f"no control matching {how}. Near: {near or 'none'}")
            time.sleep(0.3)

    def read(self, n: Node) -> str:
        """What a control shows: its Value, else its selected item (combo boxes), else its descendants' text."""
        if n.value not in (None, ""):
            return n.value
        sel = [c for c in walk(n) if c is not n and c.selected]
        if sel:
            return sel[0].name
        texts = [c.name for c in walk(n) if c is not n and c.role == "text" and c.name]
        return " ".join(texts) if texts else n.name

    def act(self, n: Node, action: str, value=None) -> None:
        """invoke | select | toggle | expand | set_value | close, through the UIA pattern (no mouse, no keys)."""
        self.backend.act(n, action, value)

    def close(self) -> None:
        _close(self.backend)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def _backend(kind: str, pid: int):
    if kind == "bridge":
        from uiagent.explore.bridge import BridgeBackend
        return BridgeBackend(pid)
    from uiagent.explore.backend import PywinautoBackend
    return PywinautoBackend(pid)


def _close(b) -> None:
    fn = getattr(b, "close", None)
    if callable(fn):
        try:
            fn()
        except Exception:
            pass
