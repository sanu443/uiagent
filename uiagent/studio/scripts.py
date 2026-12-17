"""Script store: an app's Scripts as step lists (ADR 0003), on disk in its App Model folder.

    <model_dir>/scripts/<id>/script.json    the Script (step list, typed Parameters; see uiagent/script.py)
    <model_dir>/scripts/<id>/sets/<key>.json, sets.json   Author Parameter files {name, values} (ship with the
                                            Script) and the Author's default {default: key}
    %LOCALAPPDATA%/uiagent/studio/scripts/<app>/<id>/   this PC's data about the Script (`local_dir`): Operator
                                            Parameter files `sets/<key>.json`, the PC's default `sets.json`
                                            {default: "<scope>/<key>"} and run records `runs/` (runs.py). Outside
                                            the App Model, so a republish or an import never overwrites it
    <model_dir>/scripts/<id>/revisions/<n>.json   every saved version {revision, at, source, chat?, from?, script}
    <model_dir>/scripts/<id>/published.json   the publish pointer {revision, at}: what Operators see
    <model_dir>/scripts/<id>/chats/<cid>.json     its Script chats (chats.py)

One folder per Script. A `values.json` from before named sets becomes the Author set "Default" on first read.

Parameter files (named sets of values): `sets` lists both scopes, `author` and `operator`, with the default
marked (the PC's choice wins over the Author's); `save_set` creates, renames, changes values or makes it the
default; `delete_set`; `set_values(ref)` is a set's values (`ref` "<scope>/<key>", None = the default set).

Revisions: every `save` (an agent's draft, the user's save, a rollback) writes the next revision and makes it the
current draft (`script.json`). `rollback(n)` saves revision n's content again as a new revision, so nothing is lost.
`publish(n)` points at one revision; later drafts don't move the pointer. A Script saved before revisions existed
gets its old content as revision 1 on its next save.
Hand-written Python Scripts (`scripts/<group>/<name>.py`, store.py) stay as they are; a folder holding a
`script.json` is a step-list Script, anything else is not.

Interface: `list_scripts`, `get`, `save` (create when `sid` is None), `delete`, `save_values`, `values`,
`sets`, `save_set`, `delete_set`, `set_values`, `local_dir`,
`code` (the generated Python), `content` (a hash), `revisions`, `revision`, `compare`, `rollback`, `publish`, `published`. Every `sid` goes through `_dir`, which refuses anything but a plain id.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import shutil
import time
from pathlib import Path
from typing import Optional

from .. import script as SC
from .store import _read_json, _scripts_root, _write_json, locked, slug, studio_dir

FILE, VALUES, REVS, PUBLISHED = "script.json", "values.json", "revisions", "published.json"
SETS, SETS_INDEX = "sets", "sets.json"
SCOPES = ("author", "operator")
# The one shape of a Script id and a Parameter file key (also checked on import, studio/exchange.py).
KEY = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")


def valid_key(key) -> bool:
    """Is `key` a Script id / Parameter file key (lowercase letters, digits, dashes; safe as a folder name)?"""
    return bool(KEY.fullmatch(str(key or "")))


def _dir(a: dict, sid: str) -> Path:
    if not valid_key(sid):
        raise PermissionError(f"bad Script id {sid!r}")
    return _scripts_root(a) / sid


def _view(a: dict, sid: str) -> dict:
    d = _dir(a, sid)
    if not (d / FILE).is_file():
        raise KeyError(f"no Script {sid!r}")
    script = SC.opened(_read_json(d / FILE, {}))
    return {"id": sid, "kind": "steps", "script": script, "steps_text": SC.steps_text(script),
            "warnings": SC.warnings(script), "values": values(a, sid),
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
                    "description": s.get("description", ""),
                    "scope": "project" if s.get("project") else "general", "project": s.get("project")})
    return sorted(out, key=lambda x: (x["group"].lower(), x["title"].lower()))


def get(a: dict, sid: str) -> dict:
    return _view(a, sid)


@locked
def save(a: dict, script: dict, sid: Optional[str] = None, source: str = "user", chat: Optional[str] = None,
         **extra) -> dict:
    """Validate and write a Script as its next revision (`source`: agent, user, rollback; `chat` that made it).
    Without `sid` it is new: its id comes from the title, never reusing a folder."""
    script = SC.normalize({k: v for k, v in script.items() if k != "id"})
    SC.check_conditions(script)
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
    for name in (FILE, VALUES, PUBLISHED, SETS_INDEX):
        (d / name).unlink(missing_ok=True)
    shutil.rmtree(d / REVS, ignore_errors=True)
    shutil.rmtree(d / SETS, ignore_errors=True)
    if d.is_dir() and not any(d.iterdir()):
        d.rmdir()


def values(a: dict, sid: str) -> dict:
    """What the Script runs with when no set is chosen: its Parameters' defaults < the default Parameter file."""
    return SC.coerce(_read_json(_dir(a, sid) / FILE, {}), set_values(a, sid, None))


