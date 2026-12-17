"""An app's windows as Windows itself lists them: the cheapest thing that can tell that an app changed (ADR 0006).

`windows(pid)` takes 0.02-0.1 ms and asks the app nothing, so it also answers while the app is busy (a read of the UIA
tree costs 100 ms and more). It can only say *that* something happened (a window opened, closed, was renamed, or was
disabled by a dialog in front of it); what the app shows is always read from the tree.

Used by the Script runner (`Runner.changed`: every wait wakes on it; `snapshot_scope`: which window has that title) and by
`Session._watch` (the change report after an action).
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as W
from typing import NamedTuple

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_EACH = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
_user32.EnumWindows.argtypes = [_EACH, W.LPARAM]
_user32.EnumChildWindows.argtypes = [W.HWND, _EACH, W.LPARAM]
_user32.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
_user32.IsWindowVisible.argtypes = _user32.IsWindowEnabled.argtypes = [W.HWND]
_user32.GetWindowTextLengthW.argtypes = [W.HWND]
_user32.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]


class Window(NamedTuple):
    hwnd: int
    title: str
    enabled: bool


def title(hwnd: int) -> str:
    """The window's caption as Windows keeps it (no message is sent to another process's window)."""
    size = _user32.GetWindowTextLengthW(hwnd) + 1
    buf = ctypes.create_unicode_buffer(size)
    _user32.GetWindowTextW(hwnd, buf, size)
    return buf.value


def windows(pid: int) -> tuple:
    """The visible top-level windows of process `pid` on this desktop, as `Window`s ordered by handle: two lists are
    equal when no window was opened, closed, renamed, enabled or disabled between them."""
    found = []

    def each(hwnd, _):
        owner = W.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and _user32.IsWindowVisible(hwnd):
            found.append(Window(int(hwnd), title(hwnd), bool(_user32.IsWindowEnabled(hwnd))))
        return True
    _user32.EnumWindows(_EACH(each), 0)
    return tuple(sorted(found))


def child_titles(hwnd: int) -> set:
    """The captions of every window inside `hwnd` (controls, MDI children), at any depth."""
    out = set()

    def each(child, _):
        out.add(title(child))
        return True
    _user32.EnumChildWindows(hwnd, _EACH(each), 0)
    return out
