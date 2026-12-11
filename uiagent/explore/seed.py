"""Knowledge seed: the agent reads docs and writes the app index (purpose, areas, terms, Goals).

Everything from docs is marked `unverified`. Re-seeding adds to an existing App Model: items
already observed (`seen`, `described`, `verified`) keep their status and text.
"""
from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Optional

from .agent import check_seed
from .appmodel import OBSERVED, AppModel, models_dir

DOC_SUFFIXES = {".md", ".txt", ".rst", ".html", ".htm"}
MAX_CHARS = 60_000


def read_docs(location) -> str:
    p = Path(location)
    files = [p] if p.is_file() else sorted(f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in DOC_SUFFIXES)
    parts, total = [], 0
    for f in files:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if f.suffix.lower() in (".html", ".htm"):
            text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
            text = html.unescape(re.sub(r"<[^>]+>", " ", text))
            text = re.sub(r"[ \t]+", " ", text)
        chunk = f"=== {f.name}\n{text.strip()}\n"
        parts.append(chunk[: MAX_CHARS - total])
        total += len(parts[-1])
        if total >= MAX_CHARS:
            break
    return "\n".join(parts)


def seed(app: str, docs, agent, models: Optional[Path] = None) -> dict:
    """Seed (or extend) the App Model of `app` from the docs at `docs` (a file or folder)."""
    model = AppModel(app, models or models_dir())
    text = read_docs(docs)
    report = {"app": app, "docs_chars": len(text), "areas": 0, "terms": 0, "goals": 0, "tokens": 0, "error": None}
    try:
        ans = check_seed(agent.seed(app, text))
    except Exception as e:  # noqa: BLE001 - reported, nothing written
        report["error"] = str(e)
        return report
    report["tokens"] = int(ans.get("tokens") or 0)
    k = model.knowledge
    if ans.get("purpose") and not k.get("purpose"):
        k["purpose"] = ans["purpose"]
    for a in ans.get("areas", []):
        info = k["areas"].setdefault(a["name"], {"status": "unverified"})
        if not info.get("open_when"):
            info["open_when"] = a.get("open_when", "")
        info.setdefault("status", "unverified")
        report["areas"] += 1
    for t in ans.get("terms", []):
        info = k["terms"].setdefault(t["term"], {"status": "unverified"})
        if info.get("status") not in OBSERVED:
            info["meaning"] = t.get("meaning", "")
        report["terms"] += 1
    for goal in ans.get("goals", []):
        k["goals"].setdefault(goal, {"status": "unverified"})
        report["goals"] += 1
    model.save()
    report["app_model"] = str(model.dir)
    return report
