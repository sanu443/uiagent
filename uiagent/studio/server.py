"""uiagent Studio: a local web app (PWA) for chatting with an agent about one app and managing its Scripts.

    py -m uiagent studio [--port 8770] [--no-window]      (--auto: started by a command, studio/engine.py)

Standard library only. Binds 127.0.0.1. Opens the page in an Edge/Chrome app window (no tabs or address
bar); Edge can also install it as an app (it is a PWA).

The routes are the engine's public API. Each one, with its body, answer, questions and events, is in the API REFERENCE of
AGENT_MANUAL.md (the users' reference; tests/unit/test_api_reference.py keeps it complete against the page and against
the dispatch below, whose functions are listed in `DISPATCH` of tests/unit/routes.py). The contract and how to add a
route: docs/api.md. `Handler._api` dispatches; topics of their own live in route modules (engine, operations, runfiles,
relay, reads, backgroundapps, jobs, approvals, projectprofile).

The Backend a step-list Script runs on comes from the server's `backend_factory(app, script)` when set (tests
inject the fake app), else `uiagent.script.backend_for` attaches to the app's window/process; either raises
`uiagent.script.AppNotRunning` when the app isn't running, and then `app_launcher(app)` (default `runs.open_app`:
the app's exe; `app_launcher(app, command)` with the App Model's start command for a Project) starts it. A run for a Project reads the open Project with `project_probe(app, backend)`, opens
the target with `project_opener(app, backend, project)` and restarts with `app_restarter(app, project)` (defaults
in studio/projects.py: window titles, the App Model's open-Project Capability, taskkill + start). Likewise the
provider conversation comes from `conversation_factory(app, provider, model, tools, system)` and the warm ones
are kept in `conversations` (a `Conversations`) when set on the server (tests inject a fake provider); a chat's
`app` carries `mcp_env` (App Model folder, safety mode, approvals folder: studio/approvals.py). Exploration jobs
take `explore_backend(app)`, `explore_agent(app)`, `web_search(app)` and `jobs` from the server (studio/jobs.py).

Requests that change anything must carry `X-Studio: 1` (browsers can't add it cross-site without a CORS
preflight, which this server never grants) and a Host of 127.0.0.1/localhost (DNS rebinding).
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from types import SimpleNamespace
from typing import Optional
from urllib.parse import parse_qs, urlparse

from .. import background as B
from .. import script as SC
from ..explore import exchange as XC
from ..explore import gate as G
from ..explore.backend import file_version
from . import api as API
from . import approvals as AP
from . import backgroundapps as BG
from . import chats as CH
from . import connect as K
from . import engine as E
from . import relay as RL
from . import reads as RD
from . import jobs as J
from . import projectprofile as PP
from . import operations as OP
from . import projects as PJ
from . import repair as RP
from . import runfiles as RF
from . import exchange as SX
from . import providers as P
from . import runs as R
from . import scripts as SS
from . import store as S
from . import turns as T
from .client import ApiError

STATIC = Path(__file__).resolve().parent / "static"
VERSION = "0.1.0"
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")


def default_factory(app: dict, provider: str, model, tools, system: str):
    """A real CLI conversation (providers.py). Tests replace it with the server's `conversation_factory`."""
    if provider not in P.CONVERSATIONS:
        raise KeyError(f"unknown provider {provider}")
    return P.CONVERSATIONS[provider](app["model_dir"], system, model, tools,
                                     host=S.settings().get("copilot_host") or None, dirs=[app.get("docs_dir")],
                                     mcp_env=app.get("mcp_env"))


def _alive(conv) -> bool:
    proc = getattr(conv, "proc", None)
    return bool(proc and proc.alive())


class Conversations:
    """One warm CLI conversation per chat; restarted when its provider, model or tools change.

    Each holds a CLI process, so only the MAX most recently used stay alive; an older chat restarts
    with its earlier turns as context when it is used again.
    """
    MAX = 4

    def __init__(self):
        self._items: dict = {}  # (app_id, chat_id) -> (cfg, conv), oldest first
        self._turns: dict = {}  # (app_id, chat_id) -> its last Turn (studio/turns.py), running or ended
        self._lock = threading.Lock()

    def get(self, app: dict, chat_id: str, provider: str, model, tools, factory=None):
        key = (app["id"], chat_id)
        tools = tuple(sorted(tools))
        cfg = (provider, model, tools, S.settings().get("copilot_host") or None,
               tuple(sorted((app.get("mcp_env") or {}).items())))     # safety mode: studio/approvals.py
        with self._lock:
            cur = self._items.pop(key, None)
            if cur and cur[0] != cfg:
                cur[1].close()
                cur = None
            if not cur:
                conv = (factory or default_factory)(app, provider, model, tools, S.system_prompt(app, tools))
                cur = (cfg, conv)
            self._items[key] = cur
            idle = [k for k in self._items if k != key and not self.running(*k)]    # never one that is answering
            while len(self._items) > self.MAX and idle:
                self._items.pop(idle.pop(0))[1].close()
            return cur[1]

    def begin(self, app_id: str, chat_id: str) -> "T.Turn":
        """A new turn of this chat, or Busy while its last one still runs: checked and registered in one step."""
        key = (app_id, chat_id)
        with self._lock:
            cur = self._turns.get(key)
            if cur and cur.running:
                raise T.Busy(f"chat {chat_id} is still answering: wait for it (uiagent chat wait {app_id} {chat_id}) "
                             f"or stop it (uiagent chat cancel {app_id} {chat_id})")
            self._turns[key] = T.Turn(app_id, chat_id)
            return self._turns[key]

    def forget(self, turn) -> None:
        """A turn that never started (its chat or message was refused)."""
        with self._lock:
            if self._turns.get((turn.app_id, turn.chat_id)) is turn:
                del self._turns[(turn.app_id, turn.chat_id)]

    def current(self, app_id: str, chat_id: str):
        """The chat's turn this engine holds: the one in progress, else the last one since the engine started."""
        return self._turns.get((app_id, chat_id))

    def running(self, app_id: str, chat_id: str) -> bool:
        cur = self._turns.get((app_id, chat_id))
        return bool(cur and cur.running)

    def peek(self, app_id: str, chat_id: str):
        cur = self._items.get((app_id, chat_id))
        return cur[1] if cur else None

    def reset(self, app_id: str, chat_id: str = None):
        with self._lock:
            keys = [k for k in self._items if k[0] == app_id and (chat_id is None or k[1] == chat_id)]
            items = [self._items.pop(k) for k in keys]
        for _, conv in items:
            conv.close()

    def close_all(self):
        for _, conv in list(self._items.values()):
            conv.close()


