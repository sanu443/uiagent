"""A left click without the mouse: button down and up posted as window messages to a control's own window.

    click(node)  -> "message:click"

For a Disguised control: one the app reacts to although its accessibility entry offers no action, such as a WinForms
Label with a click handler (vFlash's start page: "Open ..." is reported as plain text). `actions.click` tries this after
every accessibility action and before the mouse, when its caller allows it.

- It goes only to an element with a window handle of its own whose rectangle is the element's, never to an ancestor:
  a wrong position there could press something else.
- WinForms raises Click only if the window under the point is the control itself (it asks `WindowFromPoint`, not the
  cursor). So a minimized window is shown and a covered one brought to the front first, both without activation,
  and the window stays there.
- Everything is checked before anything is sent, because a covered control still receives the button down. Refusals
  raise `ClickMessageError`; `Blocked` when a user's click could not get through either (a modal dialog is open, or
  the control is disabled): a posted message would.
- The point is computed in the DPI context of the control's window, the one its own coordinates are in.

Posted messages are fire-and-forget: that the app reacted shows only in what changed. Windows calls go through `Win32`
so tests can fake them.
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from typing import Callable, Optional

WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MK_LBUTTON = 1
SLACK = 2                        # pixels a window's rectangle may differ from its element's (rounding between DPI contexts)
READY = 1.0                      # how long a window may take to be shown, or to come to the front


class ClickMessageError(LookupError):
    """No click was sent, and why."""


class Blocked(ClickMessageError):
    """No click was sent because the control takes none from a user either."""


class Win32:
    """The Windows calls a message click needs (one place, so tests replace them)."""

    def __init__(self):
        # its own function objects: argtypes set on the shared ctypes.windll.user32 would change other modules' calls
        u = ctypes.WinDLL("user32")
        H, B, I = wintypes.HWND, wintypes.BOOL, ctypes.c_int
        for name, result, args in (
                ("GetAncestor", H, [H, wintypes.UINT]), ("GetWindow", H, [H, wintypes.UINT]),
                ("IsWindowEnabled", B, [H]), ("IsWindowVisible", B, [H]), ("IsIconic", B, [H]),
                ("GetWindowTextW", I, [H, wintypes.LPWSTR, I]), ("GetClassNameW", I, [H, wintypes.LPWSTR, I]),
                ("ShowWindow", B, [H, I]), ("SetWindowPos", B, [H, H, I, I, I, I, wintypes.UINT]),
                ("GetWindowLongW", ctypes.c_long, [H, I]),
                ("GetWindowRect", B, [H, ctypes.POINTER(wintypes.RECT)]),
                ("GetClientRect", B, [H, ctypes.POINTER(wintypes.RECT)]),
                ("ClientToScreen", B, [H, ctypes.POINTER(wintypes.POINT)]), ("WindowFromPoint", H, [wintypes.POINT]),
                ("PostMessageW", B, [H, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM])):
            f = getattr(u, name)
            f.restype, f.argtypes = result, args
        self.u = u

    def root(self, hwnd: int) -> int:
        return self.u.GetAncestor(hwnd, 2) or 0                        # GA_ROOT

    def parent(self, hwnd: int) -> int:
        """The window `hwnd` is a child of; 0 for a top-level window."""
        return 0 if self.root(hwnd) == hwnd else self.u.GetAncestor(hwnd, 1) or 0      # GA_PARENT

    def enabled(self, hwnd: int) -> bool:
        return bool(self.u.IsWindowEnabled(hwnd))

    def visible(self, hwnd: int) -> bool:
        return bool(self.u.IsWindowVisible(hwnd))

    def dialog_over(self, root: int) -> int:
        """The dialog that blocks the disabled window `root`: its enabled popup, else another enabled window of its
        thread (a dialog shown without an owner); 0 when there is none."""
        popup = self.u.GetWindow(root, 6)                                # GW_ENABLEDPOPUP
        if popup and popup != root and self.visible(popup):
            return popup
        found = []
        proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def each(hwnd, _):
            if hwnd != root and self.visible(hwnd) and self.enabled(hwnd) and self._text(hwnd):
                found.append(hwnd)
            return True
        self.u.EnumThreadWindows(self.u.GetWindowThreadProcessId(wintypes.HWND(root), None), proc(each), 0)
        return found[0] if found else 0

    def _text(self, hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(256)
        self.u.GetWindowTextW(hwnd, buf, 256)
        return buf.value

    def name(self, hwnd: int) -> str:
        """The window's text, else its class name."""
        if text := self._text(hwnd):
            return text
        buf = ctypes.create_unicode_buffer(256)
        self.u.GetClassNameW(hwnd, buf, 256)
        return buf.value

    def minimized(self, root: int) -> bool:
        return bool(self.u.IsIconic(root))

    def show(self, root: int) -> None:
        self.u.ShowWindow(root, 4)                                       # SW_SHOWNOACTIVATE

    def raise_(self, root: int) -> None:
        """`root` in front of the other windows, not activated. A process that isn't in the foreground may not put a
        window on top of the active one, but it may make it topmost: so that, then normal again, in front."""
        keep = 0x0001 | 0x0002 | 0x0010                                  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
        if self.u.GetWindowLongW(root, -20) & 0x8:                       # GWL_EXSTYLE, WS_EX_TOPMOST: stays topmost
            self.u.SetWindowPos(root, 0, 0, 0, 0, 0, keep)               # HWND_TOP
        else:
            self.u.SetWindowPos(root, -1, 0, 0, 0, 0, keep)              # HWND_TOPMOST
            self.u.SetWindowPos(root, -2, 0, 0, 0, 0, keep)              # HWND_NOTOPMOST

    def rect(self, hwnd: int) -> Optional[tuple]:
        r = wintypes.RECT()
        return (r.left, r.top, r.right, r.bottom) if self.u.GetWindowRect(hwnd, ctypes.byref(r)) else None

    def element_rect(self, node) -> Optional[tuple]:
        """Where UI Automation says the element is now (its window may have been shown since it was read)."""
        import comtypes
        try:
            r = node.element.CurrentBoundingRectangle
        except (comtypes.COMError, AttributeError, OSError):
            return None
        return r.left, r.top, r.right, r.bottom

    def centre(self, hwnd: int) -> tuple:
        """(x, y, window): the centre of the client area of `hwnd` in its own coordinates, and the window that is at
        that point on the screen now; both as the app sees them, in the DPI context of `hwnd`."""
        before = self._dpi_context(hwnd)
        try:
            r = wintypes.RECT()
            self.u.GetClientRect(hwnd, ctypes.byref(r))
            p = wintypes.POINT(r.right // 2, r.bottom // 2)
            x, y = p.x, p.y
            self.u.ClientToScreen(hwnd, ctypes.byref(p))
            return x, y, self.u.WindowFromPoint(p) or 0
        finally:
            if before:
                self.u.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))

    def _dpi_context(self, hwnd: int) -> int:
        """This thread enters the DPI context of `hwnd`; the one to go back to, 0 on a Windows without them."""
        try:
            get, enter = self.u.GetWindowDpiAwarenessContext, self.u.SetThreadDpiAwarenessContext
        except AttributeError:
            return 0
        get.restype = enter.restype = ctypes.c_void_p
        get.argtypes, enter.argtypes = [wintypes.HWND], [ctypes.c_void_p]
        return enter(get(hwnd)) or 0

    def post(self, hwnd: int, msg: int, wparam: int, lparam: int) -> bool:
        return bool(self.u.PostMessageW(hwnd, msg, wparam, lparam))

    def now(self) -> float:
        return time.monotonic()

    def sleep(self, s: float) -> None:
        time.sleep(s)


