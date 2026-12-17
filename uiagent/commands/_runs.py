"""What every command that runs a step-list Script shares (`operator run`, `script test-run`, `author test-run`): send
the run, print its steps as they come, and turn Studio's refusals into a question with its flag or an error. `follow`:
a run is a long operation of the engine (studio/operations.py); the command reads its events by id, and Ctrl+C cancels
it (closing the command alone would not stop it). Also used by `python run`."""
from __future__ import annotations

from typing import Callable, Optional

from ..model import REACTION_SECONDS
from ..studio.client import ApiError
from . import Failed, Question, run_in_background


def say_step(ctx, s: dict) -> None:
    ctx.say(f"{'ok  ' if s['ok'] else 'FAIL'} {s['index'] + 1:>3}. {s['text']}  ({s.get('seconds') or 0:.2f} s)")
    if s.get("no_reaction"):
        ctx.say(f"          no visible change within {REACTION_SECONDS:g} s")
    if not s["ok"]:
        ctx.say(f"          expected: {s.get('expected')}")
        ctx.say(f"          found:    {s.get('found')}")


def invalid(errors: dict) -> Failed:
    return Failed("these values can't run:\n" + "\n".join(f"  {k}: {v}" for k, v in errors.items()), errors=errors)


def follow(ctx, started: dict, on_event: Callable[[dict], None]) -> str:
    """Read the events of the operation the engine just started (`{id}` of a `wait: false` request) until it ends;
    Ctrl+C cancels it. -> its id."""
    oid = started["id"]
    try:
        ctx.api.follow("/api/operations/{}/events", oid, on_event=on_event)
    except KeyboardInterrupt:
        ctx.api.post("/api/operations/{}/cancel", oid)
        raise
    return oid


def run_script(ctx, a, app: str, script: str, request: Callable[[], dict],
               on_repair: Optional[Callable[[str], None]] = None) -> dict:
    """Run it under `a`'s `background_options` -> {steps, done, still_open}; Failed when a step failed. `request()`: the
    body, asked for once the right engine is there. `on_repair(chat)`: the failure was put into that Script chat."""
    data: dict = {"steps": [], "done": {}}

    def on(ev: dict) -> None:
        if ev["type"] == "status":
            ctx.say(ev["text"])
        elif ev["type"] == "step":
            data["steps"].append(ev)
            say_step(ctx, ev)
        elif ev["type"] == "repair" and on_repair:
            on_repair(ev["chat"])
        elif ev["type"] == "done":
            data["done"] = ev

    with run_in_background(ctx, a, data):
        body = {**request(), "confirm": a.confirm, "switch": a.switch, "new_instance": a.new_instance,
                "use_open": a.use_open}
        try:
            started = ctx.api.post("/api/apps/{}/scripts/{}/run", app, script, body={**body, "wait": False})
        except ApiError as e:
            raise _refused(e) from None
        data["operation"] = follow(ctx, started, on)
        done = data["done"]
        if not done.get("ok"):
            where = done.get("error") or (f"step {done['failed_step'] + 1}" if done.get("failed_step") is not None
                                          else "the run ended early")
            raise Failed(f"FAILED at {where}  (run {done.get('run')})", **data)
        ctx.say(f"PASSED in {done['seconds']:.1f} s  (run {done['run']})")
    return data


def _refused(e: ApiError) -> Exception:
    """A run that Studio refused before anything happened: what to decide and the flag for it, or what to fix."""
    d = e.data if isinstance(e.data, dict) else {}
    if d.get("errors"):
        return invalid(d["errors"])
    if d.get("danger"):
        steps = "\n".join(f"  step {x['index'] + 1}: {x['text']}: {x['why']}" for x in d["danger"])
        return Question(f"this run has dangerous steps:\n{steps}", "--confirm", danger=d["danger"])
    for key in ("no_playground", "real_project"):
        if d.get(key):
            return Question(d[key]["warning"], "--real", **{key: d[key]})
    p = d.get("project_open")
    if not p:
        return e
    here = "--switch here runs it as it is, if that Project is open after all"
    if p.get("started"):
        return Question(d["error"], "--switch here", project_open=p)
    if p["can_open"]:
        return Question(f"{d['error']}\nThis run is for {p['target']}. --switch open opens it in the running app; {here}.",
                        "--switch open", project_open=p)
    return Question(f"{d['error']}\nThis run is for {p['target']}. --switch restart starts the app again on it. "
                    f"{p['warning']} Or {here}.", "--switch restart", project_open=p)
