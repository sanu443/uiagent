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
    val = None
    if "value" in pats:
        val = _get(el, P["value"], None)
    elif "range" in pats:
        rv = _get(el, P["range_value"], None)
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
        w = _build(el, root, 0, max_depth)
        cap = window_text(w.hwnd)
        if cap and cap != w.name:
            w.title = cap
        if w.hwnd and _user32.IsIconic(w.hwnd):
            # UIA reports everything inside a minimized window as offscreen, yet the
            # controls still answer patterns. Show them instead of an empty window.
            w.minimized = True
            for d in w.walk():
                d.offscreen = False
    # Popup menus of the app are often hosted in top-level windows of class #32768
    # that report the right pid; they are already covered by the condition above.
    infer_labels(root)
    return root


def focused_element():
    try:
        return uia().GetFocusedElement()
    except comtypes.COMError:
        return None


def wait_idle(seconds: float = 0.05):
    time.sleep(seconds)
