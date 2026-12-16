"""Studio: the safety rails of a chat whose agent acts on the live app (ticket 13).

Each chat runs its uiagent MCP server with `mcp_env(app, chat)`:

    UIAGENT_APP_MODEL   the app's App Model folder (the ui_note_* tools write there, recipes go to its recipes/)
    UIAGENT_SAFETY      `sandbox` or `ask` (`safety_mode`): see uiagent/explore/gate.py
    UIAGENT_APPROVALS   this chat's approval requests: <Studio folder>/approvals/<app>/<chat>/
    UIAGENT_APPROVAL_WAIT   seconds an action waits there for the user's answer (`approval_wait`)
    UIAGENT_APP_WINDOW, UIAGENT_APP_PROCESS   the app's window pattern and process: `ui_attach` attaches only to a
                        window matching them (mcp_server.py), never to another program or another instance's window
    UIAGENT_APP_ID, UIAGENT_APP_NAME, UIAGENT_APP_EXE     what `ui_start` starts (registered.py)
    UIAGENT_MCP_BACKGROUND   for a chat with `background`: the server, and the apps it starts, on the hidden desktop
    UIAGENT_APP_PID     in `sandbox`, the instance Studio started on the playground (`open_playground`, a Test run):
                        `ui_attach` attaches only to that process

`open_playground`: a chat on the playground with the app not running starts it there (profile `open_project`; or its
`new_instance`, which also starts beside a copy the user has open, `projects.starts_apart`).

In `sandbox` a dangerous action (explore/gate.py `Gate.dangerous`: device words, the profile's `deny`, a Screen card's
danger, a step's `danger`) still files an approval request and waits, exactly as in `ask`.

`safety_mode`: `sandbox` only when the chat's Project (`chat_project`: a Script chat's is its Script's Project, else
the chat's `project`) is the app's playground (studio/projects.py, `playground: true`) AND the running app shows it
now (`shows_on`: the run's attach and `project_probe`, else a window title with its path or name, else the instance
Studio started on it; checked at every turn); else `ask`, so on a real Project, an unknown one or with the app not running every state-changing action
waits for the user. A `background` chat acts on the hidden desktop: what the engine sees on another one says nothing about it, so such a chat
is `ask` unless the engine runs there too (`uiagent engine start --background`). This is the one place that decides; a Project feature only has to set the chat's `project`.

Routes (`/api/apps/<id>/approvals...`):

    GET  /api/apps/<id>/approvals?chat=<cid>     the chat's requests {id, tool, action, label, value, text, status}
    POST /api/apps/<id>/approvals/<rid>          {chat, approve: bool} the user's decision -> {request}

While a chat turn runs, the server calls `announce` every 0.2 s: each request the agent filed becomes an `approval
{request}` event and a transcript part (`approval`), where the page shows Approve / Don't, and the agent's tool waits
for the answer (`UIAGENT_APPROVAL_WAIT`, the setting `approval_wait`, default 300 s; then it counts as a no, status
`expired`: explore/gate.py). At the end of the turn `settle` writes each request's answer into its part, and `open_in`
says whether one still waits (the turn ended `approval`: studio/turns.py).
"""
from __future__ import annotations

import os
from pathlib import Path

from ..explore import gate as G
from .store import slug, studio_dir

DEFAULT_WAIT = 300

BRIEF = {
    "ask": "Safety: this chat works on the user's real app and Project. Opening dialogs, typing into fields, Cancel and "
           "reading are fine. Anything that changes state (OK, Finish, Apply, Save, Delete, Run, Flash, a dangerous "
           "control of a Screen card) is refused until the user approves that exact action in Studio: when a tool "
           "says it needs approval, tell the user in one line what you want to press and why, and try again after "
           "they approve.",
    "sandbox": "Safety: this chat works in a Sandbox (the app's playground Project): you may act freely, including "
               "OK/Finish/Save, to try workflows end to end. A dangerous action still waits for the user's approval: "
               "one that flashes, programs, writes, erases or downloads to a device, one on the app profile's deny "
               "list or a Screen card's danger list. The playground copies the Project, not the device it writes to.",
}
HIDDEN = ("This chat works in the background: its app runs on a hidden desktop, where the user doesn't see it and you don't "
          "see the user's windows. Start it with ui_start. If the user has it open, ask what to do, never decide it.")
