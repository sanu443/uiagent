"""Project Exploration: what one Project contains, read from the running app without changing anything.

    explore_project(backend, folder, project, sources=()) -> {project, entries, page, lists}

Read-only by construction: the Backend is wrapped in `ReadOnly`, which passes snapshots and the clock through
and refuses every action (`act`, `invoke_menu`) with `ReadOnlyError`. So it reads only what the app shows now
for the open Project: every list-like control (tree, list, table, data grid) of every window becomes a Project
profile entry `{name: its label, kind: "list", value: its item names, source: a selector that finds it}`.
`sources` are the selectors Scripts declared for their checklist / choice Parameters (`source.list`); each one
found is recorded under that exact selector, so the form's fallback finds it again. Collapsed tree branches and
lists on screens that aren't open are not read (opening them would need actions).

The profile is written through `knowledge.save_explored` (`projects/<project>/profile.json` + `profile.md`
beside the App Model, a cache: runs read live values with `read_items`).

    read_items(backend, selector) -> [item names] | None

The names of the items under the control `selector` finds in the app now (None when it isn't on screen):
what Studio's form uses for a Parameter's live options.
"""
from __future__ import annotations

from ..model import Node, stable_selector
from ..selector import select
from . import knowledge
from .backend import answered_snapshot, label_of

LISTS = ("tree", "list", "table", "datagrid")
ITEMS = ("treeitem", "listitem", "dataitem", "checkbox", "radiobutton")


class ReadOnlyError(PermissionError):
    """A read-only Project Exploration was asked to act."""


class ReadOnly:
    """A Backend that can only look: snapshots and time pass through, every action is refused."""

    def __init__(self, backend):
        self._b = backend

    def snapshot(self) -> Node:
        return self._b.snapshot()

    def now(self) -> float:
        return self._b.now() if hasattr(self._b, "now") else 0.0

    def sleep(self, s: float) -> None:
        if hasattr(self._b, "sleep"):
            self._b.sleep(s)

    def app_version(self) -> str:
        return self._b.app_version() if hasattr(self._b, "app_version") else ""

    def menu_items(self, window):
        return self._b.menu_items(window)

    def act(self, node, action, value=None):
        raise ReadOnlyError(f"read-only Project Exploration: refused {action} on {label_of(node) or node.role}")

    def invoke_menu(self, window, path):
        raise ReadOnlyError(f"read-only Project Exploration: refused menu {path}")


def items_of(node: Node) -> list:
    """Item names under a list-like control, in order, once each (nested tree items included)."""
    out = []
    for n in node.descendants():
        name = label_of(n) if n.role in ITEMS else ""
        if name and name not in out:
            out.append(name)
    return out


def read_items(backend, selector: str):
    """The items the control `selector` finds shows now, None when the app doesn't show it."""
    root = answered_snapshot(ReadOnly(backend))
    try:
        hits = select(root, selector)
    except ValueError:
        return None
    return items_of(hits[0]) if hits else None


def _lists(root: Node) -> list:
    """[(label, selector, items)] for the list-like controls of every window."""
    out, names = [], set()
    for win in root.children:
        for n in win.descendants():
            if n.role not in LISTS:
                continue
            label = label_of(n) or f"{n.role} in {label_of(win) or 'a window'}"
            while label in names:
                label += " (2)"
            names.add(label)
            try:
                sel = stable_selector(n, root)
            except Exception:  # noqa: BLE001 - a selector is a convenience; the items are what matters
                sel = ""
            out.append((label, sel, items_of(n)))
    return out


def explore_project(backend, folder, project: str, sources=()) -> dict:
    """Read the open Project's lists (read-only) and write them as the Project's profile."""
    ro = ReadOnly(backend)
    root = answered_snapshot(ro)
    entries = [{"name": label, "kind": "list", "value": items, "source": sel,
                "meaning": "items the app listed for this Project"} for label, sel, items in _lists(root)]
    for sel in dict.fromkeys(s for s in sources if s):
        try:
            hits = select(root, sel)
        except ValueError:
            continue
        if hits:
            name = label_of(hits[0]) or sel
            entries = [e for e in entries if e["name"] != name]
            entries.append({"name": name, "kind": "list", "value": items_of(hits[0]), "source": sel,
                            "meaning": "the options a Script's Parameter reads from here"})
    out = knowledge.save_explored(folder, project, entries)
    return {**out, "lists": {e["name"]: len(e["value"]) for e in entries}}
