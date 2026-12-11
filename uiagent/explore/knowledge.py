"""Knowledge writers: what an agent learns in a chat, written into the App Model as structured entries (ticket 13).

The uiagent MCP tools `ui_note_screen`, `ui_note_capability`, `ui_note_online` and `ui_note_project` call these.
Each takes an entry, validates it, stores it in the App Model's own stores and re-renders the Markdown tree, so
what the agent writes looks exactly like Exploration's output. The agent names things; it never gives a path:
names become slugs inside the App Model folder, and nothing else is written (no general file write).

| Writer | Store | Knowledge status |
|---|---|---|
| `note_screen` | knowledge.json `cards[<sid>]` of a State the crawler recorded (never a new State) | the State becomes `described` |
| `note_capability` | `capabilities/<name>.json`, `source: "chat"` | `described` (only Practice makes one `verified`) |
| `note_online` | knowledge.json `online` (explore/online.py) | `unverified` |
| `note_project` | `projects/<project>/profile.json`, rendered to `profile.md`, linked from the app index | `seen` (observed in the live app; a cache, runs read live values) |

A Project profile is also written by the read-only Project Exploration (`explore/project_explore.py`, through
`save_explored`): its entries carry `"by": "exploration"` and the `source` selector they were read from, and each
Exploration replaces the previous one's entries (the agent's, `"by": "chat"`, stay). It never creates an App Model:
the profile sits beside it in `projects/`, and the app index is re-rendered only when an App Model exists.
"""
from __future__ import annotations

import time
from pathlib import Path

from . import online
from .agent import check_capability
from .appmodel import _dump, _load, _write, slug

TEXT = 600


def _clip(x, n: int = TEXT) -> str:
    return " ".join(str(x or "").split())[:n]


def _strs(xs, n: int = TEXT) -> list:
    return [_clip(x, n) for x in (xs or []) if isinstance(x, str) and x.strip()][:30]


def find_state(model, screen: str):
    """The State id named by `screen`: an id, a Screen card name (`new-project-ab12cd`) or a window title."""
    states = model.graph["states"]
    if screen in states:
        return screen
    for sid, st in states.items():
        if screen in (model.state_name(sid), st.get("title")):
            return sid
    low = screen.strip().lower()
    return next((sid for sid, st in states.items() if (st.get("title") or "").lower() == low), None)


def note_screen(model, screen: str, purpose: str = "", area: str = "", fields=None, constraints=None,
                danger=None) -> dict:
    sid = find_state(model, screen or "")
    if sid is None:
        known = ", ".join(sorted({s.get("title", "?") for s in model.graph["states"].values()})[:15])
        raise LookupError(f"screen {screen!r} is not in the App Model (the crawler never recorded it); explore it "
                          f"first (ask the user for an Exploration). Known screens: {known}")
    old = model.knowledge["cards"].get(sid, {})
    model.knowledge["cards"][sid] = {
        "purpose": _clip(purpose) or old.get("purpose", ""),
        "area": model.area_name(_clip(area, 80) or old.get("area") or ""),
        "fields": [{"name": _clip(f.get("name"), 120), "meaning": _clip(f.get("meaning"))}
                   for f in (fields or []) if isinstance(f, dict) and f.get("name")] or old.get("fields", []),
        "constraints": _strs(constraints) or old.get("constraints", []),
        "danger": _strs(danger) if danger is not None else old.get("danger", []),
        "updated": time.strftime("%Y-%m-%d"), "source": "chat"}
    st = model.graph["states"][sid]
    if st.get("status") in (None, "unknown", "seen"):
        st["status"] = "described"
    model.save()
    return {"screen": st.get("title"), "card": f"screens/{model.state_name(sid)}.md", "status": st["status"]}


def note_capability(model, cap: dict) -> dict:
    cap = check_capability(dict(cap or {}))
    name = slug(cap["name"])
    old = model.capabilities.get(name) or model.capabilities.get(cap["name"])
    if old and old.get("status") == "verified":
        raise ValueError(f"Capability {name!r} is verified (it passed in a Sandbox); a chat can't overwrite it. "
                         "Use another name for a variant.")
    keep = ("goal", "area", "params", "preconditions", "steps", "postcondition", "description")
    entry = {k: cap[k] for k in keep if k in cap}
    entry.update(name=name, area=model.area_name(_clip(cap.get("area"), 80) or "Unsorted"), status="described",
                 source="chat", updated=time.strftime("%Y-%m-%d"))
    model.capabilities.pop(cap["name"], None)
    model.capabilities[name] = entry
    model.save()
    return {"capability": name, "file": f"capabilities/{name}.json", "status": "described",
            "note": "described, not verified: ui_learn (Practice in a Sandbox) verifies it"}


