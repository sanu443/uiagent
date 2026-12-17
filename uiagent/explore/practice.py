"""Practice: turn a Goal into a verified Capability, inside a resettable Sandbox.

The agent proposes a Capability; the deterministic runner resets the Sandbox, runs the steps
(OK/Finish allowed: this is the only mode that may press them), and checks the postcondition in the
tree. A pass saves it `verified` with `verified_on`; a failure goes back to the agent with its change
report, up to `retries` times. Without a Sandbox, Practice refuses to run.

Capability format (capabilities/<name>.json), steps in the recipe step format:

    {"name": "create-java-project", "goal": "...", "area": "Projects",
     "params": {"project": {"example": "Demo1", "description": "..."}},
     "preconditions": ["main window open, no dialog"],
     "steps": [{"do": "menu", "value": "File > New > Java Project..."},
               {"do": "wait", "target": "window \\"New Java Project\\""},
               {"do": "set_value", "target": "window \\"New Java Project\\" >> edit[label=\\"Project name\\"]", "value": "${project}"},
               {"do": "click", "target": "window \\"New Java Project\\" >> button \\"Finish\\""},
               {"do": "wait", "target": "window \\"New Java Project\\"", "state": "gone"}],
     "postcondition": [{"target": "treeitem \\"${project}\\"", "state": "exists"}],
     "status": "verified", "verified_on": {"app_version": "4.38", "date": "2026-12-11"},
     "screens": ["<sid>", ...], "attempts": 1, "last_failure": null}

Step `do`: menu (value = path), context_menu (target + value = item path, contextmenu.py), click, set_value, type, keys (keystrokes posted to the target, keymsg.py), select, toggle, check, uncheck, expand, close, wait
(target, timeout, state and the other keys of a check: script.STATES, script.CHECK_KEYS; a postcondition takes the same).
"""
from __future__ import annotations

import re
import subprocess
import time
import weakref
from pathlib import Path
from typing import Optional

from ..selector import literal_star, nearest, select
from .agent import AgentError, check_capability
from .appmodel import AppModel, models_dir
from .backend import fingerprint, label_of, window_title
from .crawler import DENY, NEVER_IN_SURVEY, change_lines

ACTIONS = {"click": "invoke", "invoke": "invoke", "set_value": "set_value", "type": "type", "keys": "keys",
           "select": "select",
           "toggle": "toggle", "check": "toggle", "uncheck": "toggle", "expand": "expand", "close": "close"}


class PracticeRefused(RuntimeError):
    pass


class StepFailed(RuntimeError):
    def __init__(self, msg, change):
        super().__init__(msg)
        self.change = change


class CommandSandbox:
    """Sandbox from a profile: {"sandbox": {"reset": [cmd...], "start": [cmd...], "wait": seconds}}."""

    def __init__(self, spec: dict):
        self.spec = spec

    def reset(self) -> None:
        for key in ("reset", "start"):
            cmd = self.spec.get(key)
            if cmd:
                if key == "start":
                    subprocess.Popen(cmd)
                else:
                    subprocess.run(cmd, check=True, timeout=self.spec.get("timeout", 120))
        if self.spec.get("wait"):
            time.sleep(float(self.spec["wait"]))


class WinProcs:
    """Process control for WorkspaceSandbox: exe path, hard stop (waits for exit), start."""

    def exe_of(self, pid: int) -> str:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)
        buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        k32.CloseHandle(h)
        return buf.value

    def cmdline(self, pid: int) -> str:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"],
                             capture_output=True, text=True, timeout=30).stdout
        return out.strip()

    def stop(self, pid: int) -> None:
        """Stop the app and its child processes (Eclipse's WebView2 helpers hold workspace files)."""
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x00100000, False, pid)        # SYNCHRONIZE
        if not h:
            return                                          # already gone
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        k32.WaitForSingleObject(h, 30000)
        k32.CloseHandle(h)

    def start(self, argv: list) -> int:
        return subprocess.Popen(argv).pid


