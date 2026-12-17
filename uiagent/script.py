"""Scripts: step lists that drive an app with no LLM (ADR 0003), the runtime that runs them, and the Python
generated from them.

A Script is a step list in the Capability step schema (uiagent/explore/practice.py):

    {"title": "Create a Java project", "group": "Projects", "status": "draft",
     "app": {"window": "Eclipse", "process": "eclipse.exe"},
     "params": [{"name": "project", "label": "Project name", "default": "Demo"}],
     "steps": [{"do": "menu", "value": "File > New > Java Project"},
               {"do": "wait", "target": "window \\"New Java Project\\""},
               {"do": "set_value", "target": "... >> edit[label=\\"Project name\\"]", "value": "${project}",
                "say": "Type the project name"},                  # optional plain-language text
               {"do": "expect", "target": "treeitem \\"${project}\\"", "state": "exists"}],
     "postcondition": [{"target": "treeitem \\"${project}\\"", "state": "exists"}]}

Step kinds (`STEPS`): click/invoke, set_value, type (text posted as keystrokes to the target's window,
no real keyboard: `\\n` Enter, `\\t` Tab, `{F12}`; uiagent/keymsg.py), keys (single named keys: "f12", "down enter"),
select, toggle, check/uncheck, expand, close, menu, context_menu, wait, expect.

- `normalize(script)` validates and fills defaults (a Capability's `{name: {example}}` params are accepted);
  `opened(script)` is the same for one saved earlier, which may hold a wait state `normalize` refuses.
- `say(step)` / `steps_text(script, values)`: the plain-language step list Studio shows.
- Typed Parameters (kind, target, screen, options, group): `coerce`, `problems` (validation), `concrete` (the
  steps with values filled in, `each` steps repeated per ticked item); see "typed Parameters" below.
- `run(script, values, backend)` yields events: `start`, one `step` per step and postcondition
  (`ok`; a failure carries `expected`, `found`, `change`), then `done`. It stops at the first failure.
  Steps run through the Practice `Runner`, on any Backend (`uiagent/explore/backend.py`).
- `generate(script)` is the Python file for "Show code" and export: it embeds the step list and calls
  `main`, so a terminal run and a Studio run go through the same `run`.
- `main(script)`: values from `params()`, a Backend from `backend_for()`, prints `::step` lines
  (`--json`: one JSON event per line); exit code 0 = passed, 1 = a step failed, 2 = no app.

- `${env.DOCUMENTS}` in a step is that folder on the PC that runs it (`FOLDERS`); `warnings(script)`: a star in a name that
  is no wildcard there.

Helpers kept from hand-written Python Scripts (still listed and runnable in Studio):
the `# uiagent-script:` header (`header`, `with_header`), `params` and `step`.

    py scripts/create_a_project.py --param project=Demo
Values come from: defaults < the Parameter file `<name>.params.json` next to the script <
UIAGENT_PARAMS (JSON) < `--param name=value`.
Each step prints one line `::step <ok|fail> <seconds> <text>`.
"""
from __future__ import annotations

import importlib
import json
import os
import pprint
import re
import sys
import time
from contextlib import contextmanager
from typing import Iterator, Optional

from .model import REACTION_SECONDS

BUSY_NOTE = ("sent; the app is busy with it and answers no message: never run this step again; the next step waits for "
             "the app to answer within its timeout (give a `wait` step one long enough)")

NO_REACTION_NOTE = (f"sent; no visible change in the app within {REACTION_SECONDS:g} s, so the next step may act on the old screen: if this action "
                    "changes the screen, add a `wait` for something only the new screen has")

HEADER = re.compile(r"^#\s*uiagent-script:\s*(\{.*\})\s*$")


def header(text: str) -> dict:
    """The metadata in a Script's first line, or {} if it has none."""
    first = text.lstrip("﻿").split("\n", 1)[0].rstrip("\r")
    m = HEADER.match(first)
    if not m:
        return {}
    try:
        meta = json.loads(m.group(1))
    except ValueError:
        return {}
    return meta if isinstance(meta, dict) else {}


def with_header(text: str, meta: dict) -> str:
    """`text` with its header line replaced by (or prefixed with) `meta`."""
    line = "# uiagent-script: " + json.dumps(meta, ensure_ascii=False)
    if header(text):
        return line + ("\n" + text.split("\n", 1)[1] if "\n" in text else "\n")
    return line + "\n" + text


def params(defaults: dict, argv=None, script: str = None) -> dict:
    """Defaults < Parameter file next to the script < UIAGENT_PARAMS (JSON) < `--param name=value`."""
    out = dict(defaults)
    script = script or (sys.argv[0] if sys.argv and sys.argv[0] else "")
    if script.endswith(".py"):
        pf = script[:-3] + ".params.json"
        if os.path.isfile(pf):
            with open(pf, encoding="utf-8") as f:
                out.update(json.load(f))
    env = os.environ.get("UIAGENT_PARAMS")
    if env:
        out.update(json.loads(env))
    args = sys.argv[1:] if argv is None else argv
    for i, a in enumerate(args):
        if a == "--param" and i + 1 < len(args) and "=" in args[i + 1]:
            k, v = args[i + 1].split("=", 1)
            out[k] = v
    return out


