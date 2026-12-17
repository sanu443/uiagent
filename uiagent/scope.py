"""Scoped reads: the windows a selector starts in, read instead of the whole app, with the answer a whole read gives.

A selector `window "X" >> …` can only match inside the windows named X. `snapshot.window_elements` finds every
element of the app whose control type is Window (a condition search, cheaper than a whole read only on big trees),
so the set of windows named X is known for sure, wherever UIA nests them; only those are read (`snapshot.refresh`).
Every match of the whole read is then in the scoped tree and nothing else is. The order of several matches can
differ, so a caller trusts a scoped tree only when it holds one match or none (`select_in`), else reads the whole app.

Used by the Script runner through `PywinautoBackend.snapshot_scope` (docs/limitations.md, "Speed and turns").
"""
from __future__ import annotations

from typing import Optional

from . import snapshot as S
from .model import Node
from .selector import WILD, Compound, SelectorError, parse

# Positional pseudos depend on the order of all matches; :visible/:offscreen/:interactive on what a whole read changes.
_SAFE_PSEUDOS = {"enabled", "disabled", "focused", "checked", "unchecked", "expanded", "collapsed", "selected"}
_SAFE_ATTRS = {"name", "id", "class", "help", "accel", "role", "value"}


def window_step(selector: str) -> Optional[Compound]:
    """The selector's first step when it names its window (`window "X"`, wildcards and more attributes allowed), else None."""
    try:
        first = parse(selector).steps[0][1]
    except SelectorError:
        return None
    named = any(a.key == "name" and a.op in ("=", WILD) and a.value.strip() for a in first.attrs)
    if first.role != "window" or not named:
        return None
    if any(a.key not in _SAFE_ATTRS for a in first.attrs) or any(p not in _SAFE_PSEUDOS for p, _ in first.pseudos):
        return None
    return first


def read(pid: int, selector: str, worth=None) -> Optional[Node]:
    """An app root holding only the windows `selector` can start in, each read whole; None when the selector doesn't
    name its window (`window_step`), a window went away while it was read, or `worth(windows)` (the matching windows,
    read alone) says a whole read is cheaper. Windows nested in one already read are not read twice. A window inside a
    minimized top-level window shows its controls as a whole read does (`snapshot.app_root`)."""
    first = window_step(selector)
    if first is None:
        return None
    hits = [(top, w, minimized) for top, w, minimized in S.window_elements(pid) if first.match(w)]
    if worth is not None and not worth([w for _, w, _ in hits]):
        return None
    root = Node(role="app", name=S.process_name(pid), pid=pid)
    inside: dict = {}                                  # top-level index -> runtime ids already read in it
    for top, w, minimized in hits:
        if w.runtime_id and w.runtime_id in inside.get(top, ()):
            continue
        sub = S.refresh(w)
        if sub is None:                                # gone while reading: only a whole read can tell
            return None
        if minimized:
            for d in sub.walk():
                d.offscreen = False
        if w.minimized or w.title:                     # the top-level window itself: as app_root has it
            sub.minimized, sub.title = w.minimized, w.title
        inside.setdefault(top, set()).update(n.runtime_id for n in sub.walk() if n.runtime_id)
        root.add(sub)
    return root


def select_in(tree: Node, selector: str) -> Optional[list]:
    """The matches in a scoped tree when they are the whole read's (one or none), else None."""
    from .selector import select
    found = select(tree, selector)
    return found if len(found) <= 1 else None
