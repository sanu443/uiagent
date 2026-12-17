"""The UIA Backend Exploration runs on, and the pure helpers that read its trees.

A Backend gives Exploration four things (see `Backend`): a snapshot of the app as a synthetic
root whose children are its top-level windows, the native menu leaves of a window, a way to fire
a menu path, and pattern actions on a node. Tests use a scripted fake (tests/unit/fakeapp.py);
real apps use `PywinautoBackend` (native UIA client) or `BridgeBackend` (managed client, A9).
"""
from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass
from typing import Callable, Optional, Protocol

from ..model import Node

# Rows of data and decoration: not part of a screen's layout, never in a fingerprint.
DATA_ROLES = {"treeitem", "listitem", "dataitem", "text", "image", "titlebar", "hyperlink", "pane", "group",
              "custom", "document", "separator", "statusbar", "header", "headeritem", "scrollbar", "thumb",
              "row", "cell", "unknown", ""}
SHORTCUT = re.compile(r"\s*\((?:Ctrl|Alt|Shift|Win|F\d)[^()]*\)$")
TRANSIENT = re.compile(r"^\s*(loading|pending|searching|initializing|please wait)\b", re.I)


@dataclass
class MenuItem:
    path: str
    enabled: bool = True


class Backend(Protocol):
    def snapshot(self) -> Node: ...                                   # root.children = top-level windows
    def menu_items(self, window: Node) -> list: ...                   # [MenuItem] leaves of the native menu
    def invoke_menu(self, window: Node, path: str) -> None: ...
    def act(self, node: Node, action: str, value: Optional[str] = None) -> Optional[str]: ...
    # answers "busy" when the action was sent and the app stopped answering while it works on it (a handler that
    # blocks its UI thread): the step counts as done and is never sent again; "held" when a value was already read
    # back; else None
    # action: invoke | select | toggle | expand | set_value | close (close = the window's own close)
    # toggle's value "on" / "off": the state wanted (a three-state checkbox may need two toggles); may be ignored
    # optional: click(node, shown) -> method ("invoke", "message:click", ...) or "busy": a Script's click, `act` "invoke" with
    # a click posted to the control's own window as the last way (uiagent/clickmsg.py, `shown` too). Only Scripts call it: Surveys and
    # Practice use `act`, which never posts one
    # optional: context_menu(node, path) -> method - open node's context menu and fire path (uiagent/contextmenu.py)
    def app_version(self) -> str: ...
    def now(self) -> float: ...
    def sleep(self, s: float) -> None: ...
    # optional, what can be told without reading the tree (uiagent/windowlist.py, docs/adr/0006; the Script runner works
    # without them, slower): window_list() -> the app's windows, comparable with ==; has_menu(hwnd); answering();
    # window_enabled(hwnd) of a control's own window
    # optional: attach(pid) - follow a restarted app (WorkspaceSandbox); without it the Sandbox sets .pid


ANSWER_WAIT = 10.0      # seconds a Survey's read waits for an app that answers no message (a just-started one)


def answered_snapshot(backend, wait: float = ANSWER_WAIT, poll: float = 0.5) -> Node:
    """`backend.snapshot()`, waiting out an app that answers no message (`_uia.NotAnswering`: busy, say just started)
    for up to `wait` seconds of the Backend's clock, then raising it. For Exploration's reads (the Survey's Crawler,
    the Probe, a Project's read-only look), which have no retry of their own; a Session action or tool call still
    fails fast, and a Script step waits within its own timeout (`practice.Runner.read`)."""
    from .._uia import NotAnswering
    end = backend.now() + wait
    while True:
        try:
            return backend.snapshot()
        except NotAnswering:
            if backend.now() >= end:
                raise
            backend.sleep(poll)


# ----------------------------------------------------------------- tree helpers
def label_of(n: Node) -> str:
    """What a human calls a control: its name, else the text that labels it."""
    s = SHORTCUT.sub("", n.name or "").replace("&", "").strip()
    if not s:
        s = (n.label or "").replace("&", "").strip()
    return s.rstrip(":").strip() if s.endswith(":") else s


def stable_aid(n: Node) -> str:
    return "" if n.aid.isdigit() else n.aid


def own_controls(win: Node) -> list:
    """Descendants of a window, not of other top-level windows nested in it (owned dialogs), not of its title
    bar. A child window inside it (Office draws a dialog's content in a NetUIHWND child) is part of it."""
    from ..guimap import is_toplevel
    out = []

    def rec(n):
        for c in n.children:
            if c.role == "titlebar" or (c.role == "window" and c.hwnd and c.hwnd != win.hwnd and is_toplevel(c)):
                continue
            out.append(c)
            rec(c)
    rec(win)
    return out


def interactive(n: Node) -> bool:
    return bool(n.patterns) and n.role not in DATA_ROLES and not n.offscreen and bool(label_of(n) or stable_aid(n))


