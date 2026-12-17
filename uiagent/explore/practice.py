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

from ..model import REACTION_SECONDS, Node, changes_nothing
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
    def __init__(self, msg, change, expected: str = ""):
        super().__init__(msg)
        self.change = change
        self.expected = expected                    # what the step wanted, when not just its control (script._expected)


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


ANY_STATE = ("close",)  # actions that also work on a disabled control (a window behind a dialog can be told to close)
MENU_POLL = 0.1         # seconds between two tries of a menu item that can't be chosen yet (asks the menu, not the tree)
WATCH = 0.1             # seconds only the window list is watched after an action, before the first read for a reaction; as long
                        # as a read takes when that is more (up to the poll): one begun too early costs a second one
MESSAGE_CLICK = "message:click"     # the Backend's `click` posted it: the app never said the control is clickable
TICK = 0.02             # seconds between two looks at the app's window list while a wait sleeps (0.02-0.1 ms each)
KEEP = 0.5              # seconds a tree read by one step may still serve the next one, when nothing was done since


class Runner:
    """Deterministic runner of Capability steps on a Backend (Practice mode). `stop`: asked while a step waits; true
    ends the step at once with `Cancelled` (a Script run's cancel, studio/runs.py `play`).

    It asks the cheapest source that can tell (docs/adr/0006): the window list (`windows`) finds the main window and
    wakes every wait (`changed`); one window is read when the target names one (`look`); the tree a looking step ended
    on serves the next step (`keep`). What the app shows is always decided on a tree."""

    def __init__(self, backend, timeout: float = 10.0, poll: float = 0.25, deny=None, scoped: bool = False,
                 messages: bool = False):
        self.b, self.timeout, self.poll = backend, timeout, poll
        self.deny = deny            # compiled deny list: menu paths and controls Practice refuses (OK/Finish are allowed)
        self.seen_states: list = []
        self.main_hwnd = None
        # scoped: a step reads only the windows its selector names when the Backend can (`look`); seen_states then
        # misses the other windows, so Practice (which learns from them) keeps whole reads
        self.scoped = scoped
        self.messages = messages    # a `click` may post a message click (Scripts; never Practice): the Backend's `click`
        self.method = ""            # how the last step's click was done, when the Backend told
        self._partial = weakref.WeakSet()       # trees read by `look` that hold only some windows
        self._stale = weakref.WeakSet()         # kept trees from before a write: for the next step's search, not to compare
        self.stop = None
        self.busy = False           # the last step's action left the app busy (the Backend's `act` answered "busy")
        self.no_reaction = False    # the last step's action showed no change within REACTION_SECONDS, and another action follows
        self._cost = 0.0            # seconds the last read of the tree took
        self._sent = float("-inf")  # when the last action was sent
        self._seen = None           # the window list just before the last read: a change since then wakes a wait
        self._read = None           # the last read: (tree, when it ended, the window list then, the window step it was
        self._kept = None           # scoped to or None); `_kept`: the one the next step may search first (`keep`)
        self._reused = None         # the tree `look` took from an earlier step
        self._least = 0.0           # seconds a pause lasts whatever the window list does (`_pause`)

    # ---- the window list: what Windows can tell without asking the app
    def windows(self) -> Optional[tuple]:
        """The app's windows now (`windowlist.windows`), to compare with a later list; None when the Backend has none."""
        f = getattr(self.b, "window_list", None)
        return f() if f else None

    def changed(self, seen: Optional[tuple], seconds: float, also=None) -> bool:
        """Sleep up to `seconds`, or until the app's windows are no longer `seen` (a `windows()` taken earlier): True
        then, at once when they already differ. `Cancelled` when the run was cancelled. The list only says *that*
        something happened: read the tree for what. `also`: another cheap question that ends the sleep when it answers
        true. Without a list (`seen` None) it just sleeps."""
        end = self.b.now() + seconds
        while True:
            if self.stop is not None and self.stop():
                raise Cancelled("cancelled")
            if seen is None:
                self.b.sleep(seconds)
                return False
            if self.windows() != seen or also is not None and also():
                return True
            left = end - self.b.now()
            if left <= 1e-6:
                return False
            self.b.sleep(min(TICK, left))

    def _pause(self, node: Optional[Node] = None) -> None:
        """Between two reads of a wait: the poll, cut short when the window list changed since the last read began, or
        when Windows enables `node`'s own window (the disabled control a step waits for). The first change ends it at once;
        an app that goes on changing (a percentage in its title) gets longer and longer pauses, up to the poll."""
        if self._least:
            self.changed(None, min(self._least, self.poll))
        enabled = getattr(self.b, "window_enabled", None) if node is not None and node.hwnd and not node.enabled else None
        if enabled and enabled(node.hwnd):                  # disabled in another way: Windows can't tell
            enabled = None
        woken = self.changed(self._seen, self.poll - min(self._least, self.poll), enabled and (lambda: enabled(node.hwnd)))
        self._least = min(max(2 * TICK, 2 * self._least), self.poll) if woken else 0.0

    def _has_menu(self, w) -> bool:
        f = getattr(self.b, "has_menu", None)
        return f(w.hwnd) if f else bool(self.b.menu_items(w))

    def main(self, root):
        if self.main_hwnd is None:
            self.main_hwnd = next((w.hwnd for w in root.children if self._has_menu(w)), root.children[0].hwnd)
        return next((w for w in root.children if w.hwnd == self.main_hwnd), root.children[0])

    def _listed_main(self) -> Optional[Node]:
        """The main window (no children) from the window list alone; None when only a read can tell: no list, several
        windows with a menu, or an app that does not answer now (a read waits for it). The first call that finds it
        settles it for the run, as `main` does."""
        if not self.scoped or self._settle_main() != 1:
            return None
        w = next((w for w in self.windows() or () if w.hwnd == self.main_hwnd), None)
        return Node(role="window", name=w.title, hwnd=w.hwnd, enabled=w.enabled) if w and self._answering() else None

    def _settle_main(self) -> int:
        """How many windows can be the main one, as far as the window list tells (1: settled, now or before)."""
        if self.main_hwnd is None:
            menus = [w.hwnd for w in self.windows() or () if self.b.has_menu(w.hwnd)] \
                if getattr(self.b, "has_menu", None) else []
            if len(menus) != 1:
                return len(menus)
            self.main_hwnd = menus[0]
        return 1

    def _answering(self) -> bool:
        f = getattr(self.b, "answering", None)
        return f() if f else True

    # ---- reading the tree
    def keep(self) -> None:
        """The step that only looked is over: its last tree may serve the next step (`look`)."""
        self._kept = self._read

    def _earlier(self, sel: str) -> tuple:
        """(tree, matches) of `sel` in the tree an earlier step kept, when it can stand for a read now: no action since
        (`run_step` drops it), at most KEEP seconds old, the same windows, an app that answers, and a scoped tree only
        for the window it was scoped to. Else (None, [])."""
        kept, self._kept = self._kept, None                 # once: a wait's second look must be a new read
        if kept is None:
            return None, []
        tree, when, windows, step = kept
        if self.b.now() - when > KEEP or self.windows() != windows or not self._answering():
            return None, []
        if step is None:
            hits = select(tree, sel)
        else:
            from ..scope import select_in, window_step
            hits = (select_in(tree, sel) or []) if window_step(sel) == step else []
        if hits:
            self._read, self._seen, self._reused = kept, windows, tree
        return tree, hits

    def read(self, until: Optional[float] = None):
        """The app's tree. A moment with no window (an SWT editor opening), a read that fails while a window
        closes (UIA's COMError) or an app that does not answer (busy: `_uia.NotAnswering`) is waited out up to the
        timeout, or up to `until` (the end of a step that waits longer), then the step fails in words."""
        end = max(self.b.now() + self.timeout, until or 0)
        while True:
            self._seen, began = self.windows(), self.b.now()
            try:
                root, err = self.b.snapshot(), None
                self._cost = self.b.now() - began
            except Exception as e:  # noqa: BLE001 - only an unreadable moment is retried
                if not _unreadable(e):
                    raise
                root, err = None, e
            if root is not None and root.children:
                self._read, self._reused = (root, self.b.now(), self.windows(), None), None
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

    def _until_listed(self, sel: str, until: Optional[float] = None) -> None:
        """Give the window `sel` names up to one poll (not past `until`) to be listed before the first read. A read begun while the app
        is still opening it blocks until the app is done and is then a whole one; the window alone is read sooner. Right
        after an action it gets a second poll: the app has only just begun."""
        from ..scope import listed
        end = min(max(self.b.now(), self._sent + self.poll) + self.poll, float("inf") if until is None else until)
        seen = self.windows() if self.scoped else None
        while seen is not None and listed(seen, sel) == [] and self.changed(seen, max(0.0, end - self.b.now())):
            seen = self.windows()

    def look(self, sel: str, until: Optional[float] = None, wanted: bool = False) -> tuple:
        """(tree, matches of `sel` in it). With `scoped`, a Backend that has `snapshot_scope` may read only the windows
        `sel` starts in: taken when it holds one match or none, which is then what a whole read finds
        (`uiagent/scope.py`); otherwise the whole app is read (`snap`). The tree an earlier step kept is searched
        first. `wanted`: the caller goes on when there is a match, so a window that is not there yet gets a moment."""
        root, hits = self._earlier(sel)
        if hits:
            return root, hits
        if wanted:
            self._until_listed(sel, until)
        part = getattr(self.b, "snapshot_scope", None) if self.scoped else None
        if part is not None and self._settle_main() <= 1:       # several: the first whole read says which, as `main` does
            from ..scope import select_in, window_step
            self._seen, began = self.windows(), self.b.now()
            try:
                root = part(sel)
                self._cost = self.b.now() - began
            except Exception as e:  # noqa: BLE001 - an unreadable moment: the whole read below waits it out
                if not _unreadable(e):
                    raise
                root = None
            hits = select_in(root, sel) if root is not None else None
            if hits is not None:
                self._partial.add(root)
                self._read, self._reused = (root, self.b.now(), self.windows(), window_step(sel)), None
                return root, hits
        root = self.snap(until)
        return root, select(root, sel)

    def until(self, sel: str, holds, timeout: Optional[float] = None, root=None) -> tuple:
        """Look for `sel` until `holds(matches)` or the timeout (default: the Runner's): (matches, their tree, the first
        tree). The one loop every wait uses. `root`: a tree read just now for `sel`, searched first (a read costs about
        1 ms per element in the app, the main cost of a step)."""
        end = self.b.now() + (self.timeout if timeout is None else float(timeout))
        first, self._least = None, 0.0
        while True:
            root, hits = (root, select(root, sel)) if root is not None else \
                self.look(sel, end, wanted=first is None and not holds([]))
            first = first or root
            if holds(hits):
                return hits, root, first
            if root is not self._reused:                # an earlier step's tree is never the last word
                if self.b.now() >= end:
                    return hits, root, first
                self._pause(hits[0] if hits else None)
            root = None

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
        """The first match (None: there is none at the timeout) and its tree; `root` as in `until`."""
        hits, root, _ = self.until(sel, bool, timeout, root)
        return (hits[0] if hits else None), root

    def usable(self, step: dict, root) -> tuple:
        """The control an action step acts on, once it is there and enabled, and its tree; StepFailed when it isn't at the
        step's timeout. A control the action would leave alone (a checkbox as wanted, one on the deny list) is enough as
        it is, and so is any for `close`. `root`: the tree read for the step."""
        do, before, since = step["do"], root, None

        def ready(hits) -> bool:
            nonlocal since
            if not hits:
                since = None
                return False
            if hits[0].enabled or do in ANY_STATE or _as_wanted(do, hits[0]) or self._denied(do, hits[0]):
                return True
            since = self.b.now() if since is None else since
            return False
        hits, root, _ = self.until(step["target"], ready, step.get("timeout"), root)
        if ready(hits):
            return hits[0], root
        if hits:
            raise StepFailed(_still_disabled(hits[0].line(with_ref=False), self.b.now() - since), self.report(before, root))
        raise StepFailed(f"target not found: {step['target']}" + self.missing(step["target"], root),
                         self.report(before, root))

    def _denied(self, do: str, node) -> bool:
        """Practice refuses it. OK/Finish/Apply are allowed in a Sandbox."""
        lab = label_of(node)
        return self.deny is not None and ACTIONS.get(do) == "invoke" and bool(self.deny.search(lab)) \
            and not NEVER_IN_SURVEY.match(lab)

    def _choose_menu(self, path: str, window, timeout: Optional[float], before=None, again: bool = False) -> tuple:
        """Choose the menu item `path` in `window` as soon as it can be: it may be disabled, or missing, or the app may
        have no menu yet. The menu is asked again, not the tree; choosing is refused before anything is sent.
        Returns the window list and the tree just before it was chosen: `before`, read again for each try if `again`."""
        end, since = self.b.now() + (self.timeout if timeout is None else float(timeout)), None
        while True:
            seen = self.windows()
            try:
                self.b.invoke_menu(window, path)
                return seen, before
            except LookupError as e:                            # nativemenu.MenuError (by name: it loads COM)
                kind = type(e).__name__
                if kind == "MenuPathError":
                    raise
                since = None if kind != "MenuDisabled" else self.b.now() if since is None else since
                if self.b.now() >= end:
                    if since is None:
                        raise
                    raise StepFailed(_still_disabled(f"menu item {path!r}", self.b.now() - since), []) from None
            listed = self._listed_main()
            self.changed(seen, MENU_POLL if listed else self.poll)
            if self.main_hwnd is not None and getattr(self.b, "has_menu", None) and not self.b.has_menu(self.main_hwnd):
                self.main_hwnd = None                           # a splash screen, say: the app's real window may come
            window = self._listed_main()
            if again or window is None:
                before = self.snap(end)
                window = window or self.main(before)

    def wait(self, sel: str, state: str = "exists", timeout: Optional[float] = None, root=None, **cond) -> bool:
        """Until `sel` is in `state` (script.STATES), and holds `cond`'s other keys (script.CHECK_KEYS); a state or key nobody
        knows fails at once. `root` as in `until`."""
        from ..script import STATES, _bad_condition, _state_of
        if state not in STATES:
            raise StepFailed(f"unknown state {state!r} (use {', '.join(STATES)})", [])
        bad = _bad_condition(cond)
        if bad:
            raise StepFailed(bad, [])
        want = {**cond, "state": state}
        hits = self.until(sel, lambda found: _state_of(found, want) is None, timeout, root)[0]
        if _state_of(hits, want) is not None:
            return False
        self.keep()
        return True

    def run_step(self, step: dict, then: Optional[list] = (), next_do: Optional[str] = None,
                 left: Optional[float] = None) -> None:
        """Do one step. `then`: the conditions checked right after it (its own `expect`, or the `wait` / `expect` step
        that follows; none: the end), which decide when the app is ready. None: another action follows, so the step ends
        when the app has visibly reacted (`_reacted`), or after REACTION_SECONDS with `no_reaction` set.
        `next_do`: the `do` of the step that follows. `left`: what is left of the step's timeout for finding the control
        and acting (an optional step has looked for it already); what comes after the action has the whole timeout."""
        do = step.get("do")
        find = step if left is None else {**step, "timeout": left}
        if self._kept is not None and self._kept[0] in self._stale and do != "wait" and (
                then is None or not then and ACTIONS.get(do) == "invoke" and self.messages and hasattr(self.b, "click")):
            self._kept = None                       # this action's reaction is told by comparing: read what it starts from
        self.busy, self.no_reaction, self.method = False, False, ""
        node = None
        # a menu needs its window only; the tree before any other step is what `look` reads for the step's target
        listed = self._listed_main() if do == "menu" else None
        before = None if listed and then is not None else self.snap() if do == "menu" or not step.get("target") else \
            self.look(step["target"], wanted=step.get("state") != "gone")[0]
        self._kept = None                           # an action may follow: no earlier tree is used after it
        if do == "menu":
            path = step.get("value") or step.get("path")
            if self.deny is not None and self.deny.search(path or ""):
                raise StepFailed(f"refused: menu {path!r} is on the deny list", [])
            seen, root = self._choose_menu(path, listed or self.main(before), find.get("timeout"), before, then is None)
            how = None
        elif do == "context_menu":
            path = step.get("value") or step.get("path")
            if self.deny is not None and self.deny.search(path or ""):
                raise StepFailed(f"refused: context menu {path!r} is on the deny list", [])
            if not hasattr(self.b, "context_menu"):
                raise StepFailed("this Backend has no context menus", [])
            node, root = self.usable(find, before)
            seen, how = self.windows(), None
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
            node, root = self.usable(find, before)
            if _as_wanted(do, node):
                return
            value = {"check": "on", "uncheck": "off"}.get(do, step.get("value"))
            if self._denied(do, node):
                raise StepFailed(f"refused: {label_of(node)!r} is on the deny list", self.report(before, root))
            seen = self.windows()
            click = getattr(self.b, "click", None) if self.messages and ACTIONS[do] == "invoke" else None

            def shown() -> None:                        # its window was minimized and is shown: only now is it as it was before
                nonlocal root, seen
                root, seen = self.look(step["target"])[0], self.windows()
            how = click(node, shown) if click else self.b.act(node, ACTIONS[do], value)
            self.busy = how == "busy"                    # sent; the next step's reads wait for it
            self.method = how if click and not self.busy else ""
        else:
            raise StepFailed(f"unknown step {do!r}", [])
        self._after(step, then, next_do, node, root, seen, how)

    # ---- after an action
    def _after(self, step: dict, then: Optional[list], next_do: Optional[str], node, before, seen, how) -> None:
        """The action was sent: end the step when the next one can start. `node`, `before`, `seen`: the control, the tree
        (None: not read) and the window list just before it was sent; `how`: what the Backend's `act` answered."""
        do, self._sent = step["do"], self.b.now()

        def rest() -> float:
            return max(0.0, self.poll - (self.b.now() - self._sent))
        if how == "held":                                # read back from a file dialog's name box: nothing to wait for
            if then is None and next_do != "read":       # only that box changed, and the next action finds its own control:
                self.keep()                              # the tree from before serves its search (`_stale`: not its comparison).
                self._stale.add(self._kept[0])           # Never a check, which would see the old name
            return
        typed = _typed_text(step) if then is None and node is not None and node.value is not None and not node.password else ""
        back = None                                      # a tree read after the last write
        if ACTIONS.get(do) == "set_value" and step.get("value"):
            back = self._rewrite_if_lost(step["target"], step["value"])
            if back is not None:
                self.keep()
        # Posted keys arrive one by one, so a change may be the first of them. No pause when the whole text can be read back
        # (`_reacted`), or before a menu command: it is posted behind them (`nativemenu`, `keymsg`) and can't overtake them.
        if do in ("type", "keys") and not typed and (then is not None or next_do != "menu"):
            self.changed(None, rest())
        if self.busy:                                    # the next step's reads wait for it
            return
        if how == MESSAGE_CLICK and not then:
            self._must_react(step, before, seen)
        elif then is not None:
            # one check that held before, and so could pass on the old screen, is enough for the pause
            if not then or not all(self._was_false(c, step.get("target"), before, seen) for c in then):
                self.changed(seen, rest())
        elif node is not None and (changes_nothing(do, node, step.get("value")) or node.password):
            self.changed(seen, rest())
        elif self.poll:
            try:
                self.no_reaction = not self._reacted(step, before, seen, back, typed)
            except StepFailed:                           # unreadable: the next step's reads wait and say so
                pass

    def _must_react(self, step: dict, before, seen) -> None:
        """A message click that no check follows: StepFailed when nothing changes within the step's timeout. It can't be
        told from the click whether the control takes any, and a run must not pass by doing nothing."""
        limit = float(self.timeout if step.get("timeout") is None else step["timeout"])
        if self._reacted(step, before, seen, limit=limit):
            return
        raise StepFailed(f"the click was sent to its window ({MESSAGE_CLICK}) and nothing changed within {limit:g} s; the control may "
                         "take no clicks. If its effect doesn't show in the app, add an `expect`, or a `wait` after it",
                         self.report(before, self._read[0]), f"something changes after the click on {step['target']}")

    def _was_false(self, cond: dict, target: Optional[str], before, seen) -> bool:
        """`cond` did not hold before the action, as far as that can be told without a read: waiting for it is enough.
        `before`: the tree read for `target`; a scoped one only tells about the window it was scoped to, and one from before a
        write about none. Then Windows' list tells whether the window was there."""
        from ..scope import listed, only_window, window_step
        from ..script import _state_of
        sel = cond["target"]
        if before is None or before in self._stale or before in self._partial and window_step(sel) != window_step(target):
            there = None if seen is None else listed(seen, sel)
            if there:                                       # its title is in the list: only "gone" is surely false
                return only_window(sel) and cond.get("state") == "gone" and "count" not in cond
            return there == [] and _state_of([], cond) is not None
        return _state_of(select(before, sel), cond) is not None

    def _reacted(self, step: dict, before, seen, back=None, typed: str = "", limit: float = REACTION_SECONDS) -> bool:
        """Wait until the app shows a change since `before` and `seen`, at most `limit`. Another window list is one, with
        no read; else the windows read for the step are read again and compared, and that tree is the next step's
        (`keep`). `typed`: text that must have arrived as well (`_arrived`). An app that stopped answering is at work: True."""
        end, last = self.b.now() + limit, None
        pause = WATCH if typed else max(WATCH, min(self._cost, self.poll))      # posted text is there at once
        while True:
            if back is None:
                if self.changed(seen, min(pause, max(0.0, end - self.b.now()))) and not typed:
                    return True
                if not self._answering():
                    return True
                back = self.look(step["target"])[0] if step.get("target") else self.snap()
            new = _look_of(back)
            if self._differs(before, back) and (not typed or _arrived(typed, before, back) or new == last):
                self.keep()
                return True
            if self.b.now() >= end:
                self.keep()
                return self.windows() != seen
            last, back, pause = new, None, self.poll
            if typed:                                    # a changed title says nothing about the last character
                seen = self.windows()

    def _differs(self, before, after) -> bool:
        """The two trees look different (not the focus or places), compared on the windows that both reads cover."""
        a, b = _look_of(before), _look_of(after)
        if (before in self._partial) == (after in self._partial) and a.keys() != b.keys():
            return True
        return any(a[h] != b[h] for h in a.keys() & b.keys())

    def _rewrite_if_lost(self, sel: str, value: str, tries: int = 3):
        """A write can land on a control the app is replacing (Windows 11 Notepad for about 0.5 s after a new tab:
        the tree still shows the old editor). Read the target back; while it is empty, find it again and write
        again (a whole value: repeating it is harmless). A control showing anything else (its own form of the
        value) is left alone; after `tries` the step passes as before, and its own expect says what is wrong. Returns the
        tree that shows what was written, None when the last write was not read back."""
        end = self.b.now() + self.timeout
        for _ in range(tries):
            self.b.sleep(self.poll)
            root, hits = self.look(sel)
            if not hits or (hits[0].value or "") != "" or self.b.now() >= end:
                return root
            self.b.act(hits[0], "set_value", value)
        return None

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


