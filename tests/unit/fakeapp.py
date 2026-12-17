"""A scripted fake application behind the Exploration Backend interface.

Windows are built from `fakes.tree` specs. Actions are applied to live copies of those trees and
every action is logged, so tests can assert what Exploration fired (and what it never fired).

    app = FakeApp(main=("window", "Main", {}, [...]),
                  menus={"File > New Project...": "New Project", "File > Exit": None},
                  dialogs={"New Project": ("window", "New Project", {}, [...])},
                  rules={("New Project", "Next"): page(("window", "New Project", {}, [...]))})

`context_menus={("Probe1", "New > Folder"): "New Folder"}`: a control's context menu item and the dialog it opens.

A rule is keyed by (window name, control label) or (window name, control label, action) and is a
callable `(app, win, node, action, value)`. Without a rule, Cancel/Close/No and the window's own
close action close the window, unless the window name is in `stuck`.
"""
from __future__ import annotations

import copy
import itertools
import random
from dataclasses import dataclass

from uiagent.model import Node, infer_labels
from uiagent.nativemenu import MenuDisabled, MenuError
from uiagent.windowlist import Window

from .fakes import tree

DISMISS = {"cancel", "close", "no"}


@dataclass
class MenuItem:
    path: str
    enabled: bool = True


class Win:
    def __init__(self, name, spec, hwnd, loading=0):
        self.name = name
        self.hwnd = hwnd
        self.root = tree(spec)
        self.root.hwnd = hwnd
        infer_labels(self.root)
        self.loading = loading


def label(n: Node) -> str:
    return (n.name or n.label).replace("&", "").strip().rstrip(":").strip()


