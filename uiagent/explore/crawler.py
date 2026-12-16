"""The deterministic crawler: walks the Frontier and writes the structural graph.

Order (cheap and safe first): menu items → read-only dialog content (tabs, tree pages) →
dialogs opened by "..." buttons → inputs → Next. Each Frontier item is reached by replaying the
Transitions that first led to its State, acted on, observed until the tree settles, and recorded.
Dialogs are always dismissed with Cancel/Close/No or the window's own close, never OK.

Safety (Survey mode): a deny list, a never-press list (OK, Finish, Apply …), system dialogs
(file pickers …) are closed untouched, and a dialog that won't close stops the run.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Optional

from ..model import Node
from .agent import check_describe, check_triage
from .appmodel import AppModel, action_text
from .backend import (answered_snapshot, controls_summary, find_control, fingerprint, interactive, is_transient, label_of,
                      own_controls, window_title)

# what writes to a device (ECU-flashing tools such as vFlash, ticket 12 of http-api): never pressed by a Survey, and
# asked for even in a Studio chat's Sandbox (explore/gate.py `Gate.dangerous`)
DEVICE = re.compile(r"flash|program|download|upload|erase|\bwrite|burn|unlock|calibrat", re.I)
DENY = re.compile(r"delete|remove|exit|quit|restart|switch workspace|install|update|upgrade|clean|build|"
                  r"\brun\b|debug|launch|profile|refactor|rename|move|format|commit|push|send|submit|"
                  r"print|save|revert|reset|restore|apply|finish|discard|terminate|kill|perform|marketplace|"
                  r"log ?out|sign ?out|shut ?down|check for|software|license|register|import|export|"
                  r"close all|replace|" + DEVICE.pattern, re.I)
NEVER_IN_SURVEY = re.compile(r"^(ok|finish|apply|apply and close|yes|save|done|create)$", re.I)
SYSTEM_TITLES = re.compile(r"^(open|open file|save as|save|browse for folder|select folder|choose folder|"
                           r"print|page setup|font|color|colour|select an archive.*|destination selection)$", re.I)
# OS file/folder pickers: a #32770 dialog hosting the shell's file view. The class alone is not enough:
# SWT (Eclipse) builds its own dialogs as #32770 too.
SHELL_VIEW_CLASSES = {"DUIViewWndClassName", "DirectUIHWND", "SHELLDLL_DefView", "ShellTabWindowClass",
                      "Breadcrumb Parent", "NamespaceTreeControl"}
NEXT = re.compile(r"^next\s*>?$", re.I)
DISMISS = ("cancel", "close", "no")
# Selecting a tab or a tree page, or typing into a field, only changes the view: the deny list
# applies to items that trigger something.
ACTING_KINDS = {"menu", "control", "button", "next"}
PRIORITY = {"menu": 0, "control": 0, "tab": 1, "page": 1, "button": 2, "input": 3, "next": 4}
# A main-window path part is acted on by role: a tab is selected, a menu or split button expanded, else invoked.
PATH_ROLES = ("tabitem", "button", "splitbutton", "menuitem", "listitem", "hyperlink", "checkbox")
SAMPLE = "uiagent1"
READ_WAIT = 1.5                # seconds a tab, page or input gets to show a change


@dataclass
class Budget:
    actions: int = 60          # Frontier actions (replays and dismissals not counted)
    depth: int = 3             # nested windows below the main window
    seconds: float = 600.0
    episode_actions: int = 25  # Describe: an Episode longer than this is split
    episodes: str = "chains"   # Episode boundary: chain (one dialog chain per call) | chains | actions (ADR 0001)
    episode_chains: int = 3    # `chains`: dialog chains per Describe call

    def __post_init__(self):
        if self.episodes not in ("chain", "chains", "actions"):
            raise ValueError(f"Budget.episodes={self.episodes!r}: use chain, chains or actions")


class Stop(Exception):
    pass


def _tid(src: str, action: dict) -> str:
    return "t" + hashlib.sha1(f"{src}|{action_text(action)}".encode()).hexdigest()[:10]


class Crawler:
    def __init__(self, model: AppModel, backend, budget: Budget, profile: Optional[dict] = None,
                 agent=None, goal: Optional[str] = None, scope=None, wait: float = 3.0, settle: float = 5.0,
                 poll: float = 0.25, probe: bool = True, skip=None, progress=None):
        self.m, self.b, self.budget, self.agent, self.goal = model, backend, budget, agent, goal
        self.skip = [s.strip().lower() for s in (skip or []) if s and s.strip()]   # the user's "don't explore" list
        self.progress = progress      # optional callback(event) after each Frontier action; returning "stop" ends the run
        self.prof = profile or {}
        self.scope = scope            # optional predicate(item, model) limiting what may be explored
        self.probe = probe
        self.wait, self.settle_s, self.poll = wait, settle, poll
        extra = self.prof.get("deny")
        self.deny = re.compile(DENY.pattern + ("|" + extra if extra else ""), re.I)
        self.allow = re.compile(self.prof["allow"], re.I) if self.prof.get("allow") else None
        sys_extra = self.prof.get("system_windows")
        self.system = re.compile(SYSTEM_TITLES.pattern + ("|" + sys_extra if sys_extra else ""), re.I)
        self.actions = 0
        self.tried: set = set()
        self.noop: dict = {}          # (dialog, kind) -> selects in a row that changed nothing
        self.windows: dict = {}       # hwnd -> sid of the State the window opened in (its dialog)
        self.trail: dict = {}         # hwnd -> transition ids that lead to the window's current State
        self.main_hwnd = 0
        self.report = {"app": model.app, "goal": goal, "states_found": 0, "new_states": 0, "transitions": 0,
                       "actions": 0, "replays": 0, "skipped": [], "stopped": None, "stuck": None,
                       "describe_calls": 0, "states_described": 0, "tokens": 0, "agent_errors": [],
                       "forms_probed": 0, "triage_calls": 0, "items_pruned": 0, "episodes": budget.episodes}
        self.episode: Optional[dict] = None
        self.chains = 0               # dialog chains in the open Episode (`chains` batching)
        self.episodes: list = []
        self.t0 = 0.0

    # ================================================================ entry
    def run(self) -> dict:
        self.t0 = self.b.now()
        g = self.m.graph
        root = self.settled()
        main = self.main_window(root)
        self.main_hwnd = main.hwnd
        home, _ = self.record_state(main, via=[], dialog=None, depth=0)
        g["home"] = home
        self.reopen_pruned()
        self.add_menu_items(main, home)
        stuck = False
        try:
            while True:
                if self.b.now() - self.t0 > self.budget.seconds:
                    self.report["stopped"] = "budget: time"
                    break
                item = self.next_item()
                if item is None:
                    break
                if self.actions >= self.budget.actions:
                    self.report["stopped"] = "budget: actions"
                    break
                self.run_item(item)
                if self.progress and self.progress({"actions": self.actions, "budget": self.budget.actions,
                                                    "states": len(g["states"]), "label": self.item_line(item),
                                                    "seconds": round(self.b.now() - self.t0, 1)}) == "stop":
                    self.report["stopped"] = "cancelled"
                    break
            # the action budget counts Frontier actions only: forms are still measured (time still counts)
            if self.probe and self.report["stopped"] in (None, "budget: actions"):
                self.probe_forms()
        except Stop as e:
            stuck = True
            self.report["stopped"] = str(e)
        finally:
            if not stuck:
                try:
                    self.go_home()
                except Stop as e:
                    self.report["stopped"] = str(e)
            self.close_episode()
        self.report["actions"] = self.actions
        self.report["states_found"] = len(g["states"])
        self.report["transitions"] = len(g["transitions"])
        self.report["frontier_left"] = sum(1 for i in g["frontier"].values() if i["status"] == "unknown")
        self.report["elapsed_s"] = round(self.b.now() - self.t0, 2)
        return self.report

    def probe_forms(self) -> None:
        from .probe import Probe
        p = Probe(self)
        for sid in p.forms():
            if self.b.now() - self.t0 > self.budget.seconds:
                self.report["stopped"] = "budget: time"
                return
            if self.scope is not None and not self.scope({"state": sid, "kind": "probe", "label": ""}, self.m):
                continue
            try:
                if p.run(sid):
                    self.report["forms_probed"] += 1
            except Stop:
                raise
            except Exception as e:  # noqa: BLE001 - a control that refuses a value ends this form's probe
                title = self.m.graph["states"][sid]["title"]
                self.report["skipped"].append({"label": f"probe {title}", "why": f"{type(e).__name__}: {e}"})
                self.go_home()

    def snapshot(self) -> Node:
        """The app's tree; an app busy for a moment is waited out (`backend.answered_snapshot`)."""
        return answered_snapshot(self.b)

    def main_now(self):
        """(main window, root) from a fresh snapshot. A real app's tree can miss its main window for a
        moment (Eclipse while a dialog closes): retry a few times, then stop the run."""
        for _ in range(5):
            root = self.snapshot()
            main = next((w for w in root.children if w.hwnd == self.main_hwnd), None)
            if main is not None:
                return main, root
            self.b.sleep(1.0)
        raise Stop("the main window is gone")

    def main_window(self, root: Node) -> Node:
        wins = root.children
        if not wins:
            raise Stop("the app has no windows")
        return next((w for w in wins if self.b.menu_items(w)), wins[0])

    # ================================================================ frontier
    def add_item(self, sid: str, kind: str, label: str, role: str, depth: int, key: Optional[str] = None,
                 shown: bool = False, **extra) -> None:
        f = self.m.graph["frontier"]
        iid = key or f"{sid}|{kind}|{label}"
        if iid in f:
            return
        it = {"id": iid, "state": sid, "kind": kind, "label": label, "role": role, "depth": depth,
              "status": "unknown", "order": len(f), **extra}
        if shown:      # the tab or page on screen now is this State itself: nothing to click
            it.update(status="seen", outcome="shown when the dialog opened")
        if kind in ACTING_KINDS and self.denied(label):
            it.update(status="pruned", reason="deny list", goal=None)
            self.report["skipped"].append({"label": label, "why": "deny list"})
        f[iid] = it

    def denied(self, text: str) -> bool:
        return bool(self.deny.search(text)) and not (self.allow and self.allow.search(text))

    def add_menu_items(self, main: Node, home: str) -> None:
        extra = set(self.prof.get("extra_menu", []))
        for mi in self.b.menu_items(main):
            if mi.path.rstrip().endswith(("...", "…")) or mi.path in extra:
                self.add_item(home, "menu", mi.path, "menuitem", 1, key=f"menu|{mi.path}", enabled=mi.enabled)
        # apps with no native menu bar (a ribbon, a toolbar): the profile names main-window paths to try,
        # "Insert > Table" = select the Insert tab, then press Table (`fire_path`)
        for path in self.prof.get("main_controls", []):
            self.add_item(home, "control", path, "path", 1, key=f"control|{path}")

    def add_window_items(self, sid: str, win: Node) -> None:
        st = self.m.graph["states"][sid]
        dlg, depth = st["dialog"], st["depth"]
        pages = 0
        for c in own_controls(win):
            lab = label_of(c)
            if c.role == "treeitem" and "select" in c.patterns and not c.offscreen and lab:
                if pages < self.prof.get("max_tree_pages", 12):
                    pages += 1
                    self.add_item(sid, "page", lab, c.role, depth, key=f"{dlg}|page|{lab}", shown=bool(c.selected))
                continue
            if not interactive(c):
                continue
            if c.role == "tabitem":
                self.add_item(sid, "tab", lab, c.role, depth, key=f"{dlg}|tab|{lab}", shown=bool(c.selected))
            elif c.role == "button" and NEXT.match(lab):
                self.add_item(sid, "next", lab, c.role, depth)
            elif c.role in ("button", "splitbutton") and lab.endswith(("...", "…")):
                self.add_item(sid, "button", lab, c.role, depth + 1)
            elif c.role in ("edit", "combobox") and "value" in c.patterns and not c.readonly and lab:
                self.add_item(sid, "input", lab, c.role, depth)

    # ================================================================ Goal and Triage
    def triaging(self) -> bool:
        return bool(self.goal) and self.agent is not None

    def reopen_pruned(self) -> None:
        """Items another Goal pruned are open again for this one (deny-listed items never are)."""
        if not self.triaging():
            return
        for it in self.m.graph["frontier"].values():
            if it["status"] == "pruned" and it.get("reason") != "deny list" and it.get("goal") != self.goal:
                it.update(status="unknown", rank=None, triaged_for=None)

    def item_line(self, it: dict) -> str:
        where = self.m.graph["states"].get(it["state"], {}).get("title", "?")
        return f"menu {it['label']}" if it["kind"] == "menu" else f"{it['kind']} {it['label']} in {where}"

    def triage_new(self) -> None:
        """One Triage call for the Frontier items that appeared since the last call."""
        if not self.triaging():
            return
        new = [i for i in self.m.graph["frontier"].values()
               if i["status"] == "unknown" and i.get("triaged_for") != self.goal
               and (self.scope is None or self.scope(i, self.m))]
        if not new:
            return
        ids = {i["id"] for i in new}
        try:
            ans = check_triage(self.agent.triage(self.goal, [{"id": i["id"], "label": self.item_line(i)} for i in new]), ids)
        except Exception as e:  # noqa: BLE001 - reported; items stay in discovery order
            self.report["agent_errors"].append(f"triage: {e}")
            for i in new:
                i["triaged_for"] = self.goal
            return
        self.report["triage_calls"] += 1
        self.report["tokens"] += int(ans.get("tokens") or 0)
        f = self.m.graph["frontier"]
        for n, iid in enumerate(ans.get("rank", [])):
            f[iid]["rank"] = n
        for s in ans.get("skip", []):
            f[s["id"]].update(status="pruned", reason=s.get("reason") or "skipped by Triage", goal=self.goal)
            self.report["items_pruned"] += 1
        for i in new:
            i["triaged_for"] = self.goal

    def prune_skipped(self) -> None:
        """Frontier items the user asked to skip (a word of the label or of its window's title) are pruned
        before they are clicked, like a Triage skip."""
        if not self.skip:
            return
        for it in self.m.graph["frontier"].values():
            if it["status"] != "unknown":
                continue
            where = self.m.graph["states"].get(it["state"], {}).get("title", "")
            hit = next((s for s in self.skip if s in it["label"].lower() or s in where.lower()), None)
            if hit:
                it.update(status="pruned", reason=f"skip list: {hit}", goal=self.goal)
                self.report["items_pruned"] += 1

    def next_item(self) -> Optional[dict]:
        self.prune_skipped()
        self.triage_new()
        cands = [i for i in self.m.graph["frontier"].values()
                 if i["status"] == "unknown" and i["id"] not in self.tried and i["depth"] <= self.budget.depth
                 and (self.scope is None or self.scope(i, self.m))]
        if not cands:
            return None
        rank = lambda i: i["rank"] if i.get("rank") is not None else 10 ** 6  # noqa: E731
        return min(cands, key=lambda i: (PRIORITY[i["kind"]], rank(i), i["order"]))

    # ================================================================ items
    def run_item(self, item: dict) -> None:
        self.tried.add(item["id"])
        if item["kind"] == "control":
            self.go_home()
            main, root = self.main_now()
            try:
                self.step(item, main, root, {"do": "path", "path": item["label"]})
            except LookupError as e:          # a part not on screen (another app version, a hidden tab)
                item.update(status="seen", outcome=f"not found: {e}")
            return
        if item["kind"] == "menu":
            if item.get("enabled") is False:
                item.update(status="seen", outcome="disabled")
                return
            self.go_home()
            main, root = self.main_now()
            try:
                self.step(item, main, root, {"do": "menu", "path": item["label"]})
            except LookupError as e:          # nativemenu.MenuError: known from another app version, or disabled since
                item.update(status="seen", outcome=f"not available: {e}")
            return
        win, root = self.reach(item)
        if win is None:
            item["outcome"] = "unreachable"
            return
        node = find_control(win, item["role"], item["label"])
        if node is None:
            item["outcome"] = "target gone"
            return
        if item["kind"] == "next" and not node.enabled:
            win, root = self.fill_inputs(win)
            node = find_control(win, item["role"], item["label"])
            if node is None or not node.enabled:
                item.update(status="seen", outcome="needs input")
                return
        if not node.enabled:
            item.update(status="seen", outcome="disabled")
            return
        kind = item["kind"]
        if kind in ("tab", "page"):
            do = "select" if "select" in node.patterns else "invoke"
        elif kind == "input":
            do = "set_value"
        else:
            do = "invoke"
        action = {"do": do, "role": item["role"], "label": item["label"]}
        if do == "set_value":
            action["value"] = self.input_value(win, item["label"])
        self.step(item, win, root, action, node)

    def input_value(self, win: Node, field: str) -> str:
        title = window_title(win)
        for rule in self.prof.get("inputs", []):
            if re.search(rule["window"], title, re.I) and field in rule["values"]:
                return rule["values"][field]
        return SAMPLE

    def fill_inputs(self, win: Node):
        """Fill every empty input of the window (profile values or a sample), as recorded steps."""
        root = None
        for c in [c for c in own_controls(win) if c.role in ("edit", "combobox") and "value" in c.patterns
                  and not c.readonly and c.enabled and not (c.value or "").strip() and label_of(c)]:
            root = self.snapshot()
            w = next((x for x in root.children if x.hwnd == win.hwnd), None)
            node = find_control(w, c.role, label_of(c)) if w is not None else None
            if node is None:
                continue
            action = {"do": "set_value", "role": c.role, "label": label_of(c), "value": self.input_value(w, label_of(c))}
            iid = f"{fingerprint(w)}|input|{label_of(c)}"
            item = self.m.graph["frontier"].get(iid) or {"id": iid, "kind": "input", "status": "unknown"}
            self.step(item, w, root, action, node)
        root = self.snapshot()
        return next((x for x in root.children if x.hwnd == win.hwnd), win), root

    # ================================================================ one step
    def act(self, node: Node, action: str, value=None, replay: bool = False) -> None:
        lab = label_of(node)
        if action == "invoke" and NEVER_IN_SURVEY.match(lab):
            raise Stop(f"refused to press {lab!r} in Survey mode")
        if not replay and action == "invoke" and self.denied(lab):
            raise Stop(f"refused denied item {lab!r}")
        self.b.act(node, action, value)

    def step(self, item: dict, win: Node, before: Node, action: dict, node: Optional[Node] = None) -> None:
        g = self.m.graph
        src_hwnd = win.hwnd
        src = fingerprint(win) if win.hwnd != self.main_hwnd else g["home"]
        if win.hwnd != self.main_hwnd and src not in g["states"]:
            self.record_state(win, via=list(self.trail.get(src_hwnd, [])), dialog=self.windows.get(src_hwnd),
                              depth=g["states"].get(self.windows.get(src_hwnd), {}).get("depth", 1))
        before_hwnds = {w.hwnd for w in before.children}
        wait = self.wait if item.get("kind") in ("menu", "button", "next") else min(self.wait, READ_WAIT)
        if action["do"] == "menu":
            self.b.invoke_menu(win, action["path"])
        elif action["do"] == "path":
            self.fire_path(action["path"])
        else:
            self.act(node, action["do"], action.get("value"))
        self.actions += 1
        t_start = self.b.now()
        after = self.observe(before, src_hwnd, wait)
        secs = self.b.now() - t_start
        tid = _tid(src, action)
        new = [w for w in after.children if w.hwnd not in before_hwnds]
        same = next((w for w in after.children if w.hwnd == src_hwnd), None)
        src_state = g["states"][src]
        trail = list(self.trail.get(src_hwnd, [])) if src_hwnd != self.main_hwnd else []
        outcome, dst, change = "no_change", None, "no visible change"
        for w in new:
            if self.is_system(w):
                self.close_system(w)
                self.report["skipped"].append({"label": item.get("label"), "why": f"system dialog {window_title(w)!r}"})
                outcome, change = "system_dialog", f"opened system dialog {window_title(w)!r} (closed untouched)"
                continue
            self.start_episode()
            via = trail + [tid]
            dst, _ = self.record_state(w, via=via, dialog=None, depth=src_state["depth"] + 1)
            self.windows[w.hwnd] = dst
            self.trail[w.hwnd] = list(via)
            outcome, change = "opened", f"opened window {window_title(w)!r}"
            self.add_window_items(dst, w)
        if outcome == "no_change" and src_hwnd != self.main_hwnd:
            if same is None:
                outcome, change = "closed", "the window closed itself"
                self.windows.pop(src_hwnd, None)
            elif fingerprint(same) != src:
                if item["kind"] in ("tab", "page"):
                    via = list(g["states"][self.windows[src_hwnd]]["via"]) + [tid]
                else:
                    via = trail + [tid]
                dst, _ = self.record_state(same, via=via, dialog=self.windows.get(src_hwnd), depth=src_state["depth"])
                self.trail[src_hwnd] = list(g["states"][dst]["via"])
                outcome, change = "changed_state", f"page changed to {window_title(same)!r}"
                self.add_window_items(dst, same)
            else:
                lines = change_lines(win, same)
                if lines:
                    outcome, change = "changed", "; ".join(lines)
                if action["do"] == "set_value":
                    self.trail[src_hwnd] = trail + [tid]
        if outcome == "no_change" and src_hwnd == self.main_hwnd and action["do"] == "path" and same is not None \
                and fingerprint(same) != g["home"]:            # (the tab may already have been shown before)
            # the main window now shows another page (a ribbon tab): a State of its own, reached by this path
            self.start_episode()
            dst, _ = self.record_state(same, via=[tid], dialog=None, depth=1)
            self.start_episode(dst)
            outcome, change = "changed_state", f"the main window now shows {action['path']!r}"
        self.record_transition(tid, src, action, outcome, dst, secs)
        if item.get("id") in g["frontier"]:
            item.update(status="seen", outcome=outcome)
            if item["kind"] in ("tab", "page"):
                self.data_list_check(item, outcome)
        if self.episode is not None and (src_hwnd != self.main_hwnd or dst):
            self.add_episode_step(src, action, change, dst)

    def data_list_check(self, item: dict, outcome: str) -> None:
        """Two selects in a row that change nothing: the tree (or tab strip) of this dialog is a data
        list, not pages. Its other items are pruned instead of clicked one by one."""
        dlg = self.m.graph["states"].get(item["state"], {}).get("dialog")
        key = (dlg, item["kind"])
        self.noop[key] = self.noop.get(key, 0) + 1 if outcome == "no_change" else 0
        if self.noop[key] < 2:
            return
        for it in self.m.graph["frontier"].values():
            if it["status"] == "unknown" and it["kind"] == item["kind"] \
                    and self.m.graph["states"].get(it["state"], {}).get("dialog") == dlg:
                it.update(status="pruned", reason="a data list, not pages: selecting changed nothing", goal=None)

    def observe(self, before: Node, src_hwnd: int, wait: Optional[float] = None) -> Node:
        """Poll until the tree differs from `before` (or `wait` passes), then settle."""
        sig0 = signature(before)
        end = self.b.now() + (self.wait if wait is None else wait)
        while True:
            root = self.snapshot()
            if signature(root) != sig0 or self.b.now() >= end:
                break
            self.b.sleep(self.poll)
        return self.settled(root)

    def settled(self, root: Optional[Node] = None) -> Node:
        """Snapshot until two in a row agree and nothing says "Loading...": transient screens
        never become States."""
        root = root or self.snapshot()
        end = self.b.now() + self.settle_s
        while self.b.now() < end:
            nxt = self.snapshot()
            if signature(nxt) == signature(root) and not any(is_transient(w) for w in nxt.children):
                return nxt
            root = nxt
            self.b.sleep(self.poll)
        return root

    # ================================================================ records
    def record_state(self, win: Node, via: list, dialog: Optional[str], depth: int):
        g = self.m.graph
        sid = fingerprint(win)
        st = g["states"].get(sid)
        new = st is None
        if new:
            st = g["states"][sid] = {"title": window_title(win), "titles": [], "cls": win.cls, "status": "seen",
                                     "via": via, "dialog": dialog or sid, "depth": depth, "seen": 0}
            self.report["new_states"] += 1
        st["seen"] += 1
        if window_title(win) not in st["titles"]:
            st["titles"].append(window_title(win))
        st["controls"] = controls_summary(win)
        if self.episode is not None and win.hwnd != self.main_hwnd:
            self.episode["states"].setdefault(sid, {"title": st["title"], "controls": st["controls"]})
        return sid, new

    def record_transition(self, tid, src, action, outcome, dst, secs) -> None:
        for t in self.m.graph["transitions"]:
            if t["id"] == tid:
                t.update(outcome=outcome, to=dst, secs=round(secs, 2))
                t["count"] = t.get("count", 1) + 1
                return
        self.m.graph["transitions"].append({"id": tid, "from": src, "action": action, "outcome": outcome,
                                            "to": dst, "status": "seen", "secs": round(secs, 2), "count": 1})

    def add_episode_step(self, src, action, change, dst) -> None:
        g = self.m.graph
        self.episode["steps"].append({"state": src, "title": g["states"][src]["title"], "action": action_text(action),
                                      "change": change, **({"to": dst} if dst else {})})
        if len(self.episode["steps"]) >= self.budget.episode_actions:
            self.close_episode()
            self.start_episode(dst or src)

    def start_episode(self, sid: Optional[str] = None) -> None:
        if self.episode is None:
            self.episode = {"states": {}, "steps": []}
        st = self.m.graph["states"].get(sid)
        if st is not None and sid != self.m.graph.get("home"):
            self.episode["states"].setdefault(sid, {"title": st["title"], "controls": st["controls"]})

    def end_chain(self) -> None:
        """Back home: a dialog chain ended. Whether the Episode ends too depends on `Budget.episodes`."""
        if self.episode is None or not self.episode["steps"]:
            return
        mode = self.budget.episodes
        if mode == "actions":
            return                                  # only the episode_actions cap (and the run's end) cut
        self.chains += 1
        if mode == "chain" or self.chains >= self.budget.episode_chains:
            self.close_episode()

    def close_episode(self) -> None:
        ep, self.episode = self.episode, None
        self.chains = 0
        if ep and ep["steps"]:
            self.episodes.append(ep)
            self.on_episode(ep)

    def on_episode(self, ep: dict) -> None:
        """Describe: one agent call per Episode that shows at least one not yet described State."""
        g = self.m.graph
        if self.agent is None or not any(g["states"].get(s, {}).get("status") == "seen" for s in ep["states"]):
            return
        try:
            ans = check_describe(self.agent.describe({"app": self.m.app, "areas": self.m.known_areas(), **ep}))
        except Exception as e:  # noqa: BLE001 - a bad answer is reported, never written
            self.report["agent_errors"].append(f"describe: {e}")
            return
        self.report["describe_calls"] += 1
        self.report["tokens"] += int(ans.get("tokens") or 0)
        self.report["states_described"] += self.m.apply_describe(list(ep["states"]), ans)

    # ================================================================ moving around
    def reach(self, item: dict):
        """Bring the item's State on screen. Returns (window, root) or (None, None)."""
        g = self.m.graph
        st = g["states"].get(item["state"])
        if st is None:
            return None, None
        root = self.snapshot()
        for w in root.children:
            if w.hwnd == self.main_hwnd or w.hwnd not in self.windows:
                continue
            here = fingerprint(w)
            if item["kind"] in ("tab", "page", "button", "input") and self.windows[w.hwnd] == st["dialog"] \
                    and (item["kind"] != "input" or here == item["state"]) \
                    and find_control(w, item["role"], item["label"]) is not None:
                return w, root
            if here == item["state"]:
                return w, root
        self.go_home()
        win = None
        for t in self.m._transitions(st["via"]):
            win = self.replay(t)
            if win is None:
                return None, None
        root = self.snapshot()
        win = next((w for w in root.children if win is not None and w.hwnd == win.hwnd), None)
        if win is None or (item["kind"] in ("next", "input") and fingerprint(win) != item["state"]):
            return None, None
        self.start_episode(fingerprint(win))
        return win, root

    def replay(self, t: dict) -> Optional[Node]:
        """Repeat a known Transition. Returns the window it leads to (or stays in)."""
        a = t["action"]
        root = self.snapshot()
        if a["do"] == "menu":
            src, root = self.main_now()
            self.b.invoke_menu(src, a["path"])
        elif a["do"] == "path":
            src, root = self.main_now()
            try:
                self.fire_path(a["path"], replay=True)
            except LookupError:
                return None
        else:
            src = next((w for w in reversed(root.children) if w.hwnd in self.windows
                        and find_control(w, a["role"], a["label"]) is not None), None)
            if src is None:
                return None
            self.act(find_control(src, a["role"], a["label"]), a["do"], a.get("value"), replay=True)
        self.report["replays"] += 1
        after = self.observe(root, src.hwnd)
        before = {w.hwnd for w in root.children}
        new = [w for w in after.children if w.hwnd not in before]
        if new:
            w = new[-1]
            if self.is_system(w):
                self.close_system(w)
                return None
            sid = fingerprint(w)
            self.windows[w.hwnd] = self.m.graph["states"].get(sid, {}).get("dialog", sid)
            self.trail[w.hwnd] = list(self.m.graph["states"].get(sid, {}).get("via", [t["id"]]))
            return w
        same = next((w for w in after.children if w.hwnd == src.hwnd), None)
        if same is not None and same.hwnd != self.main_hwnd:
            sid = fingerprint(same)
            if sid in self.m.graph["states"]:
                self.trail[same.hwnd] = list(self.m.graph["states"][sid]["via"])
        return same

    def fire_path(self, path: str, replay: bool = False) -> None:
        """Act along a main-window path ("Insert > Table"): each part is the visible control with that label
        (a tab is selected, an expandable menu or split button expanded, anything else invoked); every part
        goes through `act`, so the deny and never-press lists hold."""
        parts = [p.strip() for p in path.split(">") if p.strip()]
        for k, part in enumerate(parts):
            main, _ = self.main_now()
            hits = [n for n in main.walk() if n.role in PATH_ROLES and label_of(n) == part and not n.offscreen
                    and n.enabled and n.actions]
            if not hits:
                raise LookupError(f"no control {part!r} on the main window (path {path!r})")
            n = sorted(hits, key=lambda x: PATH_ROLES.index(x.role))[0]
            if n.role == "tabitem" and "select" in n.patterns:
                do = "select"
            elif k < len(parts) - 1 and "expand" in n.patterns:
                do = "expand"
            else:
                do = "invoke"
            self.act(n, do, replay=replay)
            if k < len(parts) - 1:
                self.b.sleep(min(self.wait, READ_WAIT))

    def go_home(self) -> None:
        """Dismiss every window but the main one (latest first). Ends the Episode."""
        while True:
            root = self.snapshot()
            others = [w for w in root.children if w.hwnd != self.main_hwnd]
            if not others:
                break
            self.dismiss(others[-1])
        self.windows.clear()
        self.trail.clear()
        self.end_chain()

    def dismiss(self, w: Node) -> None:
        if self.is_system(w):
            self.close_system(w)
            return
        buttons = {label_of(c).lower(): c for c in own_controls(w) if c.role == "button" and c.enabled}
        pick = next((buttons[k] for k in DISMISS if k in buttons), None)
        for attempt in (pick, w):
            if attempt is None:
                continue
            try:
                self.b.act(attempt, "invoke" if attempt is not w else "close")
            except Exception:  # noqa: BLE001 - the check below decides
                pass
            if self.wait_gone(w.hwnd):
                self.windows.pop(w.hwnd, None)
                return
        title = window_title(w)
        self.report["stuck"] = title
        self.m.graph["stuck"].append({"title": title, "state": fingerprint(w)})
        raise Stop(f"stuck dialog: {title!r} won't close; stopped so nothing else changes")

    def wait_gone(self, hwnd: int) -> bool:
        end = self.b.now() + self.settle_s
        while True:
            if all(w.hwnd != hwnd for w in self.snapshot().children):
                return True
            if self.b.now() >= end:
                return False
            self.b.sleep(self.poll)

    def is_system(self, w: Node) -> bool:
        if self.system.match(window_title(w)):
            return True
        return w.cls == "#32770" and any(n.cls in SHELL_VIEW_CLASSES for n in w.walk())

    def close_system(self, w: Node) -> None:
        """Close an OS dialog by its window, never by anything inside it."""
        try:
            self.b.act(w, "close")
        except Exception:  # noqa: BLE001
            pass
        if not self.wait_gone(w.hwnd):
            self.report["stuck"] = window_title(w)
            raise Stop(f"stuck system dialog: {window_title(w)!r}")


