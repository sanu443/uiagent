"""BridgeBackend: the Exploration Backend on the managed UIA client, through a small .NET process.

Why: on PCs hit by ASSUMPTIONS A9 the native IUIAutomation client (comtypes/pywinauto) returns empty
trees, while the managed client (System.Windows.Automation) still works. `uia_bridge/bridge.cs` is
compiled with the .NET Framework's own csc.exe (no install, no Python package) on first use and
spoken to over stdin/stdout, one JSON line per command. Menus still go through the native Win32
HMENU (`nativemenu`), which does not depend on UIA.
"""
from __future__ import annotations

import json
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from ..model import Node, infer_labels
from .backend import ListsWindows, exe_version, flatten, native_menu_items

HERE = Path(__file__).resolve().parent / "uia_bridge"
EXE = HERE / "bridge.exe"
TOGGLE = {"On": "on", "Off": "off", "Indeterminate": "mixed"}
EXPAND = {"Collapsed": "collapsed", "Expanded": "expanded", "PartiallyExpanded": "partial"}
ACTIONS = {"invoke": "invoke", "select": "select", "toggle": "toggle", "expand": "expand",
           "collapse": "collapse", "set_value": "setvalue", "close": "close"}
# what a click can mean, by pattern, and for which roles (None: all); the order of `actions.click`
CLICKS = {"invoke": None, "toggle": None, "select": ("listitem", "treeitem", "tabitem", "radio", "dataitem"),
          "expand": ("combobox", "splitbutton", "treeitem")}


class BridgeError(RuntimeError):
    pass


def build(force: bool = False) -> Path:
    """Compile bridge.exe next to bridge.cs (once)."""
    from ..frozen import FROZEN   # the exe ships a built bridge.exe; unpacked mtimes mean nothing
    if EXE.exists() and not force and (FROZEN or EXE.stat().st_mtime >= (HERE / "bridge.cs").stat().st_mtime):
        return EXE
    r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(HERE / "build.ps1")], capture_output=True, text=True, timeout=120)
    if r.returncode != 0 or not EXE.exists():
        raise BridgeError(f"building the UIA bridge failed: {r.stdout}{r.stderr}")
    return EXE


def _roles() -> dict:
    from .._uia import CONTROL_TYPES   # the same role names as the native snapshot
    return CONTROL_TYPES