@contextmanager
def step(name: str):
    """Times one step and prints `::step ok|fail <s> <name>`; a failure ends the Script with exit code 1."""
    log = _py_log() if os.environ.get("UIAGENT_LOG") else None
    t = time.time()
    try:
        yield
    except Exception as e:
        print(f"::step fail {time.time() - t:.2f} {name}", flush=True)
        print(f"::error {type(e).__name__}: {e}", flush=True)
        if log:
            log.event("py.step", text=name, ok=False, seconds=round(time.time() - t, 3),
                      found=f"{type(e).__name__}: {e}", expected=name)
        raise SystemExit(1)
    print(f"::step ok {time.time() - t:.2f} {name}", flush=True)
    if log:
        log.event("py.step", text=name, ok=True, seconds=round(time.time() - t, 3))


_PY_LOG = []


def _py_log():
    """One RunLog per Python Script process (UIAGENT_LOG: `uiagent test` passes its own file)."""
    if not _PY_LOG:
        from .runlog import RunLog
        _PY_LOG.append(RunLog.from_env("py"))
    return _PY_LOG[0]


# ------------------------------------------------------------------ step lists

PLACEHOLDER = re.compile(r"\$\{(\w+)\}")
FOLDER = re.compile(r"\$\{env\.(\w+)\}")
# The folders a Script can name without a Parameter, `${env.DOCUMENTS}`: no other variable, because a Script comes from
# an agent or another PC, and the environment also holds tokens.
KNOWN_FOLDERS = {"DOCUMENTS": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}", "DESKTOP": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
                 "DOWNLOADS": "{374DE290-123F-4565-9164-39C4925E467B}"}
FOLDERS = (*KNOWN_FOLDERS, "USERPROFILE", "TEMP")
ACTION_STEPS = ("click", "invoke", "set_value", "type", "keys", "select", "toggle", "check", "uncheck", "expand",
                "close")
STEPS = ACTION_STEPS + ("menu", "context_menu", "wait", "expect", "read")
READS = ("value", "name", "text", "range_value")      # what a `read` step reads (`what`; default: value, else name)
STATES = ("exists", "gone", "enabled", "disabled", "checked", "unchecked", "selected", "expanded", "collapsed")

# What a check may say besides `target` and `state`: the keys of `ui_verify` (Session.check), on the first match.
CHECK_KEYS = ("count", "name", "name_contains", "value", "value_contains", "value_matches", "text_contains",
              "range_value", "range_at_least")
NUMBER_KEYS = ("range_value", "range_at_least")         # a range control's value (a progress bar): a number


def placeholders(obj) -> set:
    """Names of the `${name}` placeholders used anywhere in `obj`."""
    if isinstance(obj, str):
        return set(PLACEHOLDER.findall(obj))
    if isinstance(obj, dict):
        return set().union(*(placeholders(v) for v in obj.values())) if obj else set()
    if isinstance(obj, list):
        return set().union(*(placeholders(v) for v in obj)) if obj else set()
    return set()


def fill(obj, values: dict):
    """`obj` with every `${name}` replaced by its value (unknown names are left as they are)."""
    if isinstance(obj, str):
        return PLACEHOLDER.sub(lambda m: _text(values[m.group(1)]) if m.group(1) in values else m.group(0), obj)
    if isinstance(obj, list):
        return [fill(v, values) for v in obj]
    if isinstance(obj, dict):
        return {k: fill(v, values) for k, v in obj.items()}
    return obj


def _known_folder(name: str) -> str:
    """Where Windows keeps the user's Documents, Desktop or Downloads (they can be moved, say into OneDrive)."""
    import ctypes
    from uuid import UUID
    out, shell = ctypes.c_wchar_p(), ctypes.WinDLL("shell32")
    shell.SHGetKnownFolderPath.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p]
    err = shell.SHGetKnownFolderPath(UUID(KNOWN_FOLDERS[name]).bytes_le, 0, None, ctypes.byref(out))
    path = out.value
    free = ctypes.WinDLL("ole32").CoTaskMemFree
    free.argtypes = [ctypes.c_void_p]
    free(ctypes.cast(out, ctypes.c_void_p))
    if err or not path:
        raise OSError(f"Windows does not say where the {name} folder is ({err & 0xFFFFFFFF:#x})")
    return path


def _with_folders(obj, braces: bool = False):
    """`obj` with every `${env.FOLDER}` (`FOLDERS`) replaced by its path: the environment variable of that name, else
    Windows' known folder. Any other name is left as it is (`_unknown_folders`). `braces`: for a `type` step, where a
    path's `{` and `}` are doubled so that they are typed."""
    def path(m) -> str:
        name = m.group(1).upper()
        if name not in FOLDERS:
            return m.group(0)
        p = os.environ.get(name) or (_known_folder(name) if name in KNOWN_FOLDERS else m.group(0))
        return p.replace("{", "{{").replace("}", "}}") if braces else p
    if isinstance(obj, str):
        return FOLDER.sub(path, obj)
    if isinstance(obj, list):
        return [_with_folders(v, braces) for v in obj]
    if isinstance(obj, dict):
        return {k: _with_folders(v, braces and k == "value") for k, v in obj.items()}
    return obj


