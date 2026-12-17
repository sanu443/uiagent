"""Capture UIA trees into `Node` objects with one cross-process call per window.

A CacheRequest with TreeScope_Subtree pulls every property we need for a whole
window in a single round trip, which is orders of magnitude faster than
walking the tree property-by-property (the main cost of naive UIA tools).
"""
from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from typing import List, Optional

import comtypes

from . import _uia
from ._uia import P, PATTERN_AVAIL, U, cached_children, uia
from .model import Node, infer_labels

_TOGGLE = {0: "off", 1: "on", 2: "mixed"}
_EXPAND = {0: "collapsed", 1: "expanded", 2: "partial", 3: None}


def _get(el, pid, default=None):
    try:
        v = el.GetCachedPropertyValue(pid)
    except comtypes.COMError:
        return default
    return default if v is None else v


def _rect(el):
    try:
        r = el.CachedBoundingRectangle
        return (r.left, r.top, r.right, r.bottom)
    except (comtypes.COMError, AttributeError):
        return (0, 0, 0, 0)


def _node_from(el) -> Node:
    ct = _get(el, P["control_type"], 0)
    role = _uia.CONTROL_TYPES.get(ct, "unknown")
    pats = tuple(k for k, pid in PATTERN_AVAIL.items() if _get(el, pid, False))
    val, rv = None, _get(el, P["range_value"], None) if "range" in pats else None
    if "value" in pats:
        val = _get(el, P["value"], None)
    elif "range" in pats:
        val = None if rv is None else f"{rv:g}"
    toggle = _TOGGLE.get(_get(el, P["toggle"], -1)) if "toggle" in pats else None
    expand = _EXPAND.get(_get(el, P["expand"], 3)) if "expand" in pats else None
    selected = bool(_get(el, P["selected"], False)) if "select" in pats else None
    rid = _get(el, P["runtime_id"], ())
    n = Node(
        role=role,
        name=str(_get(el, P["name"], "") or ""),
        aid=str(_get(el, P["aid"], "") or ""),
        cls=str(_get(el, P["cls"], "") or ""),
        value=None if val is None else str(val),
        help=str(_get(el, P["help"], "") or ""),
        accel=str(_get(el, P["accel"], "") or ""),
        access_key=str(_get(el, P["access_key"], "") or ""),
        enabled=bool(_get(el, P["enabled"], True)),
        focused=bool(_get(el, P["focused"], False)),
        focusable=bool(_get(el, P["focusable"], False)),
        offscreen=bool(_get(el, P["offscreen"], False)),
        readonly=bool(_get(el, P["readonly"], False)) if "value" in pats else None,
        toggle=toggle,
        expand=expand,
        selected=selected,
        password=bool(_get(el, P["password"], False)),
        patterns=pats,
        rect=_rect(el),
        runtime_id=tuple(rid) if rid else (),
        control_type=ct,
        range_value=rv,
        pid=int(_get(el, P["pid"], 0) or 0),
        hwnd=int(_get(el, P["hwnd"], 0) or 0),
        framework=str(_get(el, P["framework"], "") or ""),
        legacy_action=str(_get(el, P["legacy_action"], "") or ""),
        element=el,
    )
    return n


def _build(el, parent: Optional[Node], depth: int, max_depth: int) -> Node:
    n = _node_from(el)
    if parent is not None:
        parent.add(n)
    if depth < max_depth:
        for c in cached_children(el):
            _build(c, n, depth + 1, max_depth)
    return n


def check_answering(pid: int) -> None:
    """`_uia.NotAnswering` when a window of `pid` handles no message (a hung or busy app): checked before a Session or
    Script step reads or acts, since UI Automation would otherwise wait out its timeouts or answer from less."""
    _uia.check_answering(pid, process_name(pid))


def refresh(node: Node, max_depth: int = 200) -> Optional[Node]:
    """`node`'s element and its subtree read again without the rest of the app (labels inferred inside it, not for the
    element itself); None when it is gone."""
    if node.element is None:
        return None
    try:
        root = _build(node.element.BuildUpdatedCache(_uia.cache_request(subtree=True)), None, 0, max_depth)
    except (comtypes.COMError, OSError, ValueError):            # ValueError: a NULL element
        return None
    infer_labels(root)
    return root


