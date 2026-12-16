"""The reading commands' answers as data, one function for all who read: the commands (`windows`, `snapshot`, `find`,
`describe`, `menu`, `tree` print it, `--json` as is) and the session process (`sessions.OPS["read"]`, which the engine's
read routes relay to: docs/sessions-api.md). So a route's JSON is the command's JSON.

    read(s, what, args) -> data     `s`: a `Session` (attached, except for `windows`); `args`: the command's options by name
    tree_if_changed(s, seen)        the tree only when it differs from the read whose `digest` is `seen` (the watch)

`args` per `what` (all optional unless marked):
    windows   filter
    snapshot  root, interactive, offscreen, max_nodes      -> {"snapshot": text}
    find      selector (required), limit                   -> [{line, selector, ref, role, name, ...}]
    describe  selector (required)                          -> {element, selector, window, path, ...}
    menu      path                                         -> {path, items} | {path, item, items}
    tree                                                   -> the `tree` line {event, time, pid, process, elements, windows}
"""
from __future__ import annotations

import hashlib
import json
from typing import Optional

WHAT = ("windows", "snapshot", "find", "describe", "menu", "tree")


def read(s, what: str, args: Optional[dict] = None) -> object:
    a = args or {}
    if what == "windows":
        return s.windows(a.get("filter"))
    if what == "tree":
        from . import tree
        from .snapshot import process_name
        s._require()
        return tree._settled(s.pid, process_name(s.pid))
    s._require()
    if what == "snapshot":
        return {"snapshot": s.snapshot(root=a.get("root"), interactive_only=bool(a.get("interactive")),
                                       include_offscreen=bool(a.get("offscreen")),
                                       max_nodes=int(a.get("max_nodes") or 400))}
    if what == "find":
        return s.find(_needed(a, "selector"), int(a.get("limit") or 20))
    if what == "describe":
        return s.describe(_needed(a, "selector"))
    if what == "menu":
        return s.menu(a.get("path") or None)
    raise KeyError(f"no read {what!r} (reads: {', '.join(WHAT)})")


def _needed(a: dict, key: str) -> str:
    if not a.get(key):
        raise ValueError(f"{key} is needed")
    return a[key]


def digest(line: dict) -> str:
    """What identifies a tree read's content (its windows), not when it was read."""
    return hashlib.sha1(json.dumps(line["windows"], sort_keys=True).encode()).hexdigest()


def tree_if_changed(s, seen: str = "") -> dict:
    """One read of the tree: {changed: false, digest} when its windows are those of the read `seen`, else {changed: true,
    digest, tree}. Raises what a read raises (an unreadable moment: comtypes.COMError, OSError, ValueError)."""
    from . import tree
    from .snapshot import process_name
    s._require()
    line = tree.line(s.pid, process_name(s.pid))
    d = digest(line)
    return {"changed": False, "digest": d, "windows": len(line["windows"])} if d == seen else \
        {"changed": True, "digest": d, "tree": line}