def _unknown_folders(obj) -> Optional[str]:
    """Why a `${env.NAME}` in `obj` can't be filled in, or None."""
    bad = sorted({m for m in FOLDER.findall(json.dumps(obj)) if m.upper() not in FOLDERS})
    return (f"{', '.join('${env.' + b + '}' for b in bad)} is not a folder a Script can name: use one of "
            f"{', '.join(FOLDERS)}, or a Parameter") if bad else None


def warnings(script: dict) -> list:
    """What is allowed in this Script and probably not meant, one line each; told when it is saved or shown."""
    from .selector import SelectorError, literal_star
    out = []
    post = script.get("postcondition") or []
    steps = [(f"step {i}", s) for i, s in enumerate(script.get("steps") or [], 1)]
    for where, s in steps + [("postcondition", c) for c in ([post] if isinstance(post, dict) else post)]:
        for sel in filter(None, (c.get("target") for c in [s, *(s.get("checks") or []), *(s.get("expect") or [])])):
            try:
                name = literal_star(str(sel))
            except SelectorError:
                continue
            if name:
                out.append(f'{where}: the `*` in "{name}" is part of the name, not a wildcard (it is one only in the quoted '
                           'name of a window): use [name*="..."] for a part of a name')
    return out


def _conditions(step: dict) -> list:
    if step.get("checks"):
        return [dict(c) for c in step["checks"]]
    return [{k: v for k, v in step.items() if k not in ("do", "say", "danger", "each", "expect", "checks", "optional")}]


def _bad_condition(c: dict) -> Optional[str]:
    """Why `c` can't be checked, or None: what is not understood must never count as passed."""
    if c.get("state", "exists") not in STATES:
        return f"{c.get('state')!r} is not a check uiagent knows: `state` is one of {', '.join(STATES)}"
    for k in NUMBER_KEYS:
        if k in c and not _number(c[k]):
            return f"{k} is a number (a progress bar's value: 100), not {c[k]!r}"
    unknown = [k for k in c if k not in ("target", "state", "timeout", "say") + CHECK_KEYS]
    return (f"{', '.join(map(repr, unknown))} is not a check uiagent knows: use `state`, "
            + ", ".join(f"`{k}`" for k in CHECK_KEYS)) if unknown else None


def _number(v) -> bool:
    try:
        float(v)
    except (TypeError, ValueError):
        return False
    return not isinstance(v, bool)


def check_conditions(script: dict) -> None:
    """ValueError when a check of the Script has a key or state nobody evaluates. Asked when a Script is saved; one
    saved earlier can still be opened, and its run fails at that check."""
    post = script.get("postcondition") or []
    conds = [("postcondition", c) for c in ([post] if isinstance(post, dict) else post)]
    for i, s in enumerate(script.get("steps") or [], 1):
        own = _conditions(s) if s.get("do") in ("expect", "wait") else []
        conds += [(f"step {i}", c) for c in own + list(s.get("expect") or [])]
    for where, c in conds:
        bad = _bad_condition(c)
        if bad:
            raise ValueError(f"{where}: {bad}")


def normalize(script: dict) -> dict:
    """A valid Script with defaults filled in; ValueError says what is wrong. For a Script that is taken in (saved,
    imported); one already saved goes through `opened`."""
    script = opened(script)
    _known_states(c for s in script["steps"] if s["do"] == "wait" for c in _conditions(s))
    bad = _unknown_folders([script["steps"], script["postcondition"]])
    if bad:
        raise ValueError(bad)
    return script


def _known_states(conds) -> None:
    for c in conds:
        if c.get("state", "exists") not in STATES:
            raise ValueError(f"unknown state {c.get('state')!r} (use {', '.join(STATES)})")