def _as_wanted(do: str, node) -> bool:
    """A checkbox that has the state `check` / `uncheck` wants (a mixed one is neither)."""
    return do in ("check", "uncheck") and (node.toggle or "off") == ("on" if do == "check" else "off")


def _look_of(tree) -> dict:
    """What each window of a tree shows, to compare with a later read. Not the focus: a press moves it at once, before the
    app has done anything."""
    return {w.hwnd or (w.role, w.name): [(n.role, n.name, n.shown_value, n.enabled, n.toggle, n.expand, n.selected,
                                          n.offscreen, n.range_value) for n in w.walk()] for w in tree.children}


def _typed_text(step: dict) -> str:
    """The end of what a `type` step types, after its last special key: it shows when all of it has arrived."""
    return re.split(r"\n|\t|\{[^{}]*\}", str(step.get("value") or ""))[-1] if step["do"] == "type" else ""


def _arrived(text: str, before, after) -> bool:
    """More controls show `text` than before."""
    def count(tree):
        return sum(text in (n.shown_value or "") for n in tree.walk())
    return count(after) > count(before)


def _still_disabled(what: str, seconds: float) -> str:
    from ..actions import still_disabled            # the words `ui_act` uses; not at the top: it loads COM
    return still_disabled(what, seconds)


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
    from ..script import checks_after
    steps = subst(cap["steps"], params)
    for i, step in enumerate(steps):
        try:
            runner.run_step(step, checks_after(steps, i, subst(cap["postcondition"], params)),
                            steps[i + 1]["do"] if i + 1 < len(steps) else None)
        except StepFailed as e:
            return {"step": i, "step_text": step, "error": str(e), "change": e.change}
        except Exception as e:  # noqa: BLE001 - any backend error is a failed attempt
            return {"step": i, "step_text": step, "error": f"{type(e).__name__}: {e}", "change": []}
    before = runner.snap()
    err = runner.check(subst(cap["postcondition"], params))
    if err:
        return {"step": len(steps), "step_text": "postcondition", "error": err, "change": report(before, runner.snap())}
    return None
