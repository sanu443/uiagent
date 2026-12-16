"""UI Automation access, shared with pywinauto.

pywinauto owns the COM bootstrap (its IUIA singleton); this module only adds the
CacheRequest that lets a snapshot fetch a whole window in one cross-process call,
and the small constant tables the snapshot needs.
"""
from __future__ import annotations

import contextlib
import ctypes
import os
import re
import sys
import threading
import warnings

# UIA clients should live in the multi-threaded apartment: it avoids cross-apartment
# deadlocks and lets a worker thread run a pattern call that may block (an Invoke
# that opens a modal dialog) while the caller keeps a timeout. pywinauto reads this flag.
if not hasattr(sys, "coinit_flags"):
    sys.coinit_flags = 0  # COINIT_MULTITHREADED

# Per-monitor DPI awareness, so UIA rectangles and window rects agree.
try:
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except (AttributeError, OSError):
    pass

with warnings.catch_warnings():
    warnings.simplefilter("ignore", UserWarning)  # "Apply externally defined coinit_flags"
    import pywinauto  # noqa: F401
    from pywinauto.uia_defines import IUIA, NoPatternInterfaceError  # noqa: F401
    from pywinauto.uia_element_info import UIAElementInfo
    from pywinauto.controls.uiawrapper import UIAWrapper

import comtypes  # noqa: E402

U = IUIA().UIA_dll

# UI Automation's own limits on a provider that doesn't answer (IUIAutomation2), in seconds: `connection` for reaching
# it, `transaction` for one request to it (a whole-window CacheRequest is one). Windows' defaults are 2 and 20.
# UIAGENT_UIA_CONNECTION_TIMEOUT / UIAGENT_UIA_TRANSACTION_TIMEOUT override them (docs/limitations.md, "A hung app").
TIMEOUTS = {"connection": 2.0, "transaction": 10.0}


def _seconds(name: str, default: float) -> float:
    try:
        x = float(os.environ.get(name, ""))
    except ValueError:
        return default
    return x if 0 < x < 3600 else default


def _with_timeouts() -> None:
    """Replace pywinauto's client (CUIAutomation, which has no timeouts) by a CUIAutomation8 one with ours, before any
    element is read, so every read and action, pywinauto's too, goes through it. Windows before 8 keeps the old one."""
    ia = IUIA()
    try:
        client = comtypes.CoCreateInstance(U.CUIAutomation8._reg_clsid_, interface=U.IUIAutomation2,
                                           clsctx=comtypes.CLSCTX_INPROC_SERVER)
    except (OSError, AttributeError, comtypes.COMError):
        return
    for key, var in (("connection", "UIAGENT_UIA_CONNECTION_TIMEOUT"), ("transaction", "UIAGENT_UIA_TRANSACTION_TIMEOUT")):
        TIMEOUTS[key] = _seconds(var, TIMEOUTS[key])
    client.ConnectionTimeout = round(TIMEOUTS["connection"] * 1000)
    client.TransactionTimeout = round(TIMEOUTS["transaction"] * 1000)
    # Windows' default makes UIA set the focus to the element before a pattern call: measured 2026-12-16 on the hidden
    # desktop, each Toggle/SetValue/Select then took 1.8-2.3 s instead of 0.3 s (WinForms, Notepad++, Eclipse) and moved
    # Eclipse's focus more often. Off, unless UIAGENT_UIA_AUTO_SET_FOCUS=1 (docs/limitations.md, "A hung app").
    client.AutoSetFocus = os.environ.get("UIAGENT_UIA_AUTO_SET_FOCUS", "") == "1"
    ia.iuia = client
    ia.true_condition = client.CreateTrueCondition()
    ia.root = client.GetRootElement()
    ia.get_focused_element = client.GetFocusedElement


_with_timeouts()


