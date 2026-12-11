"""PROTOTYPE, throwaway. Question: how far does a deterministic graph crawl (no agent) get on Eclipse,
and where does it get stuck?

Builds an App Model: States (window class + fingerprint of its controls, so wizard pages and
tabs are separate States), Transitions (action -> outcome), and Stuck points. No LLM is called.
A profile (JSON) can add what a reviewer learned: extra deny words, input values that unlock a
form, States to skip. Runs are incremental: candidates already tried are skipped, so the crawl
can be run in chunks (--budget) with a review in between.

  py prototype/explore/crawl.py --pid <eclipse pid> --budget 15 [--profile profile.json]
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from uiagent import nativemenu  # noqa: E402  (Win32 menus: independent of UIA)

u32 = ctypes.windll.user32
DATA = {"treeitem", "listitem", "dataitem", "text", "image", "titlebar", "hyperlink", "pane", "group",
        "custom", "document", "separator", "statusbar", "header", "headeritem", "scrollbar", "thumb"}
DENY = re.compile(r"delete|remove|exit|quit|restart|switch workspace|install|update|upgrade|clean|build|"
                  r"\brun\b|debug|launch|profile|refactor|rename|move|format|commit|push|send|submit|"
                  r"print|save|revert|reset|restore|apply|finish|discard|terminate|perform|marketplace|"
                  r"check for|software|license|register|import|export|close all|replace", re.I)
TRANSIENT = re.compile(r"^(loading|pending|searching|initializing)\b", re.I)
SHORTCUT = re.compile(r"\s*\((?:Ctrl|Alt|Shift|Win|F\d)[^()]*\)$")


# ------------------------------------------------------------------ bridge
class Bridge:
    def __init__(self):
        self.p = subprocess.Popen([str(HERE / "bridge.exe")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, encoding="utf-8", bufsize=1)
        self.snap_ms = []

    def call(self, **cmd):
        self.p.stdin.write(json.dumps(cmd) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())

    def tree(self, pid):
        r = self.call(cmd="tree", pid=pid)
        if not r["ok"]:
            raise RuntimeError(r["error"])
        self.snap_ms.append(r["ms"])
        for w in r["windows"]:
            _link(w, None)
        return r["windows"]

    def act(self, node, action, value=None):
        return self.call(cmd="act", id=node["id"], action=action, value=value)


def _link(n, parent):
    n["parent"] = parent
    for c in n.get("children", []):
        _link(c, n)


def walk(n):
    yield n
    for c in n.get("children", []):
        yield from walk(c)


def is_top(n):
    return n["role"] == "window" and n["hwnd"] and u32.GetAncestor(n["hwnd"], 2) == n["hwnd"]


def toplevels(roots):
    return [n for r in roots for n in walk(r) if is_top(n)]


def aid(n):
    a = n["aid"] or ""
    return "" if a.isdigit() else a


def nm(n):
    return SHORTCUT.sub("", n["name"] or "").replace("&", "").strip()


def label_of(n):
    """SWT edits often have no name: take the closest preceding text sibling."""
    if nm(n):
        return nm(n)
    p = n["parent"]
    if not p:
        return ""
    sibs = p.get("children", [])
    i = next(k for k, s in enumerate(sibs) if s is n)
    for s in reversed(sibs[:i]):
        if s["role"] == "text" and nm(s):
            return nm(s).rstrip(":")
    return ""


def own_controls(win):
    """Controls of this window, not of windows nested in it, not of its title bar."""
    out = []

    def rec(n):
        for c in n.get("children", []):
            if is_top(c) or c["role"] == "titlebar":
                continue
            out.append(c)
            rec(c)
    rec(win)
    return out


def interactive(n):
    pats = [p for p in n["patterns"] if p != "window"]
    return pats and n["role"] not in DATA and not n["offscreen"] and (nm(n) or aid(n) or label_of(n))


def fingerprint(win):
    keys = sorted({f'{c["role"]}|{aid(c) or label_of(c)}' for c in own_controls(win) if interactive(c)})
    return (win["cls"] or "?") + ":" + hashlib.sha1("\n".join(keys).encode()).hexdigest()[:8], keys


def describe(n):
    return {"role": n["role"], "name": label_of(n), "aid": aid(n)}


# ------------------------------------------------------------------ model
class Model:
    def __init__(self, path):
        self.path = path
        self.d = json.loads(path.read_text("utf-8")) if path.exists() else \
            {"states": {}, "transitions": [], "stuck": [], "done": [], "events": []}

    def state(self, win):
        sid, keys = fingerprint(win)
        s = self.d["states"].setdefault(sid, {"titles": [], "cls": win["cls"], "controls": [], "seen": 0})
        s["seen"] += 1
        if nm(win) not in s["titles"]:
            s["titles"].append(nm(win))
        s["controls"] = [dict(describe(c), patterns=[p for p in c["patterns"] if p != "window"], enabled=c["enabled"])
                         for c in own_controls(win) if interactive(c)]
        return sid

    def trans(self, src, action, outcome, dst=None, secs=0.0, note=None):
        t = {"from": src, "action": action, "outcome": outcome, "to": dst, "secs": round(secs, 2)}
        if note:
            t["note"] = note
        self.d["transitions"].append(t)
        print(f"  {outcome:<16} {_a(action):<55} -> {self.title(dst) if dst else ''} {note or ''}")

    def title(self, sid):
        s = self.d["states"].get(sid)
        return f'"{s["titles"][0]}" [{sid}]' if s else sid

    def save(self):
        self.path.write_text(json.dumps(self.d, indent=1, ensure_ascii=False), "utf-8")


def _a(a):
    return f'menu {a["path"]}' if a["do"] == "menu" else f'{a["do"]} {a["role"]} "{a["name"] or a["aid"]}"'


# ------------------------------------------------------------------ crawler
class Crawler:
    def __init__(self, pid, model, profile):
        self.pid, self.m, self.prof = pid, model, profile
        self.b = Bridge()
        self.deny = re.compile(DENY.pattern + ("|" + profile["deny"] if profile.get("deny") else ""), re.I)
        self.allow = re.compile(profile["allow"], re.I) if profile.get("allow") else None
        self.actions = 0
        self.pages = set()

    def denied(self, text):
        return bool(self.deny.search(text)) and not (self.allow and self.allow.search(text))

    def snap(self):
        return self.b.tree(self.pid)

    def main_win(self, roots):
        return next(w for w in toplevels(roots) if nativemenu.has_menu(w["hwnd"]))

    def wait_change(self, before_hwnds, win_hwnd, before_fp, secs=4.0):
        """Poll until a new top-level window appears or the given window's fingerprint changes."""
        end = time.time() + secs
        while True:
            roots = self.snap()
            tops = toplevels(roots)
            new = [w for w in tops if w["hwnd"] not in before_hwnds]
            same = next((w for w in tops if w["hwnd"] == win_hwnd), None)
            if new or (same is not None and fingerprint(same)[0] != before_fp) or same is None or time.time() > end:
                return self.settle(roots, win_hwnd, before_hwnds)
            time.sleep(0.3)

    def settle(self, roots, win_hwnd, before_hwnds, secs=2.5):
        def sig(rs):
            tops = toplevels(rs)
            busy = any(TRANSIENT.search(n["name"] or "") for t in tops for n in walk(t))
            return busy, tuple(sorted(fingerprint(t)[0] for t in tops))
        end = time.time() + secs
        prev = sig(roots)
        while time.time() < end:
            time.sleep(0.3)
            nxt_roots = self.snap()
            cur = sig(nxt_roots)
            roots = nxt_roots
            if cur == prev and not cur[0]:
                break
            prev = cur
        tops = toplevels(roots)
        return roots, [w for w in tops if w["hwnd"] not in before_hwnds], next((w for w in tops if w["hwnd"] == win_hwnd), None)

    def dismiss(self, hwnd):
        """Close a window without applying anything. Returns True when it is gone."""
        for attempt in range(2):
            roots = self.snap()
            w = next((t for t in toplevels(roots) if t["hwnd"] == hwnd), None)
            if w is None:
                return True
            btns = {nm(c).lower(): c for c in own_controls(w) if c["role"] == "button" and c["enabled"]}
            pick = next((btns[k] for k in ("cancel", "close", "no") if k in btns), None)
            if pick is None and attempt == 0 and list(btns) == ["ok"]:
                pick = btns["ok"]
            r = self.b.act(pick, "invoke") if (pick and attempt == 0) else self.b.act(w, "close")
            end = time.time() + 3
            while time.time() < end:
                if not u32.IsWindow(hwnd) or not u32.IsWindowVisible(hwnd):
                    return True
                time.sleep(0.2)
        return False

    def fill_inputs(self, win, sid):
        """Profile-provided values for a State (learned in review): fill them, return count."""
        n = 0
        for rule in self.prof.get("inputs", []):
            if not any(re.search(rule["window"], t, re.I) for t in self.m.d["states"][sid]["titles"]):
                continue
            for field, value in rule["values"].items():
                c = next((c for c in own_controls(win) if "value" in c["patterns"] and label_of(c).rstrip(":").strip() == field), None)
                if c is not None:
                    self.b.act(c, "setvalue", value)
                    n += 1
        return n

    # ---- inside a dialog: tabs, pages (tree), Next, "..." sub-dialogs
    def explore_dialog(self, hwnd, depth):
        roots = self.snap()
        win = next((t for t in toplevels(roots) if t["hwnd"] == hwnd), None)
        if win is None:
            return
        sid = self.m.state(win)
        if any(re.search(p, t, re.I) for p in self.prof.get("skip_states", []) for t in self.m.d["states"][sid]["titles"]):
            return
        if self.fill_inputs(win, sid):
            roots = self.snap()
            win = next(t for t in toplevels(roots) if t["hwnd"] == hwnd)
        cands = []
        ctl = own_controls(win)
        cands += [c for c in ctl if c["role"] == "tabitem" and not c["offscreen"]][:12]
        cands += [c for c in ctl if c["role"] == "treeitem" and "select" in c["patterns"] and not c["offscreen"]][:self.prof.get("max_tree_pages", 10)]
        cands += [c for c in ctl if c["role"] == "button" and nm(c).endswith(("...", "…")) and depth < 2]
        nxt = [c for c in ctl if c["role"] == "button" and re.fullmatch(r"next\s*>?", nm(c), re.I)]
        keys = [(c["role"], label_of(c), aid(c)) for c in cands] + ([("button", "Next", "")] if nxt else [])
        for role, name, aid_ in keys:
            if self.actions >= self.budget:
                return
            if self.denied(name):
                self.m.trans(sid, {"do": "skip", "role": role, "name": name, "aid": aid_}, "denied")
                continue
            roots = self.snap()
            win = next((t for t in toplevels(roots) if t["hwnd"] == hwnd), None)
            if win is None:
                return
            cur = fingerprint(win)[0]
            c = next((c for c in own_controls(win) if c["role"] == role and label_of(c) == name and aid(c) == aid_
                      or (name == "Next" and role == "button" and re.fullmatch(r"next\s*>?", nm(c), re.I))), None)
            act = {"do": "select", "role": role, "name": name, "aid": aid_}
            if c is None:
                self.m.trans(cur, act, "target_gone")
                continue
            if not c["enabled"]:
                self.m.trans(cur, act, "needs_input" if name == "Next" else "disabled")
                self.m.d["stuck"].append({"state": cur, "kind": "needs_input" if name == "Next" else "disabled",
                                          "action": act, "title": nm(win)})
                continue
            act["do"] = "select" if (role != "button" and "select" in c["patterns"]) else "invoke"
            before = {t["hwnd"] for t in toplevels(roots)}
            t0 = time.time()
            r = self.b.act(c, act["do"])
            self.actions += 1
            if not r["ok"]:
                self.m.trans(cur, act, "error", note=r["error"])
                continue
            roots, new, same = self.wait_change(before, hwnd, cur, secs=2.5)
            dt = time.time() - t0
            if new:
                for w in new:
                    dst = self.m.state(w)
                    self.m.trans(cur, act, "opened_window", dst, dt)
                    if not self.dismiss(w["hwnd"]):
                        self.m.d["stuck"].append({"state": dst, "kind": "cannot_dismiss", "title": nm(w)})
                        raise SystemExit(f"STOP: cannot dismiss {nm(w)!r}")
            elif same is None:
                self.m.trans(cur, act, "window_closed", None, dt, note="dialog closed itself")
                return
            elif fingerprint(same)[0] != cur:
                dst = self.m.state(same)
                self.m.trans(cur, act, "changed_state", dst, dt)
                if name == "Next" and dst not in self.pages:
                    self.pages.add(dst)
                    self.explore_dialog(hwnd, depth)   # the new wizard page
                    return
            else:
                self.m.trans(cur, act, "no_change", None, dt)

    # ---- from the main window: every safe "..." menu item
    def run(self, budget):
        self.budget = budget
        roots = self.snap()
        main = self.main_win(roots)
        home = self.m.state(main)
        self.m.d.setdefault("home", home)
        print(f"home: {self.m.title(home)}")
        items = nativemenu.tree(main["hwnd"], depth=4)
        leaves = []

        def rec(its, pre):
            for it in its:
                path = f"{pre} > {it.text}" if pre else it.text
                if it.children:
                    rec(it.children, path)
                elif not it.has_submenu:
                    leaves.append((path, it))
        rec(items, "")
        self.m.d["menu_leaves"] = len(leaves)
        extra = self.prof.get("extra_menu", [])
        dlg = [(p, it) for p, it in leaves if it.text.rstrip().endswith(("...", "…")) or p in extra]
        print(f"menu: {len(leaves)} leaves, {len(dlg)} end in '...'")
        for path, it in dlg:
            if self.actions >= budget:
                break
            if path in self.m.d["done"]:
                continue
            act = {"do": "menu", "path": path}
            if self.denied(path):
                self.m.trans(home, act, "denied")
                self.m.d["done"].append(path)
                continue
            if not it.enabled:
                self.m.trans(home, act, "disabled")
                self.m.d["stuck"].append({"state": home, "kind": "disabled_menu", "action": act})
                self.m.d["done"].append(path)
                continue
            roots = self.snap()
            before = {t["hwnd"] for t in toplevels(roots)}
            cur = fingerprint(self.main_win(roots))[0]
            t0 = time.time()
            try:
                nativemenu.invoke(main["hwnd"], path)
            except Exception as e:  # noqa: BLE001
                self.m.trans(cur, act, "error", note=str(e))
                self.m.d["done"].append(path)
                continue
            self.actions += 1
            roots, new, same = self.wait_change(before, main["hwnd"], cur, secs=5)
            dt = time.time() - t0
            if not new:
                self.m.trans(cur, act, "no_window" if fingerprint(same)[0] == cur else "changed_state",
                             None if fingerprint(same)[0] == cur else self.m.state(same), dt)
            for w in new:
                dst = self.m.state(w)
                self.m.trans(cur, act, "opened_window", dst, dt)
                try:
                    self.explore_dialog(w["hwnd"], depth=1)
                finally:
                    if not self.dismiss(w["hwnd"]):
                        self.m.d["stuck"].append({"state": dst, "kind": "cannot_dismiss", "title": nm(w)})
                        self.m.save()
                        raise SystemExit(f"STOP: cannot dismiss {nm(w)!r}")
            self.m.d["done"].append(path)
            # reset check: are we back where we started?
            roots = self.snap()
            extra = [t for t in toplevels(roots) if t["hwnd"] != main["hwnd"] and u32.IsWindowVisible(t["hwnd"])]
            now = fingerprint(self.main_win(roots))[0]
            if extra or now != cur:
                ev = {"after": path, "extra_windows": [nm(t) for t in extra], "main_changed": now != cur}
                self.m.d["events"].append(ev)
                print("  RESET DRIFT", ev)
            self.m.save()
        self.m.save()