KNOWLEDGE = ("Write down what you learn with the ui_note_* tools (Screen cards, Capabilities, online facts, Project "
             "profile entries) when they are enabled: the App Model renders them like Exploration's output. You "
             "never write files directly.")


def chat_project(a: dict, chat: dict):
    """The Project a chat works on: a Script chat's is its Script's Project, else the chat's own (or None)."""
    pid = chat.get("project")
    if chat.get("script"):
        from . import scripts as SS
        try:
            pid = SS.get(a, chat["script"])["script"].get("project") or pid
        except (KeyError, PermissionError):
            pass
    return pid


def elsewhere(chat: dict) -> bool:
    """The chat acts on the hidden desktop and this engine is on another one."""
    from .. import background as B
    return bool(chat.get("background")) and not B.hidden()


def safety_mode(a: dict, chat: dict, shows=None) -> str:
    """`sandbox` only when the chat's Project is the playground AND the app shows it now (`shows(project)`, the
    server's check through the run's attach and `project_probe`); everything else is `ask`."""
    pid = chat_project(a, chat)
    if not pid or shows is None or elsewhere(chat):
        return "ask"
    from . import projects as PJ
    try:
        project = PJ.get(a, pid)
    except KeyError:
        return "ask"
    return "sandbox" if project.get("playground") and shows(project) else "ask"


def folder(a: dict, chat_id: str) -> Path:
    return studio_dir() / "approvals" / slug(a["id"]) / slug(chat_id)


def approval_wait() -> int:
    """How long an agent's action waits for the user's answer before it counts as a no (seconds; setting
    `approval_wait`). Below the provider's 600 s of silence that ends a turn (providers.py `_iterate`)."""
    from .store import settings
    try:
        return max(0, min(int(settings().get("approval_wait", DEFAULT_WAIT)), 540))
    except (TypeError, ValueError):
        return DEFAULT_WAIT


def mcp_env(a: dict, chat: dict, shows=None) -> dict:
    mode = safety_mode(a, chat, shows)
    return {"UIAGENT_APP_MODEL": a["model_dir"], "UIAGENT_SAFETY": mode,
            "UIAGENT_APPROVALS": str(folder(a, chat["id"])),
            "UIAGENT_APP_WINDOW": a.get("window") or "", "UIAGENT_APP_PROCESS": a.get("process") or "",
            "UIAGENT_APPROVAL_WAIT": str(approval_wait()),
            "UIAGENT_APP_ID": a["id"], "UIAGENT_APP_NAME": a.get("name") or "", "UIAGENT_APP_EXE": a.get("exe") or "",
            **({"UIAGENT_MCP_BACKGROUND": "1"} if chat.get("background") else {}),
            **({"UIAGENT_DESKTOP": os.environ["UIAGENT_DESKTOP"]} if os.environ.get("UIAGENT_DESKTOP") else {}),
            **({"UIAGENT_APP_PID": str(pid)} if mode == "sandbox" and (pid := _playground_pid(a, chat)) else {}),
            **({"UIAGENT_MAX_POLICY": os.environ["UIAGENT_MAX_POLICY"]} if os.environ.get("UIAGENT_MAX_POLICY") else {})}


def _playground(a: dict, chat: dict):
    from . import projects as PJ
    pid = chat_project(a, chat)
    try:
        project = PJ.get(a, pid) if pid else None
    except KeyError:
        return None
    return project if project and project.get("playground") else None


def _playground_pid(a: dict, chat: dict):
    """The instance Studio started on the chat's playground, still running: the chat attaches only to it."""
    from . import projects as PJ
    project = _playground(a, chat)
    return PJ.started_pid(a, project) if project else None


