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
  GET  /api/apps/<id>/scripts             list: step-list Scripts {id, kind: "steps", ...} and Python ones {path, kind: "python", ...}
  POST /api/apps/<id>/scripts             {script} create a step-list Script (uiagent/script.py) -> {id, script, steps_text, values}
  GET  /api/apps/<id>/scripts/<sid>       one;  POST  {script} save;  DELETE  remove (studio/scripts.py)
  POST /api/apps/<id>/scripts/<sid>/run   {values} -> text/event-stream of start | step {index, text, ok, seconds,
                                          expected?, found?, change?} | done {ok, failed_step}  (uiagent.script.run)
  GET  /api/apps/<id>/scripts/<sid>/code  {code}: the generated Python ("Show code", export)
  POST /api/apps/<id>/scripts/<sid>/values  {values} save its Parameter file
  GET  .../script?path=  one Python Script;  POST .../script  save;  DELETE .../script?path=
  POST /api/apps/<id>/script/run          {path, params} Python Script -> text/event-stream of {type: line|step|exit}
  GET  /api/tools                         uiagent MCP tools {name, description, kind: read|act}
  POST /api/apps/<id>/chat                {chat_id, provider, model, tools, message, context?} -> event stream;
                                          context (earlier turns) is used only when the chat's CLI conversation
                                          has to start fresh (server restart, model or tools changed)
  POST /api/apps/<id>/chat/cancel         {chat_id};  POST .../chat/reset {chat_id}
  POST /api/apps/<id>/script/params         {path, values} save the Script's Parameter file
  POST /api/apps/<id>/reveal              open the App Model folder in Explorer
  POST /api/apps/<id>/explore             501 until the Exploration backend is wired (see docs/studio.md)
  POST /api/pick                          {kind: file|folder} native dialog -> {path}

The Backend a step-list Script runs on comes from the server's `backend_factory(app, script)` when set (tests
inject the fake app), else `uiagent.script.backend_for` attaches to the app's window/process.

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
from . import providers as P
from . import scripts as SS
from . import store as S

STATIC = Path(__file__).resolve().parent / "static"
VERSION = "0.1.0"
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")


class Conversations:
    """One warm CLI conversation per chat; restarted when its provider, model or tools change.

    Each holds a CLI process, so only the MAX most recently used stay alive; an older chat restarts
    with its earlier turns as context when it is used again.
    """
    MAX = 4

    def __init__(self):
        self._items: dict = {}  # (app_id, chat_id) -> (cfg, conv), oldest first
        self._lock = threading.Lock()

    def get(self, app: dict, chat_id: str, provider: str, model, tools):
        key = (app["id"], chat_id)
        tools = tuple(sorted(tools))
        cfg = (provider, model, tools, S.settings().get("copilot_host") or None)
        with self._lock:
            cur = self._items.pop(key, None)
            if cur and cur[0] != cfg:
                cur[1].close()
                cur = None
            if not cur:
                cls = P.CONVERSATIONS[provider]
                conv = cls(app["model_dir"], S.system_prompt(app, tools), model, tools, host=cfg[3],
                           dirs=[app.get("docs_dir")])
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
                CONVS.reset(a["id"])
                return self._json({"ok": True})
            if sub == ["model"]:
                return self._json(S.model_summary(a))
            if sub == ["page"]:
                return self._json(S.read_page(a, q["path"]))
            if sub == ["scripts"]:
                if method == "POST":
                    return self._json(SS.save(a, self._body().get("script") or {}))
                return self._json({"scripts": SS.list_scripts(a) + [{**x, "kind": "python"} for x in S.scripts(a)]})
            if len(sub) >= 2 and sub[0] == "scripts":
                return self._step_script(a, method, sub[1], sub[2:])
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
            if sub == ["chat"] and method == "POST":
                return self._chat(a, self._body())
            if sub == ["chat", "cancel"] and method == "POST":
                conv = CONVS.peek(a["id"], self._body().get("chat_id", ""))
                if conv:
                    conv.cancel()
                return self._json({"ok": True})
            if sub == ["chat", "reset"] and method == "POST":
                CONVS.reset(a["id"], self._body().get("chat_id") or "")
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

    def _step_script(self, a: dict, method: str, sid: str, rest: list):
        if not rest:
            if method == "GET":
                return self._json(SS.get(a, sid))
            if method == "DELETE":
                SS.delete(a, sid)
                return self._json({"ok": True})
            return self._json(SS.save(a, self._body().get("script") or {}, sid))
        if rest == ["code"]:
            return self._json({"code": SS.code(a, sid)})
        if rest == ["values"] and method == "POST":
            return self._json(SS.save_values(a, sid, self._body().get("values") or {}))
        if rest == ["run"] and method == "POST":
            return self._run_steps(a, sid, self._body().get("values") or {})
        raise KeyError("no such API: " + "/".join(["scripts", sid] + rest))

    def _run_steps(self, a: dict, sid: str, values: dict):
        """Run a step-list Script in this process through the same runtime as its generated Python."""
        script = SS.get(a, sid)["script"]
        script = {**script, "app": {"window": a.get("window") or "", "process": a.get("process") or "",
                                    **{k: v for k, v in script["app"].items() if v}}}
        vals = {**SS.values(a, sid), **values}
        backend = (getattr(self.server, "backend_factory", None) or (lambda app, s: SC.backend_for(s)))(a, script)
        self._sse_start()
        for ev in SC.run(script, vals, backend):
            if not self._sse(ev):
                return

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

    def _chat(self, a: dict, b: dict):
        prov = b.get("provider") or S.settings()["provider"]
        if prov not in P.CONVERSATIONS:
            raise KeyError(f"unknown provider {prov}")
        chat_id = b.get("chat_id") or "default"
        tools = b.get("tools")
        if tools is None:
            tools = S.settings()["tools"]
        known = set(P.tool_names())
        tools = [t for t in tools if t in known]
        conv = CONVS.get(a, chat_id, prov, b.get("model") or None, tools)
        self._sse_start()
        t0 = time.time()
        message = b.get("message", "")
        try:
            if not conv.proc or not conv.proc.alive():
                self._sse({"type": "status", "text": f"Starting {prov} with the uiagent MCP server…"})
                conv.start()
                self._sse({"type": "session", "model": conv.current_model, "models": conv.models})
                if b.get("context"):
                    message = ("Earlier in this chat (for context; the tools may have changed since):\n"
                               f"{b['context']}\n\nNow: {message}")
            for ev in conv.send(message):
                if not self._sse(ev):
                    conv.cancel()
                    return
        except Exception as e:
            CONVS.reset(a["id"], chat_id)
            self._sse({"type": "error", "text": str(e)})
            self._sse({"type": "done", "stats": {"seconds": round(time.time() - t0, 1)}})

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
