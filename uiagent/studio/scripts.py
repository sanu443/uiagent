"""Script store: an app's Scripts as step lists (ADR 0003), on disk in its App Model folder.

    <model_dir>/scripts/<id>/script.json    the Script (step list, Parameters; see uiagent/script.py)
    <model_dir>/scripts/<id>/values.json    its Parameter file: the values it runs with (over the defaults)

One folder per Script, so later revisions, named Parameter files, chats and run history sit beside it.
Hand-written Python Scripts (`scripts/<group>/<name>.py`, store.py) stay as they are; a folder holding a
`script.json` is a step-list Script, anything else is not.

Interface: `list_scripts`, `get`, `save` (create when `sid` is None), `delete`, `save_values`, `values`,
`code` (the generated Python). Every `sid` goes through `_dir`, which refuses anything but a plain id.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Optional

from .. import script as SC
from .store import _read_json, _scripts_root, _write_json, slug

FILE, VALUES = "script.json", "values.json"


def _dir(a: dict, sid: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", sid or ""):
        raise PermissionError(f"bad Script id {sid!r}")
    return _scripts_root(a) / sid


def _view(a: dict, sid: str) -> dict:
    d = _dir(a, sid)
    if not (d / FILE).is_file():
        raise KeyError(f"no Script {sid!r}")
    script = SC.normalize(_read_json(d / FILE, {}))
    return {"id": sid, "kind": "steps", "script": script, "steps_text": SC.steps_text(script),
            "values": values(a, sid), "has_values_file": (d / VALUES).is_file(),
            "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime((d / FILE).stat().st_mtime))}


def list_scripts(a: dict) -> list:
    """Step-list Scripts in the sidebar's shape (title, group, status), sorted by group and title."""
    out = []
    for f in sorted(_scripts_root(a).glob(f"*/{FILE}")):
        s = _read_json(f, {})
        out.append({"id": f.parent.name, "kind": "steps", "title": s.get("title") or f.parent.name,
                    "group": s.get("group") or "Ungrouped", "status": s.get("status", "draft"),
                    "description": s.get("description", "")})
    return sorted(out, key=lambda x: (x["group"].lower(), x["title"].lower()))


def get(a: dict, sid: str) -> dict:
    return _view(a, sid)


def save(a: dict, script: dict, sid: Optional[str] = None) -> dict:
    """Validate and write a Script. Without `sid` it is new: its id comes from the title, never reusing a folder."""
    script = SC.normalize({k: v for k, v in script.items() if k != "id"})
    if sid is None:
        base = slug(script["title"])
        sid, n = base, 2
        while _dir(a, sid).exists():
            sid, n = f"{base}-{n}", n + 1
    elif not (_dir(a, sid) / FILE).is_file():
        raise KeyError(f"no Script {sid!r}")
    _write_json(_dir(a, sid) / FILE, script)
    return _view(a, sid)


def delete(a: dict, sid: str) -> None:
    """Remove the Script's own files; the folder goes only if nothing else is in it."""
    d = _dir(a, sid)
    for name in (FILE, VALUES):
        (d / name).unlink(missing_ok=True)
    if d.is_dir() and not any(d.iterdir()):
        d.rmdir()


def values(a: dict, sid: str) -> dict:
    """What the Script runs with: its Parameters' defaults < its Parameter file."""
    d = _dir(a, sid)
    return {**SC.defaults(_read_json(d / FILE, {})), **_read_json(d / VALUES, {})}


def save_values(a: dict, sid: str, vals: dict) -> dict:
    """Write the Parameter file (only names the Script declares)."""
    known = set(SC.defaults(_view(a, sid)["script"]))
    _write_json(_dir(a, sid) / VALUES, {k: v for k, v in vals.items() if k in known})
    return _view(a, sid)


def code(a: dict, sid: str) -> str:
    return SC.generate(_view(a, sid)["script"])
