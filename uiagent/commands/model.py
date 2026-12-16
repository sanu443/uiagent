"""An app's App Model (what Exploration and the agent learned): summary, pages, export, import."""
from __future__ import annotations

import io
import json
import os
import zipfile
from pathlib import Path

from . import Failed, Question


def register(group) -> None:
    c = group.command("show", show, "what is known: counts, Capabilities, pages, the folder")
    c.add_argument("app")
    c = group.command("page", page, "print one page (start with index.md; it routes to the others)")
    c.add_argument("app")
    c.add_argument("path", help="as `model show` lists it, e.g. areas/projects.md")
    c = group.command("export", export, "the whole App Model as one zip, with the app version")
    c.add_argument("app")
    c.add_argument("--out", metavar="FILE", help="default: APP-app-model.zip in the current folder")
    c.add_argument("--overwrite", action="store_true", help="replace the file if it exists")
    c = group.command("import", import_model, "merge an exported App Model into this one; the better-known item wins")
    c.add_argument("app")
    c.add_argument("file")


def _counts(status: dict) -> str:
    return ", ".join(f"{n} {name}" for name, n in status.items() if n) or "none"


def show(ctx, a) -> dict:
    m = ctx.api.get("/api/apps/{}/model", a.app)
    ctx.say(f"folder: {m['model_dir']}")
    if not (m["states"] or m["pages"] or m["capabilities"]):
        ctx.say(f"nothing known yet (uiagent explore plan {a.app})")
        return m
    ctx.say(f"States: {m['states']} ({_counts(m['state_status'])})\nTransitions: {m['transitions']}\n"
            f"Frontier: {m['frontier']} ({_counts(m['frontier_status'])})")
    for title, items in (("Capabilities", m["capabilities"]), ("Pages", m["pages"])):
        if items:
            ctx.say(f"{title}:")
            for x in items:
                ctx.say(f"  {x['path']:<48} {x['title']}{'  ' + x['status'] if x['status'] else ''}")
    return m


def page(ctx, a) -> dict:
    p = ctx.api.get("/api/apps/{}/page", a.app, query={"path": a.path})
    ctx.say(p["text"].rstrip("\n"))
    return p


def export(ctx, a) -> dict:
    out = Path(os.path.abspath(a.out or f"{a.app}-app-model.zip"))
    if out.exists() and not a.overwrite:
        raise Question(f"{out} exists", "--overwrite", file=str(out))
    data = ctx.api.download("/api/apps/{}/model/export", a.app)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        manifest = json.loads(z.read("manifest.json").decode("utf-8"))
    out.write_bytes(data)
    ctx.say(f"{out}\napp version {manifest['app_version']}")
    return {"file": str(out), "manifest": manifest}


def import_model(ctx, a) -> dict:
    try:
        data = Path(a.file).read_bytes()
    except OSError as e:
        raise Failed(f"cannot read {a.file}: {e.strerror}") from None
    r = ctx.api.upload("/api/apps/{}/model/import", a.app, data=data)
    ctx.say(f"app version {r['manifest'].get('app_version') or 'unknown'}: "
            f"{r['added']} added, {r['upgraded']} upgraded, {r['kept']} kept")
    return r
