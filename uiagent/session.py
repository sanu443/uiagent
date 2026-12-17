"""Session: the agent-facing API.

Holds the target application (a process, so all its windows and dialogs are in
scope), gives every element a ref that stays the same across snapshots, resolves
refs or selectors, performs actions, reports what changed, verifies expectations
and records successful steps as a replayable recipe.
"""
from __future__ import annotations

import ctypes
import difflib
import os
import re
import subprocess
import time
from typing import Optional, Union

from . import actions as A
from . import nativemenu
from . import snapshot as S
from . import windowlist
from ._uia import NotAnswering
from .guimap import GuiMap, screen_name, toplevels, window_of
from .model import REACTION_SECONDS, Node, changes_nothing, quote, render, stable_selector
from .selector import Index, SelectorError, parse, select

REF_RE = re.compile(r"^e\d+$")
ACTIONS = {"click", "double_click", "right_click", "set_value", "toggle", "check", "uncheck",
           "expand", "collapse", "select", "focus", "scroll_into_view", "set_range", "keys",
           "type", "close", "menu", "context_menu"}


import ctypes.wintypes  # noqa: E402

BUSY_CHANGE = "the app is busy with the action and does not answer yet"
BUSY_NOTE = ("the action was sent and the app is busy with it (it answers no message): it is not failed, so never send it "
             "again; wait until the app answers (ui_wait or ui_expect with a timeout long enough, a Script `wait` step) "
             "and read what it did")
CHECK_KEYS = {"target", "state", "timeout", "count", "value", "value_contains", "value_matches", "name", "name_contains",
              "text_contains", "range_value", "range_at_least"}     # what `check` knows (a Script's check keys)
AFTER_READ_SECONDS = 3.0     # how long Session.act waits out a tree that can't be read right after an action
LOOK_SECONDS = 0.25          # the pause between two reads while it looks, unless Windows' window list changes sooner
NO_CHANGE = "no visible change in the UI tree"
NO_WINDOW_SECONDS = 3.0         # how long a running app may show no window before that is an error


def _unreadable(e: Exception) -> bool:
    """What UIA raises for a moment while a window opens or closes (comtypes' COMError, matched by name)."""
    return isinstance(e, OSError) or type(e).__name__ == "COMError"


_u32 = ctypes.windll.user32
_SWP = 0x0001 | 0x0004 | 0x0010  # SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE


class TargetError(LookupError):
    pass


def _twin_positions(root: Node) -> dict:
    """{id(node): its position among the siblings that look the same (role, name, id)}, in one pass."""
    out = {}
    for p in root.walk():
        seen: dict = {}
        for c in p.children:
            k = (c.role, c.name, c.aid)
            out[id(c)] = seen.get(k, 0)
            seen[k] = out[id(c)] + 1
    return out


class RefRegistry:
    """Gives elements refs that survive across snapshots.

    UIA runtime ids are the primary identity, but some providers (MSAA-proxied
    toolbars, SWT split buttons) reuse one runtime id for several children or mint
    a new one on every query. So a runtime id is only trusted when it is unique in
    the snapshot, and a structural key (parent ref, role, name, id, nth) backs it up.
    The structural key never takes a ref whose own element (by runtime id) is in the same
    snapshot: a look-alike row inserted above must not inherit the ref of the row it pushed down.

    Virtualized lists mint new ids on every scroll, so the map is cut back to the current
    snapshot when it outgrows it; refs are never given out twice.
    """

    KEEP = 50_000                # entries kept at least before the map is cut back

    def __init__(self):
        self._map: dict = {}
        self._next = 1

    def clear(self):
        self._map.clear()
        self._next = 1

    def assign(self, root: Node) -> None:
        counts: dict = {}
        for n in root.walk():
            if n.runtime_id:
                counts[n.runtime_id] = counts.get(n.runtime_id, 0) + 1
        claimed = {self._map.get(("r",) + tuple(r)) for r, k in counts.items() if k == 1}
        root.ref = "app"
        used: set = set()
        now: dict = {}
        nth = _twin_positions(root)
        for n in root.descendants():  # parents are visited before children
            rk = ("r",) + tuple(n.runtime_id) if n.runtime_id and counts[n.runtime_id] == 1 else None
            sk = ("s", n.parent.ref, n.role, n.name, n.stable_aid, nth[id(n)])
            ref = self._map.get(rk) if rk else None
            if ref is None or ref in used:
                ref = self._map.get(sk)
                if ref in claimed:
                    ref = None
            if ref is None or ref in used:
                ref = f"e{self._next}"
                self._next += 1
            if rk:
                now[rk] = ref
            now[sk] = ref
            used.add(ref)
            n.ref = ref
        self._map.update(now)
        if len(self._map) > max(self.KEEP, 4 * len(now)):
            self._map = now