def window(hwnd: int) -> Optional[Node]:
    """One top-level window read whole by its handle, as `app_root` gives it (title, minimized; its labels are the
    caller's to infer); None when it is gone or UIA has no element for it."""
    try:
        el = uia().ElementFromHandleBuildCache(hwnd, _uia.cache_request(subtree=True))
        n = _build(el, None, 0, 200)
    except (comtypes.COMError, OSError, ValueError):            # ValueError: a NULL element
        return None
    _as_top(n)
    return n


def window_elements(pid: int) -> List[tuple]:
    """Every element of `pid` whose control type is Window, wherever it is nested, as (top, node, minimized): `top` the
    index of the top-level window it is in (in `app_root`'s order), `node` read alone (no children, no label; the
    top-level window itself with `title` and `minimized` as app_root gives them), `minimized` whether that top-level
    window is iconic. A condition search: UIA still walks the whole app, but reads
    only the windows' properties (measured 2026-12-16: a third of a whole read on 5,000 elements, most of one on
    Eclipse and Notepad++)."""
    a = uia()
    one = _uia.cache_request(subtree=False)
    cond = a.CreatePropertyCondition(U.UIA_ProcessIdPropertyId, pid)
    is_window = a.CreatePropertyCondition(U.UIA_ControlTypePropertyId, _WINDOW)
    out = []
    for i, top in enumerate(_uia.as_list(a.GetRootElement().FindAllBuildCache(_uia.TreeScope_Children, cond, one))):
        hwnd = int(_get(top, P["hwnd"], 0) or 0)
        iconic = bool(hwnd and _user32.IsIconic(hwnd))
        rid = tuple(_get(top, P["runtime_id"], ()) or ())
        for el in _uia.as_list(top.FindAllBuildCache(_uia.TreeScope_Subtree, is_window, one)):
            n = _node_from(el)
            if rid and n.runtime_id == rid:
                cap = window_text(n.hwnd)
                n.title, n.minimized = (cap if cap and cap != n.name else ""), iconic
            out.append((i, n, iconic))
    return out


_WINDOW = 50032


def capture(element, max_depth: int = 200, raw: bool = False) -> Node:
    """Snapshot the subtree under a live element."""
    cr = _uia.cache_request(subtree=True, raw=raw)
    cached = element.BuildUpdatedCache(cr)
    root = _build(cached, None, 0, max_depth)
    infer_labels(root)
    return root


# ---------------------------------------------------------------------------
# Top-level windows
# ---------------------------------------------------------------------------
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


def process_name(pid: int) -> str:
    h = _kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if _kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value)
        return ""
    finally:
        _kernel32.CloseHandle(h)


def window_enabled(hwnd: int) -> bool:
    """Whether Windows has the window enabled: microseconds, where asking UI Automation means reading the app."""
    return bool(_user32.IsWindowEnabled(wintypes.HWND(hwnd)))


def window_text(hwnd: int) -> str:
    if not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(512)
    _user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def top_windows(pid: Optional[int] = None) -> List[Node]:
    """Top-level windows (shallow), optionally restricted to one process."""
    a = uia()
    cr = _uia.cache_request(subtree=False)
    cond = a.CreatePropertyCondition(U.UIA_ProcessIdPropertyId, pid) if pid else a.ControlViewCondition
    arr = a.GetRootElement().FindAllBuildCache(_uia.TreeScope_Children, cond, cr)
    out = []
    for el in _uia.as_list(arr):
        n = _node_from(el)
        cap = window_text(n.hwnd)
        if cap and cap != n.name:
            n.title = cap
        out.append(n)
    return out