def title_key(win: Node) -> str:
    """The stable part of a window title: data after " for ", " - ", ":" and digits are dropped
    ("Properties for Foo" → "properties", "Customize Perspective - Java" → "customize perspective")."""
    t = window_title(win).lower()
    t = re.split(r"\s+for\s+|\s+-(\s+|$)|:", t)[0]
    return re.sub(r"[\d\s]+", " ", t).strip()


def fingerprint(win: Node) -> str:
    """State id: window class + hash of the title's stable part and of its controls' roles and stable
    names. Values, enabled flags and numeric AutomationIds are left out, so revisiting the same page
    gives the same id; the title keeps look-alike dialogs (Import vs Export wizard) apart."""
    keys = sorted({f"{c.role}|{stable_aid(c) or label_of(c)}" for c in own_controls(win) if interactive(c)})
    keys.insert(0, "title|" + title_key(win))
    return (win.cls or "window") + ":" + hashlib.sha1("\n".join(keys).encode()).hexdigest()[:10]


def window_title(win: Node) -> str:
    return SHORTCUT.sub("", win.name or win.title or win.cls or "window").strip()


def is_transient(win: Node) -> bool:
    return any(TRANSIENT.search(n.name or "") for n in win.walk())


def controls_summary(win: Node) -> list:
    return [{"role": c.role, "label": label_of(c) or stable_aid(c), "actions": list(c.actions),
             **({"enabled": False} if not c.enabled else {})}
            for c in own_controls(win) if interactive(c)]


def find_control(win: Node, role: str, label: str) -> Optional[Node]:
    for c in own_controls(win):
        if c.role == role and (label_of(c) == label or (not label_of(c) and stable_aid(c) == label)):
            return c
    return None


def is_decoration(w: Node) -> bool:
    """A top-level window that is no screen: untitled and with nothing to act on (SWT drop shadows,
    tooltips), or a drop-shadow window by its class whatever UIA nests in it. It can't be dismissed
    and must never become a State."""
    if "windowshadow" in (w.cls or "").lower():
        return True
    return not (w.name or w.title) and not any(interactive(c) for c in own_controls(w))


def flatten(root: Node) -> Node:
    """Make every top-level window a direct child of root (UIA nests owned dialogs)."""
    from ..guimap import is_toplevel
    tops, seen = [], set()
    for n in root.descendants():
        if is_toplevel(n) and not (n.hwnd and n.hwnd in seen):   # UIA may list an owned dialog twice
            seen.add(n.hwnd)
            tops.append(n)
    flat = Node(role="app", name=root.name, pid=root.pid)
    tops = [w for w in tops if not is_decoration(w)]
    for w in tops:
        if w.parent is not None and w.parent is not root:
            w.parent.children.remove(w)
        flat.children.append(w)
        w.parent = flat
    return flat


# ----------------------------------------------------------------- pywinauto
SCOPE_FROM = 1000       # elements: from this size on it pays to look for the windows a selector names through UIA


def _window_sizes(root: Node) -> tuple:
    """(elements in the tree, {runtime id of each window: elements in its subtree, itself included})."""
    sizes: dict = {}
    total = {}
    order = list(root.walk())
    for n in reversed(order):                   # children before parents
        total[id(n)] = 1 + sum(total[id(c)] for c in n.children)
        if n.role == "window" and n.runtime_id:
            sizes[n.runtime_id] = total[id(n)]
    return total[id(root)] - 1, sizes


class ListsWindows:
    """What a Backend of a process (`pid`) can tell without reading its tree: the same for every UIA client."""
    pid: int

    def window_list(self) -> tuple:
        from ..windowlist import windows
        return windows(self.pid)

    def has_menu(self, hwnd: int) -> bool:
        from .. import nativemenu
        return nativemenu.has_items(hwnd)

    def window_enabled(self, hwnd: int) -> bool:
        from ..snapshot import window_enabled
        return window_enabled(hwnd)

    def answering(self) -> bool:
        """The app handles messages now (microseconds when it does)."""
        from .._uia import not_answering
        return not not_answering(self.pid, 0.1)