def note_online(model, topic: str, summary: str = "", sources=None) -> dict:
    counts = online.add(model, {"topics": [{"name": topic, "summary": summary, "sources": sources or []}]})
    model.save()
    return {**counts, "page": f"online/topics/{slug(topic)}.md", "status": "unverified"}


# ------------------------------------------------------------------------------------------ Project profiles

def _project_file(model, project: str):
    return model.dir / "projects" / slug(project) / "profile.json"


def _merge(prof: dict, entries, by: str) -> int:
    items = prof.setdefault("entries", {})
    n = 0
    for e in entries or []:
        if not isinstance(e, dict) or not str(e.get("name") or "").strip():
            continue
        value = e.get("value")
        value = [_clip(v, 200) for v in value][:200] if isinstance(value, list) else _clip(value)
        items[_clip(e["name"], 120)] = {"kind": _clip(e.get("kind") or "text", 30), "value": value,
                                        "meaning": _clip(e.get("meaning")), "status": "seen", "by": by,
                                        **({"source": _clip(e["source"])} if e.get("source") else {}),
                                        "updated": time.strftime("%Y-%m-%d")}
        n += 1
    return n


def note_project(model, project: str, entries) -> dict:
    if not str(project or "").strip():
        raise ValueError("a Project profile entry needs the Project's name")
    p = _project_file(model, project)
    prof = _load(p, {}) or {}
    prof.setdefault("project", _clip(project, 120))
    n = _merge(prof, entries, "chat")
    _write(p, _dump(prof))
    model.save()
    return {"project": prof["project"], "entries": n, "page": f"projects/{slug(project)}/profile.md", "status": "seen"}


def read_profile(folder, project: str) -> dict:
    """A Project's profile {project, explored?, entries {name: entry}}; empty entries when there is none."""
    prof = _load(Path(folder) / "projects" / slug(project) / "profile.json", {}) or {}
    return {"project": prof.get("project") or project, **prof, "entries": prof.get("entries") or {}}


def save_explored(folder, project: str, entries) -> dict:
    """A Project Exploration's findings: they replace the last Exploration's entries; the agent's stay."""
    from .appmodel import AppModel
    folder = Path(folder)
    p = folder / "projects" / slug(project) / "profile.json"
    prof = _load(p, {}) or {}
    prof["project"] = _clip(project, 120)
    prof["entries"] = {k: e for k, e in (prof.get("entries") or {}).items() if e.get("by") != "exploration"}
    prof["explored"] = time.strftime("%Y-%m-%d %H:%M")
    n = _merge(prof, entries, "exploration")
    _write(p, _dump(prof))
    _render_profile(folder, slug(project), prof)
    model = AppModel.at(folder)
    if model.exists:
        model.render()                    # the app index links the profile
    return {"project": prof["project"], "entries": n, "page": f"projects/{slug(project)}/profile.md"}


def profiles(model) -> list:
    out = []
    for f in sorted((model.dir / "projects").glob("*/profile.json")):
        prof = _load(f, None)
        if isinstance(prof, dict):
            out.append((f.parent.name, prof))
    return out


def _render_profile(folder, key: str, prof: dict) -> None:
    lines = [f"# Project profile: {prof.get('project', key)}", "", "[← app index](../../index.md)", "",
             "What was observed in this Project (a cache: Scripts read live values before acting)."
             + (f" Last read-only Project Exploration: {prof['explored']}." if prof.get("explored") else ""), "",
             "| Item | Kind | Value | Meaning | Status |", "|---|---|---|---|---|"]
    for name, e in prof.get("entries", {}).items():
        v = ", ".join(e["value"]) if isinstance(e.get("value"), list) else (e.get("value") or "")
        lines.append(f"| {name} | {e.get('kind', '')} | {v} | {e.get('meaning') or '—'} | `{e.get('status', 'seen')}` |")
    _write(Path(folder) / "projects" / key / "profile.md", "\n".join(lines) + "\n")


def render_projects(model) -> None:
    for key, prof in profiles(model):
        _render_profile(model.dir, key, prof)


def index_lines(model) -> list:
    items = profiles(model)
    if not items:
        return []
    return ["", "## Project profiles", ""] + [f"- [{prof.get('project', key)}](projects/{key}/profile.md)"
                                             for key, prof in items]
