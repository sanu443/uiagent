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

- `normalize(script)` validates and fills defaults (a Capability's `{name: {example}}` params are accepted).
- `say(step)` / `steps_text(script, values)`: the plain-language step list Studio shows.
- `run(script, values, backend)` yields events: `start`, one `step` per step and postcondition
  (`ok`; a failure carries `expected`, `found`, `change`), then `done`. It stops at the first failure.
  Steps run through the Practice `Runner`, on any Backend (`uiagent/explore/backend.py`).
- `generate(script)` is the Python file for "Show code" and export: it embeds the step list and calls
  `main`, so a terminal run and a Studio run go through the same `run`.
- `main(script)`: values from `params()`, a Backend from `backend_for()`, prints `::step` lines
  (`--json`: one JSON event per line); exit code 0 = passed, 1 = a step failed, 2 = no app.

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
    t = time.time()
    try:
        yield
    except Exception as e:
        print(f"::step fail {time.time() - t:.2f} {name}", flush=True)
        print(f"::error {type(e).__name__}: {e}", flush=True)
        raise SystemExit(1)
    print(f"::step ok {time.time() - t:.2f} {name}", flush=True)


# ------------------------------------------------------------------ step lists

PLACEHOLDER = re.compile(r"\$\{(\w+)\}")
ACTION_STEPS = ("click", "invoke", "set_value", "select", "toggle", "check", "uncheck", "expand", "close")
STEPS = ACTION_STEPS + ("menu", "wait", "expect")
STATES = ("exists", "gone", "enabled", "disabled", "checked", "unchecked")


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
        return PLACEHOLDER.sub(lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), obj)
    if isinstance(obj, list):
        return [fill(v, values) for v in obj]
    if isinstance(obj, dict):
        return {k: fill(v, values) for k, v in obj.items()}
    return obj


def _conditions(step: dict) -> list:
    if step.get("checks"):
        return [dict(c) for c in step["checks"]]
    return [{k: v for k, v in step.items() if k in ("target", "state", "value", "timeout")}]


def normalize(script: dict) -> dict:
    """A valid Script with defaults filled in; ValueError says what is wrong."""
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
        q.setdefault("default", p.get("example", ""))
        out_params.append(q)
    steps = script.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ValueError("a Script needs a non-empty list of steps")
    for i, s in enumerate(steps, 1):
        if not isinstance(s, dict) or s.get("do") not in STEPS:
            raise ValueError(f"step {i}: `do` must be one of {', '.join(STEPS)}")
        if s["do"] == "menu" and not (s.get("value") or s.get("path")):
            raise ValueError(f"step {i}: a menu step needs `value` (File > New > ...)")
        if s["do"] != "menu" and not s.get("target") and not s.get("checks"):
            raise ValueError(f"step {i}: a {s['do']} step needs a `target` selector")
    post = script.get("postcondition") or []
    post = [post] if isinstance(post, dict) else list(post)
    for c in post + [c for s in steps if s["do"] == "expect" for c in _conditions(s)]:
        if c.get("state", "exists") not in STATES:
            raise ValueError(f"unknown state {c.get('state')!r} (use {', '.join(STATES)})")
    unknown = placeholders(steps) | placeholders(post)
    unknown -= {p["name"] for p in out_params}
    if unknown:
        raise ValueError(f"the steps use {', '.join('${' + n + '}' for n in sorted(unknown))}, "
                         "which is not a Parameter of this Script")
    return {**script, "title": str(script.get("title") or "").strip() or "Untitled script",
            "group": str(script.get("group") or "").strip() or "Ungrouped",
            "status": script.get("status") or "draft", "app": dict(script.get("app") or {}),
            "params": out_params, "steps": steps, "postcondition": post}


def defaults(script: dict) -> dict:
    return {p["name"]: p.get("default", "") for p in normalize(script)["params"]}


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
    return f"{name} {'exists' if state == 'exists' else 'is ' + state}"


def say(step: dict, values: Optional[dict] = None) -> str:
    """One step in plain language ("Type {project} into Project name"); the step's own `say` wins."""
    if step.get("say"):
        return _shown(step["say"], values)
    do, name = step.get("do"), control_name(step.get("target", ""))
    val = str(step.get("value") if step.get("value") is not None else "")
    text = {"menu": f"Choose {step.get('value') or step.get('path') or ''}",
            "click": f"Click {name}", "invoke": f"Click {name}",
            "set_value": f"Type {val} into {name}", "select": f"Select {name}",
            "toggle": f"Toggle {name}", "check": f"Tick {name}", "uncheck": f"Untick {name}",
            "expand": f"Expand {name}", "close": f"Close {name}",
            "wait": f"Wait for {name}" + (" to close" if step.get("state") == "gone" else ""),
            "expect": "Check that " + " and ".join(_cond_text(c) for c in _conditions(step))}.get(do, str(do))
    return _shown(text, values)