class WorkspaceSandbox:
    """Sandbox for apps that keep their state in a workspace folder (Eclipse).

    Profile: {"sandbox": {"workspace": dir, "template": dir?, "restart": [argv...], "wait": 120, "settle": 15}}.
    reset(): stop the app the backend is attached to (only if its command line names `workspace`:
    a user's own instance is refused, never killed), replace `workspace` with a copy of `template`
    (or an empty folder), run `restart` (`${app_exe}`, `${workspace}` substituted, %VARS% expanded),
    attach the backend to the new process (no process attached yet: give `exe`), and wait until a window with a menu bar is up
    (or, with `"ready": selector`, until that selector matches: apps without a menu bar), then `settle` seconds. Only a folder at least three levels deep, not the home folder, is accepted as a workspace.
    """

    def __init__(self, spec: dict, backend, procs=None, exe: Optional[str] = None):
        import os
        self.spec, self.b, self.procs = spec, backend, procs or WinProcs()
        self.ws = Path(os.path.expandvars(spec["workspace"])).resolve()
        tpl = spec.get("template")
        self.template = Path(os.path.expandvars(tpl)).resolve() if tpl else None
        if len(self.ws.parts) < 3 or self.ws == Path.home().resolve() or self.ws == self.template:
            raise PracticeRefused(f"sandbox workspace {self.ws} is not a scratch folder")
        self.exe = exe              # the app's exe; else read from the attached process at the first reset

    def reset(self) -> None:
        import os
        import shutil
        pid = getattr(self.b, "pid", None)
        if pid:
            cmd = (self.procs.cmdline(pid) or "").replace("/", "\\").lower()
            if str(self.ws).lower() not in cmd:
                raise PracticeRefused(f"the attached app (pid {pid}) is not running on the sandbox workspace "
                                      f"{self.ws}: refusing to stop it (start it there, or detach)")
            self.exe = self.exe or self.procs.exe_of(pid)
            self.procs.stop(pid)
        for attempt in range(30):                           # helper processes may hold files a moment longer
            try:
                if self.ws.exists():
                    shutil.rmtree(self.ws)
                break
            except PermissionError:
                if attempt == 29:
                    raise
                time.sleep(1)
        if self.template and self.template.exists():
            shutil.copytree(self.template, self.ws, ignore=shutil.ignore_patterns(".lock"))
        else:
            self.ws.mkdir(parents=True)
        argv = [os.path.expandvars(subst(a, {"app_exe": self.exe or "", "workspace": str(self.ws)}))
                for a in self.spec["restart"]]
        new = self.procs.start(argv)
        if hasattr(self.b, "attach"):
            self.b.attach(new)
        else:
            self.b.pid = new
        end = self.b.now() + float(self.spec.get("wait", 120))
        ready = self.spec.get("ready")          # a selector, for apps with no menu bar (Excel: "#A1")
        while True:
            try:
                root = self.b.snapshot()
                if select(root, ready) if ready else any(self.b.menu_items(w) for w in root.children):
                    break
            except Exception:  # noqa: BLE001 - the app is still starting
                pass
            if self.b.now() >= end:
                raise RuntimeError(f"sandbox: app did not show its main window within {self.spec.get('wait', 120)} s")
            self.b.sleep(2)
        self.b.sleep(float(self.spec.get("settle", 15)))


def make_sandbox(spec: dict, backend):
    """The Sandbox a profile declares: WorkspaceSandbox when it names a workspace, else CommandSandbox."""
    return WorkspaceSandbox(spec, backend) if spec.get("workspace") else CommandSandbox(spec)


def subst(x, params: dict):
    if isinstance(x, str):
        return re.sub(r"\$\{(\w+)\}", lambda m: str(params.get(m.group(1), m.group(0))), x)
    if isinstance(x, list):
        return [subst(v, params) for v in x]
    if isinstance(x, dict):
        return {k: subst(v, params) for k, v in x.items()}
    return x