def open_playground(h, a: dict, chat: dict) -> bool:
    """A chat on the playground Project with the app not running: start the app on the playground with the App
    Model profile's start command (`open_project`), as a Test run does, and remember that instance
    (`projects.note_started`). Nothing happens on any other Project, without a start command, or while the app runs.
    True when it started the app."""
    from .. import script as SC
    from . import projectprofile as PP
    from . import projects as PJ
    from . import runs as R
    project = _playground(a, chat)
    command = project and PJ.start_command(a, project)
    if not command or elsewhere(chat) or PP.attach(h, a) is not None:
        return False
    apart = PJ.starts_apart(a)          # the profile's `new_instance`: its own data, beside a copy the user has open
    launcher = getattr(h.server, "app_launcher", None) or (lambda app, cmd: R.open_app(app, cmd, new_instance=apart))
    attach = getattr(h.server, "backend_factory", None) or (lambda app, s: SC.backend_for(s))
    script = {"app": {"window": a.get("window") or "", "process": a.get("process") or ""}}
    try:
        backend, started = R.start_or_attach(a, script, attach, lambda app: launcher(app, command))
    except Exception:  # noqa: BLE001 - not startable here: the chat stays in `ask`
        return False
    if started:
        PJ.note_started(a, project, getattr(backend, "pid", None))
    return started


def shows_on(h, a: dict):
    """`shows(project)` for `safety_mode`: the running app (attached as a run does, never started) has `project`
    open: `project_probe` names it, or names nothing and a window title shows it. Not running: False."""
    def shows(project: dict) -> bool:
        from . import projectprofile as PP
        from . import projects as PJ
        backend = PP.attach(h, a)
        if backend is None:
            return False
        try:
            cur = (getattr(h.server, "project_probe", None) or PJ.detect)(a, backend)
            return PJ.same(cur, project["path"]) if cur else PJ.shows(backend, project)
        except Exception:  # noqa: BLE001 - an unreadable app proves nothing: ask
            return False
    return shows


def for_chat(a: dict, chat: dict, shows=None) -> dict:
    """The app as a chat's conversation sees it: with its MCP environment and safety mode (for the brief)."""
    env = mcp_env(a, chat, shows)
    return {**a, "mcp_env": env, "safety": env["UIAGENT_SAFETY"]}


def brief(a: dict) -> str:
    hidden = (a.get("mcp_env") or {}).get("UIAGENT_MCP_BACKGROUND")
    return " ".join([BRIEF[a.get("safety") or "ask"], *([HIDDEN] if hidden else []), KNOWLEDGE])


def announce(h, a: dict, chat: dict, m: dict) -> None:
    """Requests filed during this turn (not yet shown) become `approval` events and transcript parts."""
    shown = {(p["request"]["id"], p["request"].get("at")) for msg in chat.get("messages", [])
             for p in msg.get("parts", []) if p.get("t") == "approval"}
    for req in G.requests(folder(a, chat["id"])):
        if req["status"] == "pending" and (req["id"], req.get("at")) not in shown:
            m["parts"].append({"t": "approval", "request": req})
            h._sse({"type": "approval", "request": req})


def settle(a: dict, chat: dict, m: dict) -> None:
    """At the end of a turn: each request it showed (part `approval`) gets its answer as it stands now (approved, denied,
    used, expired: no answer in time), so the stored transcript says what became of it."""
    now = {r["id"]: r for r in G.requests(folder(a, chat["id"]))}
    for p in m.get("parts", []):
        if p.get("t") == "approval" and p["request"]["id"] in now:
            p["request"] = now[p["request"]["id"]]


def open_in(a: dict, chat: dict, m: dict) -> list:
    """The requests this turn showed that still wait for the user."""
    return [p["request"] for p in m.get("parts", []) if p.get("t") == "approval"
            and p["request"].get("status") == "pending"]


def route(h, a: dict, method: str, sub: list, q: dict) -> None:
    from . import chats as CH
    if sub == ["approvals"] and method == "GET":
        chat = CH.get(a, q.get("chat") or "")
        return h._json({"approvals": G.requests(folder(a, chat["id"]))})
    if len(sub) == 2 and method == "POST":
        b = h._body()
        chat = CH.get(a, b.get("chat") or "")
        return h._json({"request": G.decide(folder(a, chat["id"]), sub[1], b.get("approve") is True)})
    raise KeyError("no such API: /api/apps/" + "/".join([a["id"]] + sub))