CONVS = Conversations()
_models_cache: dict = {}


class Handler(BaseHTTPRequestHandler):
    server_version = "uiagent-studio/" + VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quiet: one line per API call only
        if "/api/" in (args[0] if args else ""):
            sys.stderr.write("studio: " + (fmt % args) + "\n")

    # ------------------------------------------------------------ helpers
    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _json(self, obj, code: int = 200):
        if code == 409:                                 # a question: `asks` and `answer_with` (studio/api.py)
            obj = API.question(obj)
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8-sig"))

    def _sse_start(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def _sse(self, obj, n: Optional[int] = None) -> bool:
        """One event; `n`: its number in a long operation (an `id:` line, studio/operations.py)."""
        head = f"id: {n}\n" if n is not None else ""
        try:
            self.wfile.write((head + "data: " + json.dumps(obj, ensure_ascii=False) + "\n\n").encode("utf-8"))
            self.wfile.flush()
            return True
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return False

    # ------------------------------------------------------------ routing
    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_DELETE(self):
        self._route("DELETE")

    def _route(self, method: str):
        if not self._host_ok():
            return self._json({"error": "bad host"}, 403)
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        parts = [p for p in u.path.split("/") if p]
        if not parts or parts[0] != "api":
            if method != "GET":
                return self._json({"error": "not found"}, 404)
            return self._static(u.path)
        if method != "GET" and self.headers.get("X-Studio") != "1":
            return self._json({"error": "missing X-Studio header"}, 403)
        try:
            self._api(method, parts[1:], q)
        except KeyError as e:
            self._json({"error": str(e).strip("'\"")}, 404)
        except (ValueError, PermissionError, RuntimeError, FileNotFoundError) as e:
            self._json({"error": str(e)}, 400)
        except Exception as e:
            traceback.print_exc()
            self._json({"error": f"{type(e).__name__}: {e}"}, 500)

    def _static(self, path: str):
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        f = (STATIC / rel).resolve()
        if STATIC not in f.parents or not f.is_file():
            f = STATIC / "index.html"
        data = f.read_bytes()
        self.send_response(200)
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith(("javascript", "json")):
            ctype += "; charset=utf-8"
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def _api(self, method: str, p: list, q: dict):
        # --- global
        if p == ["state"]:
            st = S.settings()
            return self._json({"version": VERSION, "api": API.VERSION, "settings": st, "apps": S.apps(),
                               "providers": {"copilot": P.status("copilot", host=st.get("copilot_host") or None),
                                             "claude": {"installed": bool(P.exe("claude"))}}})
        if p[:1] == ["engine"]:
            return E.route(self, method, p[1:])
        if p[:1] == ["operations"]:                            # long operations by id (studio/operations.py)
            return OP.route(self, method, p[1:], q)
        if p[:1] == ["runs"]:                                  # a Script file run by the engine (studio/runfiles.py)
            return RF.route(self, method, p[1:], q)
        if p[:1] == ["sessions"]:                              # sessions on target apps (studio/relay.py)
            return RL.route(self, method, p[1:], q)
        if p[:1] == ["read"]:                                  # reads and the tree, by naming the app (studio/reads.py)
            return RD.route(self, method, p[1:], q)
        if p[:1] == ["background"]:                            # apps uiagent started on the hidden desktop (studio/backgroundapps.py)
            return BG.route(self, method, p[1:], q)
        if p == ["report"] and method == "POST":                # a run log's failure report, as `uiagent report`
            return self._json(self._report(self._body()))
        if p == ["settings"] and method == "POST":
            b = self._body()
            S.check_settings(b)                                 # nothing is saved when one key is wrong
            return self._json(S.save_settings(b))
        if p == ["chats"]:                                     # every app's chats, a Script's too (`uiagent chat list`)
            return self._json({"chats": [self._listed(a, c) for a in S.apps() for c in CH.list_all(a)]})
        if p == ["tools"]:
            return self._json({"tools": P.all_tools()})
        if p == ["scripts", "import"] and method == "POST":     # a Script export (studio/exchange.py)
            return self._script_import(q)
        if p == ["programs"]:                                  # "Add an app": find a program by name
            return self._json({"programs": S.find_programs(q.get("q", ""))})
        if p == ["pick"] and method == "POST":
            b = self._body()
            if B.hidden():
                raise RuntimeError("this Studio runs in the background, where a file dialog would not be seen: type the path")
            return self._json({"path": S.pick(b.get("kind", "file"), b.get("start", ""))})

        # --- providers
        if len(p) >= 3 and p[0] == "providers":
            prov, what = p[1], p[2]
            if prov not in P.CONVERSATIONS:
                raise KeyError(f"unknown provider {prov}")
            host = S.settings().get("copilot_host") or None
            if what == "status":
                return self._json(P.status(prov, deep=q.get("deep") == "1", host=host))
            if what == "models":
                return self._json({"models": self._models(prov, host)})
            if what == "login" and method == "POST":
                b = self._body()
                if prov == "copilot" and "host" in b:
                    S.save_settings({"copilot_host": (b.get("host") or "").strip()})
                    host = b.get("host") or None
                return self._json(P.login(prov, host))
            if what == "token" and method == "POST":
                b = self._body()
                if prov != "copilot":
                    raise ValueError("token sign-in is for Copilot; Claude Code uses `claude auth login`")
                if "host" in b:
                    host = K.host_of(b["host"])                    # GHE Server: refused with what to do
                    S.save_settings({"copilot_host": host or ""})
                _models_cache.clear()
                return self._json(P.login_with_token(b.get("token") or "", host))
            if what == "logout" and method == "POST":
                return self._json(P.logout(prov))
            if prov == "copilot" and what in ("connect", "disconnect", "install"):
                return self._copilot(method, what, p[3:], q)

        # --- apps
        if p == ["apps"] and method == "POST":
            b = self._body()
            return self._json(J.after_add(self, S.save_app(b), b))   # a new app: research + Survey (studio/jobs.py)
        if p == ["apps"] and method == "GET":
            return self._json({"apps": S.apps()})
        if p == ["apps", "sample"] and method == "POST":
            return self._json(S.add_sample())
        if len(p) >= 2 and p[0] == "apps":
            a = S.app(p[1])
            sub = p[2:] if len(p) > 2 else []
            if not sub and method == "DELETE":
                S.delete_app(a["id"])
                self._convs().reset(a["id"])
                return self._json({"ok": True})
            if not sub and method == "GET":
                from ..explore import first as EF
                return self._json({**a, "profile": S.profile(a), "explore_first": EF.state(a)})
            if sub == ["profile"]:
                if method == "POST":
                    S.save_profile(a, self._body().get("profile"))
                return self._json({"profile": S.profile(a), "path": str(Path(a["model_dir"]) / "profile.json")})
            if sub == ["model"]:
                return self._json(S.model_summary(a))
            if sub == ["model", "export"]:
                return self._model_export(a)
            if sub == ["model", "import"] and method == "POST":
                n = int(self.headers.get("Content-Length") or 0)
                rep = XC.import_model(a["model_dir"], self.rfile.read(n) if n else b"")
                return self._json(rep)
            if sub == ["page"]:
                return self._json(S.read_page(a, q["path"]))
            if sub == ["scripts"]:
                if method == "POST":
                    return self._json(SS.save(a, self._body().get("script") or {}))
                return self._json({"scripts": SS.list_scripts(a) + [{**x, "kind": "python"} for x in S.scripts(a)]})
            if sub == ["published"]:
                return self._json({"scripts": [x for x in SS.list_scripts(a) if x["published"]]})
            if sub and sub[0] == "projects":
                return self._project(a, method, sub[1:])
            if len(sub) >= 2 and sub[0] == "scripts":
                return self._step_script(a, method, sub[1], sub[2:], q)
            if sub == ["script"]:
                if method == "GET":
                    return self._json(S.read_script(a, q["path"]))
                if method == "DELETE":
                    S.delete_script(a, q["path"])
                    return self._json({"ok": True})
                b = self._body()
                return self._json(S.save_script(a, b["code"], b.get("meta") or {}, b.get("path"),
                                              b.get("param_values")))
            if sub == ["script", "params"] and method == "POST":
                b = self._body()
                return self._json(S.save_param_file(a, b["path"], b.get("values") or {}))
            if sub == ["script", "run"] and method == "POST":
                return self._run_script(a, self._body())
            if sub == ["chats"]:
                if method == "POST":
                    return self._json(self._new_chat(a, self._body()))
                return self._json({"chats": [self._listed(a, c) for c in CH.list_chats(a)]})
            if len(sub) == 2 and sub[0] == "chats":
                if method == "GET":
                    return self._json({**CH.get(a, sub[1]), "answering": self._convs().running(a["id"], sub[1])})
                if method == "DELETE":
                    CH.get(a, sub[1])
                    self._convs().reset(a["id"], sub[1])
                    CH.delete(a, sub[1])
                    return self._json({"ok": True})
                return self._json(CH.patch(a, sub[1], self._body()))
            if sub == ["chat"] and method == "POST":
                return self._chat(a, self._body())
            if sub == ["chat", "events"] and method == "GET":
                return self._follow(a, CH.get(a, q.get("chat") or "")["id"], OP.after(self, q))
            if sub == ["chat", "cancel"] and method == "POST":
                cid = self._body().get("chat_id", "")
                conv, turn = self._convs().peek(a["id"], cid), self._convs().current(a["id"], cid)
                running = bool(turn and turn.cancel())          # its hooks stop the conversation: `_chat`
                if conv and not running:                        # no turn of this engine: stop the CLI anyway
                    conv.cancel()
                return self._json({"ok": True, "running": running})
            if sub == ["chat", "reset"] and method == "POST":
                self._convs().reset(a["id"], self._body().get("chat_id") or "")
                return self._json({"ok": True})
            if sub == ["reveal"] and method == "POST":
                Path(a["model_dir"]).mkdir(parents=True, exist_ok=True)
                subprocess.Popen(["explorer.exe", a["model_dir"]])
                return self._json({"ok": True})
            if sub and sub[0] == "approvals":        # the user's answer to a gated action (studio/approvals.py)
                return AP.route(self, a, method, sub, q)
            if sub and sub[0] in J.ROUTES:           # Exploration and research jobs (studio/jobs.py)
                return J.route(self, a, method, sub, q)
        raise KeyError("no such API: /" + "/".join(["api"] + p))

    def _model_export(self, a: dict):
        """The whole App Model as one zip (explore/exchange.py); the installed exe's version is the fallback."""
        exe = (a.get("exe") or "").strip('"')
        data, manifest = XC.export_bytes(a["model_dir"], file_version(exe) if exe and os.path.isfile(exe) else "")
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition",
                         f'attachment; filename="{S.slug(a["name"]) or a["id"]}-app-model.zip"')
        self.send_header("X-App-Version", manifest["app_version"])
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _app_version(self, a: dict) -> str:
        return (getattr(self.server, "app_version", None) or SX.installed_version)(a)

    def _script_export(self, a: dict, sid: str, q: dict):
        """One Script as a zip (studio/exchange.py): the published revision unless ?revision=; chats only if ?chats=1."""
        data, m = SX.export_script(a, sid, q.get("revision"), q.get("chats") == "1", self._app_version(a))
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", f'attachment; filename="{sid}.uiagent-script.zip"')
        self.send_header("X-App-Version", m["app_version"])
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _script_import(self, q: dict):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            return self._json(SX.import_script(self.rfile.read(n) if n else b"", q.get("app") or None,
                                               q.get("app_path"), q.get("project_path"), self._app_version))
        except SX.NeedsInput as e:
            return self._json(e.payload, 409)

    def _repair(self, a: dict, sid: str, rid: str) -> tuple:
        """"Repair with agent" on a failed run: a new Script chat seeded with the failure (studio/repair.py), set up like
        the Script's last chat; `provider` in the body chooses another one."""
        rec = R.get_run(a, sid, rid)
        if not RP.has_model(a):
            return {"error": "Repair needs the App Model of this app, and this PC doesn't have it: ask the Author, "
                             "or import the App Model first.", "needs_app_model": True}, 409
        chat = self._new_chat(a, {"script": sid, "title": f"Repair: {rec.get('title') or sid}",
                                  **RP.like_last_chat(a, sid, self._body().get("provider"))})
        return RP.seed(a, chat, rec), 200

    def _project(self, a: dict, method: str, rest: list):
        """Projects (studio/projects.py): list / import; one with its Scripts and "Recently used here"; change; forget."""
        if not rest:
            if method == "POST":
                return self._json(PP.after_import(self, a, PJ.save(a, self._body())))   # + Project Exploration
            return self._json({"projects": PJ.list_projects(a)})
        if len(rest) == 1:
            if method == "DELETE":
                PJ.delete(a, rest[0])
                return self._json({"ok": True})
            if method == "POST":
                return self._json(PJ.save(a, self._body(), rest[0]))
            return self._json(PJ.page(a, rest[0]))
        if len(rest) == 2:
            return PP.route(self, a, method, rest)       # explore / profile (studio/projectprofile.py)
        raise KeyError("no such API: projects/" + "/".join(rest))

    def _step_script(self, a: dict, method: str, sid: str, rest: list, q: dict):
        if not rest:
            if method == "GET":
                return self._json(SX.view(a, RP.view(a, SS.get(a, sid))))
            if method == "DELETE":
                SS.get(a, sid)
                CH.detach_all(a, sid)
                SS.delete(a, sid)
                return self._json({"ok": True})
            return self._json(SS.save(a, self._body().get("script") or {}, sid))
        if rest == ["revisions"]:
            return self._json({"revisions": SS.revisions(a, sid)})
        if len(rest) == 2 and rest[0] == "revisions":
            return self._json(SS.revision(a, sid, rest[1]))
        if rest == ["compare"]:
            return self._json(SS.compare(a, sid, q["a"], q.get("b")))
        if rest == ["rollback"] and method == "POST":
            return self._json(SS.rollback(a, sid, self._body().get("revision")))
        if rest == ["publish"] and method == "POST":
            n = self._body().get("revision")
            RP.check_publish(a, sid, n)                 # a repair needs a passing run first (studio/repair.py)
            return self._json(SS.publish(a, sid, n))
        if rest == ["published"]:
            return self._json(SX.view(a, {**SS.published(a, sid), "id": sid}))
        if rest == ["chats"]:
            SS.get(a, sid)
            return self._json({"chats": CH.list_chats(a, sid)})
        if rest == ["export"]:
            return self._script_export(a, sid, q)
        if rest == ["code"]:
            return self._json({"code": SS.code(a, sid)})
        if rest == ["values"] and method == "POST":
            return self._json(SS.save_values(a, sid, self._body().get("values") or {}))
        if rest == ["form"]:
            # POST (X-Studio checked above) reads the running app's lists; a plain GET never touches the app
            b = self._body() if method == "POST" else q
            pub, pid = b.get("published") in ("1", 1, True), b.get("project") or None
            live = PP.for_script(self, a, sid, pub, pid, read_app=method == "POST")   # projectprofile.py
            return self._json(PJ.form(a, sid, R.form(a, sid, pub, b.get("set") or None, live), pid))
        if rest == ["preview"] and method == "POST":
            body = PJ.run_body(a, sid, self._body())[0]
            prep = R.prepare(a, sid, body, PP.for_script(self, a, sid, bool(body.get("published")), body.get("project")))
            return self._json({k: v for k, v in prep.items() if k != "script"})
        if rest == ["sets"]:
            if method == "POST":
                b = self._body()
                return self._json(SS.save_set(a, sid, b.get("scope") or "author", b.get("name"), b.get("values"),
                                              b.get("default"), by=b.get("by")))
            return self._json({"sets": SS.sets(a, sid)})
        if len(rest) == 3 and rest[0] == "sets":
            if method == "DELETE":
                SS.delete_set(a, sid, rest[1], rest[2])
                return self._json({"ok": True})
            b = self._body()
            return self._json(SS.save_set(a, sid, rest[1], b.get("name"), b.get("values"), b.get("default"),
                                          key=rest[2], by=b.get("by")))
        if rest == ["runs"]:
            return self._json({"runs": R.list_runs(a, sid)})
        if len(rest) == 3 and rest[0] == "runs" and rest[2] == "repair" and method == "POST":
            return self._json(*self._repair(a, sid, rest[1]))
        if len(rest) == 2 and rest[0] == "runs":
            return self._json(R.get_run(a, sid, rest[1]))
        if rest == ["run"] and method == "POST":
            body = self._body()
            with E.working(self.server, f"a run of {SS.get(a, sid)['script']['title']}"):   # while it starts the app
                op = self._run_steps(a, sid, body)
            if op:
                self._started(op, body)
            return
        raise KeyError("no such API: " + "/".join(["scripts", sid] + rest))

    def _run_steps(self, a: dict, sid: str, body: dict):
        """Start a step-list Script run (studio/runs.py): refuse invalid values (400) and unconfirmed dangerous steps
        (409) before anything runs (-> None, answered); start or attach to the app; then the run is a long operation
        (studio/operations.py) that records itself and stops only by cancel -> the operation. Sent again with the
        `request_id` of an earlier request -> that request's operation, nothing new; while a run of this Script runs,
        another is refused (400 naming it): a request whose answer was lost never runs a step twice."""
        ops = OP.registry(self.server)
        rid = body.get("request_id")
        if rid is not None and not isinstance(rid, str):
            raise ValueError(f"request_id is a text of your own (not {rid!r})")
        again = ops.requested("run", rid)
        if again:
            return again
        key = ("run", a["id"], sid)
        busy = ops.running_with(key)
        if busy:
            return self._json({"error": f"a run of this Script is running (operation {busy.id}, since {busy.view()['started']}): "
                                        "nothing was started. Follow that one (GET /api/operations/ID); run again once "
                                        "it ended", "operation": busy.id}, 400)
        try:
            body = RP.test_body(a, body)                # a Test run: the playground, else a warning first
        except PJ.Ask as e:
            return self._json(e.payload, 409)
        body, project = PJ.run_body(a, sid, body)       # the Project path filled in (studio/projects.py)
        prep = R.prepare(a, sid, body, PP.for_script(self, a, sid, bool(body.get("published")),
                                                     project and project["id"]))
        # the target is the Project the values point at: also a path typed into the marked Project Parameter
        project = PJ.from_values(a, prep["script"], prep["values"]) or project
        prep["project"], prep["test"] = project and project["id"], bool(body.get("test"))
        if prep["errors"]:
            return self._json({"error": "; ".join(prep["errors"].values()), "errors": prep["errors"]}, 400)
        if prep["danger"] and body.get("confirm") is not True:
            return self._json({"error": "this run has dangerous steps: confirm them first",
                               "danger": prep["danger"]}, 409)
        script = prep["script"]
        script = {**script, "app": {"window": a.get("window") or "", "process": a.get("process") or "",
                                    **{k: v for k, v in script["app"].items() if v}}}
        attach = getattr(self.server, "backend_factory", None) or (lambda app, s: SC.backend_for(s))
        launcher = getattr(self.server, "app_launcher", None) or (
            lambda app, command=None: R.open_app(app, command, bool(body.get("new_instance"))))
        command = project and PJ.start_command(a, project)     # start the app on the Project when the profile says how
        start = (lambda app: launcher(app, command)) if command else launcher
        rec = R.Recorder(a, sid, prep)
        said = None
        try:
            R.guard(a, body.get("use_open") is True)    # never the user's own copy unasked (runs.py)
            backend, started = R.start_or_attach(a, script, attach, start)
            if project:                                 # not the target open: ask, then open it or restart
                backend, said = PJ.ensure_open(
                    a, project, backend, body.get("switch"),
                    reattach=lambda: R.start_or_attach(a, script, attach, lambda app: None)[0],
                    probe=getattr(self.server, "project_probe", None) or PJ.detect,
                    opener=getattr(self.server, "project_opener", None) or PJ.open_in_app,
                    restarter=getattr(self.server, "app_restarter", None) or (
                        lambda app, p: PJ.restart(app, p, bool(body.get("new_instance")))),
                    started=started, started_on_project=started and bool(command))
        except PJ.Ask as e:
            rec.discard()
            return self._json(e.payload, 409)
        except B.AlreadyOpen as e:
            rec.discard()
            return self._json({"error": e.fact, "already_open": True,
                               **({"user_desktop": True} if isinstance(e, R.UsersApp) else {})}, 409)
        except Exception as e:  # noqa: BLE001 - the run could not start: recorded, then a 400
            rec.finish(f"{type(e).__name__}: {e}")
            raise RuntimeError(str(e)) from None
        rec.rec["started_app"] = started
        if started and command:                         # this instance shows the Project even if no title says so
            PJ.note_started(a, project, getattr(backend, "pid", None))
        op = OP.Operation("run", script["title"], a["id"])
        op.pid, op.key, op.request_id = getattr(backend, "pid", None), key, rid
        if started:
            op.emit({"type": "status", "text": f"Started {a.get('name')}"})
        if said:
            op.emit({"type": "status", "text": said})

        def work(op):                                   # the run belongs to the engine: only cancel stops it
            done, fin = R.play(op, rec, script, prep["values"], backend)
            RP.run_passed(a, sid, fin)                  # a passing repair ends its chat's repair (studio/repair.py)
            if body.get("test") and not fin["ok"] and not op.cancelled:   # a failed Test run goes into the Script chat
                chat = RP.chat_for(a, sid) or self._new_chat(a, {"script": sid, "title": f"Repair: {fin['title']}"})
                RP.seed(a, chat, fin)
                op.emit({"type": "repair", "chat": chat["id"]})
            return {k: v for k, v in done.items() if k != "type"}
        return OP.start(self.server, op, work, f"a run of {script['title']}")

    def _started(self, op, body: dict, **extra) -> None:
        """The answer to a request that started a long operation: `{id, operation}` at once with `wait: false`, else
        its events as they come (header X-Operation: its id). Either way the request only reads it."""
        if body.get("wait") is False:
            return self._json({"id": op.id, "operation": op.view(), **extra})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("X-Operation", op.id)
        self.end_headers()
        self.close_connection = True
        OP.stream_op(self, op, started=True)

    # ------------------------------------------------------------ connecting Copilot (studio/connect.py)
    def _copilot(self, method: str, what: str, rest: list, q: dict):
        flow = getattr(self.server, "copilot_flow", None)
        if what == "install" and method == "POST":
            from .. import copilotcli
            cli = copilotcli.install(self._body().get("zip") or None)
            return self._json({"path": cli.path, "version": cli.version, "status": P.status("copilot")})
        if what == "disconnect" and method == "POST":
            if flow and not flow.final():
                flow.cancel()
            done = K.disconnect(S.settings())
            S.save_settings({"copilot_token_env": ""})
            _models_cache.clear()
            return self._json(done)
        if rest == ["cancel"] and method == "POST":
            if flow:
                flow.cancel()
            return self._json(flow.state() if flow else {"state": "none"})
        if method == "GET":
            if not flow:
                return self._json({"state": "none"})
            wait = min(float(q.get("wait") or 0), 60)
            return self._json(flow.wait(wait) if wait else flow.state())
        b = self._body()
        if b.get("use_env"):
            from .. import copilotcli
            name = str(b["use_env"]).upper()
            if name not in copilotcli.TOKEN_VARS:
                raise ValueError(f"--use-env takes one of {', '.join(copilotcli.TOKEN_VARS)}")
            S.save_settings({"copilot_token_env": name})
            return self._json({"state": "token_env", "token_env": name, "status": P.status("copilot")})
        host = K.host_of(b["host"]) if "host" in b else K.host_of(S.settings().get("copilot_host"))
        if flow and flow.host == host and not b.get("again") and (
                not flow.final() or flow.unreported_success()):
            return self._json(flow.state())    # joined: the same code, still waiting, or approved before this command
        st = P.status("copilot", host=host)
        if st.get("connected") and not b.get("again"):
            a = st.get("account") or st.get("token_env") or "an account"
            return self._json({"error": f"uiagent is already connected to Copilot as {a} on {st['host']}. Connect "
                                        f"again (another account or host) with --again; or first: uiagent provider "
                                        f"disconnect copilot", "answer": "--again", "connected": st.get("account")}, 409)
        if flow and not flow.final():
            flow.cancel()
        S.save_settings({"copilot_host": host or ""})
        self.server.copilot_flow = flow = K.DeviceFlow(host, limit=getattr(self.server, "connect_limit", K.LIMIT)).start()
        _models_cache.clear()
        return self._json(flow.wait_for_code(float(getattr(self.server, "connect_code_wait", 20))))

    # ------------------------------------------------------------ long calls
    def _models(self, prov: str, host):
        if prov == "claude":
            return P.CLAUDE_MODELS
        key = ("copilot", host)
        if key not in _models_cache:
            conv = P.CopilotConversation(str(Path.home()), "", None, (), host=host)
            try:
                conv.start()
                _models_cache[key] = conv.models
            finally:
                conv.close()
        return _models_cache[key]

    # ------------------------------------------------------------ chats
    def _convs(self) -> "Conversations":
        return getattr(self.server, "conversations", None) or CONVS

    def _factory(self):
        return getattr(self.server, "conversation_factory", None) or default_factory

    def _new_chat(self, a: dict, b: dict) -> dict:
        st = S.settings()
        if b.get("script"):
            SS.get(a, b["script"])
        prov = b.get("provider") or st["provider"]
        if prov not in P.CONVERSATIONS:
            raise KeyError(f"unknown provider {prov}")
        if b.get("project"):
            PJ.get(a, b["project"])
        chat = CH.create(a, {"provider": prov, "model": b.get("model", (st.get("models") or {}).get(prov)),
                             "tools": b.get("tools") if b.get("tools") is not None
                             else P.tool_names() if b.get("script") or b.get("for_script") or b.get("project")   # Script chats act
                             else st["tools"],
                             "title": b.get("title"), "background": b.get("background") is True}, b.get("script"))
        if b.get("project") and not b.get("script"):    # "New script" on a Project: its draft belongs to it
            chat["project"] = b["project"]
            CH.save(a, chat)
        return chat

    @staticmethod
    def _report(b: dict) -> dict:
        """`POST /api/report {log, goal?, commit?}`: what `uiagent report` prints (headless.py), and its self-check."""
        from .. import headless as H
        from .. import runlog as L
        if not b.get("log"):
            raise ValueError("which log? log: a run log (.jsonl) or the folder of one (its newest log)")
        path = H.newest_log(str(b["log"]))
        if not path.is_file():
            raise FileNotFoundError(f"no run log at {b['log']}")
        text = L.report(path, goal=b.get("goal") or "", commit_line=b.get("commit") or L.commit())
        return {"log": str(path), "report": text,
                "self_check": L.leaks(text, L.Sanitizer.from_env(names_only=L.names_only_log(path) or None))}

    def _listed(self, a: dict, c: dict) -> dict:
        """A chat in a list, with its app and whether an answer is in progress."""
        answering = self._convs().running(a["id"], c["id"])
        return {**c, "app": a["id"], "answering": answering, "ended": None if answering else c.get("ended")}

    def _chat(self, a: dict, b: dict):
        """A message to a chat saved on disk (chats.py): refused while the chat is answering (turns.Busy), else its
        turn starts in its own thread (`_turn`) and this request follows it, unless `wait` is false ({ok, chat, id}).
        A reader that goes away stops reading; the turn goes on (studio/turns.py)."""
        convs = self._convs()
        turn = convs.begin(a["id"], CH.get(a, b.get("chat_id") or "")["id"])
        try:
            ready = self._prepare(a, b)
        except BaseException:
            convs.forget(turn)
            raise
        conv = ready[2]

        def stop():                                    # cancel: a waiting Approval counts as a no, the CLI stops
            for r in G.requests(AP.folder(a, turn.chat_id)):
                if r["status"] == "pending":
                    G.decide(AP.folder(a, turn.chat_id), r["id"], False)
            conv.cancel()
        turn.on_cancel(stop)
        OP.registry(self.server).add(turn)             # also /api/operations/<id> (studio/operations.py)
        threading.Thread(target=self._turn, args=(a, turn, *ready), daemon=True,
                         name=f"chat turn {turn.chat_id}").start()
        if b.get("wait") is False:
            return self._json({"ok": True, "chat": turn.chat_id, "id": turn.id})
        self._started(turn, b)                         # the reader went away: the turn goes on

    def _follow(self, a: dict, cid: str, after: int = 0):
        """`GET .../chat/events?chat=&after=`: the events of the chat's turn after the `after`-th, until it ends; the last
        turn rebuilt from disk when this engine holds none (turns.replay)."""
        turn = self._convs().current(a["id"], cid)
        if turn is None:
            pending = [r for r in G.requests(AP.folder(a, cid)) if r["status"] == "pending"]
            return OP.stream(self, iter(T.replay(CH.get(a, cid), pending)[after:]), after + 1)
        OP.stream_op(self, turn, after)

    def _prepare(self, a: dict, b: dict) -> tuple:
        """Before a turn starts: the chat with the user's message and an empty answer saved, and its CLI conversation.
        A fresh CLI conversation (first message, Studio restarted, model or tools changed, condensed) gets the chat's
        history first. Raises before anything is saved when the message can't be sent."""
        chat = CH.get(a, b.get("chat_id") or "")
        chat.update({k: b[k] for k in ("provider", "model", "tools") if k in b})
        prov = chat.get("provider") or S.settings()["provider"]
        if prov not in P.CONVERSATIONS:
            raise KeyError(f"unknown provider {prov}")
        message = b.get("message") or ""
        if not message.strip():
            message = RP.take_pending(chat)            # a failure to repair
        if not message:
            raise ValueError("empty message")
        tools = chat.get("tools")
        known = set(P.tool_names())
        tools = [t for t in (S.settings()["tools"] if tools is None else tools) if t in known]
        chat.update(provider=prov, tools=tools)
        model = chat.get("model") or None
        AP.open_playground(self, a, chat)               # a playground chat: the app started on it when it isn't running
        conv = self._convs().get(AP.for_chat(a, chat, AP.shows_on(self, a)), chat["id"], prov, model, tools,
                                 self._factory())       # + safety mode
        earlier = CH.history(chat)
        if not chat["messages"] and chat.get("title") in (None, "", "New chat"):
            chat["title"] = CH.title_from(message)
        chat["messages"].append({"role": "user", "text": message, "at": CH._now()})
        m = CH.assistant_message(prov, model)
        chat["messages"].append(m)
        chat["updated"] = CH._now()
        save = CH.turn_saver(a, chat)                  # the user may rename, change or delete the chat meanwhile
        return chat, m, conv, message, earlier, save

    def _turn(self, a: dict, turn, chat: dict, m: dict, conv, message: str, earlier: str, save):
        """One turn, in its own thread: the provider's events go into `turn` and the chat file; Approval requests are
        announced as soon as the agent files one (the agent's tool waits for the answer: explore/gate.py); a
        ```uiagent-script block in the answer becomes a Script draft. How it ended is stored as the message's `ended`."""
        host = SimpleNamespace(server=self.server, _sse=turn.emit)     # what the turn's helpers write to
        prov, model, convs = chat["provider"], m.get("model"), self._convs()
        t0, failed = time.time(), False

        dirty = [False]

        def watch():                                   # requests filed while the agent's tool waits for the answer,
            while turn.running:                        # and what was said kept on disk within half a second
                with turn.lock:
                    AP.announce(host, a, chat, m)
                    if dirty[0] and time.time() - saved[0] > 0.5:
                        save()
                        dirty[0], saved[0] = False, time.time()
                time.sleep(0.2)
        saved = [time.time()]
        with E.working(self.server, "a chat turn"):
            threading.Thread(target=watch, daemon=True).start()
            sent = message
            try:
                if not _alive(conv):
                    turn.emit({"type": "status", "text": f"Starting {prov} with the uiagent MCP server…"})
                    conv.start()
                    turn.emit({"type": "session", "model": conv.current_model, "models": conv.models})
                    if earlier:
                        sent = ("Earlier in this chat (its transcript; the tools may have changed since):\n"
                                f"{earlier}\n\nNow: {message}")
                sent = PJ.context(a, chat, conv, self._with_script(a, chat, conv, sent))
                for ev in conv.send(sent):
                    with turn.lock:
                        CH.add_event(m, ev)
                        dirty[0] = True
                        if ev.get("type") == "tool" and ev.get("status") != "running":
                            save()                     # on disk as it goes: a killed turn keeps what was done
                            dirty[0], saved[0] = False, time.time()
                    failed = failed or ev.get("type") == "error"
                    if ev.get("type") != "done":
                        turn.emit(ev)
            except Exception as e:
                convs.reset(a["id"], chat["id"])
                failed = True
                with turn.lock:
                    CH.add_event(m, {"type": "error", "text": str(e)})
                turn.emit({"type": "error", "text": str(e)})
            with turn.lock:
                CH.finish(m)
                kept = save()                          # else the user deleted it: nothing is kept of this turn
                if kept:
                    self._take_script(a, chat, m, host)
                    J.take_plan(host, a, chat, m)      # an ```uiagent-explore block: a plan awaiting the OK
                    AP.announce(host, a, chat, m)      # actions waiting for the user's approval
                    AP.settle(a, chat, m)              # the final answer of each request of this turn
                ended = ("failed" if failed else "cancelled" if turn.cancelled
                         else "approval" if AP.open_in(a, chat, m) else "answered")
                m["ended"] = ended
                if kept:
                    save()
            if kept:
                self._condense(a, chat, prov, model, save, host)
            turn.finish(ended, m.get("stats") or {"seconds": round(time.time() - t0, 1)})

    def _with_script(self, a: dict, chat: dict, conv, sent: str) -> str:
        """Prefix the Script this chat is about, unless this CLI conversation already saw that version."""
        if not chat.get("script"):
            return sent
        try:
            script = SS.get(a, chat["script"])["script"]
        except KeyError:
            return sent
        text = json.dumps(script, indent=1, ensure_ascii=False)
        if getattr(conv, "studio_seen", None) == text:
            return sent
        conv.studio_seen = text
        return (f"This chat is about the Script {chat['script']!r}. It is now:\n```uiagent-script\n{text}\n```\n"
                "If you change it, answer with the whole revised Script in one uiagent-script block.\n\n" + sent)

    def _take_script(self, a: dict, chat: dict, m: dict, host) -> None:
        """A ```uiagent-script block in the answer: the chat's Script gets a new draft, or a new Script is made."""
        try:
            obj = CH.extract_script(CH.text_of(m))
            if obj is None:
                return
            created = not chat.get("script")
            obj = PJ.scoped(a, chat, obj)               # general or a Project's (studio/projects.py)
            view = SS.save(a, obj, None if created else chat["script"], source="agent", chat=chat["id"],
                           **RP.revision_extra(chat))
            if created:
                CH.attach(a, chat, view["id"])
        except (ValueError, KeyError) as e:
            err = str(e).strip("'\"")
            m["parts"].append({"t": "error", "text": f"The Script in this answer was not saved: {err}"})
            host._sse({"type": "script_error", "error": err})
            return
        m["script"] = {"id": view["id"], "revision": view.get("revision")}
        host._sse({"type": "script", "id": view["id"], "title": view["script"]["title"],
                   "revision": view.get("revision"), "created": created})

    def _condense(self, a: dict, chat: dict, prov: str, model, save, host) -> None:
        """Past the context limit, fold older turns into the chat's summary (one provider call) and restart its
        CLI conversation, so the next message sends summary + recent turns."""
        limit = int(S.settings().get("chat_context_chars") or 0)
        if not limit or len(CH.history(chat)) <= limit:
            return
        host._sse({"type": "status", "text": "Condensing older turns…"})

        def summarise(prompt: str) -> str:
            conv = self._factory()(a, prov, model, (), CH.SUMMARY_SYSTEM)
            try:
                conv.start()
                return "".join(ev.get("text", "") for ev in conv.send(prompt) if ev.get("type") == "text")
            except Exception as e:  # keep the chat going; condense again next turn
                print(f"studio: condensing failed: {e!r}", file=sys.stderr)
                return ""
            finally:
                conv.close()
        if CH.condense(chat, limit, summarise):
            save()
            self._convs().reset(a["id"], chat["id"])

    def _run_script(self, a: dict, b: dict):
        cmd = S.script_command(a, b["path"], b.get("params") or {})
        try:                                            # studio/runs.py: `open_app` there, `guard` here
            if B.hidden():
                B.check_open(a, bool(b.get("new_instance")))
            else:
                R.guard(a, b.get("use_open") is True)
        except B.AlreadyOpen as e:
            return self._json({"error": e.fact, "already_open": True,
                               **({"user_desktop": True} if isinstance(e, R.UsersApp) else {})}, 409)
        env = dict(os.environ, PYTHONPATH=str(P.REPO_ROOT), PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        op = OP.Operation("python", b["path"], a["id"])
        op.emit({"type": "line", "text": "> " + subprocess.list2cmdline(cmd[1:])})
        OP.start(self.server, op, lambda op: RF.relay(op, cmd, a["model_dir"], env), f"a run of {b['path']}")
        self._started(op, b)


def open_window(url: str) -> str:
    """An app window (no tabs or address bar) in Edge or Chrome; else the default browser."""
    candidates = [shutil.which("msedge"), shutil.which("chrome"),
                  os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                  os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
                  os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
                  os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")]
    for c in candidates:
        if c and os.path.isfile(c):
            subprocess.Popen([c, f"--app={url}", "--window-size=1440,900"])
            return c
    webbrowser.open(url)
    return "default browser"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="uiagent studio")
    ap.add_argument("--port", type=int, help=f"default: $UIAGENT_STUDIO_PORT or {E.PORT}")
    ap.add_argument("--no-window", action="store_true", help="don't open an app window")
    ap.add_argument("--auto", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    port = a.port or E.default_port()
    lock = E.claim()
    if lock is None and not a.auto:
        info = E.running()
        if info and E.out_of_sight(info):
            lock = _replace(info)
            if lock is None:
                return 1
    if lock is None:                                # one engine per data folder
        return 0 if a.auto else _use_running(a)
    try:
        try:
            httpd = E.bind(port, Handler, a.auto)
        except OSError as e:
            print(f"port {port} is taken ({e}): choose another with --port", flush=True)
            return 1
        if B.hidden():
            B.track()                               # the apps this engine starts can be closed: `uiagent background close`
        url = E.announce(httpd, a.auto)["url"] + "/"
        print(f"uiagent Studio {VERSION} on {url}  (Ctrl+C to stop)", flush=True)
        if not (a.no_window or a.auto):
            print("opened in", open_window(url), flush=True)
        from ..frozen import STUDIO_EXE
        if STUDIO_EXE and not a.auto:               # no console to stop it with: it ends with its last window
            threading.Thread(target=E.end_when_unused, args=(httpd,), daemon=True).start()
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            CONVS.close_all()
            httpd.server_close()
        return 0
    finally:
        E.retire(lock)


def _replace(info: dict):
    """End an engine on the hidden desktop, where this window's runs and dialogs would not be seen, and take its place: the
    lock. None when something uses it, or another engine came first."""
    try:
        E.stop(info)
    except (ApiError, E.EngineError) as e:
        why = e.data.get("error") if isinstance(e, ApiError) and isinstance(e.data, dict) else e
        print(f"the Studio engine of this data folder runs on the hidden desktop ({info['url']}), where you would not see what "
              f"it starts, and it was not ended: {why}.\nEnd it with `uiagent engine stop --force`, then open Studio again",
              flush=True)
        return None
    print("ended the idle Studio engine on the hidden desktop; this one takes its place", flush=True)
    lock = E.claim(15)
    if lock is None:
        print("another engine started meanwhile: open Studio again", flush=True)
    return lock


def _use_running(a) -> int:
    """An engine (a command's, or another Studio) already serves this data folder: open the window on that one."""
    info = E.running()
    if not info:
        print(f"another Studio is starting or not answering for this data folder ({S.studio_dir()})", flush=True)
        return 1
    print(f"uiagent Studio is already running on {info['url']}/", flush=True)
    if a.port and not info["url"].endswith(f":{a.port}"):
        print("one Studio per data folder: end it with `uiagent engine stop`, or set UIAGENT_STUDIO_DIR", flush=True)
        return 1
    if not a.no_window:
        print("opened in", open_window(info["url"] + "/"), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
