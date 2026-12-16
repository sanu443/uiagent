"""Explorations of an app and the other background jobs: plan, start, follow, cancel, show the report."""
from __future__ import annotations

import argparse
import json
import sys
from typing import Callable, Optional

from . import Failed, Question, say_still_open
from ..explore import first as EF
from ..studio.client import ApiError, EngineError

FLAGS = "--explore or --no-explore"


def register(group) -> None:
    c = group.command("plan", plan, "estimate an Exploration; it runs after `start`, or at once with --yes")
    c.add_argument("app")
    c.add_argument("--mode", choices=("general", "survey", "research"), default="general",
                   help="general: the whole app, described by an LLM (default); survey: read the screens only, no LLM; "
                        "research: web research by the provider CLI, then a Survey")
    c.add_argument("--actions", type=_positive, help="stop after this many actions")
    c.add_argument("--minutes", type=_positive, help="stop after this time")
    c.add_argument("--depth", type=_positive, help="how many screens deep to go")
    c.add_argument("--yes", action="store_true", help="start it at once, without a second command")
    c.add_argument("--follow", action="store_true", help="with --yes: wait until it ends, as `follow` does")
    _new_instance(c)
    c = group.command("first", first_answer, "explore the app before other work on it? show or change the answer")
    c.add_argument("app")
    c.add_argument("answer", nargs="?", choices=("yes", "no", "ask"), help="ask: forget it, so you are asked again")
    c = group.command("start", start, "run a plan (also one that the agent made in a chat)")
    _job_args(c)
    c.add_argument("--follow", action="store_true", help="wait until it ends, as `follow` does")
    _new_instance(c)
    c = group.command("list", list_jobs, "the app's jobs and plans, newest first")
    c.add_argument("app")
    c = group.command("show", show, "one job with its report")
    _job_args(c)
    c = group.command("cancel", cancel, "drop a plan, or stop a running job after its current action")
    _job_args(c)
    c = group.command("follow", follow_job, "print a running job's progress until it ends; exit 1 unless it is done")
    _job_args(c)


def _positive(text: str) -> int:
    n = int(text)
    if n < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return n


def _new_instance(c) -> None:
    """The answers to what a job asks before it starts (docs/background.md "Jobs never take the user's app")."""
    c.add_argument("--background", action="store_true",
                   help="on the hidden desktop: the engine starts there (one already running on your desktop has to be "
                        "stopped first), and the app it starts stays there")
    c.add_argument("--new-instance", action="store_true",
                   help="in the background, when the app is open on your desktop: start a second one")
    c.add_argument("--use-open", action="store_true",
                   help="when the engine is on your desktop and the app is open there: explore in that copy")
    c.add_argument("--real", action="store_true",
                   help="without a playground Project or a profile with settings of its own: start the app with your own "
                        "settings anyway")


def _job_args(c) -> None:
    c.add_argument("app")
    c.add_argument("job", help="the job's id (uiagent explore list APP)")


def first_option(c) -> None:
    """The answer to "explore this app first?" of a command that starts work on an app (`first`)."""
    c.add_argument("--explore", action=argparse.BooleanOptionalAction, default=None,
                   help="the answer for an app without an App Model, remembered: --explore only shows an Exploration's plan, "
                        "--no-explore goes on without")


def _ask(name: str) -> Optional[bool]:
    """The answer of a person at the terminal; None when there is no one."""
    if not (sys.stdin and sys.stdin.isatty() and sys.stderr and sys.stderr.isatty()):
        return None
    while True:
        print(f"{name} has no App Model. Explore it first? [y/n] ", end="", file=sys.stderr, flush=True)
        line = sys.stdin.readline()
        if not line:
            return None
        if line.strip().lower() in ("y", "yes", "n", "no"):
            return line.strip().lower().startswith("y")


def first(ctx, app: str, name: str, said: Optional[bool], state: dict, remember: Callable[[str], object],
          add: Callable[[], object] = lambda: None) -> Optional[dict]:
    """ "Explore this app first?" for a command that is about to start work on `app` (the rule: explore/first.py).
    `said`: its --[no-]explore. None: go on. A dict: the user wants to explore, the plan was shown and this is the
    command's result. Question: nobody has answered, or the Exploration that was wanted is still to be done.
    `add` makes the engine know the app before it plans."""
    if not state["app_model"]:
        if said is None and state["answer"] is None:
            said = None if ctx.json else _ask(name)
            if said is None:
                raise Question(f"{name} has no App Model: uiagent has not explored it. Explore it first? --explore shows the "
                               "plan of an Exploration (nothing runs yet); --no-explore goes on without. The answer is "
                               f"remembered (uiagent explore first {app})", FLAGS, app=app)
        if said is not None:
            remember(EF.YES if said else EF.NO)
        elif state["answer"] == EF.YES:
            raise Question(f"{name} still has no App Model, and your answer was to explore it first: uiagent explore plan {app} "
                           f"(or start a plan of uiagent explore list {app}). Or go on without", "--no-explore", app=app)
    if not said:
        return None
    add()
    job = _plan(ctx, app, "general", {})
    ctx.say("Once it has run, give this command again.")
    return {"explore": EF.YES, "job": job}


def ask_first(ctx, app: str, said: Optional[bool]) -> Optional[dict]:
    """`first` for an app that the engine knows."""
    return first(ctx, app, app, said, ctx.api.get("/api/apps/{}/explore-first", app),
                 lambda answer: ctx.api.post("/api/apps/{}/explore-first", app, body={"answer": answer}))