def _unreadable(e: Exception) -> bool:
    """What UIA raises when a window vanishes during a read: comtypes' COMError (matched by name: importing
    comtypes here, possibly on a worker thread, would leave COM uninitialised for the others) or an OSError."""
    return isinstance(e, OSError) or type(e).__name__ == "COMError"


class Cancelled(Exception):
    """The run was cancelled while a step waited (`Runner.stop`)."""


class Runner:
    """Deterministic runner of Capability steps on a Backend (Practice mode). `stop`: asked while a step waits; true
    ends the step at once with `Cancelled` (a Script run's cancel, studio/runs.py `play`)."""

    def __init__(self, backend, timeout: float = 10.0, poll: float = 0.25, deny=None, scoped: bool = False):
        self.b, self.timeout, self.poll = backend, timeout, poll
        self.deny = deny            # compiled deny list: menu paths and controls Practice refuses (OK/Finish are allowed)
        self.seen_states: list = []
        self.main_hwnd = None
        # scoped: a step reads only the windows its selector names when the Backend can (`look`); seen_states then
        # misses the other windows, so Practice (which learns from them) keeps whole reads
        self.scoped = scoped
        self._partial = weakref.WeakSet()       # trees read by `look` that hold only some windows
        self.stop = None
        self.busy = False           # the last step's action left the app busy (the Backend's `act` answered "busy")

    def _pause(self) -> None:
        """The poll's sleep in a wait, or `Cancelled` when the run was cancelled."""
        if self.stop is not None and self.stop():
            raise Cancelled("cancelled")
        self.b.sleep(self.poll)

    def main(self, root):
        if self.main_hwnd is None:
            self.main_hwnd = next((w.hwnd for w in root.children if self.b.menu_items(w)), root.children[0].hwnd)
        return next((w for w in root.children if w.hwnd == self.main_hwnd), root.children[0])

    def read(self, until: Optional[float] = None):
        """The app's tree. A moment with no window (an SWT editor opening), a read that fails while a window
        closes (UIA's COMError) or an app that does not answer (busy: `_uia.NotAnswering`) is waited out up to the
        timeout, or up to `until` (the end of a step that waits longer), then the step fails in words."""
        end = max(self.b.now() + self.timeout, until or 0)
        while True:
            try:
                root, err = self.b.snapshot(), None
            except Exception as e:  # noqa: BLE001 - only an unreadable moment is retried
                if not _unreadable(e):
                    raise
                root, err = None, e
            if root is not None and root.children:
                return root
            if self.b.now() >= end:
                raise StepFailed(f"the app's UI could not be read: {err}" if err else "the app shows no window", [])
            self._pause()

    def snap(self, until: Optional[float] = None):
        root = self.read(until)
        main = self.main(root)
        for w in root.children:
            if w is main:
                continue
            sid = fingerprint(w)
            if sid not in self.seen_states:
                self.seen_states.append(sid)
        return root

    def look(self, sel: str, until: Optional[float] = None) -> tuple:
        """(tree, matches of `sel` in it). With `scoped`, a Backend that has `snapshot_scope` may read only the windows
        `sel` starts in: taken when it holds one match or none, which is then what a whole read finds
        (`uiagent/scope.py`); otherwise the whole app is read (`snap`)."""
        part = getattr(self.b, "snapshot_scope", None) if self.scoped else None
        if part is not None:
            from ..scope import select_in
            try:
                root = part(sel)
            except Exception as e:  # noqa: BLE001 - an unreadable moment: the whole read below waits it out
                if not _unreadable(e):
                    raise
                root = None
            hits = select_in(root, sel) if root is not None else None
            if hits is not None:
                self._partial.add(root)
                return root, hits
        root = self.snap(until)
        return root, select(root, sel)

    def _hits(self, sel: str, root, until: Optional[float] = None) -> tuple:
        """`look`, or the matches in `root`, a tree read just now for this selector."""
        if root is None:
            return self.look(sel, until)
        return root, select(root, sel)

    def report(self, before, after) -> list:
        """`report` for a failed step. Two trees of the same windows (`look`) give their changes, and the open windows
        of a whole read; a whole and a partial tree can't be compared: only the open windows."""
        if (before in self._partial) == (after in self._partial):
            out = report(before, after)
            if after not in self._partial:
                return out
            now = self.snap()
            return out[:-1] + report(now, now)[-1:]
        now = self.snap()
        return report(now, now)

    def missing(self, sel: str, root) -> str:
        """What to add to "not found" for `sel`: the nearest controls (`selector.nearest`), so that its Script can be
        repaired from the error. `root`: the tree it was not found in."""
        if root in self._partial and not root.children:       # its window isn't there: the others were not read
            root = self.snap()
        near = nearest(root, sel)
        return ("; nearest: " + ", ".join(near) if near else "") + (
            "; `*` stands for any text only in the quoted name of a window, elsewhere use [name*=\"...\"]"
            if literal_star(sel, sure=False) else "")

    def find(self, sel: str, timeout: Optional[float] = None, root=None):
        """The first match and its tree; `root`: a tree read just now for `sel`, searched first (a read costs about 1 ms
        per element in the app, the main cost of a step)."""
        end = self.b.now() + (self.timeout if timeout is None else timeout)
        while True:
            root, hits = self._hits(sel, root, end)
            if hits:
                return hits[0], root
            if self.b.now() >= end:
                return None, root
            root = None
            self._pause()

    def wait(self, sel: str, state: str = "exists", timeout: Optional[float] = None, root=None, **cond) -> bool:
        """Until `sel` is in `state` (script.STATES), and holds `cond`'s other keys (script.CHECK_KEYS); a state or key nobody
        knows fails at once. `root` as in `find`."""
        from ..script import STATES, _bad_condition, _state_of
        if state not in STATES:
            raise StepFailed(f"unknown state {state!r} (use {', '.join(STATES)})", [])
        bad = _bad_condition(cond)
        if bad:
            raise StepFailed(bad, [])
        end = self.b.now() + (self.timeout if timeout is None else float(timeout))
        while True:
            root, hits = self._hits(sel, root, end)
            if _state_of(hits, {**cond, "state": state}) is None:
                return True
            if self.b.now() >= end:
                return False
            root = None
            self._pause()

    def run_step(self, step: dict) -> None:
        do = step.get("do")
        self.busy = False
        # the tree before the step: the whole app for a menu, else what `look` reads for the step's target
        before = self.snap() if do == "menu" or not step.get("target") else self.look(step["target"])[0]
        if do == "menu":
            path = step.get("value") or step.get("path")
            if self.deny is not None and self.deny.search(path or ""):
                raise StepFailed(f"refused: menu {path!r} is on the deny list", [])
            self.b.invoke_menu(self.main(before), path)
        elif do == "context_menu":
            path = step.get("value") or step.get("path")
            if self.deny is not None and self.deny.search(path or ""):
                raise StepFailed(f"refused: context menu {path!r} is on the deny list", [])
            node, root = self.find(step["target"], step.get("timeout"), before)
            if node is None:
                raise StepFailed(f"target not found: {step['target']}" + self.missing(step["target"], root),
                                 self.report(before, root))
            if not hasattr(self.b, "context_menu"):
                raise StepFailed("this Backend has no context menus", [])
            try:
                self.b.context_menu(node, path)
            except LookupError as e:          # MenuError / ContextMenuError: no such item, disabled, nothing opened
                raise StepFailed(str(e), self.report(before, self.look(step["target"])[0])) from None
        elif do == "wait":
            if not self.wait(step["target"], step.get("state", "exists"), step.get("timeout"), before, **_more(step)):
                root, hits = self.look(step["target"])
                near = self.missing(step["target"], root) if not hits and step.get("state") != "gone" else ""
                raise StepFailed(f"timed out waiting for {step['target']} to be {step.get('state', 'exists')}" + near,
                                 self.report(before, root))
            return
        elif do in ACTIONS:
            node, root = self.find(step["target"], step.get("timeout"), before)
            if node is None:
                raise StepFailed(f"target not found: {step['target']}" + self.missing(step["target"], root),
                                 self.report(before, root))
            value = step.get("value")
            if do in ("check", "uncheck"):
                value = "on" if do == "check" else "off"
                if (node.toggle or "off") == value:          # a mixed checkbox is neither
                    return
            lab = label_of(node)
            if self.deny is not None and ACTIONS[do] == "invoke" and self.deny.search(lab) \
                    and not NEVER_IN_SURVEY.match(lab):              # OK/Finish/Apply: allowed in a Sandbox
                raise StepFailed(f"refused: {lab!r} is on the deny list", self.report(before, root))
            how = self.b.act(node, ACTIONS[do], value)
            self.busy = how == "busy"                    # sent; the next step's reads wait for it
            if ACTIONS[do] == "set_value" and value and how != "held":
                self._rewrite_if_lost(step["target"], value)
        else:
            raise StepFailed(f"unknown step {do!r}", [])
        self.b.sleep(self.poll)

    def _rewrite_if_lost(self, sel: str, value: str, tries: int = 3) -> None:
        """A write can land on a control the app is replacing (Windows 11 Notepad for about 0.5 s after a new tab:
        the tree still shows the old editor). Read the target back; while it is empty, find it again and write
        again (a whole value: repeating it is harmless). A control showing anything else (its own form of the
        value) is left alone; after `tries` the step passes as before, and its own expect says what is wrong."""
        end = self.b.now() + self.timeout
        for _ in range(tries):
            self.b.sleep(self.poll)
            hits = self.look(sel)[1]
            if not hits or (hits[0].value or "") != "" or self.b.now() >= end:
                return
            self.b.act(hits[0], "set_value", value)

    def check(self, post: list) -> Optional[str]:
        for cond in post:
            try:
                ok = self.wait(cond["target"], cond.get("state", "exists"), cond.get("timeout"), **_more(cond))
            except StepFailed as e:
                return f"postcondition failed: {e}"
            if not ok:
                return (f"postcondition failed: {cond['target']} is not {cond.get('state', 'exists')}"
                        + "".join(f" with {k} {v!r}" for k, v in _more(cond).items()))
        return None


