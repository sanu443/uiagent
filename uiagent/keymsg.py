"""Typing without the real keyboard: text and keys posted as window messages to a control's window, no physical keyboard.

    type_into(node, "Ana\\tSales\\n", select=...)  -> "wm_char"
    keys(hwnd, "f12")                              # the friendly key spec of `inputs`, single keys only

Some controls report success for a UIA ValuePattern write and then ignore it: Excel's cells show the text in the
UIA tree but the workbook never gets it, and the Save As dialog's file name box keeps its old name after
WM_SETTEXT. Both take characters posted as `WM_CHAR` to their window, like a person typing. So:

- Characters go as `WM_CHAR` (UTF-16 units). `\\n` is Enter and `\\t` is Tab, sent as `WM_KEYDOWN`/`WM_KEYUP`;
  `{Name}` is any named key of `inputs.NAMED` (`{F12}`, `{Escape}`, `{Down}`); `{{` and `}}` are literal braces.
  After each key comes a short pause, so the app has moved to the next cell or field before the next character
  arrives (Excel drops the first character otherwise).
- The message goes to the control's own window handle, else its nearest ancestor's (Excel's grid has no handle
  in UIA: its XLDESK / XLMAIN ancestors pass the characters to the active cell). The control is selected through
  UIA first when it can be (a cell, a list row), so the characters land in it. No focus change.
- Text for a whole top-level window (`type` on `window "..."`) goes to the control in it that has the keyboard focus,
  as a person's typing would: the frame itself ignores characters. With no focus in that window it is refused.
- Chords (Ctrl+S, Alt+F) are refused: a posted message can't hold a modifier down (the app reads the real
  keyboard state). Use policy "keyboard" for those.

Posted messages are fire-and-forget: the app may ignore them. Check the result with an `expect` step.
Windows calls go through `Win32` so tests can fake them.
"""
from __future__ import annotations

import ctypes
import re
import time
from ctypes import wintypes
from typing import Callable, Optional

from . import filedialog
from .inputs import NAMED

WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_CHAR = 0x0102
PAUSE = 0.25                     # after each key, before the next message
READ_BACK = "wm_char:file_name"  # `type_into` in a file dialog's name box: the whole text was read back from it

VK = {"enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "space": 0x20, "backspace": 0x08,
      "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
      "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "apps": 0x5D, "menu": 0x5D,
      **{f"f{i}": 0x6F + i for i in range(1, 25)}}
assert set(VK) <= set(NAMED) | {"apps", "menu"}
TOKEN = re.compile(r"\{\{|\}\}|\{(\w+)\}|\r\n|.", re.S)


class KeyMessageError(LookupError):
    pass


class Win32:
    """The Windows calls posting needs (one place, so tests replace them)."""

    def __init__(self):
        u = ctypes.windll.user32
        u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.GetAncestor.argtypes, u.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
        self.u = u

    def post(self, hwnd: int, msg: int, wparam: int, lparam: int) -> bool:
        return bool(self.u.PostMessageW(hwnd, msg, wparam, lparam))

    def scan_code(self, vk: int) -> int:
        return self.u.MapVirtualKeyW(vk, 0)

    def is_top(self, hwnd: int) -> bool:
        return self.u.GetAncestor(hwnd, 2) == hwnd                  # GA_ROOT

    def focused_in(self, hwnd: int) -> int:
        """The window with the keyboard focus of `hwnd`'s thread when it is `hwnd` or inside it, else 0."""
        from .contextmenu import Win32 as Threads
        focus = Threads().focus_window(hwnd)
        return focus if focus and self.u.GetAncestor(focus, 2) == hwnd else 0

    def sleep(self, s: float) -> None:
        time.sleep(s)


