"""App Model exchange: export a whole App Model to one zip, import one by merging it into the local App Model.

    export_model(folder, dest, installed_version="") -> manifest
    import_model(folder, src) -> report

The zip holds the stores only (`graph.json`, `knowledge.json`, `capabilities/*.json`), the hand-written
`profile.json` and the `online/` subtree when present, plus `manifest.json`:
`{format, format_version, app, app_version, exported}`. `app_version` is the version the App Model was
learned on (graph.json's `app_version`, written by `explore()`), else the newest verified Capability's
`verified_on.app_version`, else `installed_version` from the caller (Studio: the exe's file version).
Markdown pages, run reports and Scripts are not exported: the pages are re-rendered on import, Scripts
export on their own.

Import merges item by item (States with their Screen cards, Transitions, Frontier items, areas, terms,
Goals, Capabilities, online research topics and sources): an item missing locally is added; an item both sides have is replaced only when the
imported one has a higher Knowledge status (RANK), so a verified item is never downgraded. Ties keep the
local item. The `online/` pages are rendered from knowledge.json's `online` store (explore/online.py), so they
follow its merge; an `online/` file the store doesn't render, and `profile.json`, are added only where the local one
is missing. Member names
are checked before anything is written: an absolute, drive or `..` path rejects the whole file.
"""
from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path, PurePosixPath

from .appmodel import AppModel, _dump, _write, slug

FORMAT = "uiagent-app-model"
FORMAT_VERSION = 1
MAX_BYTES = 256 * 1024 * 1024        # uncompressed; a bigger file is refused (zip bomb)

# Knowledge status order (GLOSSARY.md): pruned and unverified know more than unknown, less than seen.
RANK = {"unknown": 0, "pruned": 1, "unverified": 1, "seen": 2, "described": 3, "verified": 4}


def rank(item: dict) -> int:
    return RANK.get((item or {}).get("status") or "unknown", 0)


def app_version(model: AppModel, installed_version: str = "") -> str:
    """The version the App Model was learned on (see the module docstring)."""
    if model.graph.get("app_version"):
        return model.graph["app_version"]
    caps = sorted((c for c in model.capabilities.values() if c.get("status") == "verified"),
                  key=lambda c: (c.get("verified_on") or {}).get("date", ""))
    for c in reversed(caps):
        if (c.get("verified_on") or {}).get("app_version"):
            return c["verified_on"]["app_version"]
    return installed_version or "unknown"


# ---------------------------------------------------------------- export

def export_model(folder, dest, installed_version: str = "") -> dict:
    """Write the App Model in `folder` to the zip `dest` (a path or a binary file object). Returns the manifest."""
    folder = Path(folder)
    model = AppModel.at(folder)
    if not model.exists:
        raise FileNotFoundError(f"no App Model in {folder}")
    manifest = {"format": FORMAT, "format_version": FORMAT_VERSION, "app": model.app,
                "app_version": app_version(model, installed_version), "exported": time.strftime("%Y-%m-%d")}
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", _dump(manifest))
        z.writestr("graph.json", _dump(model.graph))
        z.writestr("knowledge.json", _dump(model.knowledge))
        for cap in model.capabilities.values():
            z.writestr(f"capabilities/{slug(cap['name'])}.json", _dump(cap))
        if (folder / "profile.json").is_file():
            z.write(folder / "profile.json", "profile.json")
        online = folder / "online"
        if online.is_dir():
            for p in sorted(online.rglob("*")):
                if p.is_file():
                    z.write(p, p.relative_to(folder).as_posix())
    return manifest


def export_bytes(folder, installed_version: str = "") -> tuple:
    """(zip bytes, manifest), for an HTTP download."""
    buf = io.BytesIO()
    manifest = export_model(folder, buf, installed_version)
    return buf.getvalue(), manifest


# ---------------------------------------------------------------- import

def _safe_name(name: str) -> bool:
    p = PurePosixPath(name)
    return bool(name) and "\\" not in name and ":" not in name and not p.is_absolute() \
        and all(part not in ("", ".", "..") for part in p.parts)


