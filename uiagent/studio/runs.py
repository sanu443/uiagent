"""Run controller: what happens between pressing Run and the step events (spec: "Run controller").

- `form(a, sid, published, ref, live)`: the Parameter form: each Parameter with its kind, target, screen, layout
  group and options (a choice / checklist with a `source` offers the items read from the running app, else the
  cached Project profile's, as `live` says (studio/projectprofile.py); else the values Exploration measured for its
  control when the App Model has them: graph.json `states[*].fields[<label>]`, `options` else `accepted`; else the
  Script's own), whether it
  is required (the Script says, else what the Required-field probe measured, else by kind), the groups in order,
  the Parameter files and the values of the chosen one.
- `prepare(a, sid, body, live)`: the values a run would use (Parameter defaults < the chosen set, else the default set
  < the values sent with the run, not saved), what is wrong with them (`problems`), the plain-language preview
  with the values filled in (from the step list; no LLM) and the dangerous steps (`danger`).
- `danger(a, steps)`: steps the App Model marks dangerous: a step carrying its own `danger`, or an action on a
  control a Screen card lists under "danger" (knowledge.json `cards[<state>].danger`, for the State whose title
  is the step's window).
- `start_or_attach(a, script, attach, launch)`: attach to the running app, else start it at once from its path and attach
  once it is up. `attach(app, script)` raises `uiagent.script.AppNotRunning` when it isn't running.
- The user's own app (docs/background.md "Jobs never take the user's app"): `guard(a, use_open)` before an engine's
  Exploration or Script run attaches: on the user's desktop an app open there is a question (`UsersApp`) unless the
  request said `use_open`. `own_settings(a)`: the profile's `new_instance` command line, which starts the app with
  settings of its own; `running_here(a)`: the app has a window on the engine's desktop.
- Run records on this PC (`scripts.local_dir(..)/runs/<id>.json`): `Recorder` collects one run's events;
  `list_runs`, `get_run`. `play`: a started run's steps as a long operation, recorded, stopped by its cancel.

Everything here only reads the App Model; nothing calls an LLM.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path
from typing import Callable, Optional

from .. import background as B
from .. import script as SC
from ..explore.practice import _unreadable
from ..selector import title_matches
from . import scripts as SS
from .store import _read_json, _write_json, is_uri, start_uri

RUNS = "runs"


# ------------------------------------------------------------------------------ the App Model, read-only

def _model(a: dict) -> tuple:
    root = Path(a["model_dir"])
    return _read_json(root / "graph.json", {}) or {}, _read_json(root / "knowledge.json", {}) or {}


def _states_titled(graph: dict, title: str) -> list:
    return [(sid, st) for sid, st in (graph.get("states") or {}).items()
            if (title or "").strip() and title_matches(title, str(st.get("title") or ""))]


def _measured(graph: dict, p: dict) -> dict:
    """What the Required-field probe measured for the Parameter's control, {} when nothing."""
    names = [n.lower() for n in (p.get("field"), SC.control_name(p.get("target", "")), p.get("label")) if n]
    for _, st in _states_titled(graph, p.get("screen")):
        for name, rec in (st.get("fields") or {}).items():
            if name.strip().rstrip(":").lower() in names:
                return rec
    return {}


def resolve(a: dict, script: dict, live: Optional[dict] = None) -> list:
    """The Script's Parameters as the form shows them: options (read live first, then measured), required, source
    of options. `live` is {name: {options?, from, note?}} (studio/projectprofile.py). A choice / checklist with a
    `source` whose items came from nowhere (app not running or not showing the list, no Project profile entry, no
    options in the Script) gets `unchecked` (the reason): `script.problems` refuses a value it can't check."""
    graph, _ = _model(a)
    out = []
    for p in SC.opened(script)["params"]:
        q = dict(p)
        m = _measured(graph, p)
        got = (live or {}).get(p["name"]) or {}
        if got.get("note"):
            q["options_note"] = got["note"]
        if "options" in got:
            q["options"], q["options_from"] = got["options"], got["from"]
        elif p["kind"] in ("choice", "checklist") and (m.get("options") or m.get("accepted")):
            q["options"], q["options_from"] = [str(x) for x in m.get("options") or m["accepted"]], "measured"
        elif p.get("options"):
            q["options_from"] = "script"
        elif got.get("from") == "script":           # a `source` list nobody could read, no options to fall back on
            q["unchecked"] = got.get("note") or "its items could not be read"
        if not isinstance(p.get("required"), bool) and isinstance(m.get("required"), bool):
            q["required"] = m["required"]
        q["required"] = SC.required(q)
        out.append(q)
    return out