def click(node, win=None) -> str:
    """Post a left click to the centre of `node`'s own window; returns the method used. ClickMessageError when it was
    refused (nothing sent)."""
    win = win or Win32()
    hwnd = getattr(node, "hwnd", 0)
    if not hwnd:
        raise ClickMessageError("it has no window of its own to send a click to")
    root = win.root(hwnd) or hwnd
    _check_not_blocked(win, hwnd, root)
    if win.minimized(root):
        win.show(root)
        _until(win, lambda: not win.minimized(root) and _matches(win, node))
    if not _matches(win, node):
        raise ClickMessageError("its rectangle does not match its window's (it is only a part of it, or the window is gone)")
    if not win.visible(hwnd):
        raise ClickMessageError("its window is not shown")
    l, t, r, b = win.rect(hwnd) or (0, 0, 0, 0)
    if r <= l or b <= t:
        raise ClickMessageError("its window has no area")
    x, y, there = win.centre(hwnd)
    if there != hwnd and win.root(there) != root:                        # another program, or another window of the app
        win.raise_(root)
        _until(win, lambda: win.centre(hwnd)[2] == hwnd)
        x, y, there = win.centre(hwnd)
    if there != hwnd:
        raise ClickMessageError(f'it is covered by "{win.name(there)}"' if there else "it is not at its place on the screen")
    at = (y & 0xFFFF) << 16 | (x & 0xFFFF)
    if not win.post(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, at):
        raise ClickMessageError("Windows did not let the message through (an app running as administrator takes none "
                                "from a normal program)")
    if not win.post(hwnd, WM_LBUTTONUP, 0, at):
        from .actions import ActionError
        raise ActionError("the click was sent by half: the window took the button down but not the button up (it closed?); "
                          "look at the app before trying again")
    return "message:click"


def _check_not_blocked(win, hwnd: int, root: int) -> None:
    if not win.enabled(root):
        dialog = win.dialog_over(root)
        raise Blocked(f'the dialog "{win.name(dialog)}" blocks its window; answer or close that first' if dialog
                      else "its window is disabled")
    at = hwnd
    while at and at != root:
        if not win.enabled(at):
            raise Blocked("it is disabled")
        at = win.parent(at)


def _matches(win, node) -> bool:
    a, b = win.element_rect(node), win.rect(node.hwnd)
    return bool(a and b) and all(abs(p - q) <= SLACK for p, q in zip(a, b))


def _until(win, done: Callable[[], bool]) -> None:
    end = win.now() + READY
    while not done() and win.now() < end:
        win.sleep(0.05)
