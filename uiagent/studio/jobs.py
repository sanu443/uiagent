"""Studio: background jobs. An Exploration (`uiagent.explore.explore`) or the web research + Survey of a newly
added app runs on a thread; its events stream to the page, which shows one progress line and the report on click.

    GET  /api/apps/<id>/explore-first        {app_model: bool, answer: yes|no|null}: does the app have an App Model, and the
                                             user's answer to "explore this app first?" (explore/first.py); POST {answer}
    POST /api/apps/<id>/explore              {mode: general|survey|research, budget?} -> {job}: a plan awaiting the OK
                                             (research: web research, then a Survey)
    GET  /api/apps/<id>/jobs                 the app's jobs, newest first (no report)
    GET  /api/apps/<id>/jobs/<jid>           one job with its report
    POST /api/apps/<id>/jobs/<jid>/start     {new_instance?, use_open?, confirm_real?} the user's OK: runs the plan
                                             (400 unless it is awaiting_ok). 409, nothing runs (`_asks`):
                                             {already_open} when this engine is on the hidden desktop and the app is
                                             open on the user's, until new_instance; {already_open, user_desktop} when
                                             this engine is on the user's desktop and the app is open there, until
                                             use_open; {no_playground: {warning}} when it would start the app with the
                                             user's own settings, until confirm_real (`default_backend`)
    POST /api/apps/<id>/jobs/<jid>/cancel    a plan never runs; a running job stops after its current action
    GET  /api/apps/<id>/jobs/<jid>/events    text/event-stream: every event so far (after the N-th: ?after=N or
                                             Last-Event-ID; `id:` lines), then live until the job ends

A job is `{id, app, kind, title, status, goal?, skip?, budget, estimate, line, created, report?, error?}`;
A job is a long operation in the shape of studio/operations.py with routes of its own (start = the OK, state, events,
cancel); `kind` is general | survey | focused | research; `status` awaiting_ok -> running -> done | failed | cancelled
(the research job of an app just added starts at once: adding it was the request). Events: `status {text}`, `progress {actions,
budget, states}`, `done {ok, error?}`; each carries `line`, the one line the page shows.

**Nothing runs before the OK.** Planning only builds the estimate: no Backend is attached and the Agent is
not asked anything. A focused Exploration (a larger one the user asks for; a small gap the agent explores itself
with its tools, BRIEF) is planned from a chat: the agent answers with one fenced
`uiagent-explore` block `{"goal": "...", "skip": ["area or label words", ...]}` (BRIEF tells it so);
`take_plan` turns it into a plan shown in the chat with Start.

**Estimate** (ASSUMPTIONS A14, Eclipse through the bridge backend): about SECONDS_PER_ACTION per Frontier
action (415 s for 60) plus PROBE_SECONDS for the forms, capped by the time budget; with an Agent about
TOKENS_PER_ACTION tokens per action (117-135k tokens for a 25-action Goal run with seed and Practice).

Injectable on the server (tests): `explore_backend(app)` -> Backend (default: start or attach to the app, as a
Script run does), `explore_agent(app)` -> Agent or None (default `default_agent`), `web_search(app)` -> research
answer (explore/research.py), `jobs` (a `Jobs`; default the module's JOBS).
"""
from __future__ import annotations

import itertools
import json
import os
import re
import shutil
import threading
import time
import traceback

from ..explore import Budget, explore
from ..explore import first as EF
from ..explore.appmodel import AppModel

SECONDS_PER_ACTION = 7.0
PROBE_SECONDS = 50.0
TOKENS_PER_ACTION = 5000
BUDGETS = {"general": {"actions": 200, "depth": 3, "seconds": 3600},
           "survey": {"actions": 60, "depth": 3, "seconds": 900},
           "focused": {"actions": 60, "depth": 3, "seconds": 1200},
           "research": {"actions": 60, "depth": 3, "seconds": 900}}      # its Survey's
KEEP = 20                       # finished jobs kept per app (the reports stay on disk under runs/)

BRIEF = """\
Exploration: when a Script needs something the App Model lacks (a dialog, a field, a control's selector), explore \
it yourself on the live app: read with ui_map, ui_snapshot, ui_find, ui_describe and ui_menu, open screens and \
dialogs with the act tools (ui_goto, ui_act, ui_batch) within the safety rails below, and write what you learn \
with the ui_note_* tools. Don't ask the user to run an Exploration for that. Only when the user asks for a larger \
Exploration of a whole part of the app (many screens: "learn the project workflow, not the debugger settings"), \
hand Studio a plan in ONE fenced block whose language is uiagent-explore, like
```uiagent-explore
{"goal": "project workflow: create, open and close projects", "skip": ["Debug", "Preferences"]}
```
"goal" is the user's request as a Goal in the app's words; "skip" lists words of menu entries or windows the user \
said to leave out. Studio shows the plan with an estimate and runs it only after the user presses Start; the \
App Model then grows by itself (read it again afterwards)."""


