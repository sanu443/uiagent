"""MCP server (stdio, JSON-RPC 2.0) exposing uiagent to any MCP client:
GitHub Copilot in VS Code, Claude Code, Claude Desktop, Cursor, ...

No MCP SDK dependency on purpose: corporate PCs often block installing packages,
and the protocol subset needed here (initialize, tools/list, tools/call, ping) is small.

Run:  python -m uiagent mcp [--background]     (--background: on the hidden desktop, docs/background.md)
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
import traceback

from . import __version__
from . import actions as A
from . import recipe as R
from .explore import first as EF
from .model import REACTION_SECONDS
from .selector import SelectorError
from .session import ACTIONS, Session

PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

INSTRUCTIONS = """\
uiagent drives Windows desktop apps through the UI Automation tree: no screenshots, no
screen coordinates, and by default no mouse, keyboard or focus changes (input policy "no-input").

Start: ui_start(app) starts a registered app (or attaches to it when it runs); ui_attach picks any open window.

Fast path (fewest model turns):
1. ui_start or ui_attach, then ui_map: every screen of this app seen before, with how to open it.
   ui_map(screen="New Project") lists that screen's controls with selectors, so you can
   act without a snapshot.
2. ui_goto(screen) opens a known screen and returns its controls in the same reply.
3. ui_batch runs several steps in one call (fill a form, click OK, check the result).
4. Every ui_act / ui_batch reply already says what changed, and lists the controls of
   any window it opened ("opened"). Do not take a new snapshot just to see the result.
   The reply comes at the first visible change; more may follow, so give ui_act an "expect" for a result you rely on.
   "no visible change ... after watching it for N s": the app may still be working. Look or wait (ui_wait, ui_verify)
   before you repeat the action: pressing again could do it twice.
   On a big app, ui_act(changes=false) skips that report (and the reads it costs) for a step
   whose result you don't need; on a ref from your last snapshot it then reads only that control.
The map learns by itself: each window an action opens is recorded for the next run.

Explore first? When the reply of ui_start or ui_attach has "app_model", the app has no App Model: do what it says, which
the first time is to ask the user whether to explore the app first. Never explore on your own: ui_explore and
ui_learn are refused until the user said yes.

App Model (what uiagent has learned and proven about this app, see docs/app-model.md):
- ui_capability(query) first when asked to automate a workflow: it returns verified Capabilities
  (proven step lists with params) to compose, or "none" plus the nearest known area.
- ui_learn(goal) fills such a gap: explores only that branch, practises the workflow in the
  app's Sandbox and saves it as verified. It needs a configured agent and Sandbox; it is slow.
- Write down what you learn on the live app, as structured entries (the App Model renders its pages;
  you never write files): ui_note_screen (a Screen card of a known screen), ui_note_capability (a step
  list you worked out: saved "described", Practice verifies it), ui_note_online (facts from the web,
  "unverified"), ui_note_project (what one Project contains: its items, names, paths).

Log your run with ui_log (it does nothing to the app): a failed run is fixed later from this log alone.
kind="plan" once at the start (the task, your approach), kind="step" before each new attempt (what and
why), kind="finding" for what you learn about the app, and always end with kind="result": ok=true when
the task is done, ok=false when you stop without it, with where you got stuck and what you expected.

Safety (in Studio): on a real Project, an action that changes the app's state (OK, Finish, Apply,
Save, Delete, Run, Flash, a menu entry like those, Enter/Ctrl keys, a Screen card's dangerous control,
and every ui_goto and ui_learn call, since those act on the app by themselves) is refused until the user
approves that exact action; then try it again. Opening dialogs, typing into
fields, Cancel and reading are always fine. In a Sandbox (a playground Project) everything runs except a
dangerous action (a control or menu entry that flashes, programs, writes, erases or downloads to a device, one on
the app profile's deny list or a Screen card's danger list, a step with "danger"): it asks there too, since the
playground copies the Project, not the device.