def first_answer(ctx, a) -> dict:
    if a.answer:
        state = ctx.api.post("/api/apps/{}/explore-first", a.app, body={"answer": None if a.answer == "ask" else a.answer})
    else:
        state = ctx.api.get("/api/apps/{}/explore-first", a.app)
    answer = {EF.YES: "yes, explore it first", EF.NO: "no, go on without"}.get(state["answer"], "not answered yet")
    ctx.say(f"{a.app} has {'an' if state['app_model'] else 'no'} App Model. Explore it first? {answer}"
            + (" (not asked: it has one)" if state["app_model"] else ""))
    return state


def _get(ctx, app: str, jid: str) -> dict:
    return ctx.api.get("/api/apps/{}/jobs/{}", app, jid)["job"]


def follow(ctx, app: str, jid: str) -> dict:
    """Print the progress of a started job until it ends -> the job with its report. Every command that starts a job
    uses it."""
    shown = 0
    while True:
        n = 0

        def event(ev):
            nonlocal n, shown
            n += 1
            if n > shown:                           # a second connection gets every event again
                shown = n
                ctx.say(ev["line"])
        try:
            ctx.api.follow("/api/apps/{}/jobs/{}/events", app, jid, on_event=event)
        except EngineError:
            if _get(ctx, app, jid)["status"] == "running":
                continue                            # the engine ends a stream after an hour, the job goes on
        return _get(ctx, app, jid)


def ended(ctx, job: dict) -> dict:
    """The answer of a command that waited for `job`: exit 1 unless it did its work."""
    data = {"job": job}
    say_still_open(ctx, data)
    if job["status"] != "done":
        raise Failed(job["line"], **data)
    return data


def say_started(ctx, job: dict) -> None:
    ctx.say(f"started: {job['title']}. Its progress: uiagent explore follow {job['app']} {job['id']}"
            + (". It runs on the hidden desktop: `uiagent background list` shows the apps it leaves open" if ctx.api.hidden() else ""))


def follow_job(ctx, a) -> dict:
    if _get(ctx, a.app, a.job)["status"] == "awaiting_ok":
        raise Failed(f"this plan was not started: uiagent explore start {a.app} {a.job}")
    return ended(ctx, follow(ctx, a.app, a.job))


def plan(ctx, a) -> dict:
    if a.follow and not a.yes:
        raise Failed("--follow needs --yes: a plan does not run by itself")
    if a.background:
        ctx.api.in_background()
    budget = {"actions": a.actions, "depth": a.depth, "seconds": a.minutes and 60 * a.minutes}
    job = _plan(ctx, a.app, a.mode, {k: v for k, v in budget.items() if v}, hint=not a.yes)
    return _start(ctx, a, job["id"]) if a.yes else {"job": job}


def _plan(ctx, app: str, mode: str, budget: dict, hint: bool = True) -> dict:
    job = ctx.api.post("/api/apps/{}/explore", app, body={"mode": mode, "budget": budget})["job"]
    ctx.say(f"{job['title']}. {job['estimate']['text']}")
    if hint:
        ctx.say(f"Nothing runs until you start it: uiagent explore start {app} {job['id']}")
    return job


def _start(ctx, a, jid: str) -> dict:
    from ..studio.runs import USE_OPEN
    body = {"new_instance": a.new_instance, "use_open": a.use_open, "confirm_real": a.real}
    try:
        job = ctx.api.post("/api/apps/{}/jobs/{}/start", a.app, jid, body=body)["job"]
    except ApiError as e:
        d = e.data if isinstance(e.data, dict) else {}
        if e.status != 409 or not (d.get("already_open") or d.get("no_playground")):
            raise
        ctx.say(f"The plan is kept: uiagent explore start {a.app} {jid}")
        if d.get("user_desktop"):
            raise Question(f"{d['error']}. {USE_OPEN}", "--use-open", job=d["job"], user_desktop=True) from None
        if d.get("no_playground"):
            raise Question(f"{d['error']}. --real starts it with your own settings anyway", "--real", job=d["job"],
                           no_playground=d["no_playground"]) from None
        raise Question(d["error"], "--new-instance", job=d["job"]) from None
    if a.follow:
        return ended(ctx, follow(ctx, a.app, jid))
    say_started(ctx, job)
    return {"job": job}


def start(ctx, a) -> dict:
    if a.background:
        ctx.api.in_background()
    return _start(ctx, a, a.job)


def list_jobs(ctx, a) -> dict:
    jobs = ctx.api.get("/api/apps/{}/jobs", a.app)["jobs"]
    for j in jobs:
        ctx.say(f"{j['id']:<16} {j['status']:<12} {j['line']}")
    if not jobs:
        ctx.say("no jobs since the engine started")
    return {"jobs": jobs}


def show(ctx, a) -> dict:
    job = _get(ctx, a.app, a.job)
    ctx.say(f"{job['status']}: {job['line']}")
    if job["report"]:
        ctx.say(json.dumps(job["report"], indent=1, ensure_ascii=False))
    return {"job": job}


def cancel(ctx, a) -> dict:
    job = _get(ctx, a.app, a.job)
    if job["status"] not in ("awaiting_ok", "running"):
        ctx.say(f"it had already ended. {job['line']}")
        return {"job": job}
    job = ctx.api.post("/api/apps/{}/jobs/{}/cancel", a.app, a.job)["job"]
    ctx.say(f"{job['title']} stops after its current action" if job["status"] == "running" else job["line"])
    return {"job": job}
