"""Script store: an app's Scripts as step lists (ADR 0003), on disk in its App Model folder.

    <model_dir>/scripts/<id>/script.json    the Script (step list, Parameters; see uiagent/script.py)
    <model_dir>/scripts/<id>/values.json    its Parameter file: the values it runs with (over the defaults)
    <model_dir>/scripts/<id>/revisions/<n>.json   every saved version {revision, at, source, chat?, from?, script}
    <model_dir>/scripts/<id>/published.json   the publish pointer {revision, at}: what Operators see
    <model_dir>/scripts/<id>/chats/<cid>.json     its Script chats (chats.py)

One folder per Script, so named Parameter files and run history can sit beside it too.

Revisions: every `save` (an agent's draft, the user's save, a rollback) writes the next revision and makes it the
current draft (`script.json`). `rollback(n)` saves revision n's content again as a new revision, so nothing is lost.
`publish(n)` points at one revision; later drafts don't move the pointer. A Script saved before revisions existed
gets its old content as revision 1 on its next save.
Hand-written Python Scripts (`scripts/<group>/<name>.py`, store.py) stay as they are; a folder holding a
`script.json` is a step-list Script, anything else is not.

Interface: `list_scripts`, `get`, `save` (create when `sid` is None), `delete`, `save_values`, `values`,
`code` (the generated Python), `revisions`, `revision`, `compare`, `rollback`, `publish`, `published`. Every `sid` goes through `_dir`, which refuses anything but a plain id.
"""
from __future__ import annotations

import difflib
import re
import shutil
import time
from pathlib import Path
from typing import Optional

from .. import script as SC
from .store import _read_json, _scripts_root, _write_json, slug

FILE, VALUES, REVS, PUBLISHED = "script.json", "values.json", "revisions", "published.json"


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
            "revision": _head(d), "published": _published(d),
            "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime((d / FILE).stat().st_mtime))}


def list_scripts(a: dict) -> list:
    """Step-list Scripts in the sidebar's shape (title, group, status), sorted by group and title."""
    out = []
    for f in sorted(_scripts_root(a).glob(f"*/{FILE}")):
        s = _read_json(f, {})
        out.append({"id": f.parent.name, "kind": "steps", "title": s.get("title") or f.parent.name,
                    "group": s.get("group") or "Ungrouped", "status": s.get("status", "draft"),
                    "revision": _head(f.parent), "published": _published(f.parent),
                    "description": s.get("description", "")})
    return sorted(out, key=lambda x: (x["group"].lower(), x["title"].lower()))


def get(a: dict, sid: str) -> dict:
    return _view(a, sid)


def save(a: dict, script: dict, sid: Optional[str] = None, source: str = "user", chat: Optional[str] = None,
         **extra) -> dict:
    """Validate and write a Script as its next revision (`source`: agent, user, rollback; `chat` that made it).
    Without `sid` it is new: its id comes from the title, never reusing a folder."""
    script = SC.normalize({k: v for k, v in script.items() if k != "id"})
    if sid is None:
        base = slug(script["title"])
        sid, n = base, 2
        while _dir(a, sid).exists():
            sid, n = f"{base}-{n}", n + 1
    elif not (_dir(a, sid) / FILE).is_file():
        raise KeyError(f"no Script {sid!r}")
    d = _dir(a, sid)
    if (d / FILE).is_file() and not _numbers(d):     # saved before revisions existed: keep it as revision 1
        _add_revision(d, _read_json(d / FILE, {}), "earlier")
    _add_revision(d, script, source, chat=chat, **extra)
    _write_json(d / FILE, script)
    return _view(a, sid)


def delete(a: dict, sid: str) -> None:
    """Remove the Script's own files; the folder goes only if nothing else is in it."""
    d = _dir(a, sid)
    for name in (FILE, VALUES, PUBLISHED):
        (d / name).unlink(missing_ok=True)
    shutil.rmtree(d / REVS, ignore_errors=True)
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


