"""Physical input, delegated to pywinauto (keyboard.send_keys, mouse, set_focus).

Only used when the session's input policy allows it: real input needs the target
window in the foreground and disturbs the person at the PC. The friendly key spec
used by agents ('ctrl+shift+s', 'alt+f n', 'enter') is translated to pywinauto's
send_keys syntax ('^+s', '%f n', '{ENTER}').
"""
from __future__ import annotations

import ctypes

from pywinauto import keyboard, mouse
from pywinauto.controls.hwndwrapper import HwndWrapper

user32 = ctypes.windll.user32

MODS = {"ctrl": "^", "control": "^", "shift": "+", "alt": "%"}
NAMED = {
    "enter": "ENTER", "return": "ENTER", "tab": "TAB", "esc": "ESC", "escape": "ESC",
    "space": "SPACE", "backspace": "BACKSPACE", "delete": "DELETE", "del": "DELETE",
    "insert": "INSERT", "home": "HOME", "end": "END", "pageup": "PGUP", "pagedown": "PGDN",
    "up": "UP", "down": "DOWN", "left": "LEFT", "right": "RIGHT", "win": "VK_LWIN",
    "apps": "VK_APPS", "menu": "VK_APPS", **{f"f{i}": f"F{i}" for i in range(1, 25)},
}
_SPECIAL = set("{}[]()+^%~")


def to_pywinauto(spec: str) -> str:
    """'ctrl+a delete' -> '^a{DELETE}'; 'alt+f n' -> '%fn'."""
    out = []
    for combo in spec.split():
        if combo.endswith("+"):  # the plus key itself: "+", "ctrl++"
            mods, key = [p.lower() for p in combo[:-1].split("+") if p], "+"
        else:
            parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
            if not parts:
                continue
            *mods, key = parts
        prefix = ""
        for m in mods:
            if m not in MODS:
                raise ValueError(f"unknown modifier {m!r} in {combo!r}")
            prefix += MODS[m]
        if key in NAMED:
            k = "{" + NAMED[key] + "}"
        elif len(key) == 1:
            k = "{" + key + "}" if key in _SPECIAL else key
        else:
            raise ValueError(f"unknown key {key!r} in {combo!r}")
        out.append(prefix + k)
    if not out:
        raise ValueError("empty key spec")
    return "".join(out)


def escape_text(text: str) -> str:
    return "".join("{" + c + "}" if c in _SPECIAL else ("{ENTER}" if c == "\n" else c) for c in text)


def keys(spec: str):
    keyboard.send_keys(to_pywinauto(spec), pause=0.03)


def type_text(text: str):
    keyboard.send_keys(escape_text(text), pause=0.01, with_spaces=True, with_tabs=True)


def click_at(x: int, y: int, button: str = "left", double: bool = False):
    if double:
        mouse.double_click(button=button, coords=(x, y))
    else:
        mouse.click(button=button, coords=(x, y))


def foreground(hwnd: int) -> bool:
    if not hwnd:
        return False
    if user32.GetForegroundWindow() == hwnd:
        return True
    try:
        HwndWrapper(hwnd).set_focus()
    except Exception:  # noqa: BLE001
        return False
    return user32.GetForegroundWindow() == hwnd


def toplevel_of(hwnd: int) -> int:
    return user32.GetAncestor(hwnd, 2) if hwnd else 0  # GA_ROOT