def opened(script: dict) -> dict:
    """`normalize` for a Script saved earlier: a wait for a state nobody knows is let through, so the Script can still
    be opened and repaired; its run fails at that step (_state_of)."""
    if not isinstance(script, dict):
        raise ValueError("a Script is a JSON object")
    params = script.get("params") or []
    if isinstance(params, dict):                     # Capability style: {name: {example, description}} or {name: default}
        params = [{"name": k, **(v if isinstance(v, dict) else {"default": v})} for k, v in params.items()]
    out_params = []
    for p in params:
        if not isinstance(p, dict) or not re.fullmatch(r"\w+", str(p.get("name") or "")):
            raise ValueError(f"a Parameter needs a name made of letters, digits or _: {p!r}")
        q = {k: v for k, v in p.items() if k != "example"}
        if "default" not in q and "example" in p:
            q["default"] = p["example"]
        out_params.append(q)
    if len({p["name"] for p in out_params}) != len(out_params):
        raise ValueError("two Parameters have the same name")
    steps = script.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ValueError("a Script needs a non-empty list of steps")
    for i, s in enumerate(steps, 1):
        if not isinstance(s, dict) or s.get("do") not in STEPS:
            raise ValueError(f"step {i}: `do` must be one of {', '.join(STEPS)}")
        if s["do"] == "menu" and not (s.get("value") or s.get("path")):
            raise ValueError(f"step {i}: a menu step needs `value` (File > New > ...)")
        if s["do"] == "context_menu" and not (s.get("value") or s.get("path")):
            raise ValueError(f"step {i}: a context_menu step needs `value` (the item path, New > Folder)")
        if s["do"] in ("type", "keys") and not str(s.get("value") or ""):
            raise ValueError(f"step {i}: a {s['do']} step needs a `value` (the text, or the keys: enter, f12)")
        if s["do"] == "read" and not re.fullmatch(r"\w+", str(s.get("as") or "")):
            raise ValueError(f"step {i}: a read step needs `as`, the name of the value in the run's result (letters, "
                             "digits, _)")
        if s["do"] == "read" and s.get("what", "value") not in READS:
            raise ValueError(f"step {i}: a read step's `what` is one of {', '.join(READS)}")
        if s.get("optional") and not s.get("target"):
            raise ValueError(f"step {i}: an optional step needs a `target`: it is skipped when that does not appear")
        if s["do"] != "menu" and not s.get("target") and not s.get("checks"):
            raise ValueError(f"step {i}: a {s['do']} step needs a `target` selector")
    post = script.get("postcondition") or []
    post = [post] if isinstance(post, dict) else list(post)
    _known_states(post + [c for s in steps if s["do"] == "expect" for c in _conditions(s)])
    unknown = placeholders(steps) | placeholders(post) | {s["each"] for s in steps if s.get("each")}
    unknown -= {p["name"] for p in out_params}
    if unknown:
        raise ValueError(f"the steps use {', '.join('${' + n + '}' for n in sorted(unknown))}, "
                         "which is not a Parameter of this Script")
    out_params = [_typed(p, steps) for p in out_params]
    return {**script, "title": str(script.get("title") or "").strip() or "Untitled script",
            "group": str(script.get("group") or "").strip() or "Ungrouped",
            "status": script.get("status") or "draft", "app": dict(script.get("app") or {}),
            "params": out_params, "steps": steps, "postcondition": post}


def defaults(script: dict) -> dict:
    return {p["name"]: p["default"] for p in opened(script)["params"]}


# ------------------------------------------------------------- typed Parameters
#
# A Parameter: {name, label?, kind, default, required?, options?, target, screen, group?, help?}
#   kind     text | longtext | checkbox | choice | checklist | file | folder (inferred from its use when missing:
#            a `check`/`uncheck` step whose value is ${name} -> checkbox; a step with "each": name -> checklist)
#   target   the selector of the control it fills, screen the window that control is on (both inferred from the
#            first step using ${name} when missing)
#   options  the values a choice / checklist allows (Studio prefers the ones Exploration measured)
#   source   where a choice's / checklist's options are read from when the form opens: {"list": selector,
#            "screen"?: window title} (Studio reads them live, read-only; studio/projectprofile.py)
#   group    the form section it is shown in (the agent decides the layout)
# Steps for the non-text kinds:
#   {"do": "check", "target": "... checkbox \"Add sample code\"", "value": "${sample}"}   ticks it when true, else unticks
#   {"do": "check", "target": "... checkbox \"${modules}\"", "each": "modules"}           once per ticked item

KINDS = ("text", "longtext", "checkbox", "choice", "checklist", "file", "folder")
TRUE = ("true", "1", "yes", "on", "checked")
FALSE = ("false", "0", "no", "off", "unchecked", "")


def window_of(selector: str) -> str:
    """The window title a selector starts from (`window "New Project" >> ...`), else ""."""
    first = (selector or "").split(">>")[0].strip()
    m = re.match(r'window\b[^"]*"([^"]*)"', first)
    return m.group(1) if m else ""


def _typed(p: dict, steps: list) -> dict:
    """A Parameter with its kind, target, screen and a default of the kind's type."""
    name, ref = p["name"], "${" + p["name"] + "}"
    use = next((s for s in steps if s.get("each") == name), None)
    kind = "checklist" if use else None
    if use is None:
        use = next((s for s in steps if s.get("do") in ("check", "uncheck") and s.get("value") == ref), None)
        kind = "checkbox" if use else None
    if use is None:
        use = next((s for s in steps if ref in str(s.get("value", ""))), None) \
            or next((s for s in steps if ref in str(s.get("target", ""))), None)
    kind = p.get("kind") or kind or "text"
    if kind not in KINDS:
        raise ValueError(f"Parameter {name}: kind must be one of {', '.join(KINDS)}")
    q = {**p, "kind": kind}
    if not q.get("target") and use is not None and use.get("target"):
        q["target"] = use["target"]
    if not q.get("screen") and q.get("target"):
        q["screen"] = window_of(q["target"])
    if "options" in q and not isinstance(q["options"], list):
        raise ValueError(f"Parameter {name}: options must be a list")
    q["default"] = coerce_value(kind, q.get("default"))
    return q