def default_agent(app: dict):
    """The Agent for Exploration jobs: UIAGENT_AGENT when set (`none` = Survey only), else the `claude` CLI when
    installed, else None. Its token use is in the estimate the user confirms."""
    if os.environ.get("UIAGENT_AGENT"):
        from ..explore.config import make_agent
        return make_agent()
    if shutil.which("claude"):
        from ..explore.llm import agent_from_env
        return agent_from_env("cli")
    return None


def default_backend(app: dict, new_instance: bool = False, use_open: bool = False, real: bool = False):
    """Start or attach to the app as a Script run does (studio/runs.py), never in the user's own copy and never with the
    user's own settings unless the request said so (docs/background.md "Jobs never take the user's app"):

    - On the user's desktop an app open there raises `runs.UsersApp` unless `use_open`.
    - On the hidden desktop it starts there, under the already-open rule (uiagent/background.py; `new_instance`: the
      user's answer).
    - An app that isn't running is started on its playground Project when its profile says how (projects.py
      `start_command`), else with the profile's `new_instance` command line (settings of its own, `runs.own_settings`),
      else plainly only with `real`, else RuntimeError (`no_own_settings`). Started plainly, Notepad++ uses the user's
      settings and Eclipse stops at its launcher, which offers the user's own workspace."""
    from .. import script as SC
    from . import projects as PJ
    from . import runs as R
    R.guard(app, use_open)
    script = {"app": {"window": app.get("window") or "", "process": app.get("process") or ""}}
    project = PJ.playground(app)
    command = (PJ.start_command(app, project) if project else None) or R.own_settings(app)

    def start(a):
        if not command and not real:
            raise RuntimeError(no_own_settings(a))
        R.open_app(a, command, new_instance)
    backend, started = R.start_or_attach(app, script, lambda a, s: SC.backend_for(s), start)
    if started and project and PJ.start_command(app, project):
        PJ.note_started(app, project, getattr(backend, "pid", None))
    return backend


def no_own_settings(app: dict) -> str:
    """Why an Exploration doesn't start `app`: nothing says how to start it with settings of its own."""
    return (f"{app['name']} has no playground Project and its profile.json has no new_instance command line, so "
            f"starting it would use your own settings. Import a playground: uiagent project import {app['id']} FOLDER "
            "--playground (or give profile.json a new_instance command line with a settings folder of its own)")


def estimate(budget: dict, agent: bool) -> dict:
    actions = int(budget.get("actions") or 60)
    seconds = min(float(budget.get("seconds") or 600), actions * SECONDS_PER_ACTION + PROBE_SECONDS)
    tokens = actions * TOKENS_PER_ACTION if agent else 0
    mins = max(1, round(seconds / 60))
    cost = f", about {round(tokens / 1000)}k tokens" if tokens else ", no LLM tokens (Survey only)"
    return {"actions": actions, "seconds": round(seconds), "tokens": tokens, "agent": agent,
            "text": f"About {mins} min for at most {actions} actions{cost}."}


# ------------------------------------------------------------------------------------------------ jobs

class Job:
    _ids = itertools.count(1)

    def __init__(self, app: dict, kind: str, title: str, goal=None, skip=None, budget=None, agent=None):
        self.id = f"j{int(time.time())}-{next(Job._ids)}"
        self.app, self.kind, self.title = app, kind, title
        self.goal, self.skip = goal, list(skip or [])
        self.budget = {**BUDGETS.get(kind, BUDGETS["survey"]), **(budget or {})}
        self.agent = agent
        self.estimate = estimate(self.budget, agent is not None)
        if agent is None and kind in ("general", "focused"):
            self.estimate["text"] += " Only the Survey: describing what it finds needs an LLM, and the claude CLI is not on PATH."
        if kind == "research":
            self.estimate["text"] = ("A web search by the provider CLI (a few minutes, uses LLM tokens), then a Survey. "
                                     + self.estimate["text"].replace(", no LLM tokens (Survey only)", ""))
        self.status, self.line = "awaiting_ok", f"{title}: waiting for your OK. {self.estimate['text']}"
        self.events: list = []
        self.report = None
        self.error = None
        self.cancelled = False
        self.created = time.strftime("%Y-%m-%d %H:%M:%S")

    def view(self, full: bool = False) -> dict:
        out = {"id": self.id, "app": self.app["id"], "kind": self.kind, "title": self.title, "status": self.status,
               "goal": self.goal, "skip": self.skip, "budget": self.budget, "estimate": self.estimate,
               "line": self.line, "created": self.created}
        if full:
            out.update(report=self.report, error=self.error)
        return out