@locked
def save_values(a: dict, sid: str, vals: dict) -> dict:
    """Write the default Parameter file's values (the Author set "Default" when there is no default yet)."""
    _view(a, sid)
    cur = next((x for x in sets(a, sid) if x["default"]), None)
    if cur:
        save_set(a, sid, cur["scope"], values=vals, key=cur["id"])
    else:
        save_set(a, sid, "author", "Default", vals, default=True)
    return _view(a, sid)


# ------------------------------------------------------------------------------ Parameter files (named sets)

def local_dir(a: dict, sid: str) -> Path:
    """This PC's data about a Script (Operator sets, the PC's default set, run records), outside the App Model."""
    _dir(a, sid)
    return studio_dir() / "scripts" / slug(a["id"]) / sid


def _sets_dir(a: dict, sid: str, scope: str) -> Path:
    if scope not in SCOPES:
        raise ValueError(f"a Parameter file is {' or '.join(SCOPES)}, not {scope!r}")
    return (_dir(a, sid) if scope == "author" else local_dir(a, sid)) / SETS


def _migrate_values(a: dict, sid: str) -> None:
    """values.json (one Parameter file, before named sets) -> the Author set "Default", made the default."""
    d = _dir(a, sid)
    old = d / VALUES
    if old.is_file():
        if not (d / SETS / "default.json").exists():
            _write_json(d / SETS / "default.json", {"name": "Default", "values": _read_json(old, {})})
            if not _read_json(d / SETS_INDEX, {}).get("default"):
                _write_json(d / SETS_INDEX, {"default": "default"})
        old.unlink()


def _known(a: dict, sid: str, vals: dict) -> dict:
    """The values of a Parameter file, checked as `params create` checks them: a name the Script doesn't have, or a
    checkbox value that is neither true nor false, is refused (ValueError -> 400) and nothing is saved."""
    params = {p["name"]: p for p in _view(a, sid)["script"]["params"]}
    vals = vals or {}
    unknown = sorted(set(vals) - set(params))
    if unknown:
        raise ValueError(f"the Script has no Parameter {', '.join(unknown)}; it has: {', '.join(params) or 'none'}")
    wrong = SC.problems([params[k] for k in vals if params[k].get("kind") == "checkbox"], vals)
    if wrong:
        raise ValueError("; ".join(wrong.values()))
    return dict(vals)


def sets(a: dict, sid: str) -> list:
    """Both scopes' Parameter files {scope, id, name, values, default}: Author's first, then this PC's."""
    if not (_dir(a, sid) / FILE).is_file():
        raise KeyError(f"no Script {sid!r}")
    _migrate_values(a, sid)
    out = []
    for scope in SCOPES:
        for f in sorted(_sets_dir(a, sid, scope).glob("*.json")):
            rec = _read_json(f, {})
            out.append({"scope": scope, "id": f.stem, "name": rec.get("name") or f.stem,
                        "values": rec.get("values") or {}, "default": False})
    refs = {f"{x['scope']}/{x['id']}": x for x in out}
    mine = _read_json(local_dir(a, sid) / SETS_INDEX, {}).get("default")
    authors = _read_json(_dir(a, sid) / SETS_INDEX, {}).get("default")
    chosen = refs.get(mine) or refs.get(f"author/{authors}")
    if chosen:
        chosen["default"] = True
    return out


def set_values(a: dict, sid: str, ref: Optional[str]) -> dict:
    """The values of the set `ref` ("<scope>/<key>"), or of the default set when `ref` is empty ({} if none)."""
    all_ = sets(a, sid)
    if ref:
        hit = next((x for x in all_ if f"{x['scope']}/{x['id']}" == ref), None)
        if hit is None:
            raise KeyError(f"Script {sid!r} has no Parameter file {ref!r}")
        return dict(hit["values"])
    return dict(next((x["values"] for x in all_ if x["default"]), {}))