def summary(m):
    from collections import Counter
    d = m.d
    oc = Counter(t["outcome"] for t in d["transitions"])
    print("\n=== App Model summary")
    print(f"states: {len(d['states'])}  transitions: {len(d['transitions'])}  stuck: {len(d['stuck'])}  "
          f"reset drift events: {len(d['events'])}")
    print("outcomes:", dict(oc))
    print("stuck kinds:", dict(Counter(s["kind"] for s in d["stuck"])))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--budget", type=int, default=20, help="max actions this run")
    ap.add_argument("--model", default=str(HERE / "out" / "PROTOTYPE-eclipse-model.json"))
    ap.add_argument("--profile", default=None)
    a = ap.parse_args()
    path = Path(a.model)
    path.parent.mkdir(exist_ok=True)
    prof = json.loads(Path(a.profile).read_text("utf-8")) if a.profile else {}
    m = Model(path)
    c = Crawler(a.pid, m, prof)
    t0 = time.time()
    try:
        c.run(a.budget)
    finally:
        m.save()
        summary(m)
        ms = c.b.snap_ms
        print(f"actions: {c.actions}  wall: {time.time() - t0:.1f}s  snapshots: {len(ms)} "
              f"avg {sum(ms) / max(1, len(ms)):.0f} ms max {max(ms or [0])} ms")