class Session:
    def __init__(self, settle: float = 0.3, policy: str = "no-input", learn: Optional[bool] = None):
        self.policy = A.policy_name(policy)
        # learn: keep a GUI map per app (screens, controls, which action opens what).
        self.learn = (os.environ.get("UIAGENT_LEARN", "1") != "0") if learn is None else learn
        self.map: Optional[GuiMap] = None
        self.parked = False
        self._park_home: dict = {}
        self.pid: Optional[int] = None
        self.window_pattern: Optional[str] = None
        self.settle = settle
        self.refs = RefRegistry()
        self.last: Optional[Node] = None
        self._owes: Optional[Node] = None       # the tree just before the last action; None when it can't show a change
        self.recording: Optional[dict] = None

    # ------------------------------------------------------------------ attach
    def windows(self, pattern_: Optional[str] = None) -> list:
        out = []
        for w in S.top_windows():
            if not w.name and not w.cls:
                continue
            title = _title(w)
            if pattern_ and not (re.search(pattern_, w.name, re.I) or re.search(pattern_, title, re.I)):
                continue
            out.append({"title": title, "name": w.name, "pid": w.pid, "process": S.process_name(w.pid),
                        "class": w.cls, "hwnd": w.hwnd, "framework": w.framework})
        return out

    def attach(self, window: Optional[str] = None, pid: Optional[int] = None,
               process: Optional[str] = None, timeout: float = 0.0) -> dict:
        deadline = time.time() + timeout
        while True:
            try:
                there = S.top_windows(pid)
            except Exception as e:  # noqa: BLE001 - only an unreadable moment is retried
                if not _unreadable(e) or time.time() >= deadline:
                    raise
                time.sleep(0.25)
                continue
            for w in there:
                pname = S.process_name(w.pid)
                if process and pname.lower() != process.lower():
                    continue
                if window and not (re.search(window, w.name, re.I) or re.search(window, _title(w), re.I)):
                    continue
                if not (window or pid or process):
                    continue
                self.pid = w.pid
                self.window_pattern = window
                self.refs.clear()
                self.map = GuiMap.load(pname) if self.learn and pname else None
                return {"pid": w.pid, "process": pname, "window": _title(w) or w.name
                        or next((_title(x) or x.name for x in there if x.pid == w.pid and (_title(x) or x.name)), "")}
            if time.time() >= deadline:
                raise TargetError(f"no window matches window={window!r} pid={pid} process={process!r}. "
                                  f"Open windows: {[x['title'] for x in self.windows()][:25]}")
            time.sleep(0.1)

    def launch(self, command: list | str, window: Optional[str] = None, timeout: float = 60.0) -> dict:
        from pywinauto import Application
        from pywinauto.application import AppStartError
        if isinstance(command, (list, tuple)):
            command = subprocess.list2cmdline([str(c) for c in command])
        try:
            app = Application(backend="uia").start(command, wait_for_idle=False)
        except AppStartError as e:
            missing = "(2, " in str(e) or "(3, " in str(e)
            raise RuntimeError(f"can't start {command}: " + ("Windows finds no such program" if missing else str(e))) from None
        if window:
            return self.attach(window=window, timeout=timeout)
        return self.attach(pid=app.process, timeout=timeout)

    def app_name(self) -> str:
        """Name of the attached app's App Model: its process name without .exe."""
        self._require()
        name = S.process_name(self.pid).lower()
        return name[:-4] if name.endswith(".exe") else name

    def _require(self):
        if self.pid is None:
            raise TargetError("no application attached: call attach(window=...) first")

    # ---------------------------------------------------------------- snapshot
    def snap(self) -> Node:
        self._require()
        S.check_answering(self.pid)
        root = S.app_root(self.pid)
        end = time.time() + NO_WINDOW_SECONDS
        while not root.children and time.time() < end and S.process_name(self.pid):     # Eclipse between two screens
            time.sleep(0.25)
            root = S.app_root(self.pid)
        if not root.children:
            raise TargetError(f"process {self.pid} has no windows (closed?)")
        self.refs.assign(root)
        if self.map is not None:
            try:
                self.map.mark_clickable(root)
            except Exception:  # noqa: BLE001 - the map only helps: a read never fails because of it
                pass
        self.last = root
        return root

    def snapshot(self, root: Optional[str] = None, **kw) -> str:
        tree = self.snap()
        self._learn_screens(tree)
        node = self._find_one(tree, root) if root else tree
        text = render(node, **kw)
        if node is tree:
            menus = [w for w in tree.children if nativemenu.has_menu(w.hwnd)]
            if menus:
                text += ("\n# native menu bar: read it with ui_menu / menu(path), fire an item with "
                         "act(action=\"menu\", value=\"File > ...\") (no focus or mouse needed)")
        return text

    # --------------------------------------------------------------- resolving
    def _find(self, tree: Node, target: str) -> list:
        target = target.strip()
        if REF_RE.match(target):
            return [n for n in tree.walk() if n.ref == target]
        return select(tree, target)

    def _find_one(self, tree: Node, target: str) -> Node:
        try:
            found = self._find(tree, target)
        except SelectorError as e:
            raise TargetError(f"bad selector {target!r}: {e}")
        if len(found) == 1:
            return found[0]
        if not found:
            raise TargetError(f"nothing matches {target!r}." + self._suggest(tree, target))
        one = _single(found)
        if one is not None:
            return one
        index = Index(tree)
        lines = "\n".join("  " + n.line() + "   selector: " + stable_selector(n, tree, index) for n in found[:8])
        raise TargetError(f"{len(found)} elements match {target!r}; refine with a parent (`… >> …`), "
                          f"an attribute, or :nth(k). Candidates:\n{lines}")

    def _suggest(self, tree: Node, target: str) -> str:
        if REF_RE.match(target):
            return " The element is gone (its window closed or the view changed); take a new snapshot."
        try:
            sel = parse(target)
            want = [a.value for _, c in sel.steps for a in c.attrs if a.key in ("name", "label", "text")]
            role = sel.steps[-1][1].role
        except SelectorError:
            return ""
        pool = [n for n in tree.walk() if n.name or n.label]
        if role:
            same_role = [n for n in pool if n.role == role]
            pool = same_role or pool
        names = {}
        for n in pool:
            for s in (n.name, n.label):
                if s:
                    names.setdefault(s, n)
        out = []
        for w in want:
            for m in difflib.get_close_matches(w, list(names), n=5, cutoff=0.5):
                n = names[m]
                out.append("  " + n.line() + "   selector: " + stable_selector(n, tree))
        if not out and role:
            out = ["  " + n.line() for n in pool[:5]]
        return (" Did you mean:\n" + "\n".join(dict.fromkeys(out))) if out else ""

    def resolve(self, target: str, timeout: float = 0.0) -> Node:
        deadline = time.time() + timeout
        while True:
            try:
                tree = self.snap()
            except Exception as e:  # noqa: BLE001 - only an unreadable moment is retried
                if not _unreadable(e) or time.time() >= deadline:
                    raise
                time.sleep(0.25)
                continue
            try:
                one = _single(self._find(tree, target))
            except SelectorError as e:          # waiting can't repair it
                raise TargetError(f"bad selector {target!r}: {e}")
            if one is not None:
                return one
            if time.time() >= deadline:
                return self._find_one(tree, target)     # raises, with candidates (slow to compute: only once)
            time.sleep(0.25)

    def _locate(self, target: str, timeout: float) -> Node:
        """`resolve` with the smallest read that gives the same answer: a ref whose element is known by a runtime id
        is read alone with what is inside it (`_ref_alone`); anything else is resolved from a whole read."""
        if REF_RE.match(target.strip()):
            n = self._ref_alone(target.strip())
            if n is not None:
                return n
        return self.resolve(target, timeout=timeout)

    def _ref_alone(self, ref: str) -> Optional[Node]:
        """The element of `ref` and its subtree read again without the rest of the app, or None when only a whole read
        can tell. A whole read would give the ref to the same element: refs follow a runtime id that is unique in the
        app (RefRegistry), so this holds while the element still answers with that id in this process. Not taken for
        an element without a unique runtime id, or inside a minimized window (a whole read shows its controls on
        screen). The node keeps its place (parent, label) from the last whole read; it is not added to that tree."""
        if self.last is None:
            return None
        old = next((n for n in self.last.walk() if n.ref == ref), None)
        if old is None or not old.runtime_id or any(a.minimized for a in [old, *old.ancestors()]):
            return None
        if sum(1 for n in self.last.walk() if n.runtime_id == old.runtime_id) != 1:
            return None
        S.check_answering(self.pid)
        n = S.refresh(old)
        if n is None or n.runtime_id != old.runtime_id or (n.pid and n.pid != self.pid):
            return None
        n.ref, n.label, n.title, n.parent = old.ref, old.label, old.title, old.parent
        return n

    def _in_last(self, node: Node) -> Node:
        """`node` as the last whole read has it (a ref read alone is not part of that tree)."""
        if node.parent is None or any(c is node for c in node.parent.children):
            return node
        return next(n for n in self.last.walk() if n.ref == node.ref)

    def find(self, selector: str, limit: int = 20) -> list:
        tree = self.snap()
        found = self._find(tree, selector)[:limit]
        index = Index(tree) if found else None
        return [dict(line=n.line(), selector=stable_selector(n, tree, index), **n.to_dict()) for n in found]

    def describe(self, target: str) -> dict:
        tree = self.snap()
        n = self._find_one(tree, target)
        anc = [a for a in n.ancestors() if a.parent is not None and a.is_interesting()]
        sibs = [s for s in (n.parent.children if n.parent else []) if s is not n and s.is_interesting()]
        window = next((a for a in n.ancestors() if a.role == "window"), None)
        return {
            "element": n.line(),
            "selector": stable_selector(n, tree),
            "window": window.name if window else None,
            "path": " > ".join(a.line(with_ref=True) for a in reversed(anc)),
            "label": n.label or None,
            "actions": n.actions,
            "states": n.marks,
            "value": n.shown_value,
            "help": n.help or None,
            "class": n.cls,
            "framework": n.framework,
            "rect": list(n.rect),
            "siblings": [s.line() for s in sibs[:12]],
            "children": [c.line() for c in n.children if c.is_interesting()][:20],
        }

    # ------------------------------------------------------------------- acting
    def _wait_enabled(self, node: Node, find, target: str, end: float) -> Node:
        """`node`, found again with `find` until it is enabled; ActionError when it still isn't at `end`."""
        since = time.time()
        while not node.enabled:
            if time.time() >= end:
                raise A.ActionError(A.still_disabled(node.line(), time.time() - since))
            self._sleep_while_disabled(node.hwnd, min(0.25, max(0.02, end - time.time())))
            node = find(target, timeout=max(0.0, end - time.time()))
        return node

    @staticmethod
    def _sleep_while_disabled(hwnd: int, seconds: float) -> None:
        """Sleep, but wake as soon as Windows enables the control's own window: the next read then tells."""
        until = time.time() + seconds
        if not hwnd or S.window_enabled(hwnd):          # no window of its own, or disabled in another way
            time.sleep(seconds)
            return
        while time.time() < until and not S.window_enabled(hwnd):
            time.sleep(0.02)

    def _invoke_when_enabled(self, hwnd: int, path, end: float, before: Optional[Node], changes: bool) -> tuple:
        """Fire a native menu item that is disabled now as soon as it is enabled: (the item, the tree right before it, for
        the change report). MenuDisabled when it still isn't at `end`. The menu is asked, not the app's tree."""
        since = time.time()
        while True:
            item = nativemenu.resolve(hwnd, path)
            if item.enabled:
                if changes:
                    before = self.snap()
                try:
                    return nativemenu.invoke(hwnd, path), before
                except nativemenu.MenuDisabled:         # disabled again meanwhile
                    pass
            if time.time() >= end:
                raise nativemenu.MenuDisabled(A.still_disabled(f"menu item {item.text!r}", time.time() - since))
            time.sleep(0.1)
            while True:                                 # an app that doesn't answer would hold up the next question
                try:
                    S.check_answering(self.pid)
                    break
                except NotAnswering:
                    if time.time() >= end:
                        raise
                    time.sleep(0.25)

    def _menu_window(self, node: Optional[Node], window: Optional[str]) -> int:
        """hwnd of the top-level window whose native menu bar should be used."""
        tree = self.last or self.snap()
        if node is not None:
            for a in [node, *node.ancestors()]:
                if a.parent is not None and a.parent.role == "app" and nativemenu.has_menu(a.hwnd):
                    return a.hwnd
        cands = [w for w in tree.children if nativemenu.has_menu(w.hwnd)]
        if window:
            cands = [w for w in cands if re.search(window, w.title or w.name, re.I)]
        if not cands:
            raise TargetError("no window of this application has a native menu bar")
        return cands[0].hwnd

    def _native_menu_of(self, node: Node) -> int:
        """hwnd whose native menu bar `node` (a menu-bar item) belongs to; 0 when the app draws its own menus
        (WPF, WinForms MenuStrip, Electron), which only their UIA elements open."""
        try:
            return self._menu_window(node, None)
        except TargetError:
            return 0

    def menu(self, path: Optional[str] = None, window: Optional[str] = None) -> dict:
        """List a native menu (or the whole bar) without opening anything on screen."""
        self._require()
        self.snap()
        hwnd = self._menu_window(None, window)
        if not path:
            its = nativemenu.tree(hwnd, depth=1)
            return {"path": "", "items": nativemenu.render(its)}
        it = nativemenu.resolve(hwnd, path)
        return {"path": path, "item": it.line(),
                "items": nativemenu.render(it.children) if it.children else None}

    def act(self, action: str, target: Optional[str] = None, value=None, *,
            timeout: float = 5.0, policy: Optional[str] = None, expect: Optional[list] = None,
            window: Optional[str] = None, changes: bool = True, watch: Union[bool, str] = True) -> dict:
        """Perform `action` on `target` (ref or selector) and report what changed.

        action "menu" takes `value` = "File > New > Java Project" and fires the item through
        the window's native menu (no focus, no mouse).
        changes=False: no change report and no `opened` (the app is not read again after the action, nor before it
        for the report), so the target is found with the smallest read that gives the same answer (`_locate`).
        The report comes at the first visible change (`_watch`), or after `expect` when there is one.
        watch=False: one look after a short pause instead, for a caller that waits for its own thing afterwards.
        watch="between": another action follows (a batch's and a recipe's steps). As True, but an action that can't change
        anything isn't watched, posted text gets the pause first, and `no_reaction` says that nothing changed.
        """
        policy = A.check_cap(policy or self.policy)
        if self.pid is not None:                    # a hung app: refused before anything is read or done
            S.check_answering(self.pid)
        t_start = time.time()
        menu_hwnd = None
        node = None
        already = False                             # a box that has the wanted state: nothing to send, enabled or not
        if target:
            find = self.resolve if changes else self._locate
            node = find(target, timeout=timeout)
            already = action in ("check", "uncheck") and node.toggle == ("on" if action == "check" else "off")
            if action not in ("focus", "close") and not already:
                node = self._wait_enabled(node, find, target, t_start + timeout)
            before = self.last
            sel = stable_selector(self._in_last(node), before)
            line = node.line()
        else:
            before = self.snap() if changes else None
            sel, line = None, None
        extra = {}

        if already:
            method = "toggle"
            extra["note"] = f"it was already {action}ed: nothing was sent"
        elif action == "menu":
            hwnd = menu_hwnd = self._menu_window(node, window)
            try:
                item = nativemenu.invoke(hwnd, value)
            except nativemenu.MenuDisabled:
                item, before = self._invoke_when_enabled(hwnd, value, t_start + timeout, before, changes)
            method = "native_menu:wm_command"
            line = line or f"menu {value!r}"
            extra["menu_item"] = item.line()
        elif action in ("click", "expand") and node is not None and A.is_menubar_item(node) \
                and not self._native_menu_of(node):
            method = A.open_drawn_menu(node, policy)
        elif action in ("click", "expand") and node is not None and A.is_menubar_item(node) \
                and not A.allows(policy, "keyboard") and self._native_menu_of(node):
            # no-input: do not pop the menu on screen; show its items instead.
            hwnd = self._native_menu_of(node)
            it = nativemenu.resolve(hwnd, node.name)
            method = "native_menu:listed"
            extra["menu_items"] = nativemenu.render(it.children)
            extra["hint"] = (f"menus are not opened on screen under input policy no-input; run "
                             f"act(action='menu', value='{it.text} > <item>') to fire an item")
        elif action == "context_menu":
            from . import contextmenu as CM
            if node is None or not value:
                raise ValueError("context_menu needs a target and value = the item path (New > Folder)")
            ui = {"invoke": lambda n: A.click(n, policy=policy), "expand": lambda n: A.expand(n, True, policy=policy),
                  "select": lambda n: A.select(n, policy=policy)}
            keyboard = (lambda: A.keys(node, "+{F10}", policy=policy)) if A.allows(policy, "keyboard") else None
            method = CM.choose(node, str(value), snapshot=self.snap, act=lambda n, a: ui[a](n), open_keyboard=keyboard)
        elif action == "click":
            def shown() -> None:                # its window was minimized: the report starts from how it looks now
                nonlocal before
                before = self._after_snap()[0] or before
            method = A.click(node, policy=policy, message=True, shown=shown if changes else None)
        elif action == "double_click":
            method = A.physical_click(node, double=True, policy=policy)
        elif action == "right_click":
            method = A.physical_click(node, button="right", policy=policy)
        elif action == "set_value":
            method = A.set_value(node, str(value), policy=policy)
        elif action == "toggle":
            method = A.toggle(node, value if value in ("on", "off", "mixed") else None, policy=policy)
        elif action in ("check", "uncheck"):
            method = A.toggle(node, "on" if action == "check" else "off", policy=policy)
        elif action == "expand":
            method = A.expand(node, True, policy=policy)
        elif action == "collapse":
            method = A.expand(node, False, policy=policy)
        elif action == "select" and value is not None:
            method = self._select_option(node, str(value), policy)
        elif action == "select":
            method = A.select(node, policy=policy)
        elif action == "focus":
            method = A.focus(node)
        elif action == "scroll_into_view":
            method = A.scroll_into_view(node)
        elif action == "set_range":
            method = A.set_range(node, value)
        elif action in ("keys", "type") and node is not None and not A.allows(policy, "keyboard"):
            from . import keymsg            # no-input: posted window messages to the control's window
            how = keymsg.type_into if action == "type" else keymsg.keys_into
            try:
                method = how(node, str(value), select=lambda n: A.select(n, policy=policy))
            except ValueError as e:         # a chord: needs the real keyboard
                raise A.ActionError(f"{e}") from None
        elif action == "keys":
            method = A.keys(node, str(value), policy=policy)
        elif action == "type":
            method = A.type_text(node, str(value), policy=policy)
        elif action == "close":
            method = A.close_window(node)
        else:
            raise ValueError(f"unknown action {action!r}; one of {sorted(ACTIONS)}")

        idle = already or method == "native_menu:listed" or node is not None and node.password or changes_nothing(action, node, value)
        self._owes = None if idle else before
        result = {"ok": True, "action": action, "method": method, "target": line, "selector": sel, **extra}
        after, busy, verify = None, False, None
        if not changes:
            A.settle(self.settle)
        else:
            if already or method == "native_menu:listed":       # nothing was sent: nothing to wait for
                after, unreadable = self._after_snap()
                said = diff(before, after) if after is not None else []
            elif expect:                                        # the check decides how long; its last read is the report's
                since = time.time()
                self._old_pause(expect, before)
                verify, read = self._expect(expect)
                after, unreadable = read or self._after_snap()
                said = _report(before, after, time.time() - since) if after is not None else []
            elif watch and not (watch == "between" and idle):
                if watch == "between" and action in ("type", "keys"):
                    A.settle(self.settle)                       # characters arrive one by one: not the first of them
                after, unreadable, said = self._watch(before, focus=action == "focus")
                if watch == "between" and after is not None and not _changed(before, after):
                    result["no_reaction"] = True
            else:
                A.settle(self.settle)
                after, unreadable = self._after_snap()
                said = diff(before, after) if after is not None else []
            busy = bool(unreadable) and unreadable.startswith("NotAnswering")
            gone = [BUSY_CHANGE] if busy else \
                [f"the app's UI could not be read after the action ({unreadable}); look again"] if unreadable \
                else ["application closed"]
            result["changes"] = said if after is not None else gone
        if not busy and method.endswith(A.BUSY) and self.pid is not None:   # the call never returned: does the app answer?
            try:
                S.check_answering(self.pid)
            except NotAnswering:
                busy = True
        if after is not None and method == "message:click":
            if _changed(before, after):
                self._learn_clickable(node, sel)
            else:
                said[-1] = (f"message click sent, nothing changed: {said[-1]}. The control may not react to a click, or later: "
                            "check, then try another way")
        if after is not None:
            opened = self._after_action(before, after, node, menu_hwnd, action, sel, value, time.time() - t_start)
            if opened:
                result["opened"] = opened
        if method.startswith("input:") or ":keys:" in method:
            result["note"] = "used physical input (took focus); no way without input was available"
        if busy:                                    # sent, and the app works on it: never "failed", never sent again
            result.update(busy=True, note=" ".join(filter(None, [result.get("note"), BUSY_NOTE])))
            if expect:
                result["verify"] = {"ok": False, "busy": True,
                                    "results": ["not checked: the app does not answer yet; wait for it, then check"]}
        elif expect:
            result["verify"] = verify or self.expect(expect)
            result["ok"] = result["verify"]["ok"]
        if self.recording is not None and method != "native_menu:listed":
            step = {"do": action}
            if sel:
                step["target"] = sel
            if value is not None:
                step["value"] = value
            if expect:
                step["expect"] = expect
            self.recording["steps"].append(step)
        return result

    # ------------------------------------------------------------- GUI map
    def _learn_screens(self, tree: Node) -> None:
        if self.map is None:
            return
        try:
            wins = toplevels(tree)
            for w in wins:
                if not w.offscreen or w.minimized:
                    self.map.record_screen(w, tree, main=nativemenu.has_menu(w.hwnd) or len(wins) == 1)
            self.map.save()
        except OSError:
            pass  # the map is an optimisation: never fail an action because of it

    def _learn_clickable(self, node: Node, sel: str) -> None:
        """A control the app never called clickable changed something when clicked by message: marked from now on."""
        win = window_of(node)
        if self.map is None or win is None:
            return
        try:
            self.map.record_clickable(screen_name(win), sel)
            self.map.save()
        except Exception:  # noqa: BLE001 - the click worked: never fail it because of the map
            pass

    def _after_action(self, before: Node, after: Node, node: Optional[Node], menu_hwnd: Optional[int],
                      action: str, sel: Optional[str], value, secs: float) -> dict:
        """Windows the action opened: show their controls now (saves the agent a snapshot
        call), record them in the GUI map, and park them off-screen in parked mode."""
        old = {w.hwnd for w in toplevels(before)}
        new = [w for w in toplevels(after) if w.hwnd not in old]
        if not new:
            return {}
        if self.parked:
            for w in new:
                self._park_one(w.hwnd)
        src = None
        if node is not None:
            win = window_of(node)
            src = screen_name(win) if win is not None else None
        elif menu_hwnd:
            src = next((screen_name(w) for w in toplevels(before) if w.hwnd == menu_hwnd), None)
        opened = {}
        for w in new:
            name = screen_name(w)
            opened[name] = render(w, interactive_only=True, max_nodes=80)
            if self.map is not None and action in ("click", "menu", "double_click", "select", "expand",
                                                   "keys", "check", "uncheck", "toggle"):
                step = {"do": action, "target": sel, "value": value if action in ("menu", "keys", "select") else None}
                self.map.record_screen(w, after)
                self.map.record_transition(src, name, step, secs)
        if self.map is not None:
            try:
                self.map.save()
            except OSError:
                pass
        return opened

    def gui_map(self, screen: Optional[str] = None) -> str:
        self._require()
        if self.map is None:
            raise TargetError("learning is off (UIAGENT_LEARN=0): no GUI map")
        return self.map.screen_text(screen) if screen else self.map.overview()

    def goto(self, screen: str, timeout: float = 15.0) -> dict:
        """Open a screen by replaying the shortest known path from what is open now."""
        self._require()
        if self.map is None:
            raise TargetError("learning is off (UIAGENT_LEARN=0): no GUI map")
        tree = self.snap()
        open_now = [screen_name(w) for w in toplevels(tree)]
        path = self.map.path_to(screen, open_now)
        if path is None:
            raise TargetError(f"no known way to open {screen!r}.\n" + self.map.overview())
        done = []
        for tr in path:
            st = tr["step"]
            self.act(st["do"], st.get("target"), st.get("value"), timeout=timeout)
            self.wait_for(f'window {quote(tr["to"])}', "exists", timeout)
            done.append(f'{st["do"]} {st.get("value") or st.get("target")} -> "{tr["to"]}"')
        key = self.map.find_screen(screen) or screen
        win = self._find_one(self.snap(), f'window {quote(key)}')
        return {"screen": key, "steps": done or ["already open"],
                "snapshot": render(win, interactive_only=True, max_nodes=120)}

    DENY = re.compile(r"delete|remove|exit|quit|restart|close|switch|install|update|upgrade|clean|build|"
                      r"\brun\b|debug|launch|profile|refactor|rename|move|format|commit|push|send|submit|"
                      r"print|save|revert|reset|log ?out|sign ?out|shut ?down|discard|terminate|kill|perform|setup|marketplace|"
                      r"check for|software|license|register", re.I)

    def explore(self, dialogs: bool = False, limit: int = 25, include: Optional[str] = None,
                depth: int = 4, wait: float = 4.0) -> dict:
        """Fill the GUI map up front.

        Always: the current windows and the whole native menu tree (read without opening
        anything). With dialogs=True: also open up to `limit` menu items that end in '...'
        (the Windows convention for "opens a dialog"), record each dialog and cancel it.
        Items whose name matches DENY (delete, exit, run, save, ...) are never fired.
        """
        self._require()
        if self.map is None:
            raise TargetError("learning is off (UIAGENT_LEARN=0): no GUI map")
        t0 = time.time()
        tree = self.snap()
        self._learn_screens(tree)
        report = {"screens_before": len(self.map.data["screens"]), "dialogs": [], "skipped": []}
        menus = [w for w in tree.children if nativemenu.has_menu(w.hwnd)]
        leaves = []
        if menus:
            items = nativemenu.tree(menus[0].hwnd, depth=depth)
            self.map.set_menus(nativemenu.render(items))

            def walk(its, prefix):
                for it in its:
                    path = f"{prefix} > {it.text}" if prefix else it.text
                    if it.children:
                        walk(it.children, path)
                    elif not it.has_submenu:
                        leaves.append((path, it))
            walk(items, "")
            report["menu_items"] = len(leaves)
        if dialogs:
            known = {t["step"].get("value") for t in self.map.data["transitions"] if t["step"].get("do") == "menu"}
            known |= set(self.map.data.get("no_dialog", []))
            for path, it in leaves:
                if len(report["dialogs"]) >= limit:
                    break
                if not it.text.rstrip().endswith(("...", "…")) or not it.enabled:
                    continue
                if include and not re.search(include, path, re.I):
                    continue
                if self.DENY.search(path):
                    report["skipped"].append(path)
                    continue
                if path in known:
                    continue   # mapped on an earlier run: exploration is incremental
                before = {w.hwnd for w in toplevels(self.snap())}
                try:
                    self.act("menu", None, path, watch=False)       # waited for below
                except Exception as e:  # noqa: BLE001 - an item that fails is just not mapped
                    report["dialogs"].append(f"{path}: failed ({e})")
                    continue
                deadline = time.time() + wait
                new = []
                while time.time() < deadline and not new:
                    new = [w for w in toplevels(self.snap()) if w.hwnd not in before]
                    if not new:
                        time.sleep(0.25)
                if not new:
                    report["dialogs"].append(f"{path}: no window opened")
                    self.map.data.setdefault("no_dialog", []).append(path)
                    continue
                for w in new:   # act() saw nothing if the dialog came late: record it here
                    name = screen_name(w)
                    self.map.record_screen(w, self.last)
                    self.map.record_transition(screen_name(menus[0]), name, {"do": "menu", "value": path})
                    report["dialogs"].append(f'{path} -> "{name}"')
                    if not self._dismiss(w):
                        report["stopped"] = f'could not close "{name}"; exploration stopped so nothing is changed by accident'
                        self.map.save()
                        report["secs"] = round(time.time() - t0, 1)
                        return report
        self.map.save()
        report["screens"] = len(self.map.data["screens"])
        report["secs"] = round(time.time() - t0, 1)
        report["map"] = str(self.map.path)
        return report

    def _dismiss(self, w: Node) -> bool:
        """Close a dialog without applying anything: Cancel, Close or No; OK only when it is
        the sole button (an information box); otherwise the window's own Close."""
        buttons = [b for b in w.descendants() if b.role == "button" and b.enabled
                   and not any(a.role == "titlebar" for a in b.ancestors())]
        by = {b.name.replace("&", "").strip().lower(): b for b in buttons}
        pick = next((by[k] for k in ("cancel", "close", "no") if k in by), None)
        if pick is None and len(buttons) == 1 and by.get("ok") is not None:
            pick = by["ok"]
        try:
            if pick is not None:
                self.act("click", pick.ref, timeout=1, watch=False)
            else:
                self.act("close", w.ref, timeout=1, watch=False)
        except Exception:  # noqa: BLE001 - the check below decides
            pass
        deadline = time.time() + 5
        while time.time() < deadline:
            if all(x.hwnd != w.hwnd for x in toplevels(self.snap())):
                return True
            time.sleep(0.25)
        return False

    def batch(self, steps: list, stop_on_error: bool = True) -> dict:
        """Several steps in one call (same step format as recipes). One model turn
        instead of one per click; returns one combined change report."""
        from . import recipe as R
        start, self._owes = self.snap(), None
        rep = R.run({"name": "batch", "steps": steps}, self, stop_on_error=stop_on_error)
        last = rep["steps"][-1] if rep["steps"] else {}
        acted = last.get("do") in ACTIONS and last["ok"] and "verify" not in last      # a check has waited already
        after, unreadable, said = self._watch(acted and self._owes or start, limit=None if acted else 0, start=start)
        gone = [f"the app's UI could not be read after the steps ({unreadable}); look again"] if unreadable \
            else ["application closed"]
        out = {"ok": rep["ok"], "report": R.format_report(rep),
               "changes": said if after is not None else gone}
        if after is not None:
            old = {w.hwnd for w in toplevels(start)}
            new = [w for w in toplevels(after) if w.hwnd not in old]
            if new:
                out["opened"] = {screen_name(w): render(w, interactive_only=True, max_nodes=80) for w in new}
        return out

    # ------------------------------------------------------- off-screen mode
    def park(self, on: bool = True) -> dict:
        """Move the app's windows off every monitor (they keep working through UIA) so the
        agent never draws over the user's work. on=False brings them back."""
        self._require()
        self.parked = on
        moved = []
        for w in S.top_windows(self.pid):
            if not w.hwnd:
                continue
            if on:
                if self._park_one(w.hwnd):
                    moved.append(_title(w))
            else:
                home = self._park_home.pop(w.hwnd, None)
                x, y = (home[0], home[1]) if home else (60, 60)
                _u32.SetWindowPos(w.hwnd, 0, x, y, 0, 0, _SWP)
                moved.append(_title(w))
        return {"parked": on, "windows": moved}

    def _park_one(self, hwnd: int) -> bool:
        if not _u32.IsWindowVisible(hwnd) or _u32.IsIconic(hwnd):
            return False
        r = ctypes.wintypes.RECT()
        _u32.GetWindowRect(hwnd, ctypes.byref(r))
        right = _u32.GetSystemMetrics(76) + _u32.GetSystemMetrics(78)  # virtual screen x + width
        if r.left >= right:
            return False
        self._park_home.setdefault(hwnd, (r.left, r.top))
        _u32.SetWindowPos(hwnd, 0, right + 100, r.top, 0, 0, _SWP)
        return True

    def _select_option(self, node: Node, option: str, policy: str) -> str:
        return A.select_option(node, option, policy) + f" option={option!r}"

    def _after_snap(self) -> tuple:
        """The tree right after an action, which already ran: (tree, None); (None, None) when the app closed. While
        a window opens or closes UIA can fail a read for a moment (COMError, OSError): retried for
        AFTER_READ_SECONDS, then (None, the error) instead of raising, so the action is not reported as failed."""
        end, pause = time.time() + AFTER_READ_SECONDS, 0.05         # a closing dialog is over in a moment
        while True:
            try:
                return self._safe_snap(), None
            except Exception as e:  # noqa: BLE001 - only an unreadable moment is retried
                if not _unreadable(e):
                    raise
                if time.time() >= end:
                    return None, f"{type(e).__name__}: {e}"
                time.sleep(pause)
                pause = min(0.25, 2 * pause)

    def _watch(self, before: Node, focus: bool = False, limit: Optional[float] = None, start: Optional[Node] = None) -> tuple:
        """Read the app until it shows a change against `before`, for at most REACTION_SECONDS: (the tree, why it can't be
        read, the change report), the first two as `_after_snap` gives them. It reads at once, then when Windows' window
        list changed, else every LOOK_SECONDS. The first change ends it, though more may follow. `focus`: a moved focus is
        enough (a press moves it before the app does anything). `start`: the tree the report begins at, when earlier than `before`."""
        since = time.time()
        limit = REACTION_SECONDS if limit is None else limit
        woken = False
        while True:
            listed, began = windowlist.windows(self.pid), time.time()
            after, unreadable = self._after_snap()
            if after is None:
                return None, unreadable, []
            if _changed(before, after, focus):
                return after, None, diff(start or before, after)
            if began - since >= limit:
                return after, None, _report(start or before, after, time.time() - since, reacted=False)
            until = min(time.time() + LOOK_SECONDS, since + limit)
            eager, woken = not woken, False             # woken for nothing: pause in full, the list may never rest
            while time.time() < until and not woken:
                time.sleep(min(0.02, until - time.time()))
                woken = eager and windowlist.windows(self.pid) != listed

    def _safe_snap(self) -> Optional[Node]:
        try:
            return self.snap()
        except TargetError:
            return None

    # --------------------------------------------------------------- verifying
    def check(self, cond: dict, tree: Optional[Node] = None) -> tuple:
        """Evaluate one expectation. Returns (ok, message). The keys are a Script check's (script.CHECK_KEYS); a key
        nobody knows fails, so that a misspelt check never passes unchecked."""
        bad = sorted(set(cond) - CHECK_KEYS)
        if bad:
            return False, f"unknown check key {bad[0]!r} (known: {', '.join(sorted(CHECK_KEYS - {'target'}))})"
        tree = tree or self.snap()
        target = cond.get("target")
        try:
            found = self._find(tree, target) if target else [tree]
        except SelectorError as e:
            return False, f"bad selector {target!r}: {e}"
        state = cond.get("state", "exists")
        if state == "gone":
            return (not found), (f"ok: {target} gone" if not found else f"{target} still present: {found[0].line()}")
        if "count" in cond:
            return len(found) == int(cond["count"]), f"{target}: {len(found)} matches (want {cond['count']})"
        if not found:
            return False, f"{target}: not found"
        n = found[0]
        if state == "exists":
            pass
        elif state in ("enabled", "disabled"):
            if n.enabled != (state == "enabled"):
                return False, f"{n.line()} is not {state}"
        elif state in ("checked", "unchecked"):
            if n.toggle != ("on" if state == "checked" else "off"):
                return False, f"{n.line()} is not {state}"
        elif state in ("expanded", "collapsed", "selected", "focused", "visible"):
            ok = {"expanded": n.expand == "expanded", "collapsed": n.expand == "collapsed",
                  "selected": bool(n.selected), "focused": n.focused, "visible": not n.offscreen}[state]
            if not ok:
                return False, f"{n.line()} is not {state}"
        else:
            return False, f"unknown state {state!r}"
        for key, op in (("value", "="), ("value_contains", "*="), ("value_matches", "~="),
                        ("name", "="), ("name_contains", "*="), ("text_contains", "*=")):
            if key not in cond:
                continue
            want = str(cond[key])
            if key.startswith("text"):
                have = A.read_text(n)
            elif key.startswith("value"):
                have = n.value if n.value is not None else A.read_text(n)
            else:
                have = n.name
            have = have or ""
            ok = (have == want if op == "=" else want.lower() in have.lower() if op == "*="
                  else re.search(want, have, re.I) is not None)
            if not ok:
                shown = "<password>" if n.password and not key.startswith("name") else repr(have[:200])
                return False, f"{n.line()}: {key} {shown} does not satisfy {want!r}"
        for key in ("range_value", "range_at_least"):          # a progress bar or slider: a number
            if key not in cond:
                continue
            have, want = n.range_value, float(cond[key])
            if have is None or not (have >= want if key == "range_at_least" else abs(have - want) < 1e-9):
                return False, f"{n.line()}: range_value {have!r} does not satisfy {key} {want:g}"
        return True, f"ok: {n.line()}"

    def expect(self, conds: list, timeout: float = 5.0) -> dict:
        """All conditions must hold; polls until `timeout` because trees lag behind actions. A read that fails while a
        window closes proves nothing, not even `gone`: read again."""
        return self._expect(conds, timeout)[0]

    def _old_pause(self, conds: list, before: Node) -> None:
        """Before the checks after an action: one that already held before it could pass on the old screen, so the app
        gets `settle` seconds first, or until Windows' window list changes (the Runner's rule, `practice._after`)."""
        if before is None or not any(self.check(c, before)[0] for c in conds):
            return
        listed, until = windowlist.windows(self.pid), time.time() + self.settle
        while time.time() < until and windowlist.windows(self.pid) == listed:
            time.sleep(min(0.02, until - time.time()))

    def _expect(self, conds: list, timeout: float = 5.0) -> tuple:
        """`expect`'s answer, and the read of the whole app it rests on, as `_after_snap` gives one (None when it read
        only single elements, or nothing)."""
        deadline = time.time() + float(timeout)
        for c in conds:
            if c.get("target") and not REF_RE.match(c["target"].strip()):
                try:
                    parse(c["target"])
                except SelectorError as e:          # waiting can't repair it
                    return {"ok": False, "results": [f"bad selector {c['target']!r}: {e}"]}, None
        while True:
            alone = self._refs_alone(conds)
            if alone is not None:                   # refs only, each element still answering: read those alone
                res = [self.check(c, alone[c["target"].strip()]) for c in conds]
                if all(r[0] for r in res) or time.time() >= deadline:
                    return {"ok": all(r[0] for r in res), "results": [r[1] for r in res]}, None
                time.sleep(0.25)
                continue
            unreadable = None
            try:
                tree = self._safe_snap()
                res = [self.check(c, tree) if tree is not None else
                       ((c.get("state") == "gone"), "application closed") for c in conds]
            except Exception as e:  # noqa: BLE001 - only an unreadable moment is waited out
                if not _unreadable(e):
                    raise
                tree, unreadable = None, f"{type(e).__name__}: {e}"
                res = [(False, f"the app's UI could not be read: {unreadable}")] * len(conds)
            ok = all(r[0] for r in res)
            if ok or time.time() >= deadline:
                return {"ok": ok, "results": [r[1] for r in res]}, (tree, unreadable)
            time.sleep(0.25)

    def _refs_alone(self, conds: list) -> Optional[dict]:
        """{ref: its element read alone (`_ref_alone`)} when every condition is on a ref whose element still answers;
        None when one needs a whole read (a selector, a ref that is gone)."""
        out = {}
        for c in conds:
            t = (c.get("target") or "").strip()
            if not REF_RE.match(t):
                return None
            if t not in out:
                n = self._ref_alone(t)
                if n is None:
                    return None
                out[t] = n
        return out

    def wait_for(self, target: str, state: str = "exists", timeout: float = 10.0) -> dict:
        r = self.expect([{"target": target, "state": state}], timeout=timeout)
        if self.recording is not None and r["ok"]:
            self.recording["steps"].append({"do": "wait", "target": target, "state": state, "timeout": timeout})
        return r

    def read(self, target: str) -> str:
        n = self.resolve(target)
        return "<password: its value is never printed>" if n.password else A.read_text(n)

    def screenshot(self, target: Optional[str] = None) -> bytes:
        from . import capture
        tree = self.snap()
        if target:
            n = self._find_one(tree, target)
            top = next((a for a in [n, *n.ancestors()] if a.hwnd and a.parent is not None and a.parent.role == "app"), None)
            hwnd = (top or n).hwnd
            return capture.screenshot(hwnd, n.rect if n is not top else None)
        win = next((w for w in tree.children if w.hwnd and not w.offscreen), tree.children[0])
        return capture.screenshot(win.hwnd)

    # ----------------------------------------------------------------- recipes
    def record_start(self, name: str) -> None:
        self.recording = {"name": name, "app": {"window": self.window_pattern} if self.window_pattern else {"pid": self.pid},
                          "steps": []}

    def record_stop(self) -> dict:
        rec, self.recording = self.recording, None
        return rec or {}