def timeouts() -> dict:
    """The timeouts in force, in seconds, as the client reports them."""
    try:
        c = IUIA().iuia.QueryInterface(U.IUIAutomation2)
    except (comtypes.COMError, AttributeError):
        return {}
    return {"connection": c.ConnectionTimeout / 1000, "transaction": c.TransactionTimeout / 1000}


class NotAnswering(TimeoutError):
    """The app's windows don't process messages: UI Automation would answer from what it can see without the app
    (fewer elements, no error) or wait out its timeouts. A read refuses instead (docs/limitations.md, "A hung app")."""


def not_answering(pid: int, wait: float = 0.0) -> list:
    """The top-level windows of process `pid` (on this desktop) that don't answer a message within `wait` seconds
    (default: the connection timeout). Responsive windows answer in microseconds."""
    from ctypes import wintypes as W
    u32 = ctypes.windll.user32
    ms = round((wait or TIMEOUTS["connection"]) * 1000)
    mine, hung = [], []
    proc = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)

    def each(hwnd, _):
        owner = W.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            mine.append(hwnd)
        return True
    u32.EnumWindows(proc(each), 0)
    seen_threads = set()
    for hwnd in mine:
        thread = u32.GetWindowThreadProcessId(hwnd, None)
        if thread in seen_threads:                      # one window per thread tells for all of them
            continue
        seen_threads.add(thread)
        result = ctypes.c_size_t()
        if not u32.SendMessageTimeoutW(W.HWND(hwnd), 0, 0, 0, 0x0002 | 0x0001, ms, ctypes.byref(result)):
            hung.append(hwnd)                           # WM_NULL, SMTO_ABORTIFHUNG | SMTO_BLOCK
    return hung


def check_answering(pid: int, process: str = "") -> None:
    """NotAnswering when a window of `pid` doesn't answer (see `not_answering`)."""
    hung = not_answering(pid)
    if hung:
        raise NotAnswering(f"{process or 'the app'} (pid {pid}) does not answer: its window {hung[0]:#x} handled no "
                           f"message within {TIMEOUTS['connection']:g} s (hung, or busy). Nothing was read; read again "
                           "when it answers")


def uia():
    """The process-wide IUIAutomation (pywinauto's). Usable from any MTA thread."""
    try:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    except OSError:
        pass
    return IUIA().iuia


def wrap(element):
    """pywinauto wrapper (ButtonWrapper, EditWrapper, ComboBoxWrapper, ...) for a raw element."""
    return UIAWrapper(UIAElementInfo(element))


# ControlType id -> short lowercase role used in snapshots and selectors.
CONTROL_TYPES = {
    50000: "button", 50001: "calendar", 50002: "checkbox", 50003: "combobox",
    50004: "edit", 50005: "link", 50006: "image", 50007: "listitem",
    50008: "list", 50009: "menu", 50010: "menubar", 50011: "menuitem",
    50012: "progressbar", 50013: "radio", 50014: "scrollbar", 50015: "slider",
    50016: "spinner", 50017: "statusbar", 50018: "tab", 50019: "tabitem",
    50020: "text", 50021: "toolbar", 50022: "tooltip", 50023: "tree",
    50024: "treeitem", 50025: "custom", 50026: "group", 50027: "thumb",
    50028: "datagrid", 50029: "dataitem", 50030: "document", 50031: "splitbutton",
    50032: "window", 50033: "pane", 50034: "header", 50035: "headeritem",
    50036: "table", 50037: "titlebar", 50038: "separator", 50039: "semanticzoom",
    50040: "appbar",
}

