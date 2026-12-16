"""The App Model of one application: stores, and the Markdown tree rendered from them.

Layout (per app, outside the code; see docs/app-model.md):

    <models>/<app>/
      index.md               app index: purpose, areas (routing table), terms, Goals. Routes only
      areas/<area>.md        area guide: its Screen cards, Capabilities, Frontier
      screens/<state>.md     Screen card: meaning of one State, measured fields
      capabilities/<name>.json  Capability: machine-readable steps (the runner reads these)
      graph.json             structural graph: States, Transitions, Frontier. Crawler-written only
      knowledge.json         agent-written meaning: app purpose, areas, terms, Goals, Screen cards
      runs/<time>.json       run reports

One fact lives in one store (graph.json, knowledge.json or a capability file). The .md pages are
views, rendered on every save; they link by stable name and never copy steps.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Optional

STATUSES = ("unknown", "seen", "described", "verified", "pruned", "unverified")
OBSERVED = {"seen", "described", "verified"}


def models_dir() -> Path:
    env = os.environ.get("UIAGENT_MODEL_DIR")
    if env:
        return Path(env)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "uiagent" / "models"


def slug(s: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", s.replace("&", "")).strip("-").lower()
    return s[:60] or "x"


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default   # missing or broken: rebuilt, never fatal


def _write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, p)


def _dump(obj) -> str:
    return json.dumps(obj, indent=1, ensure_ascii=False)


def _complete(graph: dict) -> None:
    """Fill in what the crawler always writes and a hand-written graph.json may lack (the Eclipse sample, and what was
    exported from it), so rendering and Exploration can read every item. A Frontier item that doesn't say where
    it is gets a State that doesn't exist: Exploration finds it unreachable and never acts on it."""
    for sid, st in graph["states"].items():
        for k, v in (("title", sid), ("titles", []), ("via", []), ("dialog", sid), ("depth", 1), ("seen", 0)):
            st.setdefault(k, v)
    for n, (iid, it) in enumerate(graph["frontier"].items()):
        for k, v in (("id", iid), ("state", ""), ("kind", "button"), ("label", iid), ("role", ""), ("depth", 1),
                     ("order", n), ("status", "unknown")):
            it.setdefault(k, v)