def _script(a: dict, sid: str, published: bool) -> tuple:
    """(script, revision): the published revision for an Operator, else the current draft."""
    if published:
        rev = SS.published(a, sid)
        return rev["script"], rev["revision"]
    view = SS.get(a, sid)
    return view["script"], view["revision"]


def form(a: dict, sid: str, published: bool = False, ref: Optional[str] = None, live: Optional[dict] = None) -> dict:
    script, rev = _script(a, sid, published)
    params = resolve(a, script, live)
    groups = list(dict.fromkeys(p.get("group") or "" for p in params))
    all_sets = SS.sets(a, sid)
    chosen = ref or next((f"{x['scope']}/{x['id']}" for x in all_sets if x["default"]), None)
    vals = SC.coerce(script, SS.set_values(a, sid, ref))
    return {"id": sid, "title": script["title"], "revision": rev, "published": published, "params": params,
            "groups": groups, "sets": all_sets, "set": chosen, "values": vals}


# ------------------------------------------------------------------------------ danger and preview

def danger(a: dict, steps: list) -> list:
    """[{index, text, why}] for the concrete steps the App Model marks dangerous."""
    graph, knowledge = _model(a)
    cards = knowledge.get("cards") or {}
    out = []
    for i, s in enumerate(steps):
        why = s.get("danger")
        if not why and s.get("do") in SC.ACTION_STEPS and s.get("target"):
            name = SC.control_name(s["target"]).strip()
            win = SC.window_of(s["target"])
            sids = [sid for sid, _ in _states_titled(graph, win)] if win else list(cards)
            rx = re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)", re.I) if len(name) > 1 else None
            why = next((d for sid in sids for d in (cards.get(sid) or {}).get("danger") or []
                        if rx and rx.search(str(d))), None)
        if why:
            out.append({"index": i, "text": SC.say(s), "why": why if isinstance(why, str) else "marked dangerous"})
    return out


def prepare(a: dict, sid: str, body: dict, live: Optional[dict] = None) -> dict:
    """What a run with this request would do: {script, revision, values, errors, steps: [{text, danger?}], danger}."""
    published = bool(body.get("published"))
    script, rev = _script(a, sid, published)
    ref = body.get("set") or None
    given = {**SS.set_values(a, sid, ref), **(body.get("values") or {})}
    vals = SC.coerce(script, given)
    errors = SC.problems(resolve(a, script, live), given)     # as given: a checkbox's "maybe" is no false
    steps = SC.concrete(script, vals)
    bad = danger(a, steps)
    marks = {d["index"]: d["why"] for d in bad}
    return {"script": script, "revision": rev, "published": published, "set": ref, "values": vals,
            "errors": errors, "ok": not errors,
            "steps": [{"text": SC.say(s), **({"danger": marks[i]} if i in marks else {})} for i, s in enumerate(steps)],
            "danger": bad}


# ------------------------------------------------------------------------------ start or attach

def launch(a: dict, command: Optional[list] = None) -> None:
    """Start the app from its path (the default `launch`); `command`: the whole command line (the App Model's
    start command for a Project, studio/projects.py `start_command`). A URI (`ms-settings:`) is opened by the shell."""
    exe = (a.get("exe") or "").strip('"')
    if not command and is_uri(exe):
        return start_uri(exe)
    if not os.path.isfile(exe):
        raise RuntimeError(f"the app is not running and its path {exe or '(none)'} is not a program on this PC")
    subprocess.Popen(command or [exe], cwd=str(Path(exe).parent))


def open_app(a: dict, command: Optional[list] = None, new_instance: bool = False) -> None:
    """`launch`, and on the hidden desktop (the engine runs there) under the rules of a background run: an app open on the
    user's desktop raises `background.AlreadyOpen` unless `new_instance`, and what starts is remembered, so that
    `uiagent background close` closes it. There, with no command line, it starts with the profile's own settings
    (`background.start`)."""
    from .. import background as B
    if B.hidden():
        return B.start(a, new_instance, command=command)
    return launch(a, command)


class UsersApp(B.AlreadyOpen):
    """The app is open on the user's desktop, where this engine is: work it does by itself doesn't go into the user's
    own copy unless the request says `use_open` (the command's `--use-open`, the page's OK)."""


USE_OPEN = ("--use-open works in it, where it is (it may change what is open there); --background runs on the hidden "
            "desktop instead, with --new-instance a second copy there (an engine on your desktop has to be stopped "
            "first: uiagent engine stop)")