class BridgeBackend(ListsWindows):
    def __init__(self, pid: int, timeout: float = 30.0):
        self.pid = pid
        self.timeout = timeout
        self.roles = _roles()
        self.p = subprocess.Popen([str(build())], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, encoding="utf-8", bufsize=1)
        self.lock = threading.Lock()
        self.snap_ms: list = []

    def attach(self, pid: int) -> None:
        """Follow a restarted app (WorkspaceSandbox). The bridge takes the pid on every call."""
        self.pid = pid

    def close(self) -> None:
        try:
            self.p.kill()
        except OSError:
            pass

    def call(self, **cmd) -> dict:
        with self.lock:
            if self.p.poll() is not None:
                raise BridgeError("the UIA bridge process exited")
            self.p.stdin.write(json.dumps(cmd) + "\n")
            self.p.stdin.flush()
            line = self.p.stdout.readline()
        if not line:
            raise BridgeError("no reply from the UIA bridge")
        return json.loads(line)

    # ---------------------------------------------------------------- Backend
    def snapshot(self) -> Node:
        r = self.call(cmd="tree", pid=self.pid)
        if not r.get("ok"):
            raise BridgeError(r.get("error", "tree failed"))
        self.snap_ms.append(r.get("ms", 0))
        root = Node(role="app", name=f"pid {self.pid}", pid=self.pid)
        for w in r["windows"]:
            root.add(self._node(w))
        from ..snapshot import window_text
        root = flatten(root)
        for w in root.children:
            cap = window_text(w.hwnd) if w.hwnd else ""
            if cap and cap != w.name:
                w.title = cap
        infer_labels(root)
        return root

    def _node(self, d: dict) -> Node:
        pats = tuple(p for p in d.get("patterns", []) if p != "window")
        n = Node(role=self.roles.get(d.get("ct", 0), d.get("role") or "unknown"), name=d.get("name") or "",
                 aid=d.get("aid") or "", cls=d.get("cls") or "", hwnd=int(d.get("hwnd") or 0),
                 enabled=bool(d.get("enabled", True)), offscreen=bool(d.get("offscreen", False)),
                 patterns=pats, value=d.get("value") if "value" in pats else None,
                 readonly=bool(d.get("readonly")) if "value" in pats else None,
                 toggle=TOGGLE.get(d.get("toggle")) if "toggle" in pats else None,
                 expand=EXPAND.get(d.get("expand")) if "expand" in pats else None,
                 selected=bool(d.get("selected")) if "select" in pats else None,
                 pid=self.pid, element=d["id"])
        n.ref = f"b{d['id']}"
        if "window" in d.get("patterns", []):
            n.legacy_action = "window"
        for c in d.get("children", []):
            n.add(self._node(c))
        return n

    def menu_items(self, window: Node) -> list:
        return native_menu_items(window.hwnd) if window.hwnd else []

    def invoke_menu(self, window: Node, path: str) -> None:
        from .. import nativemenu
        nativemenu.invoke(window.hwnd, path)

    def context_menu(self, node: Node, path: str) -> str:
        from .. import contextmenu
        return contextmenu.choose(node, path, snapshot=self.snapshot, act=self.act)

    def click(self, node: Node, shown: Optional[Callable[[], None]] = None) -> str:
        """A Script's click, in the order of `actions.click`: the patterns a click can mean, then a click posted from here to
        the control's own window (uiagent/clickmsg.py)."""
        from .. import clickmsg
        from ..actions import ActionError
        ways = [w for w, roles in CLICKS.items() if w in node.patterns and (roles is None or node.role in roles)]
        errors = []
        for way in ways:
            try:
                self.act(node, "collapse" if way == "expand" and node.expand == "expanded" else way)
                return way
            except BridgeError as e:
                errors.append(str(e))
        win = clickmsg.Win32()
        win.element_rect = self.rect                 # the element lives in the bridge's process
        try:
            return clickmsg.click(node, win, shown)
        except clickmsg.ClickMessageError as e:
            raise ActionError(f"{node.line()} was not clicked: " + "; ".join([*(errors or ["it exposes no actionable pattern"]),
                              f"no click was sent to its window: {e}"])) from None

    def rect(self, node: Node) -> Optional[tuple]:
        """Where UI Automation says the element is now, in screen pixels; None when it can't tell."""
        r = self.call(cmd="rect", id=node.element)
        return tuple(r["rect"]) if r.get("ok") and r.get("rect") else None

    def act(self, node: Node, action: str, value: Optional[str] = None) -> Optional[str]:
        if action in ("type", "keys"):              # posted window messages from here (uiagent/keymsg.py)
            from .. import keymsg
            how = keymsg.type_into if action == "type" else keymsg.keys_into
            done = how(node, value or "", select=lambda n: self.act(n, "select"))
            return "held" if done == keymsg.READ_BACK else None
        if action == "set_value":
            from .. import filedialog
            if filedialog.set_name(node, value or ""):
                return "held"
        if action not in ACTIONS:
            raise ValueError(f"unknown action {action!r}")
        r = self.call(cmd="act", id=node.element, action=ACTIONS[action], value=value)
        if not r.get("ok"):
            raise BridgeError(f"{action} on {node.role} {node.name!r}: {r.get('error')}")

    def app_version(self) -> str:
        return exe_version(self.pid)

    def now(self) -> float:
        return time.monotonic()

    def sleep(self, s: float) -> None:
        time.sleep(s)