Slow path: ui_snapshot -> ui_act -> ui_verify, one step at a time.
- Prefer click: it opens, presses and picks through UIA (Invoke, Toggle, SelectionItem, ExpandCollapse), with
  no mouse, also for list items and tiles you would double-click by hand (a start screen's "Blank workbook").
  double_click and right_click are always physical mouse input (refused under "no-input"); for a right-click
  menu use act(action="context_menu") instead.
- A text that reads like a command ("Open ...", "New ...") may be clickable although the tree calls it plain text: try
  click on it and check what changed. The method message:click means a click posted to its window (no mouse): the app
  never said the control is clickable, so "ok" only means it was sent. "message click sent, nothing changed": check, then
  try another way. A text marked {clickable} in a snapshot or in ui_map did react to such a click before.
- Targets are refs from the last snapshot (e.g. "e42", stable across snapshots) or
  selectors. Every snapshot line minus its [ref] is a valid selector:
  button "Finish" | edit[label="Project name"] | window "New" >> button "OK" |
  menubar > menuitem "File" | treeitem[name*="src"]:nth(0)
  Names are exact. Only in a window's name a * stands for any text: window "*new* - Notepad++*".
- Menu bars: use ui_menu to read and act(action="menu", value="File > New > Project")
  to fire items. This works without opening the menu on screen.
- Right-click menus: act(action="context_menu", target=<the item, row or cell>, value="New > Folder")
  selects the target, opens its context menu by window message (no mouse) and chooses the item. Native
  Win32 popups (Eclipse, Win32 apps) are fired through their menu handle; others (Office) through UIA.
  The result's method says which; if the control opens no menu, policy "keyboard" tries Shift+F10.
- Typing: act(action="type", target=..., value="text") posts the characters to the control's window
  (no real keyboard; "\n" = Enter, "\t" = Tab, "{F12}" a named key); action="keys" sends single keys ("enter",
  "f12"). Some apps (Excel cells) report set_value as done but ignore it: if a value does not
  stick when read back, use type.
- Dialogs are separate windows of the same app and appear in the same snapshot.
- When a target is missing or ambiguous, the error lists the closest candidates and
  their selectors.
- Save what worked with ui_recipe_start / ui_recipe_save, and replay it with ui_recipe_run.
- ui_screenshot is a last resort for controls the tree does not expose.
"""

BACKGROUND = """
This server works on a hidden desktop: the user doesn't see the apps you start, and you don't see the windows on
the user's screen. Start the app with ui_start (or ui_attach launch=...). If it is open on the user's desktop
the tool says so and starts nothing: ask the user, don't decide it yourself. The real mouse and keyboard don't
work here: only input policy "no-input" does.
An app you started stays open when you are done; say so at the end.
"""


def _schema(props: dict, required=()) -> dict:
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


S = {"type": "string"}
N = {"type": "number"}
B = {"type": "boolean"}
CHECK = {"type": "object", "properties": {
    "target": S, "state": {"type": "string", "enum": ["exists", "gone", "enabled", "disabled", "checked",
                                                      "unchecked", "expanded", "collapsed", "selected",
                                                      "focused", "visible"]},
    "value": S, "value_contains": S, "value_matches": S, "name": S, "name_contains": S,
    "text_contains": S, "count": {"type": "integer"}}}

TOOLS = [
    ("ui_windows", "List top-level windows (title, process, pid).", _schema({"filter": S})),
    ("ui_attach", "Choose the application to work on: by window title regex, process name or pid. "
                  "Optionally launch it first (launch = command line; name the program's .exe itself: what a script or shortcut "
                  "starts can't be checked in the background). In a Studio chat it always attaches to the "
                  "chat's app (its window pattern and process), never to another window, and launch needs the user's approval of that command line; "
                  "prefer ui_start. new_instance=true: with launch, only "
                  "after the user chose a second instance of an app that is open on their desktop. explore: the user's answer to "
                  "'explore this app first?' (true or false), only after you asked; it is remembered.",
     _schema({"window": S, "process": S, "pid": {"type": "integer"}, "launch": S, "timeout": N, "new_instance": B,
              "explore": B})),
    ("ui_start", "Start a registered app and attach to it; attaches only when it already runs. app = its id or name "
                 "(a wrong one lists them); in a Studio chat always the chat's app. It starts with its profile's own settings "
                 "when the profile has them, never the user's. In the background the app starts on "
                 "the hidden desktop; when the user has it open on theirs, nothing starts and you must ask the user. "
                 "new_instance=true only after the user chose a second instance. explore: the user's answer to 'explore "
                 "this app first?', only after you asked: false goes on without, true starts nothing and says how to show "
                 "the Exploration's plan; it is remembered.",
     _schema({"app": S, "new_instance": B, "explore": B})),
    ("ui_snapshot", "Compact outline of the app's UI tree (all its windows and dialogs). Each line: "
                    "[ref] role \"name\" #automationId label=... value=... {states}. Unnamed layout "
                    "panes are folded away; truncation is always announced.",
     _schema({"root": S, "max_depth": {"type": "integer"}, "max_nodes": {"type": "integer"},
              "interactive_only": B, "include_offscreen": B})),
    ("ui_find", "Find elements by selector; returns each match with a stable selector.",
     _schema({"selector": S, "limit": {"type": "integer"}}, ["selector"])),
    ("ui_describe", "Relations of one element: path of containers, label, siblings, children, "
                    "available actions, stable selector.", _schema({"target": S}, ["target"])),
    ("ui_act", "Perform an action and return what changed in the tree. Actions: "
               + ", ".join(sorted(ACTIONS)) + ". value is the text for set_value/type, the key spec for keys "
               "('f12', 'down enter'; chords like 'ctrl+s' need policy keyboard; under no-input type/keys post "
               "window messages to the control's window), the menu path for menu, the item path for context_menu (the target's "
               "right-click menu, opened without the mouse). expect: checks verified after the action. Prefer click "
               "(no mouse: through UIA, also for items you would double-click by hand); double_click and right_click are "
               "physical mouse input, refused under no-input; for a right-click menu use context_menu. "
               "A text that reads like a command (\"Open ...\") may be clickable: try click on it and check what changed "
               "(method message:click: sent to its window without the mouse). "
               "A disabled target or menu item is waited for within timeout (default 5 s), then refused with nothing sent; a missing "
               "menu item fails at once. "
               f"The reply comes at the first visible change, or after about {REACTION_SECONDS:g} s with how long it watched; with expect, when the "
               "checks hold. When nothing changed, check or wait before repeating the action: it was sent. "
               "changes=false: no change report and no 'opened' (saves reading the whole app, twice on a ref from your "
               "last snapshot); use it for steps whose result you don't need to see, or check with expect.",
     _schema({"action": {"type": "string", "enum": sorted(ACTIONS)}, "target": S, "value": S,
              "expect": {"type": "array", "items": CHECK},
              "policy": {"type": "string", "enum": list(A.POLICIES)},
              "window": S, "timeout": N, "changes": {"type": "boolean"}}, ["action"])),
    ("ui_menu", "Read a native menu bar without opening it: no path = top menus; "
                "'File' or 'File > New' = that submenu's items (dynamic menus are populated).",
     _schema({"path": S, "window": S})),
    ("ui_wait", "Wait until an element reaches a state (exists, gone, enabled, ...).",
     _schema({"target": S, "state": S, "timeout": N}, ["target"])),
    ("ui_verify", "Check expectations by reading the tree (polled until timeout). "
                  "Example: [{\"target\": \"treeitem \\\"Demo\\\"\", \"state\": \"exists\"}]",
     _schema({"checks": {"type": "array", "items": CHECK}, "timeout": N}, ["checks"])),
    ("ui_read", "Full text of an element (document text, value or name).", _schema({"target": S}, ["target"])),
    ("ui_screenshot", "LAST RESORT: PNG of the app window or one element, rendered off-screen. Use "
                      "only for controls the tree does not expose.", _schema({"target": S})),
    ("ui_recipe_start", "Start recording successful actions as a recipe.", _schema({"name": S}, ["name"])),
    ("ui_recipe_save", "Stop recording and save the recipe JSON (returns it). In a Studio chat the file is always "
                       "saved in the App Model's recipes/ folder: give a file name only; a path outside it is "
                       "refused.", _schema({"path": S}, ["path"])),
    ("ui_recipe_run", "Replay a recipe (file path or JSON text) step by step with verification. Between two actions it waits "
                        f"for the app to react, as ui_batch does ('no visible change within {REACTION_SECONDS:g} s').",
     _schema({"recipe": S, "params": {"type": "object"}, "stop_on_error": B}, ["recipe"])),
    ("ui_map", "What this app's GUI looks like, from earlier runs and ui_explore: known screens and "
               "how to open each one. screen=<name> lists its controls with selectors; screen='menus' "
               "gives the whole menu tree. Call it right after ui_attach.", _schema({"screen": S})),
    ("ui_explore", "Fill the GUI map up front: current windows plus the whole menu tree (nothing is "
                   "opened). dialogs=true also opens menu items ending in '...' one by one, records "
                   "each dialog and cancels it; destructive names (delete, exit, run, save, ...) are "
                   "never fired. include = regex to limit which menu paths are opened. On an app without an App Model "
                   "only after the user agreed to explore it.",
     _schema({"dialogs": B, "limit": {"type": "integer"}, "include": S})),
    ("ui_goto", "Open a screen by replaying the shortest known path (from ui_map) and return its "
                "controls. Errors list the known screens. In a Studio chat on a real Project it needs the "
                "user's approval first (it replays clicks).", _schema({"screen": S, "timeout": N}, ["screen"])),
    ("ui_batch", "Run several steps in one call and get one change report. Step format: "
                 "{\"do\": action|wait|expect|sleep, \"target\": selector, \"value\": ..., "
                 "\"expect\": [checks], \"optional\": bool}. Stops at the first failure unless "
                 "stop_on_error=false. Between two actions it waits for the first visible change, at most "
                 f"{REACTION_SECONDS:g} s; a step reported with 'no visible change within {REACTION_SECONDS:g} s' was sent, but the next one may "
                 "have acted on the old screen: put a wait or expect for something only the new screen has between them.",
     _schema({"steps": {"type": "array", "items": {"type": "object"}}, "stop_on_error": B}, ["steps"])),
    ("ui_park", "on=true moves the app's windows (and every dialog it opens later) off all "
                "monitors; they keep working. on=false brings them back.", _schema({"on": B}, ["on"])),
    ("ui_capability", "Is there a verified Capability (a proven, parameterized step list) for this "
                      "workflow in the attached app's App Model? Returns the matches with their params and "
                      "file, or 'none' plus the nearest known area and screen. No app actions.",
     _schema({"query": S}, ["query"])),
    ("ui_learn", "Fill a missing Capability: explore only the nearest area's branch for this Goal, then "
                 "practise it in the app's Sandbox (declared in its profile) and save it verified. Needs "
                 "UIAGENT_AGENT. Slow (minutes). Does nothing if ui_capability already finds one. In a Studio "
                 "chat on a real Project it needs the user's approval first.",
     _schema({"goal": S, "actions": {"type": "integer"}}, ["goal"])),
    ("ui_note_screen", "Write a Screen card into the App Model: what a screen the App Model already knows is for, "
                       "its fields, constraints and dangerous controls. screen = its window title (or card name). "
                       "The State becomes 'described'. Refused for a screen the crawler never recorded.",
     _schema({"screen": S, "purpose": S, "area": S,
              "fields": {"type": "array", "items": {"type": "object", "properties": {"name": S, "meaning": S}}},
              "constraints": {"type": "array", "items": S}, "danger": {"type": "array", "items": S}}, ["screen"])),
    ("ui_note_capability", "Write a Capability (a parameterized step list for one workflow) into the App Model: "
                           "{name, goal, area, params {name: {example}}, preconditions, steps [{do, target, value}], "
                           "postcondition [{target, state}]}. Saved 'described'; only Practice (ui_learn) verifies.",
     _schema({"capability": {"type": "object"}}, ["capability"])),
    ("ui_note_online", "Write what the web says about the app into the App Model's online research: a topic with a "
                       "short summary and its sources {url, title, date, facts: [short facts in your words]}. "
                       "Everything is 'unverified'. No page text.",
     _schema({"topic": S, "summary": S, "sources": {"type": "array", "items": {"type": "object", "properties": {
         "url": S, "title": S, "date": S, "facts": {"type": "array", "items": S}}}}}, ["topic"])),
    ("ui_note_project", "Write what one Project contains into its Project profile (kept apart from the app's "
                        "knowledge): entries {name, kind: text|list|path, value, meaning}. A cache: Scripts read "
                        "live values before acting.",
     _schema({"project": S, "entries": {"type": "array", "items": {"type": "object", "properties": {
         "name": S, "kind": S, "value": {}, "meaning": S}}}}, ["project", "entries"])),
    ("ui_log", "Write to this run's log (sanitized, kept on this PC; it does nothing to the app), so a run that "
               "fails can be understood and fixed later. kind=plan: once at the start, the task and how you will "
               "approach it. step: what you try next and why. finding: something you learned about the app (a "
               "dialog that appears, a control that ignores an action). result: once at the end, ok=true when the "
               "task is done, ok=false when you stop without it, text = why: where you got stuck and what you "
               "expected to see instead.",
     _schema({"kind": {"type": "string", "enum": ["plan", "step", "finding", "result"]}, "text": S, "ok": B},
             ["kind", "text"])),
    ("ui_policy", "Set the input policy: no-input (default, never touches mouse/keyboard/focus), "
                  "keyboard (may focus the window and send keys), mouse (may also click on an "
                  "element's tree-derived centre). Refused above this PC's cap (env UIAGENT_MAX_POLICY).",
     _schema({"policy": {"type": "string", "enum": list(A.POLICIES)}}, ["policy"])),
]


NOTE_TOOLS = ("ui_note_screen", "ui_note_capability", "ui_note_online", "ui_note_project")
GATED = ("ui_act", "ui_batch", "ui_recipe_run", "ui_goto", "ui_learn", "ui_start", "ui_attach")
UNATTACHED = NOTE_TOOLS + ("ui_windows", "ui_attach", "ui_start", "ui_policy", "ui_recipe_start", "ui_recipe_save", "ui_log")


class Server:
    """Studio starts this server per chat with UIAGENT_APP_MODEL (the App Model folder the note tools write to),
    UIAGENT_SAFETY (sandbox | ask: explore/gate.py) and UIAGENT_APPROVALS (where approval requests go). Without
    them the note tools use the attached app's App Model and no action is gated."""

    def __init__(self, session: Session | None = None, log=None):
        from .runlog import RunLog
        self.s = session or Session()
        self.app = None                         # the app it attached to (registered.py), for the explore-first question
        self.log = log if log is not None else RunLog.from_env("mcp")   # UIAGENT_LOG: sanitized call log (runlog.py)

    # ---- App Model and safety (Studio chats) -------------------------------------
    def _folder(self):
        return os.environ.get("UIAGENT_APP_MODEL") or None

    def _model(self):
        from .explore.appmodel import AppModel
        folder = self._model_folder()
        return AppModel.at(folder) if folder else AppModel(self.s.app_name())

    def _model_folder(self):
        """The App Model folder of the app this server works on: the chat's, else the registered app's own."""
        return self._folder() or (self.app or {}).get("model_dir")

    def _label(self, target) -> str:
        import re
        from .explore.gate import label_from
        if not re.fullmatch(r"e\d+", str(target or "")):
            return label_from(target)
        try:                                   # a ref ("e42"): its name from the live tree
            return self.s.resolve(target).name or label_from(target)
        except Exception:  # noqa: BLE001 - fall back to the selector text
            return label_from(target)

    def _guard(self, name: str, a: dict):
        """Refuse a state-changing action outside a Sandbox until the user approved it (explore/gate.py; ui_goto and
        ui_learn always count as one, as they act by themselves; so do `ui_attach(launch=…)` of anything but the chat's
        app as it is, and a second instance); keep recipe files inside the App Model (the agent
        has no general file write). Returns (gate, approvals the call relies on) for `call` to spend once it ran."""
        from pathlib import Path
        if name == "ui_recipe_save" and self._folder():
            root = (Path(self._folder()) / "recipes").resolve()
            p = (root / a["path"]).resolve()
            if root not in p.parents:
                raise PermissionError("recipes are saved inside the App Model (recipes/): give a file name only")
            a["path"] = str(p)
            return None, []
        if name not in GATED or not os.environ.get("UIAGENT_SAFETY"):
            return None, []
        command = a.get("launch") if name == "ui_attach" else None
        if name in ("ui_start", "ui_attach") and not a.get("new_instance"):
            from .registered import plain
            if not command or plain(command):       # the chat's own app, as it is: the already-open rule is enough
                return None, []
        from .explore.gate import Gate
        gate = Gate.from_env(self._model())
        if name in ("ui_goto", "ui_learn"):         # tools that act by themselves: the whole call is the action
            return gate, [gate.check(name, name[3:], str(a.get("screen") or a.get("goal") or ""))]
        if command:                                 # the user decides about this very command line
            return gate, [gate.check(name, "new_instance" if a.get("new_instance") else "launch", f"`{command}`")]
        if name in ("ui_start", "ui_attach"):
            return gate, [gate.check(name, "new_instance", os.environ.get("UIAGENT_APP_NAME") or "instance of the app")]
        if name == "ui_act":
            steps = [{"do": a.get("action"), "target": a.get("target"), "value": a.get("value")}]
        elif name == "ui_batch":
            steps = a.get("steps") or []
        else:
            rec = a.get("recipe")
            try:
                rec = json.loads(rec) if str(rec).lstrip().startswith("{") else json.loads(Path(rec).read_text("utf-8"))
            except (OSError, ValueError):
                raise PermissionError("in a Studio chat a recipe must be readable to be checked before it runs")
            steps = rec.get("steps") or []
        used = []                                   # every step is checked before any runs: one waiting = none run
        for st in steps:
            do = st.get("do") or st.get("action")
            if do in ("wait", "expect", "sleep", None):
                continue
            used.append(gate.check(name, do, self._label(st.get("target")) if do != "menu" else "", st.get("value"),
                                   st.get("danger")))
        return gate, used

    def _reattach(self, name: str) -> None:
        """A Studio chat's server pinned to its app (UIAGENT_APP_WINDOW / _PROCESS / _PID) attaches to it again by
        itself when it isn't attached (a provider may restart the server between turns). Failing is fine: the tool
        then says "no application attached" as before."""
        if name in UNATTACHED or getattr(self.s, "pid", 0) is not None:
            return
        window, process = os.environ.get("UIAGENT_APP_WINDOW"), os.environ.get("UIAGENT_APP_PROCESS")
        pid = int(os.environ["UIAGENT_APP_PID"]) if os.environ.get("UIAGENT_APP_PID", "").isdigit() else None
        if not (window or process or pid):
            return
        try:
            self.s.attach(window=window or None, pid=pid, process=process or None, timeout=0)
        except Exception:  # noqa: BLE001 - the app isn't running: the tool's own error says so
            pass

    # ---- tool implementations -------------------------------------------------
    def call(self, name: str, a: dict):
        from . import background as BG
        self._reattach(name)
        gate, approvals = self._guard(name, a)
        try:
            out = self._call(name, a)
        except (LookupError, PermissionError, SelectorError, BG.AlreadyOpen):   # nothing was pressed (not attached, no such
            raise                   # control, refused by input policy, a malformed selector) or started: kept
        except Exception:
            if gate:
                gate.spend([r for r in approvals if r])
            raise
        if gate:
            gate.spend([r for r in approvals if r])  # the action ran: its approvals are used
        return out

    def _call(self, name: str, a: dict):
        s = self.s
        if name in NOTE_TOOLS:
            from .explore import knowledge as K
            m = self._model()
            if name == "ui_note_screen":
                return K.note_screen(m, a["screen"], a.get("purpose", ""), a.get("area", ""), a.get("fields"),
                                     a.get("constraints"), a.get("danger"))
            if name == "ui_note_capability":
                return K.note_capability(m, a["capability"])
            if name == "ui_note_online":
                return K.note_online(m, a["topic"], a.get("summary", ""), a.get("sources"))
            return K.note_project(m, a["project"], a.get("entries"))
        if name == "ui_windows":
            return s.windows(a.get("filter"))
        if name == "ui_attach":
            # a Studio chat is about one app: its window pattern and process replace the agent's, so another
            # program, or another instance of the same one (the user's own work), is never attached; UIAGENT_APP_PID:
            # the one instance Studio started on the chat's playground (studio/approvals.py)
            window = os.environ.get("UIAGENT_APP_WINDOW") or a.get("window")
            process = os.environ.get("UIAGENT_APP_PROCESS") or a.get("process")
            pinned = os.environ.get("UIAGENT_APP_PID", "")
            pid = int(pinned) if pinned.isdigit() else a.get("pid")
            from . import registered as RG
            if a.get("launch") and not pinned:
                found = RG.launch(s, a["launch"], window, a.get("timeout", 60), bool(a.get("new_instance")))
            else:
                found = s.attach(window=window, pid=pid, process=process, timeout=a.get("timeout", 5))
            self.app = RG.attached(found)
            self._keep_answer(self.app, a)
            return self._noted(found, self.app)
        if name == "ui_start":
            from . import registered as RG
            app = RG.find(a.get("app") or "")
            self._keep_answer(app, a)           # also when the app then can't be started
            if a.get("explore") is True and not EF.has_model(app):      # the Exploration starts the app itself
                return {"started": False, "app_model": EF.note(app)}
            found = RG.start(s, app, bool(a.get("new_instance")))
            self.app = app
            return self._noted(found, app)
        if name == "ui_snapshot":
            kw = {k: a[k] for k in ("max_depth", "max_nodes", "interactive_only", "include_offscreen") if k in a}
            return s.snapshot(root=a.get("root"), **kw)
        if name == "ui_find":
            return s.find(a["selector"], a.get("limit", 20))
        if name == "ui_describe":
            return s.describe(a["target"])
        if name == "ui_act":
            return s.act(a["action"], a.get("target"), a.get("value"), expect=a.get("expect"),
                         policy=a.get("policy"), window=a.get("window"), timeout=a.get("timeout", 5),
                         changes=a.get("changes", True) is not False)
        if name == "ui_menu":
            return s.menu(a.get("path"), a.get("window"))
        if name == "ui_wait":
            return s.wait_for(a["target"], a.get("state", "exists"), a.get("timeout", 10))
        if name == "ui_verify":
            return s.expect(a["checks"], a.get("timeout", 5))
        if name == "ui_read":
            return s.read(a["target"])
        if name == "ui_screenshot":
            return {"__image__": s.screenshot(a.get("target"))}
        if name == "ui_recipe_start":
            s.record_start(a["name"])
            return f"recording {a['name']!r}"
        if name == "ui_recipe_save":
            rec = s.record_stop()
            path = R.save(rec, a["path"])
            return {"saved": path, "recipe": rec}
        if name == "ui_recipe_run":
            rep = R.run(a["recipe"], s, a.get("params"), a.get("stop_on_error", True))
            return R.format_report(rep)
        if name == "ui_map":
            return s.gui_map(a.get("screen"))
        if name in ("ui_explore", "ui_learn"):
            EF.check(self._app())
        if name == "ui_explore":
            return s.explore(dialogs=a.get("dialogs", False), limit=a.get("limit", 25), include=a.get("include"))
        if name == "ui_goto":
            r = s.goto(a["screen"], a.get("timeout", 15))
            return "\n".join([f"screen {r['screen']!r} via: " + "; ".join(r["steps"]), r["snapshot"]])
        if name == "ui_batch":
            return s.batch(a["steps"], a.get("stop_on_error", True))
        if name == "ui_park":
            return s.park(a["on"])
        if name == "ui_capability":
            from .explore import lookup
            r = lookup(s.app_name(), a["query"], folder=self._model_folder())
            if r["found"]:
                return r
            n = r["nearest"]
            return (f"none: no verified Capability for {a['query']!r}. Nearest known: area {n.get('area')!r}, "
                    f"screen {n.get('title')!r}. ui_learn(goal) can fill the gap.")
        if name == "ui_learn":
            from .explore import Budget, fill_gap
            from .explore.config import make_agent, make_backend
            agent = make_agent()
            if agent is None:
                raise RuntimeError("no agent configured: set UIAGENT_AGENT (see docs/app-model/agent.md)")
            return fill_gap(s.app_name(), a["goal"], make_backend(s.pid), agent,
                            budget=Budget(actions=a.get("actions", 30)), folder=self._model_folder())
        if name == "ui_log":
            if not self.log:
                return "not logged: this server runs with the run log off (UIAGENT_LOG=off)"
            fields = {"text": a["text"]}
            if a["kind"] == "result":
                fields["ok"] = bool(a.get("ok"))
                if not fields["ok"]:
                    fields["screen"] = self._screen()
            self.log.event("agent." + a["kind"], **fields)
            return "logged"
        if name == "ui_policy":
            s.policy = A.check_cap(a["policy"])
            return f"policy = {s.policy}"
        raise KeyError(f"unknown tool {name}")

    def _app(self):
        """The app this server works on; after a re-attach that no tool call made, the chat's."""
        from . import registered as RG
        return self.app or RG.attached({}) if os.environ.get("UIAGENT_APP_MODEL") else self.app

    @staticmethod
    def _keep_answer(app: dict, a: dict) -> None:
        if isinstance(a.get("explore"), bool):
            EF.remember(app["id"], EF.YES if a["explore"] else EF.NO)

    @staticmethod
    def _noted(found: dict, app: dict) -> dict:
        """The reply of an attach, with what the agent must know about an app without an App Model."""
        note = EF.note(app)
        return {**found, "app_model": note} if note else found

    def _screen(self, max_nodes: int = 120) -> str:
        """The attached app's interactive controls now (for the log at a failure), or "" when unreadable."""
        try:
            from .model import render
            return render(self.s.snap(), interactive_only=True, max_nodes=max_nodes, with_ref=False)
        except Exception:  # noqa: BLE001 - a diagnostic must never fail the call
            return ""

    # ---- JSON-RPC ---------------------------------------------------------------
    def handle(self, msg: dict):
        mid = msg.get("id")
        method = msg.get("method")
        if mid is None:  # notification
            return None
        try:
            if method == "initialize":
                from . import background as BG
                want = (msg.get("params") or {}).get("protocolVersion")
                ver = want if want in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
                if self.log:
                    client = (msg.get("params") or {}).get("clientInfo") or {}
                    self.log.event("mcp.init", client=client.get("name", ""), protocol=ver,
                                   strict=self.log.san.strict, names_only=self.log.san.names_only)
                res = {"protocolVersion": ver, "capabilities": {"tools": {"listChanged": False}},
                       "serverInfo": {"name": "uiagent", "version": __version__},
                       "instructions": INSTRUCTIONS + (BACKGROUND if BG.hidden() else "")}
            elif method == "ping":
                res = {}
            elif method == "tools/list":
                res = {"tools": [{"name": n, "description": d, "inputSchema": sch} for n, d, sch in TOOLS]}
            elif method == "tools/call":
                p = msg.get("params") or {}
                res = self._tool(p.get("name"), p.get("arguments") or {})
            else:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
        except Exception as e:  # noqa: BLE001
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)}}
        return {"jsonrpc": "2.0", "id": mid, "result": res}

    def _tool(self, name, args):
        if name not in {t[0] for t in TOOLS}:
            return {"content": [{"type": "text", "text": f"unknown tool {name}"}], "isError": True}
        from . import background as BG
        t = time.perf_counter()
        try:
            out = self.call(name, args)
        except Exception as e:  # noqa: BLE001 - tool errors go back to the model, not the transport
            text = f"{type(e).__name__}: {e}"
            if self.log:
                extra = {} if name in UNATTACHED else {"screen": self._screen()}   # what the app showed instead
                self.log.event("mcp.call", tool=name, args=args, ok=False, seconds=round(time.perf_counter() - t, 3),
                               error=text, **extra)
            if not isinstance(e, (LookupError, ValueError, RuntimeError, PermissionError)):
                text += "\n" + traceback.format_exc(limit=3)
            out = {"content": [{"type": "text", "text": text}], "isError": True}
            if isinstance(e, BG.AlreadyOpen):           # a question, answered by this argument (uiagent call: exit 2)
                out["_meta"] = {"question": "new_instance"}
            return out
        if self.log and name != "ui_log":                  # ui_log wrote its own agent.* event
            shown = "<image>" if isinstance(out, dict) and "__image__" in out else out
            self.log.event("mcp.call", tool=name, args=args, ok=True, seconds=round(time.perf_counter() - t, 3),
                           result=shown)
        if isinstance(out, dict) and "__image__" in out:
            return {"content": [{"type": "image", "mimeType": "image/png",
                                 "data": base64.b64encode(out["__image__"]).decode()}]}
        text = out if isinstance(out, str) else json.dumps(out, indent=1, ensure_ascii=False)
        return {"content": [{"type": "text", "text": text}], "isError": False}