def _more(cond: dict) -> dict:
    """What a wait step or postcondition checks besides its state: every other key, so none is passed over."""
    from ..script import _conditions
    return {k: v for k, v in _conditions(cond)[0].items() if k not in ("target", "state", "timeout")}


def report(before, after) -> list:
    """Change report: windows opened/closed and what changed inside the ones that stayed."""
    b = {w.hwnd: w for w in before.children}
    a = {w.hwnd: w for w in after.children}
    out = [f"+ window {window_title(w)!r}" for h, w in a.items() if h not in b]
    out += [f"- window {window_title(w)!r}" for h, w in b.items() if h not in a]
    for h in a.keys() & b.keys():
        out += [f"{window_title(a[h])}: {line}" for line in change_lines(b[h], a[h])]
    out.append("open windows now: " + ", ".join(repr(window_title(w)) for w in after.children))
    return out


def context_of(model: AppModel) -> dict:
    """What the agent knows to write a Capability: screens (meaning, constraints, controls) and Transitions."""
    g, k = model.graph, model.knowledge
    screens = []
    for sid, st in g["states"].items():
        card = k["cards"].get(sid, {})
        screens.append({"state": sid, "title": st["title"], "purpose": card.get("purpose", ""),
                        "constraints": card.get("constraints", []),
                        "controls": st.get("controls", [])[:60], "fields": st.get("fields", {}),
                        "reach": [model.transition_name(t) for t in model._transitions(st.get("via", []))]})
    return {"app": model.app, "areas": model.known_areas(), "screens": screens,
            "verified": [c["name"] for c in model.capabilities.values() if c.get("status") == "verified"]}