def _read_zip(src) -> dict:
    """{member name: bytes}; refuses unsafe names, a missing manifest and oversize files."""
    if isinstance(src, (bytes, bytearray)):
        src = io.BytesIO(src)
    try:
        z = zipfile.ZipFile(src)
    except zipfile.BadZipFile:
        raise ValueError("not an App Model export (not a zip file)")
    with z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        bad = [i.filename for i in infos if not _safe_name(i.filename)]
        if bad:
            raise ValueError(f"unsafe path in App Model export: {bad[0]}")
        if sum(i.file_size for i in infos) > MAX_BYTES:
            raise ValueError("App Model export too large")
        files = {i.filename: z.read(i) for i in infos}
    try:
        manifest = json.loads(files.get("manifest.json", b"{}").decode("utf-8"))
    except ValueError:
        manifest = {}
    if manifest.get("format") != FORMAT:
        raise ValueError("not an App Model export (no uiagent manifest)")
    return files


def _json(files: dict, name: str, default):
    try:
        v = json.loads(files[name].decode("utf-8"))
        return v if isinstance(v, type(default)) else default
    except (KeyError, ValueError):
        return default


class _Count:
    def __init__(self):
        self.added = self.upgraded = self.kept = 0

    def merge(self, local: dict, key, theirs: dict) -> bool:
        """Put `theirs` at `local[key]` when it is new or knows more. True when it was taken."""
        mine = local.get(key)
        if mine is None:
            self.added += 1
        elif rank(theirs) > rank(mine):
            self.upgraded += 1
        else:
            self.kept += 1
            return False
        local[key] = theirs
        return True


def import_model(folder, src) -> dict:
    """Merge the export `src` (path, file object or bytes) into the App Model in `folder` (created if
    missing), then re-render its Markdown tree. Returns `{manifest, added, upgraded, kept}`."""
    folder = Path(folder)
    files = _read_zip(src)
    manifest = _json(files, "manifest.json", {})
    model = AppModel.at(folder, manifest.get("app"))
    g, k = model.graph, model.knowledge
    tg, tk = _json(files, "graph.json", {}), _json(files, "knowledge.json", {})
    n = _Count()

    for sid, st in (tg.get("states") or {}).items():
        card = (tk.get("cards") or {}).get(sid)
        if n.merge(g["states"], sid, st):
            if card is not None:
                k["cards"][sid] = card
            else:
                k["cards"].pop(sid, None)
        elif card is not None and sid not in k["cards"]:
            k["cards"][sid] = card
    for sid, card in (tk.get("cards") or {}).items():       # cards of States the graph doesn't hold
        if sid not in g["states"] and sid not in k["cards"]:
            k["cards"][sid] = card
    trans = {t.get("id"): t for t in g["transitions"]}
    for t in tg.get("transitions") or []:
        n.merge(trans, t.get("id"), t)
    g["transitions"] = list(trans.values())
    for fid, it in (tg.get("frontier") or {}).items():
        n.merge(g["frontier"], fid, it)
    for key in ("skipped", "stuck"):
        seen = {json.dumps(x, sort_keys=True) for x in g[key]}
        g[key] += [x for x in tg.get(key) or [] if json.dumps(x, sort_keys=True) not in seen]
    for key, v in tg.items():
        if key not in g or (key != "app" and not g[key] and v):
            g[key] = v
    for key in ("areas", "terms", "goals"):
        for name, info in (tk.get(key) or {}).items():
            n.merge(k[key], name, info)
    for key in ("topics", "sources"):                        # online research (explore/online.py)
        for name, info in ((tk.get("online") or {}).get(key) or {}).items():
            n.merge(k.setdefault("online", {}).setdefault(key, {}), name, info)
    for key, v in tk.items():
        if key not in k or (key == "purpose" and not k[key] and v):
            k[key] = v
    for name, data in files.items():
        if name.startswith("capabilities/") and name.endswith(".json") and name.count("/") == 1:
            cap = _json(files, name, {})
            if cap.get("name"):
                n.merge(model.capabilities, cap["name"], cap)

    for name, data in files.items():                          # added only where missing locally
        if name == "profile.json" or name.startswith("online/"):
            p = folder / name
            if folder.resolve() not in p.resolve().parents:
                raise ValueError(f"unsafe path in App Model export: {name}")
            if not p.exists():
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
    model.save()
    return {"manifest": manifest, "added": n.added, "upgraded": n.upgraded, "kept": n.kept}