def coerce_value(kind: str, v):
    """A value as its kind holds it: bool for a checkbox, a list of strings for a checklist, else a string."""
    if kind == "checkbox":
        return v if isinstance(v, bool) else str(v or "").strip().lower() in TRUE
    if kind == "checklist":
        if isinstance(v, (list, tuple)):
            return [str(x) for x in v]
        text = str(v or "").strip()
        if text.startswith("["):
            try:
                return [str(x) for x in json.loads(text)]
            except ValueError:
                pass
        return [x.strip() for x in re.split(r"[,\n]", text) if x.strip()]
    return "" if v is None else str(v)


def coerce(script: dict, values: Optional[dict]) -> dict:
    """The Script's values: defaults < `values`, each as its kind holds it (unknown names dropped)."""
    script = opened(script)
    vals = values or {}
    return {p["name"]: coerce_value(p["kind"], vals[p["name"]] if p["name"] in vals else p["default"])
            for p in script["params"]}


def required(p: dict) -> bool:
    """A Parameter must be filled unless it says otherwise; a checkbox or checklist may stay empty."""
    if isinstance(p.get("required"), bool):
        return p["required"]
    return p.get("kind", "text") not in ("checkbox", "checklist")


def problems(params: list, values: dict) -> dict:
    """What is wrong with `values` for these Parameters, {name: message}; {} when they can run.
    `params` may carry resolved `options` (Studio fills in the ones Exploration measured) and `unchecked` (why a
    choice / checklist whose items come from the app could not be read: a value for it is refused)."""
    out = {}
    for p in params:
        name, kind = p["name"], p.get("kind", "text")
        raw = values.get(name, p.get("default"))
        v = coerce_value(kind, raw)
        label = p.get("label") or name
        if kind == "checkbox" and not (raw is None or isinstance(raw, bool)
                                       or isinstance(raw, str) and raw.strip().lower() in (*TRUE, *FALSE)):
            out[name] = f"{label} is a checkbox: true or false, not {raw!r}"
            continue
        empty = not v if kind == "checklist" else (kind != "checkbox" and not str(v).strip())
        opts = [str(o) for o in p.get("options") or []]
        if empty:
            if required(p):
                out[name] = f"{label} is required"
        elif p.get("unchecked") and kind in ("choice", "checklist") and not opts:
            out[name] = f"{label}: can't check the items: {p['unchecked']}"
        elif kind == "choice" and opts and v not in opts:
            out[name] = f"{label}: {v!r} is not one of {', '.join(opts)}"
        elif kind == "checklist" and opts and [x for x in v if x not in opts]:
            out[name] = f"{label}: {', '.join(x for x in v if x not in opts)} not found"
        elif kind == "file" and not os.path.isfile(v):
            out[name] = f"{label}: no file {v}"
        elif kind == "folder" and not os.path.isdir(v):
            out[name] = f"{label}: no folder {v}"
    return out


def _text(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, tuple)):
        return ", ".join(str(x) for x in v)
    return str(v)


def concrete(script: dict, values: Optional[dict] = None) -> list:
    """The steps a run executes with `values` (postcondition last): folders and placeholders filled (in a `type` step a value's
    `{` and `}` doubled, so it is typed as text, never as key names), an `each` step once per ticked item, a check
    step with a value set to tick or untick."""
    script = opened(script)
    vals = coerce(script, values)
    out = []
    for s in script["steps"] + _post_steps(script):
        each = s.get("each")
        items = [{**vals, each: x} for x in vals.get(each) or []] if each else [vals]
        s = _with_folders(s, braces=s.get("do") == "type")
        for v in items:
            step = fill({k: x for k, x in s.items() if k != "each"}, v)
            if s.get("do") == "type" and "value" in s:      # a value is text, never key names: its braces doubled
                step["value"] = fill(s["value"], {k: _text(x).replace("{", "{{").replace("}", "}}") for k, x in v.items()})
            if step.get("do") in ("check", "uncheck") and "value" in step:
                on = str(step.pop("value")).strip().lower() in TRUE
                step["do"] = "check" if on == (s["do"] == "check") else "uncheck"
            out.append(step)
    return out


# ---------------------------------------------------------- plain language

def _shown(text: str, values: Optional[dict]) -> str:
    """`${name}` → the value, or `{name}` when no value is given (the step view)."""
    text = fill(text, values) if values else text
    return PLACEHOLDER.sub(r"{\1}", text)


def control_name(selector: str) -> str:
    """What a person calls the control a selector points at: its quoted label or name, else the selector."""
    last = (selector or "").split(">>")[-1].strip()
    m = re.search(r'(?:label|name)\s*[*~^$]?=\s*"([^"]*)"', last) or re.search(r'"([^"]*)"', last)
    return m.group(1) if m else last