class AppModel:
    def __init__(self, app: str, root: Optional[Path] = None, *, folder: Optional[Path] = None):
        """`<root>/<slug(app)>`, or the App Model in `folder` itself (Studio's per-app model_dir)."""
        self.app = app
        self.dir = Path(folder) if folder else Path(root or models_dir()) / slug(app)
        self.graph = _load(self.dir / "graph.json", {})
        self.graph.setdefault("app", app)
        for k, v in (("states", {}), ("transitions", []), ("frontier", {}), ("skipped", []), ("stuck", [])):
            self.graph.setdefault(k, v)
        _complete(self.graph)
        self.knowledge = _load(self.dir / "knowledge.json", {})
        for k, v in (("purpose", ""), ("areas", {}), ("terms", {}), ("goals", {}), ("cards", {})):
            self.knowledge.setdefault(k, v)
        self.capabilities = {}
        for f in sorted((self.dir / "capabilities").glob("*.json")):
            cap = _load(f, None)
            if isinstance(cap, dict) and cap.get("name"):
                self.capabilities[cap["name"]] = cap

    @classmethod
    def at(cls, folder, app: Optional[str] = None) -> "AppModel":
        """The App Model stored in `folder`; its app name from graph.json, else `app`, else the folder name."""
        folder = Path(folder)
        name = _load(folder / "graph.json", {}).get("app") or app or folder.name
        return cls(name, folder=folder)

    @property
    def exists(self) -> bool:
        return (self.dir / "graph.json").exists() or (self.dir / "knowledge.json").exists()

    # ------------------------------------------------------------ structure
    def state_name(self, sid: str) -> str:
        """Stable, readable name of a State: page title plus a short fingerprint."""
        s = self.graph["states"].get(sid, {})
        return f'{slug(s.get("title") or "state")}-{sid.split(":")[-1][:6]}'

    def transition_name(self, t: dict) -> str:
        frm = self.graph["states"].get(t["from"], {}).get("title", "?")
        return f'{frm} › {action_text(t["action"])}'

    def has_card(self, sid: str) -> bool:
        """A Screen card is rendered for a described State, or one with measured fields."""
        return sid in self.knowledge["cards"] or bool(self.graph["states"].get(sid, {}).get("fields"))

    def area_of_state(self, sid: str) -> str:
        return self.knowledge["cards"].get(sid, {}).get("area") or "Unsorted"

    def area_of_item(self, item: dict) -> str:
        return item.get("area") or self.area_of_state(item["state"])

    def areas(self) -> list:
        names = list(self.knowledge["areas"])
        for sid in self.graph["states"]:
            if self.has_card(sid):
                names.append(self.area_of_state(sid))
        for it in self.graph["frontier"].values():
            if it["status"] == "pruned":
                names.append(self.area_of_item(it))
        for c in self.capabilities.values():
            names.append(c.get("area") or "Unsorted")
        return list(dict.fromkeys(names))

    def known_areas(self) -> list:
        """The areas so far (seeded or described), for the agent to reuse: `[{name, about}]`."""
        k = self.knowledge["areas"]
        return [{"name": a, "about": k.get(a, {}).get("summary") or k.get(a, {}).get("open_when", "")}
                for a in self.areas() if a != "Unsorted"]

    def area_name(self, name: str) -> str:
        """The known area `name` refers to: one whose page slug is the same ("Project creation" is
        "Project Creation"), else `name` itself. Two spellings of one area would share one page."""
        if not name:
            return "Unsorted"
        want = slug(name)
        known = list(self.knowledge["areas"]) + [c.get("area") for c in self.knowledge["cards"].values()] \
            + [c.get("area") for c in self.capabilities.values()]
        return next((a for a in known if a and slug(a) == want), name)

    # ------------------------------------------------------------ meaning
    def apply_describe(self, sids: list, ans: dict) -> int:
        """Write a Describe answer: cards for the Episode's States only, area summaries. Returns
        how many States became `described`."""
        n = 0
        for c in ans.get("cards", []):
            sid = c["state"]
            if sid not in sids or sid not in self.graph["states"]:
                continue   # an answer about a State the Episode didn't show is not trusted
            self.knowledge["cards"][sid] = {
                "purpose": c.get("purpose", ""), "area": self.area_name(c.get("area")),
                "fields": [{"name": f["name"], "meaning": f.get("meaning", "")} for f in c.get("fields", [])],
                "constraints": list(c.get("constraints", [])), "danger": list(c.get("danger", [])),
                "updated": time.strftime("%Y-%m-%d")}
            st = self.graph["states"][sid]
            if st.get("status") in (None, "unknown", "seen"):
                st["status"] = "described"
                n += 1
        for a in ans.get("areas", []):
            info = self.knowledge["areas"].setdefault(self.area_name(a["name"]), {})
            if a.get("summary"):
                info["summary"] = a["summary"]
            if info.get("status") in (None, "unverified"):
                info["status"] = "described"
        return n

    # ------------------------------------------------------------ storage
    def save(self) -> None:
        _complete(self.graph)               # an import may have added items to it
        self.dir.mkdir(parents=True, exist_ok=True)
        _write(self.dir / "graph.json", _dump(self.graph))
        _write(self.dir / "knowledge.json", _dump(self.knowledge))
        for cap in self.capabilities.values():
            _write(self.dir / "capabilities" / f"{slug(cap['name'])}.json", _dump(cap))
        self.render()

    def save_report(self, report: dict) -> Path:
        p = self.dir / "runs" / (time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}.json")
        _write(p, _dump(report))
        return p

    # ------------------------------------------------------------ rendering
    def render(self) -> None:
        _write(self.dir / "index.md", self.render_index())
        want = set()
        for area in self.areas():
            p = self.dir / "areas" / f"{slug(area)}.md"
            want.add(p.name)
            _write(p, self.render_area(area))
        for old in (self.dir / "areas").glob("*.md"):
            if old.name not in want:
                old.unlink()
        for sid in self.graph["states"]:
            if self.has_card(sid):
                _write(self.dir / "screens" / f"{self.state_name(sid)}.md", self.render_card(sid))
        from . import knowledge, online
        online.render(self)              # online/: web research (explore/online.py)
        knowledge.render_projects(self)  # projects/<p>/profile.md: Project profiles (explore/knowledge.py)

    def render_index(self) -> str:
        k, g = self.knowledge, self.graph
        out = [f"# App Model: {self.app}", ""]
        out.append(f"Purpose: {k['purpose'] or 'not known yet (seed from docs, or Describe)'}")
        out += ["", "Read only the area your task needs. Statuses: unknown → seen → described → verified;"
                " `unverified` = from docs, never observed; `pruned` = skipped for a Goal.", ""]
        out += ["## Areas", ""]
        areas = self.areas()
        if areas:
            out += ["| Area | Open when the task is … | Status |", "|---|---|---|"]
            for a in areas:
                info = k["areas"].get(a, {})
                out.append(f"| [{a}](areas/{slug(a)}.md) | {info.get('open_when') or '—'} | {info.get('status', 'seen')} |")
        else:
            out.append("No areas yet: seed from docs, or run Exploration with an agent (Describe).")
        if k["terms"]:
            out += ["", "## Terms of the app", ""]
            for term, info in k["terms"].items():
                out.append(f"- **{term}**: {info.get('meaning', '')} `{info.get('status', 'unverified')}`")
        if k["goals"]:
            out += ["", "## Goals", ""]
            for goal, info in k["goals"].items():
                out.append(f"- {goal} `{info.get('status', 'unverified')}`")
        from . import knowledge, online
        out += online.index_lines(self) + knowledge.index_lines(self)   # online research, Project profiles
        caps = [c for c in self.capabilities.values() if c.get("status") == "verified"]
        out += ["", "## Layers", "",
                f"- Structural graph: [graph.json](graph.json), {len(g['states'])} States, "
                f"{len(g['transitions'])} Transitions, "
                f"{sum(1 for i in g['frontier'].values() if i['status'] == 'unknown')} open Frontier items. Crawler-written only.",
                f"- Capabilities: {len(self.capabilities)} ({len(caps)} verified), listed in their area guide.",
                "- Run reports: runs/."]
        return "\n".join(out) + "\n"

    def render_area(self, area: str) -> str:
        k, g = self.knowledge, self.graph
        info = k["areas"].get(area, {})
        out = [f"# Area: {area}", "", f"[← index](../index.md)", ""]
        if info.get("open_when"):
            out += [f"Open when the task is: {info['open_when']} `{info.get('status', 'unverified')}`", ""]
        if info.get("summary"):
            out += [info["summary"], ""]
        out += ["## Screens", ""]
        sids = [s for s in g["states"] if self.has_card(s) and self.area_of_state(s) == area]
        for sid in sids:
            card = k["cards"].get(sid, {})
            out.append(f"- [{g['states'][sid]['title']}](../screens/{self.state_name(sid)}.md): "
                       f"{card.get('purpose', '')} `{g['states'][sid].get('status')}`")
        if not sids:
            out.append("None described yet.")
        out += ["", "## Capabilities", ""]
        caps = [c for c in self.capabilities.values() if (c.get("area") or "Unsorted") == area]
        for c in caps:
            out.append(f"- [{c['name']}](../capabilities/{slug(c['name'])}.json): {c.get('goal', '')} `{c.get('status')}`")
        if not caps:
            out.append("None yet.")
        out += ["", "## Frontier", ""]
        items = [i for i in g["frontier"].values()
                 if self.area_of_item(i) == area and i["status"] in ("unknown", "pruned")]
        for i in items:
            extra = f" ({i.get('reason')}; Goal: {i.get('goal') or '—'})" if i["status"] == "pruned" else ""
            out.append(f"- {i['kind']} `{i['label']}` in {g['states'].get(i['state'], {}).get('title', '?')}: "
                       f"`{i['status']}`{extra}")
        if not items:
            out.append("Nothing open.")
        return "\n".join(out) + "\n"

    def render_card(self, sid: str) -> str:
        st = self.graph["states"][sid]
        card = self.knowledge["cards"].get(sid, {})
        area = self.area_of_state(sid)
        out = [f"# Screen: {st['title']}", "",
               f"[← area {area}](../areas/{slug(area)}.md) · State `{sid}` in [graph.json](../graph.json) · "
               f"status `{st.get('status')}`", ""]
        if card.get("purpose"):
            out += [f"Purpose: {card['purpose']}", ""]
        via = st.get("via") or []
        names = [self.transition_name(t) for t in self._transitions(via)]
        out += ["## How to reach it", "", ("Transitions: " + " → ".join(f"`{n}`" for n in names)) if names
                else "It is the main window." if sid == self.graph.get("home") else "Not known.", ""]
        out += ["## Fields", ""]
        meanings = {f.get("name"): f for f in card.get("fields", [])}
        measured = st.get("fields", {})
        names_ = list(dict.fromkeys(list(meanings) + list(measured)))
        if names_:
            out += ["| Field | Meaning | Required (measured) | Accepted | Rejected (error) |", "|---|---|---|---|---|"]
            for n in names_:
                m = measured.get(n, {})
                req = {True: "yes", False: "no"}.get(m.get("required"), "not measured")
                acc = ", ".join(f"`{v}`" for v in m.get("accepted", [])) or "—"
                rej = "; ".join(f"`{r['value']}` ({r['error']})" for r in m.get("rejected", [])) or "—"
                out.append(f"| {n} | {meanings.get(n, {}).get('meaning', '—')} | {req} | {acc} | {rej} |")
        else:
            out.append("None recorded.")
        for key, title in (("constraints", "Constraints"), ("danger", "Dangerous controls")):
            if card.get(key):
                out += ["", f"## {title}", ""] + [f"- {x}" for x in card[key]]
        caps = [c for c in self.capabilities.values() if sid in c.get("screens", [])]
        if caps:
            out += ["", "## Capabilities using it", ""]
            out += [f"- [{c['name']}](../capabilities/{slug(c['name'])}.json) `{c.get('status')}`" for c in caps]
        return "\n".join(out) + "\n"

    def _transitions(self, ids: list) -> list:
        by = {t["id"]: t for t in self.graph["transitions"]}
        return [by[i] for i in ids if i in by]


def action_text(a: dict) -> str:
    if a.get("do") == "menu":
        return f"menu {a.get('path')}"
    if a.get("do") == "path":                       # a main-window path (ribbon: "Insert > Table")
        return f"path {a.get('path')}"
    s = f"{a.get('do')} {a.get('role', '')} \"{a.get('label', '')}\"".replace("  ", " ")
    if a.get("value") not in (None, ""):
        s += f" = {a['value']!r}"
    return s