def default_log():
    """The run log of `uiagent mcp`: on by default. UIAGENT_LOG names the file or folder; unset, the default folder
    (%LOCALAPPDATA%\\uiagent\\logs); "off" (or 0/no/none/false), no log (None)."""
    from .headless import log_target
    from .runlog import OFF, RunLog
    if os.environ.get("UIAGENT_LOG", "").strip().lower() in OFF:
        return None
    return RunLog.from_env("mcp", log_target())


def serve(stdin=None, stdout=None):
    stdin = stdin or sys.stdin
    out = stdout or sys.stdout
    sys.stdout = sys.stderr  # stray prints must never corrupt the protocol stream
    srv = Server(log=default_log())
    try:
        first = True
        for line in stdin:
            if first:                   # Windows PowerShell starts redirected stdin with a UTF-8 BOM (code page 65001)
                line, first = line.lstrip("﻿"), False
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                out.write(json.dumps({"jsonrpc": "2.0", "id": None,
                                      "error": {"code": -32700, "message": "parse error"}}) + "\n")
                out.flush()
                continue
            msgs = msg if isinstance(msg, list) else [msg]
            replies = [r for r in (srv.handle(m) for m in msgs) if r is not None]
            for r in replies:
                out.write(json.dumps(r, ensure_ascii=False) + "\n")
            out.flush()
    finally:
        from . import background as BG
        BG.save()                       # apps that a launcher started after their window was up