def _cond_text(c: dict) -> str:
    name, state = control_name(c.get("target", "")), c.get("state", "exists")
    more = [f"{k} {c[k]}" if k == "count" else f"{k} {c[k]!r}" for k in CHECK_KEYS if k in c]
    return f"{name} {'exists' if state == 'exists' else 'is ' + state}" if not more else \
        f"{name} {'has' if state == 'exists' else 'is ' + state + ' with'} {' and '.join(more)}"


def say(step: dict, values: Optional[dict] = None) -> str:
    """One step in plain language ("Type {project} into Project name"); the step's own `say` wins."""
    if step.get("say"):
        return _shown(step["say"], values)
    do, name = step.get("do"), control_name(step.get("target", ""))
    val = str(step.get("value") if step.get("value") is not None else "")
    text = {"menu": f"Choose {step.get('value') or step.get('path') or ''}",
            "context_menu": f"Right-click {name} and choose {step.get('value') or step.get('path') or ''}",
            "click": f"Click {name}", "invoke": f"Click {name}",
            "set_value": f"Type {val} into {name}", "type": f"Type {val} into {name}",
            "keys": f"Press {val} in {name}", "select": f"Select {name}",
            "toggle": f"Toggle {name}",
            "check": f"Tick {name}" + (f" if {val}, else untick it" if "value" in step else ""),
            "uncheck": f"Untick {name}" + (f" if {val}, else tick it" if "value" in step else ""),
            "expand": f"Expand {name}", "close": f"Close {name}",
            "wait": f"Wait for {name}" + (" to close" if step.get("state") == "gone" else ""),
            "expect": "Check that " + " and ".join(_cond_text(c) for c in _conditions(step)),
            "read": f"Read the {step.get('what') or 'value'} of {name} as {step.get('as')}"}.get(do, str(do))
    if step.get("optional"):
        text += " (if it appears)"
    if step.get("each"):
        text += f" (for each ticked ${{{step['each']}}})"
    return _shown(text, values)


def _post_steps(script: dict) -> list:
    return [{"do": "expect", **c} for c in script["postcondition"]]


def steps_text(script: dict, values: Optional[dict] = None) -> list:
    """The Script as plain-language lines, postcondition last; with `values` filled in when given."""
    script = opened(script)
    if values is not None:
        return [say(s) for s in concrete(script, values)]
    return [say(s) for s in script["steps"] + _post_steps(script)]


# ------------------------------------------------------------------ runtime

class AppNotRunning(RuntimeError):
    """The Script's app is not running (Studio's run controller then starts it from its path)."""


class _Mismatch(Exception):
    def __init__(self, expected: str, found: str, change=None):
        super().__init__(found)
        self.expected, self.found, self.change = expected, found, change or []


def _state_of(hits: list, cond: dict) -> Optional[str]:
    """None if `cond` holds on the matches, else what was found instead."""
    bad = _bad_condition(cond)
    if bad:
        return bad
    state = cond.get("state", "exists")
    if "count" in cond:
        return None if len(hits) == int(cond["count"]) else f"{len(hits)} match"
    if state == "gone":
        return None if not hits else "it is still there"
    if not hits:
        return "not found"
    n = hits[0]
    if state in ("enabled", "disabled") and n.enabled != (state == "enabled"):
        return "it is " + ("enabled" if n.enabled else "disabled")
    if state in ("checked", "unchecked") and (n.toggle == "on") != (state == "checked"):
        return "it is " + ("checked" if n.toggle == "on" else "unchecked")
    if state == "selected" and not n.selected:
        return "it is not selected"
    if state in ("expanded", "collapsed") and n.expand != state:
        return f"it is {n.expand}" if n.expand else f"it can't be {state}"
    for key in NUMBER_KEYS:
        if key not in cond:
            continue
        have = n.range_value
        if have is None or not (float(have) >= float(cond[key]) if key == "range_at_least" else
                                abs(float(have) - float(cond[key])) < 1e-9):
            return f"its range_value is {have!r}" if have is not None else "it has no range_value (not a range control)"
    for key in CHECK_KEYS:
        if key not in cond or key in NUMBER_KEYS or key == "count":
            continue
        what = key.split("_")[0]
        have, want = str({"name": n.name, "value": n.value, "text": n.text}[what] or ""), str(cond[key])
        if not (want.lower() in have.lower() if key.endswith("_contains") else
                re.search(want, have, re.I) if key.endswith("_matches") else have == want):
            return f"its {what} is another one (a password is never printed)" if n.password and what != "name" \
                else f"its {what} is {have!r}"
    return None


def _await(runner, cond: dict, timeout: Optional[float]) -> None:
    hits, root, before = runner.until(cond["target"], lambda h: _state_of(h, cond) is None, timeout)
    found = _state_of(hits, cond)
    if found is not None:
        want = cond.get("state", "exists") + "".join(f" with {k} {cond[k]!r}" for k in CHECK_KEYS if k in cond)
        if not hits and found == "not found":
            found += runner.missing(cond["target"], root)
        raise _Mismatch(f"{cond['target']} {want}", found, runner.report(before, root))
    runner.keep()


