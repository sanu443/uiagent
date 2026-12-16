"""Authoring support: "is there a verified Capability for this?" and targeted gap exploration.

`lookup` answers from the App Model alone (no app, no LLM). `fill_gap` runs only when lookup finds
nothing: an Exploration whose Goal is the missing Capability, limited to the nearest known area's
branch, then Practice. The result is written back, so the same lookup finds it next time.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from .appmodel import AppModel, models_dir
from .crawler import Budget

STOP = {"a", "an", "the", "to", "of", "in", "on", "and", "or", "for", "with", "into", "new", "my", "this", "that"}


def words(text: str) -> set:
    out = set()
    for w in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if w in STOP or len(w) < 2:
            continue
        out.add(w[:-1] if w.endswith("s") and len(w) > 3 else w)
    return out


def lookup(app: str, query: str, models: Optional[Path] = None, folder: Optional[Path] = None) -> dict:
    """Verified Capabilities matching `query`, best first; or none plus the nearest area/State. `folder`: as `explore()`."""
    model = AppModel.at(folder, app) if folder else AppModel(app, models or models_dir())
    q = words(query)
    found = []
    for cap in model.capabilities.values():
        if cap.get("status") != "verified":
            continue
        score = len(q & words(" ".join([cap["name"].replace("-", " "), cap.get("goal", "")])))
        if q and score * 3 >= len(q) * 2:                  # covers 2/3 of the query: one shared word is no match
            found.append((score, cap))
    found.sort(key=lambda x: -x[0])
    out = {"app": app, "query": query,
           "found": [{"name": c["name"], "goal": c.get("goal"), "params": c.get("params", {}),
                      "file": str(model.dir / "capabilities" / f"{c['name']}.json"),
                      "verified_on": c.get("verified_on")} for _, c in found]}
    if not found:
        out["nearest"] = nearest(model, q)
    return out


def nearest(model: AppModel, q: set) -> dict:
    best, best_score = None, 0
    for sid, st in model.graph["states"].items():
        card = model.knowledge["cards"].get(sid, {})
        score = len(q & words(" ".join([st.get("title", ""), card.get("purpose", ""), card.get("area", "")])))
        if score > best_score:
            best, best_score = sid, score
    if best is None:
        best_area = None
        for area, info in model.knowledge["areas"].items():
            score = len(q & words(area + " " + info.get("open_when", "") + " " + info.get("summary", "")))
            if score > best_score:
                best_area, best_score = area, score
        if best_area is not None:
            return {"area": best_area, "state": None, "title": None}
        return {"area": None, "state": model.graph.get("home"), "title": "main window"}
    return {"area": model.area_of_state(best), "state": best, "title": model.graph["states"][best]["title"]}


def fill_gap(app: str, query: str, backend, agent, *, sandbox=None, models: Optional[Path] = None,
             profile=None, budget: Optional[Budget] = None, retries: int = 2,
             folder: Optional[Path] = None) -> dict:
    """Lookup; if nothing is verified, explore just the gap's branch for Goal=query, then Practice."""
    from . import explore
    from .practice import practice
    first = lookup(app, query, models, folder)
    if first["found"]:
        return {"explored": False, **first}
    near = first["nearest"]
    scope = None
    if near.get("area"):
        area, branch = near["area"], near.get("state")

        def scope(item, m, _area=area, _branch=branch):
            st = m.graph["states"].get(item["state"], {})
            in_branch = _branch is not None and _branch in (st.get("dialog"), item["state"])
            return in_branch or m.area_of_item(item) == _area
    rep = explore(app, backend, agent=agent, models=models, profile=profile, goal=query, scope=scope,
                  budget=budget or Budget(actions=30), folder=folder)
    prac = practice(app, backend, agent, query, sandbox=sandbox, models=models, profile=profile, retries=retries,
                    folder=folder)
    return {"explored": True, "nearest": near, "exploration": rep, **prac,
            "found": lookup(app, query, models, folder)["found"]}
