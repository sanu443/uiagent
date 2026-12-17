"""A left click without the mouse: button down and up posted as window messages to a control's own window.

    click(node)  -> "message:click"
    press(node)  -> "bm_click" | "message:menu_item" | None     # instead of UIA's Invoke, see below

For a Disguised control: one the app reacts to although its accessibility entry offers no action, such as a WinForms
Label with a click handler (vFlash's start page: "Open ..." is reported as plain text). `actions.click` tries this after
every accessibility action and before the mouse, when its caller allows it: `ui_act` and a Script's `click` (the Backends'
`click`) do, Surveys and Practice never.

- It goes only to an element with a window handle of its own whose rectangle is the element's, never to an ancestor:
  a wrong position there could press something else.
- WinForms raises Click only if the window under the point is the control itself (it asks `WindowFromPoint`, not the
  cursor). So a minimized window is shown and a covered one brought to the front first, both without activation,
  and the window stays there.
- Everything is checked before anything is sent, because a covered control still receives the button down. Refusals
  raise `ClickMessageError`; `Blocked` when a user's click could not get through either (a modal dialog is open, or
  the control is disabled): a posted message would.
- The point is computed in the DPI context of the control's window, the one its own coordinates are in.

`press` is for WinForms buttons and the items of an open WinForms menu, which do offer Invoke. Their Invoke returns only
when the click's handler has ended, and until then UI Automation answers nobody about that process (no window of it, not
even in another thread): a handler that opens a modal dialog makes the dialog unreadable until it is closed. The same press
posted as a message leaves UI Automation free. A button gets `BM_CLICK`, which WinForms answers as Invoke does
(`PerformClick`; covered and minimized windows too); a menu item a click at its place in its drop-down window. `None`: not
such a control, or nothing was sent: use Invoke.

Posted messages are fire-and-forget: that the app reacted shows only in what changed. Windows calls go through `Win32`
so tests can fake them.
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from typing import Callable, Optional

BM_CLICK = 0x00F5
WM_MOUSEMOVE = 0x0200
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

    def winforms_class(self, hwnd: int) -> str:
        """What a WinForms window is: "BUTTON" in `WindowsForms10.BUTTON.app.0.…`, "Window" for a form or a control that draws
        itself, "drop-down" for an open menu (its class style, the hexadecimal part, has CS_SAVEBITS); "" for any other
        program's window."""
        buf = ctypes.create_unicode_buffer(256)
        self.u.GetClassNameW(hwnd, buf, 256)
        parts = buf.value.split(".")
        if len(parts) < 3 or not parts[0].startswith("WindowsForms"):
            return ""
        menu = parts[1] == "Window" and parts[2].isalnum() and int(parts[2], 16) & 0x0800
        return "drop-down" if menu else parts[1]

    def pid_of(self, hwnd: int) -> int:
        pid = wintypes.DWORD()
        self.u.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        return pid.value

    def item_point(self, x: int, y: int) -> tuple:
        """(window, x, y): the window at a point of the screen, and that point in the window's own coordinates."""
        p = wintypes.POINT(x, y)
        hwnd = self.u.WindowFromPoint(p) or 0
        if not hwnd:
            return 0, 0, 0
        try:
            self.u.PhysicalToLogicalPointForPerMonitorDPI(wintypes.HWND(hwnd), ctypes.byref(p))
        except AttributeError:                                           # Windows before 8.1
            pass
        before = self._dpi_context(hwnd)
        try:
            self.u.ScreenToClient(wintypes.HWND(hwnd), ctypes.byref(p))
        finally:
            if before:
                self.u.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))
        return hwnd, p.x, p.y

    def post(self, hwnd: int, msg: int, wparam: int, lparam: int) -> bool:
        return bool(self.u.PostMessageW(hwnd, msg, wparam, lparam))

    def now(self) -> float:
        return time.monotonic()

    def sleep(self, s: float) -> None:
        time.sleep(s)


def click(node, win=None, shown: Optional[Callable[[], None]] = None) -> str:
    """Post a left click to the centre of `node`'s own window; returns the method used. ClickMessageError when it was
    refused (nothing sent). `shown`: called right before the click when the window was minimized and had to be shown: its
    tree looks different then (controls come back, another button in the title bar), so whoever wants to see what the click
    changes reads it here."""
    win = win or Win32()
    hwnd = getattr(node, "hwnd", 0)
    if not hwnd:
        raise ClickMessageError("it has no window of its own to send a click to")
    root = win.root(hwnd) or hwnd
    _check_not_blocked(win, hwnd, root)
    minimized = win.minimized(root)
    if minimized:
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
    if minimized and shown:
        shown()
    if not _post_click(win, hwnd, x, y):
        raise ClickMessageError("Windows did not let the message through (an app running as administrator takes none "
                                "from a normal program)")
    return "message:click"


def press(node, win=None) -> Optional[str]:
    """Press a WinForms button or menu item by message; the method used, or None when nothing was sent (use Invoke)."""
    if node.role != "menuitem" and (node.role != "button" or node.framework != "WinForm"):
        return None                             # the items of a MenuStrip name no framework: their window tells
    win = win or Win32()
    if node.role == "button":
        hwnd = node.hwnd
        if not hwnd or win.winforms_class(hwnd) != "BUTTON":
            return None
        try:
            _check_not_blocked(win, hwnd, win.root(hwnd) or hwnd)
        except Blocked:
            return None                         # disabled or behind a dialog: Invoke says so, a message would be ignored
        return "bm_click" if win.post(hwnd, BM_CLICK, 0, 0) else None
    l, t, r, b = node.rect
    if r <= l or b <= t:
        return None
    drop, x, y = win.item_point((l + r) // 2, (t + b) // 2)
    if not drop or win.winforms_class(drop) != "drop-down" or win.pid_of(drop) != node.pid:
        return None                             # its menu isn't open, or something lies over it
    dl, dt, dr, db = win.rect(drop) or (0, 0, 0, 0)
    if l < dl - SLACK or t < dt - SLACK or r > dr + SLACK or b > db + SLACK:
        return None
    win.post(drop, WM_MOUSEMOVE, 0, _at(x, y))          # the item under the mouse is the one a press goes to
    return "message:menu_item" if _post_click(win, drop, x, y) else None


def _at(x: int, y: int) -> int:
    return (y & 0xFFFF) << 16 | (x & 0xFFFF)


def _post_click(win, hwnd: int, x: int, y: int) -> bool:
    """Button down and up at (x, y) of `hwnd`; False when nothing was sent. ActionError for half a click: no other way of
    clicking may follow it."""
    if not win.post(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, _at(x, y)):
        return False
    if not win.post(hwnd, WM_LBUTTONUP, 0, _at(x, y)):
        from .actions import ActionError
        raise ActionError("the click was sent by half: the window took the button down but not the button up (it closed?); "
                          "look at the app before trying again")
    return True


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
