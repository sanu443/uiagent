"""The question "explore this app first?", asked when work starts on an app that has no App Model. The one place that
decides when it applies, what the answers mean and where they are kept.

**Having an App Model**: the app's graph.json knows at least one State (`has_model`). An Exploration that was stopped early
or an imported App Model counts; notes an agent wrote, Scripts, documentation or web research alone do not.

**Starting work**, so asked:
    uiagent chat new / author new     unless the chat is about an existing Script (commands/explore.py, `first`)
    uiagent call ui_start             the same question, before anything starts
    POST /api/sessions/NAME/start     409 `explore_first` until `explore` is given (studio/relay.py `ask_before_start`)
    MCP ui_start, ui_attach           never blocked: the reply carries `note`, which tells the agent to ask the user
**Never asked**: running, testing, importing or saving a Script, everything about an existing Script or chat, Projects,
reading windows. They work from what is there.

An agent never explores on its own: `check` refuses `ui_explore` and `ui_learn` until the user's answer is yes.

Answers, per app id, in <Studio folder>/explore-first.json: {"<app>": "yes" | "no"}; `remember(app, None)` forgets one.
    yes  explore before other work. An Exploration still needs its own OK (studio/jobs.py): the answer only leads to its plan.
         Until the app has an App Model, starting work says that this is still to be done.
    no   go on without: the agent drives the app, checks each result in the tree and makes a Script of what worked.
`app` is a registered app's record, one of the workspace's that Studio doesn't know (`workspace`), or the one registered.py
makes for a program nobody registered (`unregistered`).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

YES, NO = "yes", "no"
WITHOUT = ("Work out the steps on the live app: act, check the result of each action in the UI tree (ui_act's changes, "
           "ui_verify, ui_read), and build the Script only from actions that worked, with selectors you saw.")


def has_model(app: dict) -> bool:
    from .appmodel import _load
    graph = _load(Path(app.get("model_dir") or "?") / "graph.json", {}) if app.get("model_dir") else {}
    return isinstance(graph, dict) and bool(graph.get("states"))


def _file() -> Path:
    from ..studio.store import studio_dir
    return studio_dir() / "explore-first.json"


def _answers() -> dict:
    from ..studio.store import _read_json
    found = _read_json(_file(), {})
    return found if isinstance(found, dict) else {}


def answer(app_id: str) -> Optional[str]:
    got = _answers().get(app_id)
    return got if got in (YES, NO) else None


def remember(app_id: str, said: Optional[str]) -> None:
    from ..studio.store import WRITE_LOCK, _write_json
    if said not in (YES, NO, None):
        raise ValueError(f"the answer is yes, no or null, not {said!r}")
    with WRITE_LOCK:
        kept = {k: v for k, v in _answers().items() if k != app_id}
        _write_json(_file(), {**kept, app_id: said} if said else kept)


def state(app: dict) -> dict:
    return {"app_model": has_model(app), "answer": answer(app["id"])}


def _how(app: dict) -> str:
    """How an agent gets the Exploration's plan shown."""
    if os.environ.get("UIAGENT_APP_MODEL"):                 # a Studio chat
        return ("answer with one uiagent-explore block (goal: what the user wants to do with the app); Studio shows its "
                "plan and runs it only after the user's OK")
    command = f"uiagent explore plan {app['id']}"
    if app.get("workspace"):                                # Studio doesn't know it yet; this registers it too
        command = f"uiagent call ui_start --app {app['id']} --explore"
    elif app.get("unregistered"):
        command = "uiagent app add NAME --exe PATH (it prints the app's id), then uiagent explore plan ID"
    return f"show the user the plan that this command prints: {command}; it runs only after their OK"


def note(app: dict) -> str:
    """What an agent is told when it starts work on `app`; "" when the app has an App Model."""
    if has_model(app):
        return ""
    name, said = app.get("name") or app["id"], answer(app["id"])
    if said == NO:
        return f"{name} has no App Model and the user chose to go on without one, so don't explore. {WITHOUT}"
    if said == YES:
        return (f"{name} has no App Model yet and the user chose to explore it first: {_how(app)}. If the user changes "
                "their mind, call this tool with explore=false.")
    return (f"{name} has no App Model: uiagent has not explored it. Ask the user now whether to explore it first, and wait "
            f"for the answer; never decide it or explore yourself. Yes: call this tool with explore=true, then {_how(app)}. "
            f"No: call it with explore=false and go on without. The answer is remembered for this app.")


def check(app: Optional[dict]) -> None:
    """Refuse a tool that explores an app without an App Model until the user said yes."""
    if app and not has_model(app) and answer(app["id"]) != YES:
        raise PermissionError(f"not explored: {note(app)}")


def brief(app: dict, tools) -> str:
    """The same for the system prompt of a Studio chat with these tools; "" when it can't work on the app."""
    start = next((t for t in ("ui_start", "ui_attach") if t in (tools or ())), None)
    if not start or has_model(app):
        return ""
    said = answer(app["id"])
    if said == NO:
        return f"This app has no App Model and the user chose to go on without one: don't propose an Exploration. {WITHOUT}"
    ask = ("the user chose to explore it first" if said == YES else
           "before you work on it, ask the user in one line whether to explore it first, and wait for the answer. No: call "
           f"{start} with explore=false (the answer is remembered) and go on without one. {WITHOUT} Yes")
    return (f"This app has no App Model yet: {ask}: answer with one uiagent-explore block; Studio shows its plan and runs it "
            "only after the user's OK. Never use ui_explore or ui_learn before the user said yes.")
