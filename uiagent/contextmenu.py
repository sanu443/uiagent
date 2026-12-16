"""Right-click context menus without the mouse: open a control's context menu by window message and choose an item.

    choose(node, "New > Folder", snapshot=..., act=...)  -> the method used

1. **Open**: post `WM_CONTEXTMENU` to the control's window in its keyboard form (lParam -1, "the menu key was
   pressed"), so the app shows the menu for its current selection at the selection. Select the item first
   (UIA SelectionItem). No mouse, no keyboard, no focus change; the menu is drawn on screen until it is
   closed (about half a second).
2. **Native Win32 popup** (window class `#32768`: Win32, MFC, WinForms ContextMenu, SWT/Eclipse): read its HMENU
   with `MN_GETHMENU`, walk the path like a menu bar (`nativemenu`: dynamic submenus are filled by
   `WM_INITMENUPOPUP` to the owner), close the popup with Escape, then post `WM_COMMAND` with the item id to the
   owner. The owner is taken to be the control's top-level window (what SWT and most frameworks pass to
   `TrackPopupMenu`); an app whose popup belongs to the control itself would ignore the command.
3. **Any other popup** (Office "Net UI" menus, WPF, UWP): the menu shows in the UIA tree. Each part of the path is
   found as a visible `menuitem` and expanded (submenus) or invoked (the last one) through `act`, i.e. the
   caller's Backend, so it needs no input where the app's menu items support UIA patterns.

If no menu appears (the control ignores `WM_CONTEXTMENU`), `ContextMenuError` says so; `Session` then falls back to
Shift+F10 when the input policy allows the keyboard. Windows calls go through `Win32` so tests can fake them.
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from typing import Callable, Optional

from . import nativemenu

WM_CONTEXTMENU = 0x007B
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_COMMAND = 0x0111
MN_GETHMENU = 0x01E1
VK_ESCAPE = 0x1B
VK_APPS = 0x5D
GA_ROOT = 2
POPUP_CLASS = "#32768"


class ContextMenuError(LookupError):
    pass


class Win32:
    """The Windows calls `choose` needs (one place, so tests replace them)."""

    def __init__(self):
        u = ctypes.windll.user32
        u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                                          wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
        u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        u.GetAncestor.restype = wintypes.HWND
        self.u = u

    def pid_of(self, hwnd: int) -> int:
        pid = wintypes.DWORD()
        self.u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def root(self, hwnd: int) -> int:
        return self.u.GetAncestor(hwnd, GA_ROOT) or hwnd

    def post_context_menu(self, hwnd: int) -> bool:
        return bool(self.u.PostMessageW(hwnd, WM_CONTEXTMENU, hwnd, -1))

    def focus_window(self, hwnd: int) -> int:
        """The window with keyboard focus in `hwnd`'s GUI thread (Excel's grid, which UIA shows without a handle)."""
        class GUITHREADINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hwndActive", wintypes.HWND),
                        ("hwndFocus", wintypes.HWND), ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                        ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND), ("rcCaret", wintypes.RECT)]
        info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
        tid = self.u.GetWindowThreadProcessId(hwnd, None)
        if not self.u.GetGUIThreadInfo(tid, ctypes.byref(info)):
            return 0
        return info.hwndFocus or 0

    def post_apps_key(self, hwnd: int) -> bool:
        """The Apps (menu) key as window messages: no physical input, no focus change."""
        ok = self.u.PostMessageW(hwnd, WM_KEYDOWN, VK_APPS, 0x015D0001)
        return bool(ok and self.u.PostMessageW(hwnd, WM_KEYUP, VK_APPS, 0xC15D0001))

    def popups(self, pid: int) -> list:
        out = []
        proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def cb(h, _):
            buf = ctypes.create_unicode_buffer(32)
            self.u.GetClassNameW(h, buf, 32)
            if buf.value == POPUP_CLASS and self.u.IsWindowVisible(h) and self.pid_of(h) == pid:
                out.append(h)
            return True
        self.u.EnumWindows(proc(cb), 0)
        return out

    def hmenu(self, popup: int) -> int:
        res = ctypes.c_size_t()
        ok = self.u.SendMessageTimeoutW(popup, MN_GETHMENU, 0, 0, 0x0002, 1000, ctypes.byref(res))  # SMTO_ABORTIFHUNG
        return res.value if ok else 0

    def resolve(self, owner: int, hmenu: int, path: str):
        from pywinauto.controls.hwndwrapper import HwndWrapper
        from pywinauto.controls.menuwrapper import Menu
        return nativemenu.resolve_in(Menu(HwndWrapper(owner), hmenu), path)

    def close(self, popup: int) -> None:
        self.u.PostMessageW(popup, WM_KEYDOWN, VK_ESCAPE, 0)

    def post_command(self, owner: int, item_id: int) -> bool:
        return bool(self.u.PostMessageW(owner, WM_COMMAND, item_id & 0xFFFF, 0))

    def now(self) -> float:
        return time.monotonic()

    def sleep(self, s: float) -> None:
        time.sleep(s)


def control_hwnd(node) -> int:
    """The window that gets the message: the node's own (a native control), else its nearest ancestor's."""
    n = node
    while n is not None:
        if getattr(n, "hwnd", 0):
            return n.hwnd
        n = n.parent
    return 0


def _visible_items(root, want: str) -> list:
    w = nativemenu.norm(want)
    return [n for n in root.walk() if n.role == "menuitem" and not n.offscreen and nativemenu.norm(n.name) == w]


def _menu_names(root) -> list:
    return [n.name for n in root.walk() if n.role == "menuitem" and not n.offscreen and n.name]


def choose(node, path: str, *, snapshot: Callable, act: Callable, win: Optional[Win32] = None,
           timeout: float = 3.0, open_keyboard: Optional[Callable] = None) -> str:
    """Open `node`'s context menu without the mouse and fire `path` ("New > Folder"); returns the method used.

    `snapshot()` gives the app's tree now (root Node), `act(node, action)` performs a UIA action
    ("invoke" | "expand") on a node: the caller's Backend or Session. `open_keyboard()`, when given, opens the menu
    by keyboard (Shift+F10) if the window message opened nothing."""
    win = win or Win32()
    parts = nativemenu.split_path(path)
    if not parts:
        raise ContextMenuError("empty context menu path")
    hwnd = control_hwnd(node)
    if not hwnd:
        raise ContextMenuError(f"{node.line() if hasattr(node, 'line') else node} has no window handle to send "
                               "WM_CONTEXTMENU to")
    if "select" in (getattr(node, "actions", None) or ()):
        try:
            act(node, "select")         # the menu is for the selection (a tree item, a list row, a cell)
        except Exception as e:  # noqa: BLE001 - a COMError: some controls offer select and then refuse it
            if not node.selected:       # the menu would act on whatever else is selected
                raise ContextMenuError(f"{node.line()} could not be selected, so its context menu was not opened "
                                       f"({type(e).__name__}); use the menu bar or a button instead") from None
    pid = win.pid_of(hwnd)
    before = set(win.popups(pid))
    names_before = set(_menu_names(snapshot()))
    openers = [("wm_contextmenu", lambda: win.post_context_menu(hwnd)),
               ("vk_apps", lambda: win.post_apps_key(win.focus_window(hwnd) or hwnd))]
    if open_keyboard is not None:
        openers.append(("keys:shift+f10", open_keyboard))
    for how, open_ in openers:
        open_()
        popup = _wait(win, lambda: [p for p in win.popups(pid) if p not in before], min(timeout, 1.5))
        if popup:
            return _fire_native(win, popup[0], win.root(hwnd), parts, pid, how)
        if _wait(win, lambda: _uia_menu(snapshot(), names_before), min(timeout, 1.5)):
            return _fire_uia(win, snapshot, act, parts, timeout, how)
    raise ContextMenuError("no context menu opened: the control ignores WM_CONTEXTMENU and the Apps key"
                           + ("" if open_keyboard else " (input policy 'keyboard' would try Shift+F10)"))


def _wait(win, probe: Callable, timeout: float):
    end = win.now() + timeout
    while True:
        got = probe()
        if got or win.now() >= end:
            return got
        win.sleep(0.05)


def _uia_menu(root, names_before: set):
    """A context menu shown in the UIA tree: visible menu items that were not there before (or the root)."""
    new = [n for n in _menu_names(root) if n not in names_before]
    return root if new else None


def _close_all(win, pid: int) -> None:
    for _ in range(6):
        open_ = win.popups(pid)
        if not open_:
            return
        for p in open_:
            win.close(p)
        win.sleep(0.1)


def _fire_native(win, popup: int, owner: int, parts: list, pid: int, how: str) -> str:
    hm = win.hmenu(popup)
    try:
        if not hm:
            raise ContextMenuError("the popup did not give its menu handle (MN_GETHMENU)")
        item = win.resolve(owner, hm, " > ".join(parts))
        if item.has_submenu:
            raise ContextMenuError(f"{item.text!r} is a submenu; pick one of: {[c.text for c in item.children]}")
        if not item.enabled:
            raise ContextMenuError(f"{item.text!r} is disabled")
    finally:
        _close_all(win, pid)            # never leave a menu loop running in the app
    if not win.post_command(owner, item.id):
        raise ContextMenuError("PostMessage(WM_COMMAND) failed")
    return f"context_menu:{how}+native_menu:wm_command"


def _fire_uia(win, snapshot: Callable, act: Callable, parts: list, timeout: float, how: str) -> str:
    for k, part in enumerate(parts):
        last = k == len(parts) - 1
        hits = _wait(win, lambda: _visible_items(snapshot(), part), timeout)
        if not hits:
            raise ContextMenuError(f"no menu item {part!r} in the context menu; visible: {_menu_names(snapshot())}")
        item = hits[-1]                 # the most recently shown (innermost) menu
        if last:
            act(item, "invoke")
        else:
            act(item, "expand" if "expand" in (item.actions or ()) else "invoke")
    return f"context_menu:{how}+uia"
