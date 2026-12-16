"""Exploration: turns docs and clicks into an App Model (docs/app-model.md, GLOSSARY.md).

    from uiagent.explore import explore, Budget
    report = explore("eclipse", backend, agent=None, budget=Budget(actions=60), models=Path(...))

`backend` is any object with the Backend interface (explore/backend.py). `agent` is optional:
without one the run is a Survey (structure only, no LLM).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .appmodel import AppModel, models_dir
from .crawler import Budget, Crawler, Stop
from .seed import seed
from .practice import PracticeRefused, practice
from .lookup import fill_gap, lookup

__all__ = ["explore", "seed", "lookup", "fill_gap", "practice", "PracticeRefused", "Budget", "AppModel", "Stop", "load_profile"]


def load_profile(model: AppModel, profile) -> dict:
    """A profile dict, a path to one, or the App Model's own profile.json (or none)."""
    if isinstance(profile, dict):
        return profile
    p = Path(profile) if profile else model.dir / "profile.json"
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def explore(app: str, backend, *, agent=None, budget: Optional[Budget] = None, models: Optional[Path] = None,
            profile=None, goal: Optional[str] = None, scope=None, wait: float = 3.0, probe: bool = True,
            folder: Optional[Path] = None, skip=None, progress=None) -> dict:
    """Run Exploration on `app` through `backend` and update its App Model under `models` (or the App Model in
    `folder` itself, as Studio keeps one folder per app).

    `skip`: words; Frontier items whose label or window title contains one are pruned unclicked (a focused
    Exploration's skip list). `progress(event)` is called after each Frontier action with `{actions, budget,
    states, label, seconds}`; returning "stop" ends the run (`stopped: "cancelled"`).

    Continues from an existing App Model (known Transitions are not fired again). Returns the run
    report, which is also saved under runs/.
    """
    model = AppModel.at(folder, app) if folder else AppModel(app, models or models_dir())
    report = {"continued": model.exists}
    crawler = Crawler(model, backend, budget or Budget(), load_profile(model, profile), agent=agent, goal=goal,
                      scope=scope, wait=wait, probe=probe, skip=skip, progress=progress)
    report.update(crawler.run())
    try:   # the version the App Model was learned on; an App Model export records it
        model.graph["app_version"] = backend.app_version() or model.graph.get("app_version", "")
    except (AttributeError, OSError):
        pass
    model.save()
    report["app_model"] = str(model.dir)
    report["report_file"] = str(model.save_report(report))
    return report
