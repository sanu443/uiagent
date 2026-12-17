"""The file name box of a Windows file dialog (Open, Save As): a name set so that the dialog uses it.

    set_name(node, r"C:\\work\\hello.txt")  -> "wm_char", or None when `node` is no file dialog's name box
    type_name(node, text)                    the same for typed text, None also when it belongs behind what is there

The Save As dialog keeps its own copy of the name. UIA's ValuePattern changes what the box shows and reports success,
and Save then writes a file under the old name (measured on Notepad++, 2026-12-17; Open dialogs do take it). Posted
characters (as `keymsg` sends them) are used by both, so the old name is selected and the new one typed over it. The
box is then read until it holds the name: a dialog still opening may put its own back, then it is typed again; a name
that can't be made to hold is an `ActionError`, never a silent ok.

The box is known by its window, in any language: an Edit in a dialog (`#32770`) inside the host of a Save As
dialog's controls (`FloatNotifySink`), or with the id of the name box of the other file dialogs (commdlg's cmb13, edt1).
Windows calls go through `Win32` so tests can fake them.
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from typing import Optional

EM_GETSEL = 0x00B0
EM_SETSEL = 0x00B1
WM_CHAR = 0x0102
WM_GETTEXT = 0x000D
BACKSPACE = 8
NAME_IDS = (1148, 1152)             # commdlg: cmb13 (the combo box with an edit), edt1 (dialogs without one)
TRIES = 3
HOLD = 0.05                         # seconds the box must show the name to count as held
STILL = 0.5                         # seconds without a change after which what it shows is final


class Win32:
    """The Windows calls needed (one place, so tests replace them)."""

    def __init__(self):
        u = ctypes.WinDLL("user32")
        u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_void_p,
                                          wintypes.UINT, wintypes.UINT, ctypes.c_void_p]
        u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetAncestor.argtypes, u.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
        u.GetDlgCtrlID.argtypes = [wintypes.HWND]
        u.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
        u.FindWindowExW.restype = wintypes.HWND
        self.u = u

    def cls(self, hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(64)
        self.u.GetClassNameW(hwnd, buf, 64)
        return buf.value

    def parent(self, hwnd: int) -> int:
        return self.u.GetAncestor(hwnd, 1) or 0                     # GA_PARENT

    def root(self, hwnd: int) -> int:
        return self.u.GetAncestor(hwnd, 2) or 0                     # GA_ROOT

    def control_id(self, hwnd: int) -> int:
        return self.u.GetDlgCtrlID(hwnd)

    def edit_in(self, hwnd: int) -> int:
        """The Edit of a combo box, or of the combo box in a host window."""
        combo = self.u.FindWindowExW(hwnd, None, "ComboBox", None)
        return self.u.FindWindowExW(hwnd, None, "Edit", None) or \
            (self.u.FindWindowExW(combo, None, "Edit", None) if combo else 0) or 0

    def post(self, hwnd: int, msg: int, wparam: int, lparam: int) -> bool:
        return bool(self.u.PostMessageW(hwnd, msg, wparam, lparam))

    def text(self, hwnd: int) -> Optional[str]:
        """What the box shows now; None when it doesn't answer."""
        buf, n = ctypes.create_unicode_buffer(32768), ctypes.c_size_t()
        ok = self.u.SendMessageTimeoutW(hwnd, WM_GETTEXT, 32768, buf, 2, 500, ctypes.byref(n))    # SMTO_ABORTIFHUNG
        return buf.value if ok else None

    def selection(self, hwnd: int) -> Optional[tuple]:
        """(start, end) of what is selected in the box, equal where the caret is; None when it doesn't answer."""
        r = ctypes.c_size_t()
        ok = self.u.SendMessageTimeoutW(hwnd, EM_GETSEL, 0, None, 2, 500, ctypes.byref(r))
        return (r.value & 0xFFFF, r.value >> 16 & 0xFFFF) if ok else None

    def now(self) -> float:
        return time.monotonic()

    def sleep(self, s: float) -> None:
        time.sleep(s)


def name_box(node, win) -> int:
    """The window of the file name's Edit when `node` is it or the combo box around it, else 0."""
    hwnd = node.hwnd
    if hwnd and win.cls(hwnd) != "Edit":
        hwnd = win.edit_in(hwnd) if node.role == "combobox" else 0
    if not hwnd or win.cls(win.root(hwnd)) != "#32770":
        return 0
    if win.control_id(hwnd) in NAME_IDS:
        return hwnd
    combo = win.parent(hwnd)
    return hwnd if "FloatNotifySink" in (win.cls(combo), win.cls(win.parent(combo))) else 0


def set_name(node, text: str, win=None) -> Optional[str]:
    """Type `text` over the file name; the method used, or None when `node` is not a file dialog's name box."""
    if node.role not in ("edit", "combobox") or not node.hwnd:
        return None
    win = win or Win32()
    hwnd = name_box(node, win)
    if not hwnd:
        return None
    shown = None
    for _ in range(TRIES):
        units = text.encode("utf-16-le")
        chars = [int.from_bytes(units[i:i + 2], "little") for i in range(0, len(units), 2)] or [BACKSPACE]
        if not all([win.post(hwnd, EM_SETSEL, 0, -1)] + [win.post(hwnd, WM_CHAR, c, 1) for c in chars]):
            break                                                   # the dialog is gone
        shown, since = win.text(hwnd), win.now()
        while win.now() - since < (HOLD if shown == text else STILL):
            win.sleep(0.02)
            now = win.text(hwnd)
            if now != shown:
                shown, since = now, win.now()
        if shown == text:
            return "wm_char"
    from .actions import ActionError
    raise ActionError(f"the dialog did not take the file name {text!r}: "
                      + (f"its box shows {shown!r}" if shown is not None else "its box does not answer"))


def type_name(node, text: str, win=None) -> Optional[str]:
    """`set_name` for text typed into the box. A dialog selects its suggested name a moment after it filled it in, and
    characters that come before that end up in front of it ("hello.txtnew 2", measured 2026-12-17): so the text replaces
    the suggestion, selected or not. None, nothing sent, when the caret is behind text that is there: typed there before,
    so this belongs behind it; and when `node` is not a name box."""
    if node.role not in ("edit", "combobox") or not node.hwnd:
        return None
    win = win or Win32()
    hwnd = name_box(node, win)
    if not hwnd:
        return None
    at, shown = win.selection(hwnd), win.text(hwnd)
    if at and shown and at[0] == at[1] == len(shown):
        return None
    return set_name(node, text, win)
