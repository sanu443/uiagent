"""UI Automation access, shared with pywinauto.

pywinauto owns the COM bootstrap (its IUIA singleton); this module only adds the
CacheRequest that lets a snapshot fetch a whole window in one cross-process call,
and the small constant tables the snapshot needs.
"""
from __future__ import annotations

import contextlib
import ctypes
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