def _as_top(w: Node) -> None:
    """What a whole read adds to a top-level window: its caption when UIA names it otherwise, and minimized windows."""
    cap = window_text(w.hwnd)
    if cap and cap != w.name:
        w.title = cap
    if w.hwnd and _user32.IsIconic(w.hwnd):
        # UIA reports everything inside a minimized window as offscreen, yet the
        # controls still answer patterns. Show them instead of an empty window.
        w.minimized = True
        for d in w.walk():
            d.offscreen = False


def app_root(pid: int, max_depth: int = 200, raw: bool = False) -> Node:
    """Synthetic root whose children are full snapshots of every window of `pid`.

    SWT/Win32 dialogs are separate top-level windows, so an "app" scope (not a
    single window) is what lets selectors like `window "New" >> button "Finish"` work.
    """
    a = uia()
    cr = _uia.cache_request(subtree=True, raw=raw)
    cond = a.CreatePropertyCondition(U.UIA_ProcessIdPropertyId, pid)
    arr = a.GetRootElement().FindAllBuildCache(_uia.TreeScope_Children, cond, cr)
    root = Node(role="app", name=process_name(pid), pid=pid)
    for el in _uia.as_list(arr):
        _as_top(_build(el, root, 0, max_depth))
    # Popup menus of the app are often hosted in top-level windows of class #32768
    # that report the right pid; they are already covered by the condition above.
    infer_labels(root)
    return root


# ---------------------------------------------------------------------------
# The whole tree, as UIA reports it (`uiagent tree`)
# ---------------------------------------------------------------------------
def windows_as_reported(pid: int) -> List[Node]:
    """Every window of `pid` with every element in it, in UIA's order and with what UIA says: no depth limit, no label,
    no changed state. `all_patterns` is filled in, and `unread` where UIA doesn't give an element's children."""
    a = uia()
    cr = _uia.cache_request(subtree=True, all_patterns=True)
    cond = a.CreatePropertyCondition(U.UIA_ProcessIdPropertyId, pid)
    root = Node(role="app", pid=pid)
    for el in _uia.as_list(a.GetRootElement().FindAllBuildCache(_uia.TreeScope_Children, cond, cr)):
        _build_whole(el, root, cr)
    _list_once(root)
    return root.children


def _build_whole(el, parent: Node, cr) -> None:
    n = parent.add(_node_from(el))
    n.all_patterns = tuple(k for k, pid in _uia.ALL_PATTERNS.items() if _get(el, pid, False))
    if n.role == "window" or parent.role == "app":
        n.title = caption(n.hwnd)
    try:
        kids = el.GetCachedChildren()
    except comtypes.COMError:
        try:                                                    # once more, from the live element
            kids = el.BuildUpdatedCache(cr).GetCachedChildren()
        except (comtypes.COMError, ValueError) as e:            # ValueError: a NULL element
            n.unread, kids = str(e) or type(e).__name__, None
    for c in _uia.as_list(kids):
        _build_whole(c, n, cr)


def _list_once(root: Node) -> None:
    """UIA lists an owned dialog under its owner and often again at the top: the listing nearest to the top goes. Only
    for real windows (hwnd and runtime id): some toolbars give several buttons one runtime id."""
    listed: dict = {}
    for n in root.descendants():
        if n.hwnd and n.runtime_id:
            listed.setdefault((n.hwnd, n.runtime_id, n.control_type), []).append(n)
    for twins in (t for t in listed.values() if len(t) > 1):
        def depth(n):
            return sum(1 for _ in n.ancestors())
        there = sorted((n for n in twins if root in n.ancestors()), key=depth)
        for n in there[:-1]:
            if n not in there[-1].ancestors():
                n.parent.children.remove(n)
                n.parent = None


def caption(hwnd: int) -> str:
    """A window's whole Win32 title."""
    if not hwnd:
        return ""
    size = _user32.GetWindowTextLengthW(hwnd) + 1
    buf = ctypes.create_unicode_buffer(size)
    _user32.GetWindowTextW(hwnd, buf, size)
    return buf.value


def focused_element():
    try:
        return uia().GetFocusedElement()
    except comtypes.COMError:
        return None


def wait_idle(seconds: float = 0.05):
    time.sleep(seconds)