def _single(found: list) -> Optional[Node]:
    """The one match, or the only visible one of several; None when there is none or it is ambiguous."""
    vis = found if len(found) == 1 else [n for n in found if not n.offscreen]
    return vis[0] if len(vis) == 1 else None


def _title(w: Node) -> str:
    """Real Win32 caption (SWT reports a product name as the UIA Name of the shell)."""
    return w.title or S.window_text(w.hwnd) or w.name


# ---------------------------------------------------------------------- diff
_SHORTCUT = re.compile(r"\s*\((?:Ctrl|Alt|Shift|Win|F\d)[^()]*\)$")


def _nm(name: str) -> str:
    """Name without a keybinding suffix: Eclipse flips toolbar names between
    "Save" and "Save (Ctrl+S)" as focus moves, which is not a real change."""
    return _SHORTCUT.sub("", name or "")


def _sig(n: Node, focus: bool = True) -> tuple:
    return (_nm(n.name), n.value, tuple(st for st in n.states() if focus or st != "focused"))


def _changed(before: Node, after: Node, focus: bool = False) -> bool:
    """Whether `diff` has something to say, not counting a moved focus unless `focus`."""
    return diff(before, after, focus=focus) != [NO_CHANGE]


def _report(before: Node, after: Node, seconds: float, reacted: Optional[bool] = None) -> list:
    """`diff`, and when the app shows no reaction (a moved focus is none), how long it was looked for. `reacted`: whether it
    did, when the trees don't tell (they also hold what earlier steps changed)."""
    said = diff(before, after)
    if _changed(before, after) if reacted is None else reacted:
        return said
    return [c for c in said if c != NO_CHANGE] + [f"{NO_CHANGE} after watching it for {seconds:.1f} s" if said == [NO_CHANGE]
                                                  else f"nothing else changed after watching it for {seconds:.1f} s"]