def guard(a: dict, use_open: bool = False) -> None:
    """Raise `UsersApp` when this engine is on the user's desktop (not the hidden one) and `a` has a window there,
    unless `use_open`. On the hidden desktop the already-open rule of `open_app` applies instead."""
    if use_open or B.hidden():
        return
    w = B.open_on(a).get(B.here())
    if w:
        raise UsersApp(f"{a.get('name') or w['process']} is open on your desktop ({w['process']}, pid {w['pid']}), so "
                       "nothing was done in it: work that uiagent's engine does by itself never takes your own copy",
                       USE_OPEN)


def running_here(a: dict) -> bool:
    """`a` has a window on this engine's desktop."""
    return B.here() in B.open_on(a)


OWN_SETTINGS = "app-settings"        # <data folder>/app-settings/<app id>: `${own_settings}` in a profile


def own_settings_dir(a: dict, prof: Optional[dict] = None) -> Path:
    """The settings folder of uiagent's own copies of `a` (`${own_settings}` in profile.json), made on first use; then the
    profile's `own_settings_files` ({name: text}) are written into it (Notepad++: a config.xml without the update check)."""
    from .store import slug, studio_dir
    d = studio_dir() / OWN_SETTINGS / slug(str(a.get("id") or a.get("name") or "app"))
    if not d.is_dir():
        d.mkdir(parents=True)
        for name, text in ((prof or {}).get("own_settings_files") or {}).items():
            if re.fullmatch(r"[\w.-]+", name):
                (d / name).write_text(str(text), encoding="utf-8")
    return d


def _profile(a: dict) -> dict:
    prof = _read_json(Path(a["model_dir"]) / "profile.json", {}) if a.get("model_dir") else {}
    return prof if isinstance(prof, dict) else {}


def expand(a: dict, cmd: list, prof: dict, project: Optional[str] = None) -> list:
    """A profile command line with `${app_exe}`, `${project}` and `${own_settings}` filled in."""
    vals = {"app_exe": a.get("exe") or "", **({"project": project} if project is not None else {})}
    if any("${own_settings}" in str(x) for x in cmd):
        vals["own_settings"] = str(own_settings_dir(a, prof))
    return [re.sub(r"\$\{(\w+)\}", lambda m: str(vals.get(m.group(1), m.group(0))), str(x)) for x in cmd]


def new_instance_command(a: dict) -> Optional[list]:
    """The command line of the App Model profile's `new_instance` (profile.json): a second, separate copy, for
    `--new-instance`; None when the profile has none."""
    prof = _profile(a)
    cmd = prof.get("new_instance")
    return expand(a, cmd, prof) if isinstance(cmd, list) and cmd else None


def own_settings(a: dict) -> Optional[list]:
    """`new_instance_command`, when it starts the app with settings of its own; None when there is none, or the profile
    says `"shares_user_settings": true` (an app with no switch for another settings place: Excel's `/x`)."""
    return None if _profile(a).get("shares_user_settings") is True else new_instance_command(a)


COMING_UP = 10.0                     # seconds an app that runs already may take to show its window, before another is started
COMING_UP_POLL = 0.2                 # seconds between two looks for that window, or for the one of an app just started


def _at_once(script: dict) -> dict:
    """`script` for an attach that looks once: `script.backend_for` else waits up to 10 s for the window."""
    return {**script, "app": {**script["app"], "timeout": 0}} if script.get("app") else script


def start_or_attach(a: dict, script: dict, attach: Callable, start: Callable = launch,
                    wait: Optional[float] = None, sleep: Callable = time.sleep) -> tuple:
    """(backend, started): attach if the app runs, else start it and attach once it is up (`wait` seconds,
    default the app's `start_timeout` or 60). An app that isn't running is started at once; only one that may be coming up
    already (`background.coming_up`) is waited for first. While the app is coming up any attach error counts as
    "not up yet": a window still being made can fail UIA calls (Excel: a COM error) instead of being missing."""
    now = _at_once(script)
    until = time.monotonic() + COMING_UP
    while True:
        try:
            return attach(a, now), False
        except SC.AppNotRunning:
            if time.monotonic() >= until or not B.coming_up(a):
                break
        except Exception as e:  # noqa: BLE001 - a moment its window could not be read
            if time.monotonic() >= until or not _unreadable(e):
                raise
        sleep(COMING_UP_POLL)
    start(a)
    end = time.monotonic() + float(wait if wait is not None else a.get("start_timeout") or 60)
    while True:
        try:
            backend = attach(a, now)
            B.save()                                # in the background: the app, also when a launcher started it
            return backend, True
        except Exception as e:  # noqa: BLE001 - AppNotRunning, or a half-made window's UIA error
            if time.monotonic() >= end:
                raise RuntimeError(f"started {a.get('exe')}, but it did not come up: {e}") from None
            sleep(COMING_UP_POLL)