class Jobs:
    """The job registry: in memory (reports are saved by explore() under the App Model's runs/)."""

    def __init__(self):
        self._items: dict = {}
        self._cond = threading.Condition()

    def add(self, job: Job) -> Job:
        with self._cond:
            self._items[job.id] = job
            mine = [j for j in self._items.values() if j.app["id"] == job.app["id"] and j.status in
                    ("done", "failed", "cancelled")]
            for old in mine[:-KEEP]:
                self._items.pop(old.id, None)
        return job

    def get(self, app_id: str, jid: str) -> Job:
        with self._cond:
            j = self._items.get(jid)
        if j is None or j.app["id"] != app_id:
            raise KeyError(f"unknown job {jid!r}")
        return j

    def list(self, app_id: str) -> list:
        with self._cond:
            items = list(self._items.values())
        return [j for j in reversed(items) if j.app["id"] == app_id]

    def running(self) -> list:
        with self._cond:
            return [j for j in self._items.values() if j.status == "running"]

    def emit(self, job: Job, ev: dict) -> None:
        with self._cond:
            if ev.get("line"):
                job.line = ev["line"]
            job.events.append({**ev, "line": job.line})
            self._cond.notify_all()

    def finish(self, job: Job, status: str, line: str, error=None) -> None:
        with self._cond:
            job.status, job.error = status, error
        self.emit(job, {"type": "done", "ok": status == "done", "line": line,
                        **({"error": error} if error else {})})

    def start(self, job: Job, work) -> None:
        """Run `work(job, jobs)` on a thread. Only a plan awaiting the OK can start, once."""
        with self._cond:
            if job.status != "awaiting_ok":
                raise ValueError(f"the job is {job.status}, not waiting for an OK")
            job.status = "running"
        self.emit(job, {"type": "status", "line": f"{job.title}: starting…"})

        def body():
            try:
                work(job, self)
            except Exception as e:  # noqa: BLE001 - shown on the job's line, details in its report
                traceback.print_exc()
                self.finish(job, "failed", f"{job.title} failed: {type(e).__name__}: {e}", f"{type(e).__name__}: {e}")
        threading.Thread(target=body, daemon=True, name=f"studio-job-{job.id}").start()

    def cancel(self, job: Job) -> None:
        with self._cond:
            job.cancelled = True
            waiting = job.status == "awaiting_ok"
        if waiting:
            self.finish(job, "cancelled", f"{job.title}: cancelled")

    def stream(self, job: Job, timeout: float = 3600, after: int = 0):
        """Every event after the `after`-th so far, then each new one, until the job has ended."""
        i, end = after, time.time() + timeout
        while True:
            with self._cond:
                while i >= len(job.events) and job.status in ("awaiting_ok", "running") and time.time() < end:
                    self._cond.wait(1.0)
                new, i = job.events[i:], len(job.events)
                over = job.status not in ("awaiting_ok", "running") and i >= len(job.events)
            yield from new
            if over or time.time() >= end:
                return


JOBS = Jobs()


# ------------------------------------------------------------------------------------------- the work

def run_exploration(backend_factory, cancelled=None):
    """The work of an Exploration job: attach (or start) the app, explore() into its App Model, report.
    `cancelled()`: ask this instead of the job (a Survey inside a research job)."""
    def work(job: Job, jobs: Jobs) -> None:
        app = job.app
        jobs.emit(job, {"type": "status", "line": f"{job.title}: attaching to {app['name']}…"})
        backend = backend_factory(app)

        def progress(ev):
            jobs.emit(job, {"type": "progress", **{k: ev[k] for k in ("actions", "budget", "states")},
                            "line": f"{job.title}: {ev['actions']} of {ev['budget']} actions, {ev['states']} States "
                                    f"· {ev['label']}"})
            return "stop" if (cancelled() if cancelled else job.cancelled) else None

        b = job.budget
        rep = explore(app["name"], backend, agent=job.agent, folder=app["model_dir"], goal=job.goal, skip=job.skip,
                      budget=Budget(actions=int(b["actions"]), depth=int(b.get("depth", 3)),
                                    seconds=float(b.get("seconds", 600))), progress=progress)
        job.report = rep
        if rep.get("stopped") == "cancelled":
            return jobs.finish(job, "cancelled", f"{job.title}: stopped after {rep['actions']} actions")
        line = (f"{job.title} done: {rep['states_found']} States ({rep['new_states']} new), "
                f"{rep['actions']} actions, {round(rep.get('elapsed_s') or 0)} s"
                + (f"; stopped: {rep['stopped']}" if rep.get("stopped") and not rep["stopped"].startswith("budget") else ""))
        jobs.finish(job, "done", line)
    return work