def diff(before: Node, after: Node, limit: int = 25, focus: bool = True) -> list:
    """Human/LLM-readable summary of what changed between two snapshots. focus=False: a moved focus is no change."""
    b = {n.ref: n for n in before.walk()}
    a = {n.ref: n for n in after.walk()}
    out = []
    added = [n for k, n in a.items() if k not in b and n.parent is not None and n.parent.ref in b]
    removed = [n for k, n in b.items() if k not in a and n.parent is not None and n.parent.ref in a]
    # Toolkits often rebuild identical controls (new runtime ids, same look): not a change.
    removed_sigs = {}
    for n in removed:
        k = (n.role, _nm(n.name), n.stable_aid, tuple(n.states()))
        removed_sigs[k] = removed_sigs.get(k, 0) + 1
    rebuilt = []
    for n in added:
        k = (n.role, _nm(n.name), n.stable_aid, tuple(n.states()))
        if removed_sigs.get(k):
            removed_sigs[k] -= 1
            rebuilt.append(n)
    rebuilt_keys = {}
    for n in rebuilt:
        k = (n.role, _nm(n.name), n.stable_aid, tuple(n.states()))
        rebuilt_keys[k] = rebuilt_keys.get(k, 0) + 1
    same = {id(n) for n in rebuilt}
    added = [n for n in added if id(n) not in same]
    keep_removed = []
    for n in removed:
        k = (n.role, _nm(n.name), n.stable_aid, tuple(n.states()))
        if rebuilt_keys.get(k):
            rebuilt_keys[k] -= 1
        else:
            keep_removed.append(n)
    removed = keep_removed
    for n in added:
        if n.offscreen and n.role != "window":
            continue
        cnt = sum(1 for x in n.descendants() if x.is_interesting())
        if n.is_interesting() or cnt:
            out.append(f"+ {n.line()}" + (f" (+{cnt} inside)" if cnt else ""))
    for n in removed:
        if n.is_interesting():
            out.append(f"- {n.line()}")
    for k, n in a.items():
        o = b.get(k)
        if o is not None and _sig(o, focus) != _sig(n, focus) and n.is_interesting() and not (o.offscreen and n.offscreen):
            out.append(f"~ {o.line()}  ->  {n.line(with_ref=False)}")
    if len(out) > limit:
        out = out[:limit] + [f"… {len(out) - limit} more changes (take a snapshot)"]
    return out or [NO_CHANGE]