class FakeApp:
    def __init__(self, main, menus=None, dialogs=None, rules=None, stuck=(), renumber=False,
                 loading=None, version="1.0", disabled_menus=(), context_menus=None):
        self._hwnd = itertools.count(100)
        self.main = Win(main[1], main, 1)
        self.menus = dict(menus or {})
        self.disabled_menus = set(disabled_menus)
        self.context_menus = dict(context_menus or {})    # (control label, "New > Folder") -> dialog name
        self.dialogs = dict(dialogs or {})
        self.rules = dict(rules or {})
        self.stuck = set(stuck)
        self.renumber = renumber
        self.loading = dict(loading or {})   # dialog name -> number of "Loading..." snapshots
        self.version = version
        self.windows = [self.main]
        self.log: list = []
        self.t = 0.0
        self.snapshots = 0
        self.resets = 0

    # ---------------------------------------------------------------- Backend
    def now(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.t += s

    def app_version(self) -> str:
        return self.version

    def snapshot(self) -> Node:
        self.snapshots += 1
        self.t += 0.05
        root = Node(role="app", name="fake.exe")
        for w in self.windows:
            if w.loading > 0:
                w.loading -= 1
                c = tree(("window", w.name, {"hwnd": w.hwnd, "cls": w.root.cls},
                          [("text", "Loading...")]))
            else:
                c = copy.deepcopy(w.root)
                for i, n in enumerate(c.walk()):
                    n.ref = f"{w.hwnd}:{i}"
                    if self.renumber and n.aid.isdigit():
                        n.aid = str(random.randint(1000, 99999))
            root.add(c)
        infer_labels(root)
        return root

    def menu_items(self, window: Node) -> list:
        return [MenuItem(p, p not in self.disabled_menus) for p in self.menus]

    def invoke_menu(self, window: Node, path: str) -> None:
        if path not in self.menus:              # as nativemenu: refused before anything is sent
            raise MenuError(f"no menu item {path!r}; available: {sorted(self.menus)}" if self.menus else
                            "window has no native menu bar")
        if path in self.disabled_menus:
            raise MenuDisabled(f"{path!r} is disabled")
        self.log.append({"menu": path})
        self.t += 0.1
        target = self.menus[path]
        if callable(target):
            target(self)
        elif target:
            self.open(target)

    def context_menu(self, node: Node, path: str) -> str:
        lab = label(node)
        self.log.append({"context_menu": path, "target": lab})
        self.t += 0.1
        if (lab, path) not in self.context_menus:
            raise LookupError(f"no menu item {path!r} in the context menu of {lab!r}")
        if self.context_menus[(lab, path)]:
            self.open(self.context_menus[(lab, path)])
        return "context_menu:fake"

    def act(self, node: Node, action: str, value=None) -> None:
        hwnd, idx = (int(x) for x in node.ref.split(":"))
        win = next((w for w in self.windows if w.hwnd == hwnd), None)
        if win is None:
            raise LookupError("window is gone")
        live = list(win.root.walk())[idx]
        lab = label(live)
        self.log.append({"window": win.name, "target": lab, "role": live.role, "action": action, "value": value})
        self.t += 0.1
        rule = self.rules.get((win.name, lab, action)) or self.rules.get((win.name, lab))
        if action == "set_value":
            live.value = value
        if action == "select":
            for s in live.parent.children if live.parent else []:
                if s.role == live.role:
                    s.selected = s is live
        if rule is not None:
            rule(self, win, live, action, value)
            return
        if win.name in self.stuck:
            return
        if (action == "close" and live is win.root) or (live.role == "button" and lab.lower() in DISMISS):
            self.close(win)

    # ---------------------------------------------------------------- helpers
    def open(self, name: str) -> Win:
        spec = self.dialogs[name]
        w = Win(name, spec, next(self._hwnd), self.loading.get(name, 0))
        self.windows.append(w)
        return w

    def close(self, win: Win) -> None:
        self.windows = [w for w in self.windows if w is not win]

    def fired(self) -> list:
        """Labels of every control or menu path acted on, in order."""
        return [e.get("menu") or e["target"] for e in self.log]

    def open_names(self) -> list:
        return [w.name for w in self.windows]


# ------------------------------------------------------------- rule helpers
def opens(name):
    def rule(app, win, node, action, value):
        app.open(name)
    return rule


def page(spec):
    """Replace the window's content (wizard Next, a tab, a preference page)."""
    def rule(app, win, node, action, value):
        new = tree(spec)
        new.hwnd = win.hwnd
        infer_labels(new)
        win.root = new
    return rule


def enables(target_label):
    """Setting a non-empty value enables the control labelled target_label (e.g. Next)."""
    def rule(app, win, node, action, value):
        for n in win.root.walk():
            if label(n) == target_label:
                n.enabled = bool(value)
    return rule


def _flat(children):
    out = []
    for c in children:
        out.extend(c if isinstance(c, list) else [c])
    return out


def dialog(name, *children, cls="SWT_Window0", cancel=True):
    kids = _flat(children) + ([("button", "Cancel", {"patterns": ("invoke",)})] if cancel else [])
    return ("window", name, {"cls": cls}, kids)


def btn(name, **kw):
    return ("button", name, dict({"patterns": ("invoke",)}, **kw))


def edit(lab, value="", **kw):
    return [("text", lab + ":"), ("edit", "", dict({"patterns": ("value",), "value": value}, **kw))]


def main_window(*children):
    return ("window", "Main", {"cls": "MainFrame"}, [("menubar", "Application", {"aid": "MenuBar"}), *children])


class LateApp(FakeApp):
    """A FakeApp that also answers the Backend's cheap questions (`window_list`, `has_menu`, `answering`) and reacts late:
    `later(seconds, fn)` calls `fn(app)` when the fake clock has got that far, also in the middle of a read."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._due: list = []
        self.answers, self.menu_walks = True, 0

    def later(self, seconds: float, fn) -> None:
        self._due.append((self.t + seconds, fn))

    def _catch_up(self) -> None:
        due = [d for d in self._due if d[0] <= self.t + 1e-9]
        self._due = [d for d in self._due if d not in due]
        for _, fn in sorted(due, key=lambda d: d[0]):
            fn(self)

    def sleep(self, s: float) -> None:
        super().sleep(s)
        self._catch_up()

    def snapshot(self) -> Node:
        root = super().snapshot()               # as the app was when the read began
        self._catch_up()
        return root

    def window_list(self) -> tuple:
        return tuple(Window(w.hwnd, w.root.name, w.root.enabled) for w in self.windows)

    def has_menu(self, hwnd: int) -> bool:
        return hwnd == self.main.hwnd and bool(self.menus)

    def answering(self) -> bool:
        return self.answers

    def window_enabled(self, hwnd: int) -> bool:
        """For controls with a window of their own (`hwnd` in their spec), as Windows tells it without a read."""
        return next((n.enabled for w in self.windows for n in w.root.walk() if n.hwnd == hwnd), False)

    def menu_items(self, window: Node) -> list:
        self.menu_walks += 1
        return super().menu_items(window)