def signature(root: Node) -> tuple:
    return tuple((w.hwnd, fingerprint(w), is_transient(w),
                  tuple((c["role"], c["label"], c.get("enabled", True)) for c in controls_summary(w)),
                  tuple(sorted(c.name for c in own_controls(w) if c.role == "text" and c.name)),
                  tuple((label_of(c), c.value) for c in own_controls(w) if c.value is not None))
                 for w in root.children)


def change_lines(before: Node, after: Node) -> list:
    a = {(c["role"], c["label"]): c for c in controls_summary(before)}
    b = {(c["role"], c["label"]): c for c in controls_summary(after)}
    out = [f'+ {k[0]} "{k[1]}"' for k in b if k not in a] + [f'- {k[0]} "{k[1]}"' for k in a if k not in b]
    for k in a.keys() & b.keys():
        if a[k].get("enabled", True) != b[k].get("enabled", True):
            out.append(f'~ {k[0]} "{k[1]}" {"enabled" if b[k].get("enabled", True) else "disabled"}')
    va = {label_of(c): c.value for c in own_controls(before) if c.value is not None}
    now = own_controls(after)
    for c in now:
        if c.value is not None and label_of(c) in va and va[label_of(c)] != c.value and c.role != "edit":
            out.append(f'~ {c.role} "{label_of(c)}" value')
    texts = {x.name for x in own_controls(before) if x.role == "text"}
    for c in now:
        if c.role == "text" and c.name and c.name not in texts:
            out.append(f'+ text "{c.name}"')
    return out
