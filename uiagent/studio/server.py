"""uiagent Studio: a local web app (PWA) for chatting with an agent about one app and managing its Scripts.

    py -m uiagent studio [--port 8770] [--no-window]

Standard library only. Binds 127.0.0.1. Opens the page in an Edge/Chrome app window (no tabs or address
bar); Edge can also install it as an app (it is a PWA). API (JSON unless noted):

  GET  /api/state                         settings, apps, provider sign-in (fast), version
  POST /api/settings                      patch settings
  GET  /api/providers/<p>/status?deep=1   sign-in state; deep opens a session to prove it (Copilot)
  POST /api/providers/<p>/login           {host?} opens the CLI's sign-in in a console window
  POST /api/providers/<p>/token           {token, host?} Copilot: store a fine-grained PAT
  POST /api/providers/<p>/logout
  GET  /api/providers/<p>/models          models the account may use (Copilot: from its policy)
  POST /api/apps                          create/update {id?, name, exe, process, window, model_dir, docs_dir}
  POST /api/apps/sample                   register the bundled Eclipse sample App Model
  DELETE /api/apps/<id>                   forget (files stay)
  GET  /api/apps/<id>/model               App Model summary;  GET .../page?path=areas/x.md  one page
  GET  /api/apps/<id>/model/export        the whole App Model as one zip (header X-App-Version) (explore/exchange.py)
  POST /api/apps/<id>/model/import        body: such a zip; merged, higher Knowledge status wins -> {manifest,
                                          added, upgraded, kept}
  GET  /api/apps/<id>/scripts             list: step-list Scripts {id, kind: "steps", ...} and Python ones {path, kind: "python", ...}
  POST /api/apps/<id>/scripts             {script} create a step-list Script (uiagent/script.py) -> {id, script, steps_text, values}
  GET  /api/apps/<id>/scripts/<sid>       one {.., revision, published};  POST {script} save (a new revision);
                                          DELETE remove (its chats go back to the app's chats) (studio/scripts.py)
  GET  .../scripts/<sid>/revisions        newest first {revision, at, source, chat, from?, title, published}
  GET  .../scripts/<sid>/revisions/<n>    one {script, steps_text, ...};  GET .../compare?a=<n>&b=<m>  {diff: [{op, text}]}
                                          (b defaults to the current draft)
  POST .../scripts/<sid>/rollback         {revision} saves it again as the newest revision
  POST .../scripts/<sid>/publish          {revision?} (default: the current draft);  GET .../published  that revision
  GET  .../scripts/<sid>/chats            the Script's chats
  GET  .../scripts/<sid>/form?published=1&set=<scope>/<key>   the Parameter form (studio/runs.py): {params (kind,
                                          target, screen, group, options, options_from, required), groups, sets, set,
                                          values}; published=1: the published revision (404 if none)
  POST .../scripts/<sid>/preview          {set?, values?, published?} -> {ok, errors {name: msg}, values, steps [{text,
                                          danger?}], danger [{index, text, why}], revision}: no LLM, nothing runs
  POST /api/apps/<id>/scripts/<sid>/run   {set?, values?, published?, confirm?} -> 400 {errors} on invalid values,
                                          409 {danger} when a step is dangerous and confirm is not true (nothing runs);
                                          else starts the app if it isn't running, then text/event-stream of
                                          status? | start | step {index, text, ok, seconds, expected?, found?, change?}
                                          | done {ok, failed_step, run}; the run is recorded on this PC
  GET  .../scripts/<sid>/runs             this PC's runs, newest first;  GET .../runs/<rid>  one, with its steps
  GET  .../scripts/<sid>/sets             Parameter files [{scope: author|operator, id, name, values, default}]
  POST .../scripts/<sid>/sets             {scope, name, values?, default?, by?} a new one;  POST .../sets/<scope>/<key>
                                          {name?, values?, default?, by?} rename / change / make default;  DELETE it
  GET  /api/apps/<id>/scripts/<sid>/code  {code}: the generated Python ("Show code", export)
  POST /api/apps/<id>/scripts/<sid>/values  {values} save the default Parameter file's values
  GET  /api/apps/<id>/published           the Run view's list: published Scripts only {id, title, group, revision}
  GET  .../script?path=  one Python Script;  POST .../script  save;  DELETE .../script?path=
  POST /api/apps/<id>/script/run          {path, params} Python Script -> text/event-stream of {type: line|step|exit}
  GET  /api/tools                         uiagent MCP tools {name, description, kind: read|act}
  GET  /api/apps/<id>/chats               the app's own chats (not a Script's), newest first, without messages
  POST /api/apps/<id>/chats               {script?, provider?, model?, tools?, title?} a new chat on disk (studio/chats.py)
  GET  /api/apps/<id>/chats/<cid>         the whole chat {.., messages, summary};  POST {title?, provider?, model?,
                                          tools?} change it;  DELETE remove it
  POST /api/apps/<id>/chat                {chat_id, message, provider?, model?, tools?} -> event stream (providers.py
                                          events, then script {id, title, revision, created} | script_error {error},
                                          then done). A fresh CLI conversation first gets the chat's history
                                          (summary + later turns); a ```uiagent-script block becomes a Script draft
  POST /api/apps/<id>/chat/cancel         {chat_id};  POST .../chat/reset {chat_id}
  POST /api/apps/<id>/script/params         {path, values} save the Script's Parameter file
  POST /api/apps/<id>/reveal              open the App Model folder in Explorer
  POST /api/apps/<id>/explore             501 until the Exploration backend is wired (see docs/studio.md)
  POST /api/pick                          {kind: file|folder} native dialog -> {path}

The Backend a step-list Script runs on comes from the server's `backend_factory(app, script)` when set (tests
inject the fake app), else `uiagent.script.backend_for` attaches to the app's window/process; either raises
`uiagent.script.AppNotRunning` when the app isn't running, and then `app_launcher(app)` (default `runs.launch`:
the app's exe) starts it. Likewise the
provider conversation comes from `conversation_factory(app, provider, model, tools, system)` and the warm ones
are kept in `conversations` (a `Conversations`) when set on the server (tests inject a fake provider).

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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import script as SC
from ..explore import exchange as XC
from ..explore.backend import file_version
from . import chats as CH
from . import providers as P
from . import runs as R
from . import scripts as SS
from . import store as S

STATIC = Path(__file__).resolve().parent / "static"
VERSION = "0.1.0"
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")


def default_factory(app: dict, provider: str, model, tools, system: str):
    """A real CLI conversation (providers.py). Tests replace it with the server's `conversation_factory`."""
    if provider not in P.CONVERSATIONS:
        raise KeyError(f"unknown provider {provider}")
    return P.CONVERSATIONS[provider](app["model_dir"], system, model, tools,
                                     host=S.settings().get("copilot_host") or None, dirs=[app.get("docs_dir")])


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
        self._lock = threading.Lock()

    def get(self, app: dict, chat_id: str, provider: str, model, tools, factory=None):
        key = (app["id"], chat_id)
        tools = tuple(sorted(tools))
        cfg = (provider, model, tools, S.settings().get("copilot_host") or None)
        with self._lock:
            cur = self._items.pop(key, None)
            if cur and cur[0] != cfg:
                cur[1].close()
                cur = None
            if not cur:
                conv = (factory or default_factory)(app, provider, model, tools, S.system_prompt(app, tools))
                cur = (cfg, conv)
            self._items[key] = cur
            while len(self._items) > self.MAX:
                _, (_, old) = next(iter(self._items.items()))
                self._items.pop(next(iter(self._items)))
                old.close()
            return cur[1]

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
        return json.loads(self.rfile.read(n).decode("utf-8"))

    def _sse_start(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def _sse(self, obj) -> bool:
        try:
            self.wfile.write(("data: " + json.dumps(obj, ensure_ascii=False) + "\n\n").encode("utf-8"))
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
            return self._json({"version": VERSION, "settings": st, "apps": S.apps(),
                               "providers": {"copilot": P.status("copilot", host=st.get("copilot_host") or None),
                                             "claude": {"installed": bool(P.exe("claude"))}}})
        if p == ["settings"] and method == "POST":
            return self._json(S.save_settings(self._body()))
        if p == ["tools"]:
            return self._json({"tools": P.all_tools()})
        if p == ["pick"] and method == "POST":
            b = self._body()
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
                    S.save_settings({"copilot_host": (b.get("host") or "").strip()})
                return self._json(P.login_with_token(b["token"], b.get("host") or host))
            if what == "logout" and method == "POST":
                return self._json(P.logout(prov))

        # --- apps
        if p == ["apps"] and method == "POST":
            return self._json(S.save_app(self._body()))
        if p == ["apps", "sample"] and method == "POST":
            return self._json(S.add_sample())
        if len(p) >= 2 and p[0] == "apps":
            a = S.app(p[1])
            sub = p[2:] if len(p) > 2 else []
            if not sub and method == "DELETE":
                S.delete_app(a["id"])
                self._convs().reset(a["id"])
                return self._json({"ok": True})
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
                return self._json({"chats": CH.list_chats(a)})
            if len(sub) == 2 and sub[0] == "chats":
                if method == "GET":
                    return self._json(CH.get(a, sub[1]))
                if method == "DELETE":
                    CH.get(a, sub[1])
                    self._convs().reset(a["id"], sub[1])
                    CH.delete(a, sub[1])
                    return self._json({"ok": True})
                return self._json(CH.patch(a, sub[1], self._body()))
            if sub == ["chat"] and method == "POST":
                return self._chat(a, self._body())
            if sub == ["chat", "cancel"] and method == "POST":
                conv = self._convs().peek(a["id"], self._body().get("chat_id", ""))
                if conv:
                    conv.cancel()
                return self._json({"ok": True})
            if sub == ["chat", "reset"] and method == "POST":
                self._convs().reset(a["id"], self._body().get("chat_id") or "")
                return self._json({"ok": True})
            if sub == ["reveal"] and method == "POST":
                Path(a["model_dir"]).mkdir(parents=True, exist_ok=True)
                subprocess.Popen(["explorer.exe", a["model_dir"]])
                return self._json({"ok": True})
            if sub == ["explore"] and method == "POST":
                b = self._body()
                return self._json({"error": "The Exploration backend is not wired into Studio yet.",
                                   "planned": {"call": "uiagent.explore.explore(app, backend, agent, budget, goal)",
                                               "request": b}}, 501)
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

    def _step_script(self, a: dict, method: str, sid: str, rest: list, q: dict):
        if not rest:
            if method == "GET":
                return self._json(SS.get(a, sid))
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
            return self._json(SS.publish(a, sid, self._body().get("revision")))
        if rest == ["published"]:
            return self._json(SS.published(a, sid))
        if rest == ["chats"]:
            SS.get(a, sid)
            return self._json({"chats": CH.list_chats(a, sid)})
        if rest == ["code"]:
            return self._json({"code": SS.code(a, sid)})
        if rest == ["values"] and method == "POST":
            return self._json(SS.save_values(a, sid, self._body().get("values") or {}))
        if rest == ["form"]:
            return self._json(R.form(a, sid, q.get("published") == "1", q.get("set") or None))
        if rest == ["preview"] and method == "POST":
            prep = R.prepare(a, sid, self._body())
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
        if len(rest) == 2 and rest[0] == "runs":
            return self._json(R.get_run(a, sid, rest[1]))
        if rest == ["run"] and method == "POST":
            return self._run_steps(a, sid, self._body())
        raise KeyError("no such API: " + "/".join(["scripts", sid] + rest))

    def _run_steps(self, a: dict, sid: str, body: dict):
        """Run a step-list Script (studio/runs.py): refuse invalid values (400) and unconfirmed dangerous steps
        (409) before anything runs; start or attach to the app; stream the step events; record the run."""
        prep = R.prepare(a, sid, body)
        if prep["errors"]:
            return self._json({"error": "; ".join(prep["errors"].values()), "errors": prep["errors"]}, 400)
        if prep["danger"] and body.get("confirm") is not True:
            return self._json({"error": "this run has dangerous steps: confirm them first",
                               "danger": prep["danger"]}, 409)
        script = prep["script"]
        script = {**script, "app": {"window": a.get("window") or "", "process": a.get("process") or "",
                                    **{k: v for k, v in script["app"].items() if v}}}
        attach = getattr(self.server, "backend_factory", None) or (lambda app, s: SC.backend_for(s))
        start = getattr(self.server, "app_launcher", None) or R.launch
        rec = R.Recorder(a, sid, prep)
        try:
            backend, started = R.start_or_attach(a, script, attach, start)
        except Exception as e:  # noqa: BLE001 - the run could not start: recorded, then a 400
            rec.finish(f"{type(e).__name__}: {e}")
            raise RuntimeError(str(e)) from None
        rec.rec["started_app"] = started
        self._sse_start()
        if started:
            self._sse({"type": "status", "text": f"Started {a.get('name')}"})
        gone = False
        for ev in SC.run(script, prep["values"], backend):
            rec.event(ev)
            if ev["type"] == "done":
                ev = {**ev, "run": rec.rec["id"]}
            if not gone and not self._sse(ev):
                gone = True
                break
        rec.finish("the window was closed during the run" if gone else None)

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
        return CH.create(a, {"provider": prov, "model": b.get("model", (st.get("models") or {}).get(prov)),
                             "tools": b.get("tools") if b.get("tools") is not None else st["tools"],
                             "title": b.get("title")}, b.get("script"))

    def _chat(self, a: dict, b: dict):
        """One turn of a chat saved on disk (chats.py). A fresh CLI conversation (first message, Studio restarted,
        model or tools changed, condensed) gets the chat's history first; a Script chat shows the agent the
        Script whenever it changed; a ```uiagent-script block in the answer becomes a Script draft."""
        chat = CH.get(a, b.get("chat_id") or "")
        chat.update({k: b[k] for k in ("provider", "model", "tools") if k in b})
        prov = chat.get("provider") or S.settings()["provider"]
        if prov not in P.CONVERSATIONS:
            raise KeyError(f"unknown provider {prov}")
        message = (b.get("message") or "").strip()
        if not message:
            raise ValueError("empty message")
        tools = chat.get("tools")
        known = set(P.tool_names())
        tools = [t for t in (S.settings()["tools"] if tools is None else tools) if t in known]
        chat.update(provider=prov, tools=tools)
        model = chat.get("model") or None
        convs = self._convs()
        conv = convs.get(a, chat["id"], prov, model, tools, self._factory())
        earlier = CH.history(chat)
        if not chat["messages"] and chat.get("title") in (None, "", "New chat"):
            chat["title"] = CH.title_from(message)
        chat["messages"].append({"role": "user", "text": message, "at": CH._now()})
        m = CH.assistant_message(prov, model)
        chat["messages"].append(m)
        chat["updated"] = CH._now()
        CH.save(a, chat)
        self._sse_start()
        t0 = time.time()
        sent, gone = message, False
        try:
            if not _alive(conv):
                self._sse({"type": "status", "text": f"Starting {prov} with the uiagent MCP server…"})
                conv.start()
                self._sse({"type": "session", "model": conv.current_model, "models": conv.models})
                if earlier:
                    sent = ("Earlier in this chat (its transcript; the tools may have changed since):\n"
                            f"{earlier}\n\nNow: {message}")
            sent = self._with_script(a, chat, conv, sent)
            for ev in conv.send(sent):
                CH.add_event(m, ev)
                if ev.get("type") != "done" and not gone and not self._sse(ev):
                    gone = True
                    conv.cancel()
        except Exception as e:
            convs.reset(a["id"], chat["id"])
            CH.add_event(m, {"type": "error", "text": str(e)})
            self._sse({"type": "error", "text": str(e)})
        CH.finish(m)
        self._take_script(a, chat, m)
        CH.save(a, chat)
        self._condense(a, chat, prov, model)
        self._sse({"type": "done", "stats": m.get("stats") or {"seconds": round(time.time() - t0, 1)}})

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

    def _take_script(self, a: dict, chat: dict, m: dict) -> None:
        """A ```uiagent-script block in the answer: the chat's Script gets a new draft, or a new Script is made."""
        try:
            obj = CH.extract_script(CH.text_of(m))
            if obj is None:
                return
            created = not chat.get("script")
            view = SS.save(a, obj, None if created else chat["script"], source="agent", chat=chat["id"])
            if created:
                CH.attach(a, chat, view["id"])
        except (ValueError, KeyError) as e:
            err = str(e).strip("'\"")
            m["parts"].append({"t": "error", "text": f"The Script in this answer was not saved: {err}"})
            self._sse({"type": "script_error", "error": err})
            return
        m["script"] = {"id": view["id"], "revision": view.get("revision")}
        self._sse({"type": "script", "id": view["id"], "title": view["script"]["title"],
                   "revision": view.get("revision"), "created": created})

    def _condense(self, a: dict, chat: dict, prov: str, model) -> None:
        """Past the context limit, fold older turns into the chat's summary (one provider call) and restart its
        CLI conversation, so the next message sends summary + recent turns."""
        limit = int(S.settings().get("chat_context_chars") or 0)
        if not limit or len(CH.history(chat)) <= limit:
            return
        self._sse({"type": "status", "text": "Condensing older turns…"})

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
            CH.save(a, chat)
            self._convs().reset(a["id"], chat["id"])

    def _run_script(self, a: dict, b: dict):
        cmd = S.script_command(a, b["path"], b.get("params") or {})
        env = dict(os.environ, PYTHONPATH=str(P.REPO_ROOT), PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        self._sse_start()
        self._sse({"type": "line", "text": "> " + subprocess.list2cmdline(cmd[1:])})
        t0 = time.time()
        proc = subprocess.Popen(cmd, cwd=a["model_dir"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", env=env,
                                creationflags=P.NO_WINDOW)
        for line in proc.stdout:
            line = line.rstrip("\n")
            if line.startswith("::step "):
                _, ok, secs, name = (line.split(" ", 3) + ["", ""])[:4]
                ev = {"type": "step", "ok": ok == "ok", "seconds": float(secs or 0), "name": name}
            else:
                ev = {"type": "line", "text": line}
            if not self._sse(ev):
                proc.kill()
                return
        code = proc.wait()
        self._sse({"type": "exit", "code": code, "seconds": round(time.time() - t0, 1)})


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
    ap.add_argument("--port", type=int, default=int(os.environ.get("UIAGENT_STUDIO_PORT", "8770")))
    ap.add_argument("--no-window", action="store_true", help="don't open an app window")
    a = ap.parse_args(argv)
    httpd = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    httpd.daemon_threads = True
    url = f"http://127.0.0.1:{a.port}/"
    print(f"uiagent Studio {VERSION} on {url}  (Ctrl+C to stop)", flush=True)
    if not a.no_window:
        print("opened in", open_window(url), flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        CONVS.close_all()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