# ------------------------------------------------------------------------------ revisions

def _numbers(d: Path) -> list:
    return sorted(int(p.stem) for p in (d / REVS).glob("*.json") if p.stem.isdigit())


def _head(d: Path) -> Optional[int]:
    n = _numbers(d)
    return n[-1] if n else None


def _published(d: Path) -> Optional[int]:
    return _read_json(d / PUBLISHED, {}).get("revision")


def _add_revision(d: Path, script: dict, source: str, chat: Optional[str] = None, **extra) -> int:
    n = (_head(d) or 0) + 1
    rec = {"revision": n, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "source": source, "chat": chat,
           **extra, "script": script}
    _write_json(d / REVS / f"{n:04d}.json", rec)
    return n


def _rev(a: dict, sid: str, n) -> dict:
    d = _dir(a, sid)
    rec = _read_json(d / REVS / f"{int(n):04d}.json", None) if str(n).isdigit() else None
    if not rec:
        raise KeyError(f"Script {sid!r} has no revision {n}")
    return rec


def revisions(a: dict, sid: str) -> list:
    """Newest first, without the step lists: {revision, at, source, chat, from?, title, published}."""
    _view(a, sid)
    d = _dir(a, sid)
    pub = _published(d)
    out = []
    for n in reversed(_numbers(d)):
        rec = _read_json(d / REVS / f"{n:04d}.json", {})
        out.append({**{k: v for k, v in rec.items() if k != "script"},
                    "title": (rec.get("script") or {}).get("title", ""), "published": n == pub})
    return out


def revision(a: dict, sid: str, n) -> dict:
    rec = _rev(a, sid, n)
    script = SC.normalize(rec["script"])
    return {**rec, "script": script, "steps_text": SC.steps_text(script)}


def _lines(script: dict) -> list:
    """A Script as the lines a user compares: title, Parameters, then its plain-language steps."""
    return ([f"Title: {script['title']}"]
            + [f"Parameter: {p['name']}" + (f" ({p['label']})" if p.get("label") else "") + f" = {p.get('default', '')}"
               for p in script["params"]]
            + SC.steps_text(script))


def compare(a: dict, sid: str, x, y) -> dict:
    """Revision x against y (y defaults to the current draft) as {op: " " | "-" | "+", text} lines."""
    old = _lines(revision(a, sid, x)["script"])
    new = _lines(revision(a, sid, y)["script"] if y not in (None, "") else _view(a, sid)["script"])
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes():
        if op == "equal":
            out += [{"op": " ", "text": t} for t in old[i1:i2]]
        else:
            out += [{"op": "-", "text": t} for t in old[i1:i2]] + [{"op": "+", "text": t} for t in new[j1:j2]]
    return {"a": int(x), "b": int(y) if y not in (None, "") else _head(_dir(a, sid)), "diff": out}


def rollback(a: dict, sid: str, n) -> dict:
    """Make revision n the current draft again, as a new revision."""
    return save(a, _rev(a, sid, n)["script"], sid, source="rollback", **{"from": int(n)})


def publish(a: dict, sid: str, n=None) -> dict:
    """Point Operators at revision n (default: the current draft, saving it as revision 1 if it has none)."""
    view = _view(a, sid)
    d = _dir(a, sid)
    if n in (None, ""):
        n = view["revision"] or _add_revision(d, _read_json(d / FILE, {}), "earlier")
    _rev(a, sid, n)
    _write_json(d / PUBLISHED, {"revision": int(n), "at": time.strftime("%Y-%m-%d %H:%M:%S")})
    return _view(a, sid)


def published(a: dict, sid: str) -> dict:
    """The published revision of a Script (what an Operator runs); KeyError when none is."""
    _view(a, sid)
    n = _published(_dir(a, sid))
    if n is None:
        raise KeyError(f"Script {sid!r} is not published")
    return revision(a, sid, n)