@locked
def save_set(a: dict, sid: str, scope: str, name: Optional[str] = None, values: Optional[dict] = None,
             default: Optional[bool] = None, key: Optional[str] = None, by: Optional[str] = None) -> dict:
    """Create a set (no `key`) or change one: rename, new values, make it the default. The default an Author picks
    ships with the Script; one picked `by` an Operator stays on this PC and wins."""
    d = _sets_dir(a, sid, scope)
    _view(a, sid)
    if key is None:
        if not (name or "").strip():
            raise ValueError("a Parameter file needs a name")
        base = slug(name)
        key, n = base, 2
        while (d / f"{key}.json").exists():
            key, n = f"{base}-{n}", n + 1
        rec = {"name": name.strip(), "values": {}}
    else:
        if not valid_key(key) or not (d / f"{key}.json").is_file():
            raise KeyError(f"no Parameter file {scope}/{key}")
        rec = _read_json(d / f"{key}.json", {})
    if name is not None and name.strip():
        rec["name"] = name.strip()
    if values is not None:
        rec["values"] = _known(a, sid, values)
    _write_json(d / f"{key}.json", rec)
    if default:
        by = by or scope
        if by == "author":
            if scope != "author":
                raise ValueError("the Author's default must be one of the Author's Parameter files")
            _write_json(_dir(a, sid) / SETS_INDEX, {"default": key})
        else:
            _write_json(local_dir(a, sid) / SETS_INDEX, {"default": f"{scope}/{key}"})
    return next(x for x in sets(a, sid) if x["scope"] == scope and x["id"] == key)


@locked
def delete_set(a: dict, sid: str, scope: str, key: str) -> None:
    f = _sets_dir(a, sid, scope) / f"{key}.json"
    if not valid_key(key) or not f.is_file():
        raise KeyError(f"no Parameter file {scope}/{key}")
    f.unlink()


def code(a: dict, sid: str) -> str:
    """The generated Python. It names the app's window and process (the Script's own win), as a run and an
    export do, so it attaches when run from a terminal."""
    script = SC.opened(_view(a, sid)["script"])
    script["app"] = {"window": a.get("window") or "", "process": a.get("process") or "",
                     **{k: v for k, v in script["app"].items() if v}}
    return SC.generate(script)


# ------------------------------------------------------------------------------ revisions

def _numbers(d: Path) -> list:
    return sorted(int(p.stem) for p in (d / REVS).glob("*.json") if p.stem.isdigit())


def _head(d: Path) -> Optional[int]:
    n = _numbers(d)
    return n[-1] if n else None


def _published(d: Path) -> Optional[int]:
    return _read_json(d / PUBLISHED, {}).get("revision")


@locked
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
    script = SC.opened(rec["script"])
    return {**rec, "script": script, "steps_text": SC.steps_text(script)}


def _lines(script: dict) -> list:
    """A Script as the lines a user compares, [(text, what it says in the JSON)]: title, Parameters, then its
    plain-language steps and the checks at its end."""
    ends = [{"do": "expect", **c} for c in script["postcondition"]]
    return ([(f"Title: {script['title']}", {})]
            + [(f"Parameter: {p['name']}" + (f" ({p['label']})" if p.get("label") else "") + f" = {p.get('default', '')}", p)
               for p in script["params"]]
            + list(zip(SC.steps_text(script), script["steps"] + ends, strict=True)))


def _changed(line: tuple, others: list) -> str:
    """The line's text; when the other revision has the same words for something else (a step keeps its "say" while its
    selector changes), also what differs."""
    text, item = line
    other = next((o for t, o in others if t == text), None)
    if other is None:
        return text
    what = [f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}"
            for k, v in item.items() if other.get(k) != v]
    return text + (f"  [{'; '.join(what)}]" if what else "")


def compare(a: dict, sid: str, x, y) -> dict:
    """Revision x against y (y defaults to the current draft) as {op: " " | "-" | "+", text} lines."""
    old = _lines(revision(a, sid, x)["script"])
    new = _lines(revision(a, sid, y)["script"] if y not in (None, "") else _view(a, sid)["script"])
    keys = [[(t, json.dumps(item, sort_keys=True)) for t, item in lines] for lines in (old, new)]
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=keys[0], b=keys[1], autojunk=False).get_opcodes():
        if op == "equal":
            out += [{"op": " ", "text": t} for t, _ in old[i1:i2]]
        else:
            out += [{"op": "-", "text": _changed(x, new[j1:j2])} for x in old[i1:i2]]
            out += [{"op": "+", "text": _changed(x, old[i1:i2])} for x in new[j1:j2]]
    return {"a": int(x), "b": int(y) if y not in (None, "") else _head(_dir(a, sid)), "diff": out}


def content(script: dict) -> str:
    """The same for two Scripts with the same content: what a run record proves something about (repair.py)."""
    return hashlib.sha256(json.dumps(SC.opened(script), sort_keys=True).encode()).hexdigest()


def rollback(a: dict, sid: str, n) -> dict:
    """Make revision n the current draft again, as a new revision (an agent's repair stays one)."""
    rev = _rev(a, sid, n)
    return save(a, rev["script"], sid, source="rollback", **{"from": int(n)},
                **({"repair": rev["repair"]} if rev.get("repair") else {}))


@locked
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