def _post_steps(script: dict) -> list:
    return [{"do": "expect", **c} for c in script["postcondition"]]


def steps_text(script: dict, values: Optional[dict] = None) -> list:
    """The Script as plain-language lines, postcondition last; with `values` filled in when given."""
    script = normalize(script)
    return [say(s, values) for s in script["steps"] + _post_steps(script)]


# ------------------------------------------------------------------ runtime

class _Mismatch(Exception):
    def __init__(self, expected: str, found: str, change=None):
        super().__init__(found)
        self.expected, self.found, self.change = expected, found, change or []


def _state_of(hits: list, cond: dict) -> Optional[str]:
    """None if `cond` holds on the matches, else what was found instead."""
    state = cond.get("state", "exists")
    if state == "gone":
        return None if not hits else "it is still there"
    if not hits:
        return "not found"
    n = hits[0]
    if state in ("enabled", "disabled") and n.enabled != (state == "enabled"):
        return "it is " + ("enabled" if n.enabled else "disabled")
    if state in ("checked", "unchecked") and (n.toggle == "on") != (state == "checked"):
        return "it is " + ("checked" if n.toggle == "on" else "unchecked")
    if "value" in cond and str(n.value or "") != str(cond["value"]):
        return f"its value is {n.value or ''!r}"
    return None


def _await(runner, cond: dict, timeout: Optional[float]) -> None:
    from .explore.practice import report
    from .selector import select
    b = runner.b
    end = b.now() + (runner.timeout if timeout is None else float(timeout))
    before = runner.snap()
    while True:
        root = runner.snap()
        found = _state_of(select(root, cond["target"]), cond)
        if found is None:
            return
        if b.now() >= end:
            want = cond.get("state", "exists") + (f" with value {cond['value']!r}" if "value" in cond else "")
            raise _Mismatch(f"{cond['target']} {want}", found, report(before, root))
        b.sleep(runner.poll)


def _windows(change: list) -> str:
    last = next((c for c in reversed(change) if c.startswith("open windows now:")), "")
    return "; " + last if last else ""


def _expected(step: dict) -> str:
    do = step.get("do")
    if do == "menu":
        return f"menu {step.get('value') or step.get('path')} can be chosen"
    if do == "wait":
        return f"{step['target']} {step.get('state', 'exists')}"
    return f"{step['target']} exists (to {do} it)"


def _do(runner, step: dict) -> None:
    from .explore.practice import StepFailed
    if step["do"] == "expect":
        for c in _conditions(step):
            _await(runner, c, c.get("timeout", step.get("timeout")))
        return
    try:
        runner.run_step(step)
    except StepFailed as e:
        raise _Mismatch(_expected(step), str(e) + _windows(e.change), e.change) from None
    for c in step.get("expect") or []:          # recipe-style checks right after an action
        _await(runner, c, c.get("timeout", step.get("timeout")))


def run(script: dict, values: Optional[dict], backend, *, timeout: float = 10.0,
        poll: float = 0.25) -> Iterator[dict]:
    """Run a Script with `values` on `backend`, yielding step events (see the module docstring)."""
    from .explore.practice import Runner
    script = normalize(script)
    vals = {**defaults(script), **(values or {})}
    steps = fill(script["steps"] + _post_steps(script), vals)
    t0 = time.perf_counter()
    yield {"type": "start", "title": script["title"], "total": len(steps), "values": vals,
           "steps": [say(s) for s in steps]}
    runner = Runner(backend, timeout=timeout, poll=poll)    # no deny list: the user runs their own Script
    failed = None
    for i, step in enumerate(steps):
        t = time.perf_counter()
        ev = {"type": "step", "index": i, "text": say(step), "ok": True}
        try:
            _do(runner, step)
        except _Mismatch as e:
            ev.update(ok=False, expected=e.expected, found=e.found, change=e.change)
        except Exception as e:  # noqa: BLE001 - any Backend error fails the step, the run stops
            ev.update(ok=False, expected=_expected(step), found=f"{type(e).__name__}: {e}", change=[])
        ev["seconds"] = round(time.perf_counter() - t, 3)
        yield ev
        if not ev["ok"]:
            failed = i
            break
    yield {"type": "done", "ok": failed is None, "failed_step": failed,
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
        raise RuntimeError(f"the app is not running: {e}") from None
    return make_backend(info["pid"])


def generate(script: dict) -> str:
    """The Python file for a Script: runs on its own (`py <file> --param k=v`), through `run`."""
    script = normalize(script)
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
