"""Recipes: explore once with an agent, save the steps, replay them deterministically.

A recipe is plain JSON so people can read and diff it:

{
  "name": "create java project",
  "params": {"project": "Demo"},
  "app": {"window": "Eclipse IDE", "launch": ["C:/tools/eclipse/eclipse.exe"], "timeout": 90},
  "steps": [
    {"do": "menu", "value": "File > New > Java Project"},
    {"do": "set_value", "target": "edit[label=\"Project name\"]", "value": "${project}",
     "expect": [{"target": "button \"Finish\"", "state": "enabled"}]},
    {"do": "wait", "target": "window \"New Java Project\"", "state": "gone", "timeout": 30}
  ]
}

Every step can carry `expect` (verified by reading the UIA tree, polled until
`timeout`), `timeout`, `optional` (failure does not stop the run), `policy`
(no-input | keyboard | mouse; default no-input; the old name headless still works) and `note`.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Optional

from .model import REACTION_SECONDS
from .session import ACTIONS, Session, TargetError

CONTROL = {"attach", "wait", "expect", "sleep"}
_VAR = re.compile(r"\$\{(\w+)\}")


class RecipeError(ValueError):
    pass


def load(src) -> dict:
    if isinstance(src, dict):
        return src
    p = Path(src)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8-sig"))
    return json.loads(src)


def save(recipe: dict, path) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(recipe, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return str(p)


def validate(recipe: dict) -> list:
    errs = []
    if not isinstance(recipe.get("steps"), list):
        return ["recipe needs a 'steps' list"]
    from .selector import parse, SelectorError
    for i, s in enumerate(recipe["steps"]):
        do = s.get("do")
        if do not in ACTIONS | CONTROL:
            errs.append(f"step {i}: unknown 'do': {do!r}")
            continue
        for t in [s.get("target")] + [c.get("target") for c in s.get("expect", []) + s.get("checks", [])]:
            if t and "${" not in t:
                try:
                    parse(t)
                except SelectorError as e:
                    errs.append(f"step {i}: bad selector {t!r}: {e}")
        if do in ("set_value", "keys", "type", "set_range", "menu") and "value" not in s:
            errs.append(f"step {i}: '{do}' needs a 'value'")
        if do in ACTIONS - {"keys", "type", "menu"} and not s.get("target"):
            errs.append(f"step {i}: '{do}' needs a 'target'")
    return errs


def _subst(obj, params: dict):
    if isinstance(obj, str):
        def rep(m):
            if m.group(1) not in params:
                raise RecipeError(f"missing parameter {m.group(1)!r}")
            return str(params[m.group(1)])
        return _VAR.sub(rep, obj)
    if isinstance(obj, list):
        return [_subst(x, params) for x in obj]
    if isinstance(obj, dict):
        return {k: _subst(v, params) for k, v in obj.items()}
    return obj


def run(recipe, session: Optional[Session] = None, params: Optional[dict] = None,
        stop_on_error: bool = True, log=None) -> dict:
    recipe = load(recipe)
    errs = validate(recipe)
    if errs:
        return {"ok": False, "name": recipe.get("name"), "errors": errs, "steps": []}
    params = {**recipe.get("params", {}), **(params or {})}
    s = session or Session()
    report = {"name": recipe.get("name"), "ok": True, "steps": []}
    t_all = time.time()

    app = _subst(recipe.get("app") or {}, params)
    if app:
        try:
            _attach(s, app)
        except TargetError as e:
            report.update(ok=False, error=f"attach failed: {e}")
            return report

    for i, raw in enumerate(recipe["steps"]):
        do = raw["do"]
        t0 = time.time()
        entry = {"i": i, "do": do, "target": raw.get("target")}
        if raw.get("note"):
            entry["note"] = raw["note"]
        step = raw
        try:
            step = _subst(raw, params)
            entry["target"] = step.get("target")
            timeout = float(step.get("timeout", 10))
            if do == "attach":
                entry["result"] = _attach(s, step)
                ok = True
            elif do == "sleep":
                time.sleep(float(step.get("seconds", 1)))
                ok = True
            elif do == "wait":
                r = s.expect([{"target": step["target"], "state": step.get("state", "exists"),
                               **{k: v for k, v in step.items() if k in ("value", "value_contains", "name", "name_contains", "text_contains")}}],
                             timeout=timeout)
                ok, entry["result"] = r["ok"], r["results"]
            elif do == "expect":
                r = s.expect(step["checks"], timeout=timeout)
                ok, entry["result"] = r["ok"], r["results"]
            else:
                r = s.act(do, step.get("target"), step.get("value"), timeout=timeout,
                          policy=step.get("policy", recipe.get("policy")), window=step.get("window"),
                          watch="between" if _acts_next(recipe["steps"], i) else False)
                entry["method"] = r["method"]
                if r.get("no_reaction"):
                    entry["no_reaction"] = True
                ok = True
                if step.get("expect"):
                    v = s.expect(step["expect"], timeout=timeout)
                    ok, entry["verify"] = v["ok"], v["results"]
        except Exception as e:  # noqa: BLE001 - report everything per step
            ok = False
            entry["error"] = f"{type(e).__name__}: {e}"
        entry["ok"] = ok
        entry["secs"] = round(time.time() - t0, 2)
        report["steps"].append(entry)
        if log:
            log(entry)
        if not ok and not step.get("optional"):
            report["ok"] = False
            if stop_on_error:
                report["stopped_at"] = i
                break
    report["secs"] = round(time.time() - t_all, 2)
    return report


def _acts_next(steps: list, i: int) -> bool:
    """Another action follows step `i` with no check between (`script.checks_after` for Scripts): the app must react first."""
    return not steps[i].get("expect") and i + 1 < len(steps) and steps[i + 1].get("do") in ACTIONS


def _attach(s: Session, app: dict) -> dict:
    timeout = float(app.get("timeout", 30))
    try:
        return s.attach(window=app.get("window"), pid=app.get("pid"), process=app.get("process"),
                        timeout=0 if app.get("launch") else timeout)
    except TargetError:
        if not app.get("launch"):
            raise
        return s.launch(app["launch"], window=app.get("window"), timeout=timeout)


def format_report(rep: dict) -> str:
    lines = [f"recipe {rep.get('name')!r}: {'PASS' if rep['ok'] else 'FAIL'} ({rep.get('secs', 0)}s)"]
    for e in rep.get("errors", []):
        lines.append("  ! " + e)
    if rep.get("error"):
        lines.append("  ! " + rep["error"])
    for st in rep["steps"]:
        mark = "ok " if st["ok"] else "FAIL"
        line = f"  [{mark}] {st['i']:>2} {st['do']:<10} {st.get('target') or ''}"
        if st.get("method"):
            line += f"  via {st['method']}"
        if st.get("no_reaction"):
            line += f"  (no visible change within {REACTION_SECONDS:g} s)"
        lines.append(line)
        for k in ("error",):
            if st.get(k):
                lines.append("        " + st[k].replace("\n", "\n        "))
        if not st["ok"]:
            for r in st.get("verify", []) + (st.get("result") if isinstance(st.get("result"), list) else []):
                lines.append("        " + r)
    return "\n".join(lines)
