"""GUI map: what an application's screens contain and how to reach them, learned once.

Without a map an agent rediscovers the UI on every run: snapshot, read, act, snapshot
again, one model turn per step. The map persists, per application (process name):

- screens: every window or dialog seen, with its controls and ready-to-use selectors,
- transitions: which action (menu path, button) opened which screen,
- menus: the whole native menu tree, read without opening anything on screen.

The map grows by itself: every action that opens a window is recorded (see
Session.act). `explore()` fills it up front, and `path_to()` gives the shortest known
way to a screen so `Session.goto()` can get there without the model in the loop.

Stored as JSON in %LOCALAPPDATA%\\uiagent\\maps\\<process>.json, or UIAGENT_MAP_DIR.
The file can be committed and shared with colleagues: it holds selectors and
menu paths, not screen positions, so it works on other screens and DPI settings.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import time
from collections import deque
from pathlib import Path
from typing import Optional

from .model import Node, stable_selector
from .selector import Index, SelectorError, select

# Rows of data (tree/list items, cells) change between runs: not part of a screen's layout.
DATA_ROLES = {"treeitem", "listitem", "dataitem", "row", "cell", "text", "titlebar", "image"}
MAX_CONTROLS = 200


def map_dir() -> Path:
    env = os.environ.get("UIAGENT_MAP_DIR")
    if env:
        return Path(env)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "uiagent" / "maps"


def screen_name(w: Node) -> str:
    """Stable name of a top-level window: its UIA name (Eclipse: 'Eclipse SDK'), else its caption."""
    return w.name or w.title or w.cls or "window"


def is_toplevel(n: Node) -> bool:
    """A real top-level Win32 window. UIA nests owned dialogs under their owner window,
    so a dialog is not always a direct child of the app root."""
    if n.parent is not None and n.parent.role == "app":
        return True
    if n.role != "window" or not n.hwnd:
        return False
    try:
        return ctypes.windll.user32.GetAncestor(n.hwnd, 2) == n.hwnd   # GA_ROOT
    except (AttributeError, OSError):
        return False


def toplevels(root: Node) -> list:
    """Every top-level window in a snapshot, nested dialogs included."""
    return [n for n in root.descendants() if is_toplevel(n)]


def window_of(n: Node) -> Optional[Node]:
    """Innermost top-level window (dialog or main window) that contains n."""
    for a in [n, *n.ancestors()]:
        if a.parent is not None and is_toplevel(a):
            return a
    return None


def controls_of(window: Node, root: Node) -> list:
    """The window's own controls with their selectors: not those of dialogs nested in it, nor of its title bar
    (minimize / maximize / close: every window has them)."""
    out = []
    index = Index(root)
    stack = list(reversed(window.children))
    while stack:
        n = stack.pop()
        if n.role == "titlebar" or is_toplevel(n):
            continue
        stack.extend(reversed(n.children))
        if n.offscreen or n.role in DATA_ROLES or not n.is_interactive():
            continue
        if not (n.name or n.stable_aid or n.label):
            continue
        try:
            sel = stable_selector(n, root, index)
        except Exception:  # noqa: BLE001 - a control we cannot address is not worth storing
            continue
        entry = {"selector": sel, "actions": list(n.actions)}
        what = f'{n.role} "{n.name or n.label}"'
        if (n.name or n.label) and (n.name or n.label) not in sel:
            entry["is"] = what
        out.append(entry)
        if len(out) >= MAX_CONTROLS:
            break
    return out


class GuiMap:
    def __init__(self, app: str, path: Optional[Path] = None, data: Optional[dict] = None):
        self.app = app
        self.path = path or map_dir() / f"{re.sub(r'[^A-Za-z0-9_.-]', '_', app.lower())}.json"
        self.data = data or {"app": app, "screens": {}, "transitions": [], "menus": None}

    # ------------------------------------------------------------------ storage
    @classmethod
    def load(cls, app: str, path: Optional[Path] = None) -> "GuiMap":
        m = cls(app, path)
        if m.path.exists():
            try:
                data = json.loads(m.path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    m.data = data
            except (OSError, ValueError):
                pass  # a broken map is rebuilt, never fatal
        screens, ways = m.data.get("screens"), m.data.get("transitions")
        m.data["screens"] = {k: v for k, v in screens.items() if isinstance(v, dict)} if isinstance(screens, dict) else {}
        m.data["transitions"] = ways if isinstance(ways, list) else []
        m.data.setdefault("menus", None)
        return m

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    # ----------------------------------------------------------------- learning
    def record_screen(self, window: Node, root: Node, main: bool = False) -> str:
        name = screen_name(window)
        scr = self.data["screens"].setdefault(name, {"seen": 0})
        scr["seen"] = scr.get("seen", 0) + 1
        scr["main"] = scr.get("main", False) or main
        scr["controls"] = controls_of(window, root)
        scr["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        return name

    def clickable(self, name: str) -> list:
        """What proved clickable on a screen although the app's entry doesn't say so: [{selector, by}]."""
        known = self.data["screens"].get(name, {}).get("clickable")
        return [e for e in known if isinstance(e, dict) and isinstance(e.get("selector"), str)] if isinstance(known, list) else []

    def record_clickable(self, name: str, selector: str, by: str = "message") -> None:
        known = self.clickable(name)
        if all(e["selector"] != selector for e in known):
            known.append({"selector": selector, "by": by, "since": time.strftime("%Y-%m-%d")})
        self.data["screens"].setdefault(name, {"seen": 0})["clickable"] = known     # record_screen replaces only `controls`

    def mark_clickable(self, root: Node) -> None:
        """Set `Node.clickable` on the controls of a snapshot that proved clickable on their screen. One whose selector
        finds several controls now is left alone: which of them it was can't be told."""
        if not any(self.clickable(name) for name in self.data["screens"]):
            return
        for w in toplevels(root):
            for e in self.clickable(screen_name(w)):
                try:
                    found = [n for n in select(root, e["selector"]) if window_of(n) is w]
                except SelectorError:
                    continue
                if len(found) == 1:
                    found[0].clickable = True

    def record_transition(self, src: Optional[str], dst: str, step: dict, secs: float = 0.0) -> None:
        step = {k: v for k, v in step.items() if v is not None}
        for t in self.data["transitions"]:
            if t["from"] == src and t["to"] == dst and t["step"] == step:
                t["count"] += 1
                t["secs"] = round(secs, 2)
                return
        self.data["transitions"].append({"from": src, "to": dst, "step": step, "count": 1, "secs": round(secs, 2)})

    def set_menus(self, rendered: str) -> None:
        self.data["menus"] = rendered

    # ---------------------------------------------------------------- reading
    def path_to(self, target: str, open_screens: list) -> Optional[list]:
        """Shortest list of transitions from any open screen to `target` (None if unknown)."""
        want = self.find_screen(target)
        if want is None:
            return None
        if want in open_screens:
            return []
        start = list(open_screens)
        prev = {s: None for s in start}
        q = deque(start)
        while q:
            cur = q.popleft()
            for t in self.data["transitions"]:
                if t["from"] == cur and t["to"] not in prev:
                    prev[t["to"]] = (cur, t)
                    if t["to"] == want:
                        path, node = [], want
                        while prev[node] is not None:
                            p, tr = prev[node]
                            path.append(tr)
                            node = p
                        return list(reversed(path))
                    q.append(t["to"])
        return None

    def find_screen(self, name: str) -> Optional[str]:
        screens = list(self.data["screens"]) + [t["to"] for t in self.data["transitions"]]
        screens = list(dict.fromkeys(screens))
        if name in screens:
            return name
        low = name.lower()
        hits = [s for s in screens if s.lower() == low] or [s for s in screens if low in s.lower()]
        return hits[0] if len(hits) == 1 else None

    def overview(self) -> str:
        """Compact text: every known screen and how to open it. One call instead of exploring."""
        sc = self.data["screens"]
        if not sc:
            return f"# GUI map of {self.app}: empty. Run ui_explore, or just work: every window an action opens is recorded."
        lines = [f"# GUI map of {self.app}: {len(sc)} screens, {len(self.data['transitions'])} known transitions",
                 "# ui_goto(screen) opens a screen by its known path; ui_map(screen) lists its controls."]
        how = {}
        for t in self.data["transitions"]:
            how.setdefault(t["to"], t)
        for name in sorted(sc, key=lambda s: (not sc[s].get("main"), s.lower())):
            info = sc[name]
            n = len(info.get("controls", [])) + len(self.clickable(name))
            if info.get("main"):
                lines.append(f'screen "{name}" (main window, {n} controls)')
                continue
            t = how.get(name)
            via = _step_text(t["step"]) + (f' from "{t["from"]}"' if t and t["from"] else "") if t else "how to open it is not known yet"
            lines.append(f'screen "{name}" ({n} controls) <- {via}')
        if self.data.get("menus"):
            lines.append(f"# native menu tree known ({self.data['menus'].count(chr(10)) + 1} items): ui_map(screen='menus')")
        return "\n".join(lines)

    def screen_text(self, name: str) -> str:
        if name.lower() == "menus":
            return self.data.get("menus") or "menu tree not explored yet (run ui_explore)"
        key = self.find_screen(name)
        if key is None:
            known = ", ".join(f'"{s}"' for s in self.data["screens"])
            raise LookupError(f"no screen {name!r} in the map. Known: {known or 'none'}")
        info = self.data["screens"].get(key, {})
        proved = self.clickable(key)
        out = [f'screen "{key}": {len(info.get("controls", [])) + len(proved)} controls (selectors work with ui_act / ui_batch)']
        for c in info.get("controls", []):
            out.append(f"  {c['selector']}" + (f"   = {c['is']}" if c.get("is") else "")
                       + (f"   [{', '.join(c['actions'])}]" if c.get("actions") else ""))
        out += [f"  {e['selector']}   [click] {{clickable}}" for e in proved]
        return "\n".join(out)


def _step_text(step: dict) -> str:
    if step.get("do") == "menu":
        return f"menu {step.get('value')!r}"
    s = f"{step.get('do')} {step.get('target') or ''}".strip()
    return s