def run_research(backend_factory, web_search):
    """The work of a research job (ticket 12): web research into online/, then a Survey (no LLM). A failed
    research is reported on the line and the Survey still runs."""
    def work(job: Job, jobs: Jobs) -> None:
        from ..explore.research import research
        app = job.app
        jobs.emit(job, {"type": "status", "line": f"Researching {app['name']} on the web…"})
        job.report = {"research": None, "survey": None}
        note = ""
        try:
            job.report["research"] = research(app["model_dir"], app, web_search)
            r = job.report["research"]
            note = f"{r['topics']} topics from {r['sources']} sources"
        except Exception as e:  # noqa: BLE001 - the Survey is still worth running
            job.report["research_error"] = f"{type(e).__name__}: {e}"
            note = f"web research failed ({e})"
        if job.cancelled:
            return jobs.finish(job, "cancelled", f"{app['name']}: {note}; cancelled before the Survey")
        jobs.emit(job, {"type": "status", "line": f"Survey of {app['name']}: attaching… ({note})"})
        survey = Job(app, "survey", f"Survey of {app['name']}", budget=job.budget)
        survey.status = "running"
        inner = Jobs()                     # the Survey's events go out on this job's line
        inner.emit = lambda j, ev: jobs.emit(job, ev) if ev["type"] != "done" else None
        inner.finish = lambda j, status, line, error=None: setattr(j, "line", line)
        run_exploration(backend_factory, lambda: job.cancelled)(survey, inner)
        job.report["survey"] = survey.report
        status = "cancelled" if (survey.report or {}).get("stopped") == "cancelled" else "done"
        jobs.finish(job, status, f"{app['name']}: {note}; {survey.line}")
    return work


def after_add(h, rec: dict, body: dict) -> dict:
    """`POST /api/apps` with `research: true` adding an app whose App Model was never explored: start the research
    job at once (adding the app was the request) and return the app with its `job`."""
    if not body.get("research") or body.get("id") or model_exists(rec):
        return rec
    job = _jobs(h).add(Job(rec, "research", f"Learning about {rec['name']}"))
    _jobs(h).start(job, _work(h, job.kind))
    return {**rec, "job": job.view()}


# ----------------------------------------------------------------------------------- focused plans

PLAN_BLOCK = re.compile(r"```uiagent-explore[ \t]*\r?\n(.*?)```", re.S)


def extract_plan(text: str):
    """The last ```uiagent-explore block of an answer as {goal, skip}, None without one; ValueError if malformed."""
    blocks = PLAN_BLOCK.findall(text or "")
    if not blocks:
        return None
    try:
        obj = json.loads(blocks[-1])
    except ValueError as e:
        raise ValueError(f"the Exploration plan is not valid JSON: {e}") from None
    if not isinstance(obj, dict) or not isinstance(obj.get("goal"), str) or not obj["goal"].strip():
        raise ValueError("the Exploration plan needs a goal (text)")
    skip = obj.get("skip") or []
    if not isinstance(skip, list) or not all(isinstance(s, str) for s in skip):
        raise ValueError("the Exploration plan's skip must be a list of words")
    return {"goal": obj["goal"].strip(), "skip": [s.strip() for s in skip if s.strip()],
            "budget": obj.get("budget") if isinstance(obj.get("budget"), dict) else None}


# ------------------------------------------------------------------------------------------ server glue

def _jobs(h) -> Jobs:
    return getattr(h.server, "jobs", None) or JOBS


def busy(h) -> list:
    """What the running jobs of this server do, for "stopping it also ends …" (engine.py)."""
    return [j.title for j in _jobs(h).running()]


def _agent(h, app):
    return (getattr(h.server, "explore_agent", None) or default_agent)(app)


def _work(h, kind: str, new_instance: bool = False, use_open: bool = False, real: bool = False):
    backend = getattr(h.server, "explore_backend", None) or (
        lambda app: default_backend(app, new_instance, use_open, real))
    return run_research(backend, getattr(h.server, "web_search", None)) if kind == "research" \
        else run_exploration(backend)