def _windows(change: list) -> str:
    last = next((c for c in reversed(change) if c.startswith("open windows now:")), "")
    return "; " + last if last else ""


def _expected(step: dict) -> str:
    do = step.get("do")
    if do == "menu":
        return f"menu {step.get('value') or step.get('path')} can be chosen"
    if do == "context_menu":
        return f"the context menu of {step['target']} offers {step.get('value') or step.get('path')}"
    if do == "wait":
        return f"{step['target']} {step.get('state', 'exists')}"
    return f"{step['target']} exists (to {do} it)"


def _read(runner, step: dict) -> dict:
    """A `read` step: {as: the target's value} (`what`: value, name, text or range_value; default the value, else
    the name, which is what a status text shows)."""
    node, root = runner.find(step["target"], step.get("timeout"))
    if node is None:
        raise _Mismatch(f"{step['target']} exists (to read it)", "not found" + runner.missing(step["target"], root),
                        runner.report(root, root))
    runner.keep()
    what = step.get("what")
    have = getattr(node, what) if what else (node.value if node.value not in (None, "") else node.name)
    if node.password and what in (None, "value"):
        raise _Mismatch(f"{step['target']} can be read", "it is a password field: its value is never read")
    return {step["as"]: "" if have is None else str(have)}


def checks_after(steps: list, i: int, post: list = ()) -> Optional[list]:
    """What is checked right after step `i`: its own `expect`, else the conditions of a `wait` or `expect` step that follows,
    else (at the end) `post`. None: another action or a `read` follows, which would take the screen as it is."""
    if steps[i].get("expect"):
        return steps[i]["expect"]
    if i + 1 == len(steps):
        return list(post)
    return _conditions(steps[i + 1]) if steps[i + 1].get("do") in ("wait", "expect") else None


def _do(runner, step: dict, then: Optional[list] = (), next_do: Optional[str] = None,
        left: Optional[float] = None) -> Optional[dict]:
    """Run one step (`then`: `checks_after`, `next_do`: what the next step does, `left`: see `Runner.run_step`); a `read` step answers {name: value}."""
    from .explore.practice import StepFailed
    if step["do"] == "read":
        return _read(runner, step)
    # A plain wait (exists, gone) is the Runner's; any other is waited for as a check, whose failure says what was found.
    if step["do"] == "expect" or step["do"] == "wait" and (
            step.get("state", "exists") not in ("exists", "gone") or set(_conditions(step)[0]) - {"target", "state", "timeout"}):
        for c in _conditions(step):
            _await(runner, c, c.get("timeout", step.get("timeout")))
        return
    try:
        runner.run_step(step, then, next_do, left)
    except StepFailed as e:
        raise _Mismatch(e.expected or _expected(step), str(e) + _windows(e.change), e.change) from None
    for c in step.get("expect") or []:          # recipe-style checks right after an action
        _await(runner, c, c.get("timeout", step.get("timeout")))


def run(script: dict, values: Optional[dict], backend, *, timeout: float = 10.0,
        poll: float = 0.25, diagnose: bool = False, stop=None) -> Iterator[dict]:
    """Run a Script with `values` on `backend`, yielding step events (see the module docstring).
    `diagnose`: a failed step also carries `screen`, the app's controls at that moment (runlog.screen_of), for
    the log of `uiagent test` and failure report (docs/run-log.md). `stop()`: true ends a waiting step at once, as
    failed with `found: "cancelled"` (the run's cancel). The values `read` steps read are the `done` event's `outputs`
    (and the step's `output`). An `optional` step whose target does not appear within its timeout is skipped
    (`skipped: true`, ok)."""
    from .explore.practice import Cancelled, Runner
    script = opened(script)
    vals = coerce(script, values)
    steps = concrete(script, vals)
    t0 = time.perf_counter()
    yield {"type": "start", "title": script["title"], "total": len(steps), "values": vals,
           "steps": [say(s) for s in steps]}
    runner = Runner(backend, timeout=timeout, poll=poll, scoped=True, messages=True)   # no deny list: the user runs their own Script
    runner.stop = stop
    failed, outputs = None, {}
    for i, step in enumerate(steps):
        t = time.perf_counter()
        ev = {"type": "step", "index": i, "text": say(step), "ok": True}
        runner.busy, runner.no_reaction, runner.method = False, False, ""
        try:
            bad = _unknown_folders(step)
            if bad:
                raise _Mismatch(_expected(step), bad)
            since = backend.now()
            if step.get("optional") and runner.find(step["target"], step.get("timeout"))[0] is None:
                ev["skipped"] = True
            else:
                left = None
                if step.get("optional"):
                    runner.keep()                   # the step itself starts on the tree that showed its target
                    # looking for the target and acting share one timeout; what is checked after it has its own
                    left = max(0.0, float(timeout if step.get("timeout") is None else step["timeout"]) - (backend.now() - since))
                    if step["do"] in ("wait", "expect", "read"):
                        step = {**step, "timeout": left}
                got = _do(runner, step, checks_after(steps, i), steps[i + 1]["do"] if i + 1 < len(steps) else None, left)
                if got:
                    outputs.update(got)
                    ev["output"] = got
                if runner.busy:
                    ev.update(busy=True, note=BUSY_NOTE)
                elif runner.no_reaction:
                    ev.update(no_reaction=True, note=NO_REACTION_NOTE)
        except Cancelled:
            ev.update(ok=False, expected=_expected(step), found="cancelled", change=[])
        except _Mismatch as e:
            ev.update(ok=False, expected=e.expected, found=e.found, change=e.change)
        except Exception as e:  # noqa: BLE001 - any Backend error fails the step, the run stops
            ev.update(ok=False, expected=_expected(step), found=f"{type(e).__name__}: {e}", change=[])
        if runner.method:                           # how the click was done, also for a step that then failed
            ev["method"] = runner.method
        ev["seconds"] = round(time.perf_counter() - t, 3)
        if diagnose and not ev["ok"]:
            from .runlog import screen_of
            ev["screen"] = screen_of(backend)
        yield ev
        if not ev["ok"]:
            failed = i
            break
    yield {"type": "done", "ok": failed is None, "failed_step": failed, "outputs": outputs,
           "seconds": round(time.perf_counter() - t0, 3)}


