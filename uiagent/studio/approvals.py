"""Studio: the safety rails of a chat whose agent acts on the live app (ticket 13).

Each chat runs its uiagent MCP server with `mcp_env(app, chat)`:

    UIAGENT_APP_MODEL   the app's App Model folder (the ui_note_* tools write there, recipes go to its recipes/)
    UIAGENT_SAFETY      `sandbox` or `ask` (`safety_mode`): see uiagent/explore/gate.py
    UIAGENT_APPROVALS   this chat's approval requests: <Studio folder>/approvals/<app>/<chat>/
    UIAGENT_APP_WINDOW, UIAGENT_APP_PROCESS   the app's window pattern and process: `ui_attach` attaches only to a
                        window matching them (mcp_server.py), never to another program or another instance's window

`safety_mode`: `sandbox` only when the chat's Project (`chat_project`: a Script chat's is its Script's Project, else
the chat's `project`) is the app's playground (studio/projects.py, `playground: true`) AND the running app shows it
now (`shows_on`: the run's attach and `project_probe`, else a window title with its path or name; checked at every
turn); else `ask`, so on a real Project, an unknown one or with the app not running every state-changing action
waits for the user. This is the one place that decides; a Project feature only has to set the chat's `project`.

Routes (`/api/apps/<id>/approvals...`):

    GET  /api/apps/<id>/approvals?chat=<cid>     the chat's requests {id, tool, action, label, value, text, status}
    POST /api/apps/<id>/approvals/<rid>          {chat, approve: bool} the user's decision -> {request}

After a chat turn, `announce` sends each request the turn created as an `approval {request}` event and keeps it in
the transcript (part `approval`), where the page shows Approve / Don't.
"""
from __future__ import annotations

import os
from pathlib import Path

from ..explore import gate as G
from .store import slug, studio_dir

BRIEF = {
    "ask": "Safety: this chat works on the user's real app and Project. Opening dialogs, typing into fields, Cancel and "
           "reading are fine. Anything that changes state (OK, Finish, Apply, Save, Delete, Run, Flash, a dangerous "
           "control of a Screen card) is refused until the user approves that exact action in Studio: when a tool "
           "says it needs approval, tell the user in one line what you want to press and why, and try again after "
           "they approve.",
    "sandbox": "Safety: this chat works in a Sandbox (the app's playground Project): you may act freely, including "
               "OK/Finish/Save, to try workflows end to end.",
}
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


def safety_mode(a: dict, chat: dict, shows=None) -> str:
    """`sandbox` only when the chat's Project is the playground AND the app shows it now (`shows(project)`, the
    server's check through the run's attach and `project_probe`); everything else is `ask`."""
    pid = chat_project(a, chat)
    if not pid or shows is None:
        return "ask"
    from . import projects as PJ
    try:
        project = PJ.get(a, pid)
    except KeyError:
        return "ask"
    return "sandbox" if project.get("playground") and shows(project) else "ask"


def folder(a: dict, chat_id: str) -> Path:
    return studio_dir() / "approvals" / slug(a["id"]) / slug(chat_id)


def mcp_env(a: dict, chat: dict, shows=None) -> dict:
    return {"UIAGENT_APP_MODEL": a["model_dir"], "UIAGENT_SAFETY": safety_mode(a, chat, shows),
            "UIAGENT_APPROVALS": str(folder(a, chat["id"])),
            "UIAGENT_APP_WINDOW": a.get("window") or "", "UIAGENT_APP_PROCESS": a.get("process") or "",
            **({"UIAGENT_MAX_POLICY": os.environ["UIAGENT_MAX_POLICY"]} if os.environ.get("UIAGENT_MAX_POLICY") else {})}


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
    return BRIEF[a.get("safety") or "ask"] + " " + KNOWLEDGE


def announce(h, a: dict, chat: dict, m: dict) -> None:
    """Requests filed during this turn (not yet shown) become `approval` events and transcript parts."""
    shown = {(p["request"]["id"], p["request"].get("at")) for msg in chat.get("messages", [])
             for p in msg.get("parts", []) if p.get("t") == "approval"}
    for req in G.requests(folder(a, chat["id"])):
        if req["status"] == "pending" and (req["id"], req.get("at")) not in shown:
            m["parts"].append({"t": "approval", "request": req})
            h._sse({"type": "approval", "request": req})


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