def _asks(h, app: dict, new_instance: bool, use_open: bool, real: bool):
    """What the user decides before the job may start, as a 409 answer (None: nothing): the app is open on the user's
    desktop (`already_open`; `user_desktop` when this engine is there too), or nothing says how to start it with
    settings of its own (`no_playground`). Not with an injected Backend (tests)."""
    from .. import background as B
    from . import projects as PJ
    from . import runs as R
    if getattr(h.server, "explore_backend", None):
        return None
    try:
        if B.hidden():
            B.check_open(app, new_instance)
        else:
            R.guard(app, use_open)
    except R.UsersApp as e:
        return {"error": e.fact, "already_open": True, "user_desktop": True}
    except B.AlreadyOpen:
        return {"error": f"{app['name']} is already open on your desktop, so it was not started in the background. Close "
                         "it, or start a second one in the background (an app that allows only one may hand that start "
                         "over to the open one)", "already_open": True}
    if not real and not R.running_here(app) and not PJ.playground(app) and not R.own_settings(app):
        warning = no_own_settings(app)
        return {"error": warning, "no_playground": {"warning": warning}}
    return None


def plan(h, app: dict, kind: str, goal=None, skip=None, budget=None) -> Job:
    if kind not in BUDGETS:
        raise ValueError(f"unknown Exploration mode {kind!r}: use general, survey, focused or research")
    budget = {k: v for k, v in (budget or {}).items() if k in ("actions", "depth", "seconds") and v}
    agent = None if kind in ("survey", "research") else _agent(h, app)
    title = {"general": f"Exploring {app['name']}", "survey": f"Survey of {app['name']}",
             "focused": f"Exploring {goal}", "research": f"Learning about {app['name']}"}[kind]
    return _jobs(h).add(Job(app, kind, title, goal=goal, skip=skip, budget=budget, agent=agent))


def take_plan(h, app: dict, chat: dict, m: dict) -> None:
    """After a chat turn: an `uiagent-explore` block in the answer becomes a focused plan waiting for the OK; it is
    kept in the transcript (part `explore`) and sent as an `explore {job}` event (`explore_error` if malformed)."""
    from . import chats as CH
    try:
        p = extract_plan(CH.text_of(m))
    except ValueError as e:
        m["parts"].append({"t": "error", "text": f"The Exploration plan was not started: {e}"})
        h._sse({"type": "explore_error", "error": str(e)})
        return
    if p is None:
        return
    job = plan(h, app, "focused", p["goal"], p["skip"], p["budget"])
    job.chat = chat["id"]
    m["parts"].append({"t": "explore", "job": job.view()})
    h._sse({"type": "explore", "job": job.view()})


def route(h, a: dict, method: str, sub: list, q: dict) -> None:
    """/api/apps/<id>/explore and /api/apps/<id>/jobs/... (see the module docstring)."""
    jobs = _jobs(h)
    if sub == ["explore-first"]:
        if method == "POST":
            EF.remember(a["id"], h._body().get("answer"))
        return h._json(EF.state(a))
    if sub == ["explore"] and method == "POST":
        b = h._body()
        mode = b.get("mode") or "general"
        if mode == "focused":
            raise ValueError("a focused Exploration is planned from a chat (the agent writes its Goal and skip list)")
        return h._json({"job": plan(h, a, mode, b.get("goal") or None, b.get("skip"), b.get("budget")).view()})
    if sub == ["jobs"]:
        return h._json({"jobs": [j.view() for j in jobs.list(a["id"])]})
    if len(sub) >= 2 and sub[0] == "jobs":
        job = jobs.get(a["id"], sub[1])
        rest = sub[2:]
        if not rest:
            return h._json({"job": job.view(full=True)})
        if rest == ["start"] and method == "POST":
            b = h._body()
            flags = {k: b.get(k) is True for k in ("new_instance", "use_open")}
            flags["real"] = b.get("confirm_real") is True
            asked = _asks(h, a, **flags)
            if asked:
                return h._json({**asked, "job": job.view()}, 409)
            jobs.start(job, _work(h, job.kind, **flags))
            return h._json({"job": job.view()})
        if rest == ["cancel"] and method == "POST":
            jobs.cancel(job)
            return h._json({"job": job.view()})
        if rest == ["events"]:                  # numbered and resumable as a long operation's (studio/operations.py)
            from . import operations as OP
            n = OP.after(h, q)
            return OP.stream(h, jobs.stream(job, after=n), n + 1)
    raise KeyError("no such API: /api/apps/" + "/".join([a["id"]] + sub))


ROUTES = ("explore", "explore-first", "jobs")


def model_exists(app: dict) -> bool:
    return AppModel.at(app["model_dir"], app["name"]).exists