# Properties fetched in one round trip when building a snapshot.
P = {
    "runtime_id": U.UIA_RuntimeIdPropertyId,
    "rect": U.UIA_BoundingRectanglePropertyId,
    "pid": U.UIA_ProcessIdPropertyId,
    "control_type": U.UIA_ControlTypePropertyId,
    "name": U.UIA_NamePropertyId,
    "accel": U.UIA_AcceleratorKeyPropertyId,
    "access_key": U.UIA_AccessKeyPropertyId,
    "focused": U.UIA_HasKeyboardFocusPropertyId,
    "focusable": U.UIA_IsKeyboardFocusablePropertyId,
    "enabled": U.UIA_IsEnabledPropertyId,
    "aid": U.UIA_AutomationIdPropertyId,
    "cls": U.UIA_ClassNamePropertyId,
    "help": U.UIA_HelpTextPropertyId,
    "offscreen": U.UIA_IsOffscreenPropertyId,
    "hwnd": U.UIA_NativeWindowHandlePropertyId,
    "framework": U.UIA_FrameworkIdPropertyId,
    "password": U.UIA_IsPasswordPropertyId,
    "value": U.UIA_ValueValuePropertyId,
    "readonly": U.UIA_ValueIsReadOnlyPropertyId,
    "toggle": U.UIA_ToggleToggleStatePropertyId,
    "expand": U.UIA_ExpandCollapseExpandCollapseStatePropertyId,
    "selected": U.UIA_SelectionItemIsSelectedPropertyId,
    "legacy_action": U.UIA_LegacyIAccessibleDefaultActionPropertyId,
    "range_value": U.UIA_RangeValueValuePropertyId,
}

# Pattern availability -> capability name shown to agents.
PATTERN_AVAIL = {
    "invoke": U.UIA_IsInvokePatternAvailablePropertyId,
    "value": U.UIA_IsValuePatternAvailablePropertyId,
    "toggle": U.UIA_IsTogglePatternAvailablePropertyId,
    "expand": U.UIA_IsExpandCollapsePatternAvailablePropertyId,
    "select": U.UIA_IsSelectionItemPatternAvailablePropertyId,
    "scroll_into_view": U.UIA_IsScrollItemPatternAvailablePropertyId,
    "text": U.UIA_IsTextPatternAvailablePropertyId,
    "legacy": U.UIA_IsLegacyIAccessiblePatternAvailablePropertyId,
    "range": U.UIA_IsRangeValuePatternAvailablePropertyId,
    "window": U.UIA_IsWindowPatternAvailablePropertyId,
}

# Every pattern this Windows knows, by UIA's own name ("Invoke", "ExpandCollapse", "Text2"): for the whole tree.
ALL_PATTERNS = {m[1] + m[2]: getattr(U, n) for n in sorted(dir(U))
                if (m := re.fullmatch(r"UIA_Is(\w+?)Pattern(\d?)AvailablePropertyId", n))}

TreeScope_Element = U.TreeScope_Element
TreeScope_Children = U.TreeScope_Children
TreeScope_Subtree = U.TreeScope_Subtree

_cache_requests = {}
_lock = threading.Lock()


def cache_request(subtree: bool = True, raw: bool = False, all_patterns: bool = False):
    """Cache request fetching all snapshot properties (optionally for the whole subtree). `all_patterns`: also which of
    `ALL_PATTERNS` an element supports, not only the ones uiagent uses."""
    key = (subtree, raw, all_patterns)
    with _lock:
        cr = _cache_requests.get(key)
        if cr is None:
            a = uia()
            cr = a.CreateCacheRequest()
            for pid in list(P.values()) + list(PATTERN_AVAIL.values()):
                cr.AddProperty(pid)
            for pid in (set(ALL_PATTERNS.values()) - set(PATTERN_AVAIL.values()) if all_patterns else ()):
                with contextlib.suppress(comtypes.COMError):    # one that only a newer Windows knows
                    cr.AddProperty(pid)
            cr.TreeScope = TreeScope_Subtree if subtree else TreeScope_Element
            cr.TreeFilter = a.RawViewCondition if raw else a.ControlViewCondition
            cr.AutomationElementMode = U.AutomationElementMode_Full
            _cache_requests[key] = cr
    return cr


def cached_children(element):
    try:
        arr = element.GetCachedChildren()
    except comtypes.COMError:
        return []
    return as_list(arr)


def as_list(arr):
    if not arr:
        return []
    return [arr.GetElement(i) for i in range(arr.Length)]
