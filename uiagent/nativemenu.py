"""Access without input or focus to classic Win32 menu bars (HMENU), via pywinauto's menu wrapper.

UI Automation cannot open Win32/SWT (Eclipse) menu bars without taking the
foreground. But those menus are kernel objects: pywinauto's `Menu`/`MenuItem`
read them from another process (text, enabled, checked, submenus) and send
WM_INITMENUPOPUP so applications fill dynamic submenus (Eclipse's File > New).

pywinauto's own MenuItem.select() focuses the window and waits synchronously; here
an item is fired by *posting* WM_COMMAND with its id, which is what the window gets
when a user picks it: nothing is drawn, no focus change, no mouse, and a modal
dialog opened by the command cannot block the caller.
"""
from __future__ import annotations

import ctypes
import re
from dataclasses import dataclass, field
from typing import List

from pywinauto.controls.hwndwrapper import HwndWrapper
from pywinauto.controls.menuwrapper import Menu

user32 = ctypes.windll.user32
WM_COMMAND = 0x0111
MF_SEPARATOR = 0x800


class MenuError(LookupError):
    pass


class MenuDisabled(MenuError):
    """The item is there but disabled now: it may be enabled later, unlike one that is missing."""


class MenuPathError(MenuError):
    """The path can't name an item to choose, however long one waits (it ends at a submenu, or is empty)."""


@dataclass
class Item:
    text: str            # display text: mnemonic '&' removed, accelerator split off
    accel: str
    id: int
    enabled: bool
    checked: bool
    has_submenu: bool
    wrapper: object = None
    children: List["Item"] = field(default_factory=list)

    def line(self) -> str:
        s = self.text + (" ›" if self.has_submenu else "")
        flags = [f for f, on in (("disabled", not self.enabled), ("checked", self.checked)) if on]
        if flags:
            s += " {" + ", ".join(flags) + "}"
        if self.accel:
            s += f" <{self.accel}>"
        return s


def clean(text: str) -> tuple:
    label, _, accel = (text or "").partition("\t")
    label = label.replace("&&", "\0").replace("&", "").replace("\0", "&").strip()
    return label, accel.strip()


def norm(text: str) -> str:
    t = clean(text)[0].lower().replace("…", "...").rstrip(".").strip()
    return re.sub(r"\s+", " ", t)


def split_path(path) -> List[str]:
    if isinstance(path, (list, tuple)):
        return [str(p) for p in path]
    return [p.strip() for p in re.split(r"\s*(?:->|>|›)\s*", str(path)) if p.strip()]


def has_menu(hwnd: int) -> bool:
    return bool(hwnd and user32.IsWindow(hwnd) and user32.GetMenu(hwnd))


def has_items(hwnd: int) -> bool:
    """The window has a menu bar with something in it: known in 0.02 ms, without reading the menu (`tree`)."""
    return has_menu(hwnd) and user32.GetMenuItemCount(user32.GetMenu(hwnd)) > 0


def _bar(hwnd: int) -> Menu:
    h = user32.GetMenu(hwnd)
    if not h:
        raise MenuError("window has no native menu bar")
    return Menu(HwndWrapper(hwnd), h)


def _items(menu: Menu) -> List[Item]:
    out = []
    for mi in menu.items():
        try:
            if mi.type() & MF_SEPARATOR:
                continue
        except Exception:  # noqa: BLE001
            pass
        label, accel = clean(mi.text())
        if not label:
            continue
        has_sub = bool(mi._read_item().hSubMenu)
        out.append(Item(label, accel, mi.item_id(), mi.is_enabled(), mi.is_checked(), has_sub, mi))
    return out


def _match(items: List[Item], want: str) -> Item:
    w = norm(want)
    # Dynamic lists number their entries ("1 Java Application", "2 Main.java"):
    # let the agent write the name without that number.
    bare = lambda t: re.sub(r"^\d+\s+", "", t)  # noqa: E731
    rules = (lambda t: t == w, lambda t: bare(t) == w,
             lambda t: t.startswith(w), lambda t: bare(t).startswith(w))
    for rule in rules:
        hits = [it for it in items if rule(norm(it.text))]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            raise MenuError(f"menu item {want!r} is ambiguous: {[h.text for h in hits]}")
    raise MenuError(f"no menu item {want!r}; available: {[it.text for it in items]}")


def tree(hwnd: int, depth: int = 1) -> List[Item]:
    """Menu bar `depth` levels deep (1 = top menus and their items). Submenus are populated."""
    def fill(menu: Menu, level: int) -> List[Item]:
        its = _items(menu)
        if level < depth:
            for it in its:
                if it.has_submenu:
                    sub = it.wrapper.sub_menu()  # sends WM_INITMENUPOPUP
                    it.children = fill(sub, level + 1) if sub else []
        return its
    return fill(_bar(hwnd), 0)


def resolve(hwnd: int, path) -> Item:
    """Walk 'File > New > Java Project', populating each submenu on the way."""
    return resolve_in(_bar(hwnd), path)


def resolve_in(menu: Menu, path) -> Item:
    """The same walk from any menu: a menu bar, or a context menu's popup HMENU (contextmenu.py)."""
    parts = split_path(path)
    if not parts:
        raise MenuPathError("empty menu path")
    item = None
    for k, part in enumerate(parts):
        item = _match(_items(menu), part)
        if k < len(parts) - 1:
            if not item.has_submenu:
                raise MenuError(f"{item.text!r} has no submenu")
            menu = item.wrapper.sub_menu()
    if item.has_submenu:
        sub = item.wrapper.sub_menu()
        item.children = _items(sub) if sub else []
    return item


def invoke(hwnd: int, path) -> Item:
    item = resolve(hwnd, path)
    if item.has_submenu:
        raise MenuPathError(f"{item.text!r} is a submenu; pick one of: {[c.text for c in item.children]}")
    if not item.enabled:
        raise MenuDisabled(f"{item.text!r} is disabled")
    if not user32.PostMessageW(hwnd, WM_COMMAND, item.id & 0xFFFF, 0):
        raise MenuError("PostMessage(WM_COMMAND) failed")
    return item


def render(items: List[Item], indent: int = 0) -> str:
    out = []
    for it in items:
        out.append("  " * indent + it.line())
        if it.children:
            out.append(render(it.children, indent + 1))
    return "\n".join(out)