class PywinautoBackend(ListsWindows):
    """Native UIA client (comtypes via pywinauto). Broken on PCs hit by A9: use BridgeBackend there."""

    def __init__(self, pid: int):
        self.pid = pid
        self._whole, self._sizes = 0, {}        # the last whole read: its size, and each window's (by runtime id)

    def attach(self, pid: int) -> None:
        self.pid = pid
        self._whole, self._sizes = 0, {}

    def snapshot(self) -> Node:
        from ..snapshot import app_root, check_answering
        check_answering(self.pid)                   # a hung app: NotAnswering (Exploration waits: answered_snapshot)
        root = app_root(self.pid)
        self._whole, self._sizes = _window_sizes(root)
        return flatten(root)

    def snapshot_scope(self, selector: str) -> Optional[Node]:
        """Only the windows `selector` starts in (`uiagent/scope.py`), flattened like `snapshot`: the one top-level window
        with that title, else found through UIA. None when only a whole read can tell, or when UIA's way would not be
        cheaper: the last whole read had fewer than SCOPE_FROM elements (finding the windows costs most of a whole read
        there), or those windows held half of it."""
        from .. import scope
        from ..snapshot import check_answering
        if scope.window_step(selector) is None:
            return None
        check_answering(self.pid)
        one = scope.read_listed(self.pid, selector)
        if one is not None:
            return scope.in_order(flatten(one))
        if self._whole < SCOPE_FROM:
            return None

        def worth(windows) -> bool:
            return 2 * sum(self._sizes.get(w.runtime_id, 0) for w in windows) <= self._whole
        root = scope.read(self.pid, selector, worth)
        return None if root is None else flatten(root)

    def menu_items(self, window: Node) -> list:
        return native_menu_items(window.hwnd)

    def invoke_menu(self, window: Node, path: str) -> None:
        from .. import nativemenu
        nativemenu.invoke(window.hwnd, path)

    def context_menu(self, node: Node, path: str) -> str:
        from .. import contextmenu
        return contextmenu.choose(node, path, snapshot=self.snapshot, act=self.act)

    def click(self, node: Node, shown: Optional[Callable[[], None]] = None, message: bool = True) -> str:
        from .. import actions as A
        from .._uia import not_answering
        if self._drawn_menu(node):
            return A.open_drawn_menu(node, "no-input")
        how = A.click(node, message=message, shown=shown)
        if how.endswith(A.BUSY):
            return "busy" if not_answering(self.pid) else how[:-len(A.BUSY)]     # the press blocks the app: sent, busy
        return how

    def _drawn_menu(self, node: Node) -> bool:
        """An item of a menu bar the app draws itself (WinUI, WPF): opened by its UIA pattern, as Session does."""
        from .. import actions as A
        from .. import nativemenu
        return A.is_menubar_item(node) and not nativemenu.has_menu(A._top_hwnd(node))

    def act(self, node: Node, action: str, value: Optional[str] = None) -> Optional[str]:
        from .. import actions as A
        if action == "invoke":
            return "busy" if self.click(node, message=False) == "busy" else None
        if action == "expand" and self._drawn_menu(node):
            A.open_drawn_menu(node, "no-input")
        elif action == "select":
            A.select(node)
        elif action == "toggle":
            A.toggle(node, value if value in ("on", "off") else None)
        elif action == "expand":
            A.expand(node)
        elif action == "set_value":
            if A.set_value(node, value or "") == "wm_char":      # a file dialog's name, read back (uiagent/filedialog.py)
                return "held"
        elif action in ("type", "keys"):             # posted window messages, no input (uiagent/keymsg.py)
            from .. import keymsg
            how = keymsg.type_into if action == "type" else keymsg.keys_into
            if how(node, value or "", select=A.select) == keymsg.READ_BACK:
                return "held"
        elif action == "close":
            A.close_window(node)
        else:
            raise ValueError(f"unknown action {action!r}")

    def app_version(self) -> str:
        return exe_version(self.pid)

    def now(self) -> float:
        return time.monotonic()

    def sleep(self, s: float) -> None:
        time.sleep(s)


def native_menu_items(hwnd: int, depth: int = 4) -> list:
    from .. import nativemenu
    if not nativemenu.has_menu(hwnd):
        return []
    out = []

    def walk(its, prefix):
        for it in its:
            path = f"{prefix} > {it.text}" if prefix else it.text
            if it.children:
                walk(it.children, path)
            elif not it.has_submenu:
                out.append(MenuItem(path, it.enabled))
    walk(nativemenu.tree(hwnd, depth=depth), "")
    return out


def exe_version(pid: int) -> str:
    """File version of the process's exe, or its name when there is none."""
    import ctypes
    from ctypes import wintypes
    try:
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        k32.CloseHandle(h)
    except (OSError, AttributeError, ValueError):
        return "unknown"
    return file_version(buf.value) or buf.value.rsplit("\\", 1)[-1]


def file_version(path: str) -> str:
    """File version of an exe on disk ("4.38.0.0"), or "" when it has none or can't be read."""
    import ctypes
    from ctypes import wintypes
    try:
        ver = ctypes.windll.version
        n = ver.GetFileVersionInfoSizeW(str(path), None)
        if not n:
            return ""
        data = ctypes.create_string_buffer(n)
        ver.GetFileVersionInfoW(str(path), 0, n, data)
        p = ctypes.c_void_p()
        ln = wintypes.UINT()
        if not ver.VerQueryValueW(data, "\\", ctypes.byref(p), ctypes.byref(ln)) or not p.value:
            return ""
        ms, ls = ctypes.cast(p, ctypes.POINTER(wintypes.DWORD * 4)).contents[2:4]
        return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"
    except (OSError, AttributeError, ValueError):
        return ""