def parse(text: str) -> list:
    """`text` as [("char", ch) | ("key", vk)]; ValueError on an unknown {Name}."""
    out = []
    for m in TOKEN.finditer(text):
        tok = m.group(0)
        if tok in ("{{", "}}"):
            out.append(("char", tok[0]))
        elif m.group(1) is not None:
            vk = VK.get(m.group(1).lower())
            if vk is None:
                raise ValueError(f"unknown key {tok} (use one of {', '.join(sorted(VK))})")
            out.append(("key", vk))
        elif tok in ("\n", "\r", "\r\n"):
            out.append(("key", VK["enter"]))
        elif tok == "\t":
            out.append(("key", VK["tab"]))
        else:
            out.append(("char", tok))
    return out


def _send(hwnd: int, tokens: list, win) -> None:
    for kind, x in tokens:
        if kind == "key":
            sc = win.scan_code(x) & 0xFF
            ok = win.post(hwnd, WM_KEYDOWN, x, 1 | (sc << 16)) and \
                win.post(hwnd, WM_KEYUP, x, 1 | (sc << 16) | 0xC0000000)
            win.sleep(PAUSE)
        else:
            units = x.encode("utf-16-le")
            ok = all(win.post(hwnd, WM_CHAR, int.from_bytes(units[i:i + 2], "little"), 1)
                     for i in range(0, len(units), 2))
        if not ok:
            raise KeyMessageError(f"PostMessage to window {hwnd} failed (the window is gone?)")


def post(hwnd: int, text: str, win=None) -> None:
    """Post `text` (characters, \\n, \\t, {Named} keys) to the window `hwnd`."""
    tokens = parse(text)                        # refuse a bad key before anything is sent
    _send(hwnd, tokens, win or Win32())


def keys(hwnd: int, spec: str, win=None) -> None:
    """Post the friendly key spec ("f12", "down down enter") to `hwnd`: single keys only, no chords."""
    tokens = []
    for combo in spec.split():
        if "+" in combo.strip("+"):
            raise ValueError(f"{combo!r} needs a modifier held down, which a window message can't do "
                             "(use policy 'keyboard')")
        k = combo.lower()
        if k in VK:
            tokens.append(("key", VK[k]))
        elif len(combo) == 1:
            tokens.append(("char", combo))
        else:
            raise ValueError(f"unknown key {combo!r}")
    _send(hwnd, tokens, win or Win32())


def window_of(node) -> int:
    """The window that gets the messages: the node's own handle, else its nearest ancestor's."""
    n = node
    while n is not None:
        if getattr(n, "hwnd", 0):
            return n.hwnd
        n = n.parent
    return 0


def _prepare(node, select: Callable) -> int:
    hwnd = window_of(node)
    if not hwnd:
        raise KeyMessageError(f"{node.line() if hasattr(node, 'line') else node} has no window handle to post "
                              "keys to")
    if "select" in (getattr(node, "actions", None) or ()):
        select(node)                    # the characters go to the selection (a cell, a row)
    return hwnd


def type_into(node, text: str, *, select: Callable, win=None) -> str:
    """Select `node` (when it can be) and post `text` to its window, or, when `node` is a whole top-level window, to
    the control in it that has the focus; returns the method used. A file dialog's name is typed over the suggested one
    and read back first (`filedialog.type_name`), then come the keys after it."""
    tokens = parse(text)
    lead = next((i for i, (kind, _) in enumerate(tokens) if kind != "char"), len(tokens))
    if lead and filedialog.type_name(node, "".join(c for _, c in tokens[:lead])):
        _send(window_of(node), tokens[lead:], win or Win32())
        return READ_BACK if lead == len(tokens) else "wm_char"
    win = win or Win32()
    if node.role == "window" and node.hwnd and win.is_top(node.hwnd):
        hwnd = win.focused_in(node.hwnd)
        if not hwnd:
            raise KeyMessageError(f"nothing in {node.line(with_ref=False)} has the keyboard focus, so the text would go "
                                  "nowhere: name the control to type into as the target")
    else:
        hwnd = _prepare(node, select)
    _send(hwnd, tokens, win)
    return "wm_char"


def keys_into(node, spec: str, *, select: Callable, win: Optional[object] = None) -> str:
    """Select `node` (when it can be) and post the key spec to its window; returns the method used."""
    hwnd = _prepare(node, select)
    keys(hwnd, spec, win)
    return "wm_keydown"