def practice(app: str, backend, agent, goal: str, *, sandbox=None, models: Optional[Path] = None, profile=None,
             retries: int = 2, timeout: float = 10.0, folder: Optional[Path] = None) -> dict:
    """Propose, practise and (on a pass) save a verified Capability for `goal`."""
    from . import load_profile
    model = AppModel.at(folder, app) if folder else AppModel(app, models or models_dir())
    prof = load_profile(model, profile)
    rep = {"app": app, "goal": goal, "capabilities_verified": 0, "attempts": 0, "tokens": 0, "sandbox": "given"}
    deny = re.compile(DENY.pattern + ("|" + prof["deny"] if prof.get("deny") else ""), re.I)
    if sandbox is None:
        if not prof.get("sandbox"):
            raise PracticeRefused(f"no Sandbox declared for {app!r}: Practice refuses to run "
                                  "(declare one in the profile: {\"sandbox\": {\"reset\": [...]}})")
        sandbox, rep["sandbox"] = make_sandbox(prof["sandbox"], backend), "profile"
    cap = check_capability(agent.propose_capability(goal, context_of(model)))
    rep["tokens"] += int(cap.get("tokens") or 0)
    failure = None
    for attempt in range(retries + 1):
        rep["attempts"] = attempt + 1
        sandbox.reset()
        runner = Runner(backend, timeout=timeout, deny=deny)
        params = {k: (v.get("example") if isinstance(v, dict) else v) for k, v in cap.get("params", {}).items()}
        failure = run_capability(runner, cap, params)
        if failure is None:
            break
        if attempt < retries:
            try:
                fixed = check_capability(agent.fix_capability(cap, failure))
            except AgentError as e:  # reported; the Capability is saved unverified with its failure
                rep["agent_error"] = str(e)
                break
            rep["tokens"] += int(fixed.get("tokens") or 0)
            cap = fixed
    cap = {k: v for k, v in cap.items() if k != "tokens"}
    cap.setdefault("goal", goal)
    known = [s for s in runner.seen_states if s in model.graph["states"]]
    cap["screens"] = known
    if not cap.get("area"):
        cap["area"] = next((model.area_of_state(s) for s in known if s in model.knowledge["cards"]), "Unsorted")
    cap["area"] = model.area_name(cap["area"])
    cap["attempts"] = rep["attempts"]
    if failure is None:
        cap.update(status="verified", last_failure=None,
                   verified_on={"app_version": backend.app_version(), "date": time.strftime("%Y-%m-%d")})
        rep["capabilities_verified"] = 1
    else:
        cap.update(status="described", last_failure=failure)
    model.capabilities[cap["name"]] = cap
    goal_info = model.knowledge["goals"].setdefault(goal, {"status": "unverified"})
    if failure is None:
        goal_info.update(status="verified", capability=cap["name"])
    model.save()
    rep.update(capability=cap["name"], status=cap["status"], last_failure=failure)
    return rep


def run_capability(runner: Runner, cap: dict, params: dict) -> Optional[dict]:
    steps = subst(cap["steps"], params)
    for i, step in enumerate(steps):
        try:
            runner.run_step(step)
        except StepFailed as e:
            return {"step": i, "step_text": step, "error": str(e), "change": e.change}
        except Exception as e:  # noqa: BLE001 - any backend error is a failed attempt
            return {"step": i, "step_text": step, "error": f"{type(e).__name__}: {e}", "change": []}
    before = runner.snap()
    err = runner.check(subst(cap["postcondition"], params))
    if err:
        return {"step": len(steps), "step_text": "postcondition", "error": err, "change": report(before, runner.snap())}
    return None