# ------------------------------------------------------------------------------ run records (this PC)

def _runs_dir(a: dict, sid: str) -> Path:
    return SS.local_dir(a, sid) / RUNS


class Recorder:
    """One run's record, written when it ends: when, Script revision, set, values, each step, where it failed."""

    def __init__(self, a: dict, sid: str, prep: dict):
        self.a, self.sid = a, sid
        now = time.time()
        stamp, ms = time.strftime("%Y%m%d-%H%M%S", time.localtime(now)), int(now * 1000) % 1000
        rid = f"{stamp}-{ms:03d}"                     # fixed width, so names sort by time
        while (_runs_dir(a, sid) / f"{rid}.json").exists():
            ms += 1
            rid = f"{stamp}-{ms:04d}" if ms > 999 else f"{stamp}-{ms:03d}"
        self.rec = {"id": rid, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "script": sid,
                    "title": prep["script"]["title"], "revision": prep["revision"], "published": prep["published"],
                    "content": SS.content(prep["script"]),
                    "set": prep["set"], "values": prep["values"], "project": prep.get("project"),
                    "test": bool(prep.get("test")), "started_app": False,
                    "ok": False, "failed_step": None, "seconds": 0, "steps": []}
        _write_json(_runs_dir(a, sid) / f"{rid}.json", {**self.rec, "error": "still running"})

    def event(self, ev: dict) -> None:
        if ev["type"] == "step":
            self.rec["steps"].append({k: ev[k] for k in ("index", "text", "ok", "seconds", "busy", "no_reaction", "method", "expected", "found",
                                                         "skipped", "output") if k in ev})
        elif ev["type"] == "done":
            self.rec.update(ok=ev["ok"], failed_step=ev["failed_step"], seconds=ev["seconds"],
                            outputs=ev.get("outputs") or {})

    def discard(self) -> None:
        """Not a run after all (the user is asked something first): remove the record."""
        (_runs_dir(self.a, self.sid) / f"{self.rec['id']}.json").unlink(missing_ok=True)

    def finish(self, error: Optional[str] = None) -> dict:
        if error:
            self.rec["error"] = error
        _write_json(_runs_dir(self.a, self.sid) / f"{self.rec['id']}.json", self.rec)
        return self.rec


def play(op, rec: Recorder, script: dict, values: dict, backend) -> tuple:
    """Run `script`'s steps as the long operation `op` (studio/operations.py): each event recorded and emitted, the
    run stopped after its current step when `op` is cancelled (then a `done` that says `cancelled`); a step that waits
    ends at once on the cancel. -> (done event, the finished run record)."""
    gen = SC.run(script, values, backend, stop=lambda: op.cancelled)
    done = {}
    try:
        for ev in gen:
            rec.event(ev)
            if ev["type"] == "done":
                done = ev = {**ev, "run": rec.rec["id"]}
            op.emit(ev)
            if op.cancelled and ev["type"] != "done":
                break
    except Exception as e:
        rec.finish(f"{type(e).__name__}: {e}")
        raise
    finally:
        gen.close()
    if op.cancelled and not done:
        done = {"type": "done", "ok": False, "failed_step": None, "run": rec.rec["id"], "cancelled": True,
                "seconds": round(time.time() - op.started, 2)}
        rec.rec.update(ok=False, failed_step=None, seconds=done["seconds"])
        op.emit(done)
    return done, rec.finish("cancelled" if op.cancelled else None)


def list_runs(a: dict, sid: str) -> list:
    """Newest first, without the steps."""
    out = []
    for f in sorted(_runs_dir(a, sid).glob("*.json"), reverse=True):
        rec = _read_json(f, {})
        out.append({k: v for k, v in rec.items() if k != "steps"})
    return out


def get_run(a: dict, sid: str, rid: str) -> dict:
    if not re.fullmatch(r"[0-9-]{1,40}", rid or ""):
        raise KeyError(f"no run {rid!r}")
    rec = _read_json(_runs_dir(a, sid) / f"{rid}.json", None)
    if rec is None:
        raise KeyError(f"no run {rid!r}")
    return rec