# --------------------------------------------------------- generated Python

def backend_for(script: dict):
    """The Backend a Script runs on outside Studio. `UIAGENT_SCRIPT_BACKEND=module:factory` names a factory
    `factory(script) -> Backend` (tests use the fake app); else attach to the app's window/process and use
    the Exploration Backend (`UIAGENT_BACKEND`: pywinauto or bridge)."""
    spec = os.environ.get("UIAGENT_SCRIPT_BACKEND")
    if spec:
        mod, _, fn = spec.partition(":")
        return getattr(importlib.import_module(mod), fn or "backend")(script)
    from .explore.config import make_backend
    from .session import Session
    app = script.get("app") or {}
    if not (app.get("window") or app.get("process")):
        raise RuntimeError("the Script names no app window or process to attach to")
    try:
        info = Session(learn=False).attach(window=app.get("window") or None, process=app.get("process") or None,
                                           timeout=float(app.get("timeout", 10)))
    except LookupError as e:          # TargetError: the app is not running
        raise AppNotRunning(f"the app is not running: {e}") from None
    return make_backend(info["pid"])


def generate(script: dict) -> str:
    """The Python file for a Script: runs on its own (`py <file> --param k=v`), through `run`."""
    script = opened(script)
    meta = {"title": script["title"], "group": script["group"], "params": defaults(script),
            "status": script["status"], "kind": "steps"}
    lines = "\n".join(f"  {i}. {t}" for i, t in enumerate(steps_text(script), 1))
    args = " ".join(f"--param {k}=..." for k in meta["params"])
    body = {k: v for k, v in script.items() if k not in ("id",)}
    doc = (f"{script['title']}. Generated by uiagent from the Script's step list: change the Script in\n"
           f"Studio, not this file.\n\nSteps:\n{lines}\n\n"
           f"Run:  py <this file> {args}   (--json: one JSON event per line)\n")
    doc = doc.replace("\\", "\\\\").replace('"""', "'''")
    return (f"# uiagent-script: {json.dumps(meta, ensure_ascii=False)}\n"
            f'"""{doc}"""\nfrom uiagent.script import main\n\n'
            f"SCRIPT = {pprint.pformat(body, width=110, sort_dicts=False)}\n\n"
            'if __name__ == "__main__":\n    raise SystemExit(main(SCRIPT))\n')


def main(script: dict, argv=None) -> int:
    """Entry point of a generated Script: values from `params()`, then `run` on `backend_for(script)`."""
    args = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in args
    values = params(defaults(script), [a for a in args if a != "--json"])
    out = (lambda ev: print(json.dumps(ev, ensure_ascii=False), flush=True)) if as_json else _print_event
    try:
        backend = backend_for(script)
    except Exception as e:  # noqa: BLE001 - reported, exit 2
        out({"type": "done", "ok": False, "failed_step": None, "seconds": 0, "error": f"{type(e).__name__}: {e}"})
        return 2
    ok = False
    for ev in run(script, values, backend):
        out(ev)
        ok = ev["ok"] if ev["type"] == "done" else ok
    return 0 if ok else 1


def _print_event(ev: dict) -> None:
    if ev["type"] == "step":
        print(f"::step {'ok' if ev['ok'] else 'fail'} {ev['seconds']:.2f} {ev['text']}", flush=True)
        if not ev["ok"]:
            print(f"::expected {ev['expected']}\n::found {ev['found']}", flush=True)
    elif ev["type"] == "done" and ev.get("error"):
        print(f"::error {ev['error']}", flush=True)
