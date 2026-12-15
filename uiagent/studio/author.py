"""Headless Author client: drive a running Studio through its HTTP API, one person-like turn per call, with no
browser. Made so that an agent (Claude Code) can play the Author end to end (docs/studio.md, "Driving Studio
headlessly"). Standard library only; it uses only routes the Studio page uses.

  py -m uiagent author apps                                   registered apps
  py -m uiagent author projects [APP]                         the app's Projects (* = playground)
  py -m uiagent author new APP [--playground | --project PID] [--provider copilot|claude] [--model M] [--script SID]
                                                              a new Script chat; it becomes the current chat
  py -m uiagent author use CHAT [--app APP]                   make an existing chat the current one
  py -m uiagent author say "TEXT"                             send a message; prints the streamed answer, one line
                                                              per tool call, a Script draft or script_error, and
                                                              Approval requests
  py -m uiagent author approvals                              the current chat's pending Approval requests
  py -m uiagent author approve [RID] | deny [RID]             answer one (default: the only pending one)
  py -m uiagent author script [--code]                        the current Script: steps in plain words, revision,
                                                              published, needs a passing run; --code its Python
  py -m uiagent author test-run [--param k=v ...] [--confirm] [--real] [--switch open|restart|here]
                                                              a Test run (on the playground); prints each step,
                                                              expected vs found on a failure
  py -m uiagent author publish [--revision N]
  py -m uiagent author status                                 what the client remembers

Global options: --url (default $UIAGENT_STUDIO_URL or http://127.0.0.1:8770), --state FILE (default: author.json in
the Studio folder). The state file remembers the app, chat and Script between calls.

Exit codes: 0 done; 1 failed (HTTP error, a failed Test run); 2 Studio asks the Author first (a 409: dangerous
steps, no playground, a real or another Project open). The question is printed with the flag that answers it.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Optional, TextIO
from urllib.parse import quote

DEFAULT_URL = "http://127.0.0.1:8770"
TIMEOUT = 3600          # an agent turn or a run may take many minutes


class ApiError(Exception):
    def __init__(self, status: int, data):
        self.status, self.data = status, data
        super().__init__(f"HTTP {status}: {data.get('error') if isinstance(data, dict) else data}")


class Client:
    """Studio's HTTP API as the page calls it (X-Studio on every request that changes anything)."""

    def __init__(self, url: str):
        self.url = url.rstrip("/")

    def _req(self, method: str, path: str, body: Optional[dict]):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.url + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "X-Studio": "1"})
        try:
            return urllib.request.urlopen(req, timeout=TIMEOUT)
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            try:
                payload = json.loads(raw)
            except ValueError:
                payload = {"error": raw}
            raise ApiError(e.code, payload) from None

    def get(self, path: str):
        with self._req("GET", path, None) as r:
            return json.loads(r.read().decode())

    def post(self, path: str, body: Optional[dict] = None):
        with self._req("POST", path, body or {}) as r:
            return json.loads(r.read().decode())

    def stream(self, path: str, body: dict, on_event: Callable[[dict], None]) -> None:
        """POST and read a text/event-stream, one `data: {json}` line per event."""
        with self._req("POST", path, body) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if line.startswith("data: "):
                    on_event(json.loads(line[6:]))


# ------------------------------------------------------------------------------------------------- state

def default_state() -> Path:
    from .store import studio_dir
    return studio_dir() / "author.json"


def load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(path: Path, st: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(st, indent=1), encoding="utf-8")


# ------------------------------------------------------------------------------------------------- commands

def _short(v, n: int = 100) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"


class Author:
    def __init__(self, client: Client, st: dict, out: TextIO):
        self.c, self.st, self.out = client, st, out

    def p(self, *parts) -> None:
        print(*parts, file=self.out, flush=True)

    def need(self, *keys: str) -> None:
        missing = [k for k in keys if not self.st.get(k)]
        if missing:
            hint = "`new APP` or `use CHAT`" if "chat" in missing or "app" in missing else "a chat that made a Script"
            raise SystemExit(f"no current {' / '.join(missing)}: start with {hint}")

    @property
    def app_url(self) -> str:
        return f"/api/apps/{quote(self.st['app'])}"

    @property
    def script_url(self) -> str:
        return f"{self.app_url}/scripts/{quote(self.st['script'])}"

    # -- apps and projects
    def apps(self, a) -> int:
        for x in self.c.get("/api/state")["apps"]:
            self.p(f"{x['id']:<24} {x.get('name', '')}  {x.get('exe') or ''}")
        return 0

    def projects(self, a) -> int:
        app = a.app or self.st.get("app")
        if not app:
            raise SystemExit("name the app: projects APP")
        for x in self.c.get(f"/api/apps/{quote(app)}/projects")["projects"]:
            self.p(f"{'*' if x.get('playground') else ' '} {x['id']:<24} {x.get('name', '')}  {x.get('path', '')}")
        return 0

    # -- chats
    def new(self, a) -> int:
        project = a.project
        if a.playground:
            plays = [x for x in self.c.get(f"/api/apps/{quote(a.app)}/projects")["projects"] if x.get("playground")]
            if not plays:
                raise SystemExit(f"{a.app} has no playground Project (add one in Studio, or POST .../projects)")
            project = plays[0]["id"]
        body = {"provider": a.provider, "for_script": True, "script": a.script, "project": project}
        if a.model:
            body["model"] = a.model
        chat = self.c.post(f"/api/apps/{quote(a.app)}/chats", body)
        self.st.clear()
        self.st.update(app=a.app, chat=chat["id"], script=chat.get("script"), project=chat.get("project"))
        self.p(f"chat {chat['id']} ({chat.get('provider')}{', on Project ' + project if project else ''})")
        return 0

    def use(self, a) -> int:
        app = a.app or self.st.get("app")
        if not app:
            raise SystemExit("name the app: use CHAT --app APP")
        chat = self.c.get(f"/api/apps/{quote(app)}/chats/{quote(a.chat)}")
        self.st.update(app=app, chat=chat["id"], script=chat.get("script"), project=chat.get("project"))
        self.p(f"chat {chat['id']}: {chat.get('title') or ''} ({len(chat.get('messages') or [])} messages)")
        return 0

    def say(self, a) -> int:
        self.need("app", "chat")
        state = {"text": False, "failed": False}
        inputs: dict = {}                       # a tool's input comes with its first event (ACP), not its last

        def end_text():
            if state["text"]:
                self.out.write("\n")
                state["text"] = False

        def on(ev: dict) -> None:
            t = ev.get("type")
            if t == "text":
                self.out.write(ev.get("text") or "")
                self.out.flush()
                state["text"] = True
                return
            if t in ("thought", "session", "status", "permission"):
                return
            end_text()
            if t == "tool":
                if ev.get("input") and ev.get("id"):
                    inputs[ev["id"]] = ev["input"]
                if ev.get("status") != "running":
                    out = f" -> {_short(ev['output'], 160)}" if ev.get("output") and ev.get("status") == "failed" else ""
                    self.p(f"  [tool {ev.get('status')}] {ev.get('name')} {_short(ev.get('input') or inputs.get(ev.get('id')) or {})}{out}")
            elif t == "mcp":
                bad = [s for s in ev.get("servers") or [] if s.get("status") != "connected"]
                if bad:
                    self.p(f"!! uiagent MCP server: {', '.join(s.get('status', '?') for s in bad)}")
            elif t == "script":
                self.st["script"] = ev["id"]
                self.p(f"== Script draft saved: {ev['id']} revision {ev['revision']} ({ev.get('title', '')})")
            elif t == "script_error":
                self.p(f"!! The Script in this answer was not saved: {ev.get('error')}")
            elif t == "approval":
                r = ev["request"]
                self.p(f"== Approval needed {r['id']}: {r.get('text')}  (approve / deny)")
            elif t == "explore":
                self.p(f"== Exploration plan {ev['job'].get('id')}: {_short(ev['job'].get('estimate') or ev['job'])}")
            elif t in ("error", "explore_error"):
                state["failed"] = True
                self.p(f"!! {ev.get('text') or ev.get('error')}")
            elif t == "done":
                s = ev.get("stats") or {}
                if s.get("seconds") is not None:
                    self.p(f"-- turn done in {s['seconds']:.1f} s")

        self.c.stream(f"{self.app_url}/chat", {"chat_id": self.st["chat"], "message": a.text}, on)
        end_text()
        return 1 if state["failed"] else 0

    # -- approvals
    def _pending(self) -> list:
        return [r for r in self.c.get(f"{self.app_url}/approvals?chat={quote(self.st['chat'])}")["approvals"]
                if r.get("status", "pending") == "pending"]

    def approvals(self, a) -> int:
        self.need("app", "chat")
        pend = self._pending()
        for r in pend:
            self.p(f"{r['id']}: {r.get('text')}")
        if not pend:
            self.p("no pending Approval requests")
        return 0

    def decide(self, a, yes: bool) -> int:
        self.need("app", "chat")
        rid = a.request
        if not rid:
            pend = self._pending()
            if len(pend) != 1:
                raise SystemExit(f"{len(pend)} pending requests: name one ({', '.join(r['id'] for r in pend)})")
            rid = pend[0]["id"]
        r = self.c.post(f"{self.app_url}/approvals/{quote(rid)}", {"chat": self.st["chat"], "approve": yes})
        self.p(f"{rid}: {r['request']['status']}")
        return 0

    # -- the Script
    def script(self, a) -> int:
        self.need("app", "script")
        if a.code:
            self.p(self.c.get(f"{self.script_url}/code")["code"])
            return 0
        s = self.c.get(self.script_url)
        title = (s.get("script") or {}).get("title") or s.get("title") or self.st["script"]
        pub = f"published revision {s['published']}" if s.get("published") else "not published"
        self.p(f"{title}  [{self.st['script']}, revision {s.get('revision')}, {pub}"
               f"{', needs a passing run before Publish' if s.get('needs_passing_run') else ''}]")
        params = (s.get("script") or {}).get("params") or []
        if params:
            self.p("Parameters: " + ", ".join(f"{x['name']}={x.get('default', '')!r}" for x in params))
        for i, line in enumerate(s.get("steps_text") or [], 1):
            self.p(f"{i:>3}. {line}")
        return 0

    def test_run(self, a) -> int:
        self.need("app", "script")
        values = dict(kv.split("=", 1) for kv in a.param)
        body = {"test": True, "values": values}
        if self.st.get("project"):
            body["project"] = self.st["project"]
        if a.confirm:
            body["confirm"] = True
        if a.real:
            body["confirm_real"] = True
        if a.switch:
            body["switch"] = a.switch
        result = {"ok": None}

        def on(ev: dict) -> None:
            t = ev.get("type")
            if t == "status":
                self.p(f"   {ev.get('text')}")
            elif t == "start":
                self.p(f"Test run: {ev.get('total')} steps")
            elif t == "step":
                mark = "ok  " if ev.get("ok") else "FAIL"
                self.p(f"{mark} {ev['index'] + 1:>3}. {ev.get('text')}  ({ev.get('seconds', 0):.2f} s)")
                if not ev.get("ok"):
                    self.p(f"        expected: {ev.get('expected')}")
                    self.p(f"        found:    {ev.get('found')}")
            elif t == "repair":
                self.p(f"-- the failure was put into Script chat {ev['chat']}: `say \"\"` sends it to the agent")
                self.st["chat"] = ev["chat"]
            elif t == "done":
                result["ok"] = bool(ev.get("ok"))
                if ev.get("error"):
                    self.p(f"FAILED: could not run: {ev['error']}")
                else:
                    secs = f" in {ev['seconds']:.1f} s" if ev.get("seconds") is not None else ""
                    self.p(("PASSED" if ev.get("ok") else f"FAILED at step {ev.get('failed_step')}") + secs
                           + (f"  (run {ev['run']})" if ev.get("run") else ""))

        try:
            self.c.stream(f"{self.script_url}/run", body, on)
        except ApiError as e:
            return self._asked(e)
        return 0 if result["ok"] else 1

    def _asked(self, e: ApiError) -> int:
        d = e.data if isinstance(e.data, dict) else {}
        if e.status == 409:
            if d.get("danger"):
                self.p("Studio asks first: dangerous steps:")
                for x in d["danger"]:
                    self.p(f"  step {x['index'] + 1}: {x.get('text')}: {x.get('why')}")
                self.p("Run again with --confirm to run them.")
                return 2
            for key, flag in (("no_playground", "--real"), ("real_project", "--real")):
                if d.get(key):
                    self.p(f"Studio asks first: {d[key].get('warning')}\nRun again with {flag} to run anyway.")
                    return 2
            if d.get("project_open"):
                po = d["project_open"]
                self.p(f"Studio asks first: {po.get('warning') or 'another Project is open'} (open: {po.get('open')}, "
                       f"target: {po.get('target')})\nRun again with --switch open|restart|here.")
                return 2
        if e.status == 400 and d.get("errors"):
            for k, v in d["errors"].items():
                self.p(f"!! {k}: {v}")
            return 1
        self.p(f"!! {e}")
        return 1

    def publish(self, a) -> int:
        self.need("app", "script")
        try:
            r = self.c.post(f"{self.script_url}/publish", {} if a.revision is None else {"revision": a.revision})
        except ApiError as e:
            return self._asked(e)
        self.p(f"published revision {r['published']}")
        return 0

    def status(self, a) -> int:
        self.p(json.dumps({"url": self.c.url, **self.st}, indent=1))
        return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="uiagent author", description="Drive Studio as the Author, with no browser.")
    ap.add_argument("--url", default=os.environ.get("UIAGENT_STUDIO_URL") or DEFAULT_URL)
    ap.add_argument("--state", type=Path)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("apps")
    pr = sub.add_parser("projects")
    pr.add_argument("app", nargs="?")
    n = sub.add_parser("new")
    n.add_argument("app")
    g = n.add_mutually_exclusive_group()
    g.add_argument("--playground", action="store_true", help="on the app's playground Project (the Sandbox)")
    g.add_argument("--project")
    n.add_argument("--provider", default="copilot", choices=("copilot", "claude"))
    n.add_argument("--model")
    n.add_argument("--script", help="a chat about this existing Script")
    u = sub.add_parser("use")
    u.add_argument("chat")
    u.add_argument("--app")
    s = sub.add_parser("say")
    s.add_argument("text")
    sub.add_parser("approvals")
    for name in ("approve", "deny"):
        sub.add_parser(name).add_argument("request", nargs="?")
    sc = sub.add_parser("script")
    sc.add_argument("--code", action="store_true")
    t = sub.add_parser("test-run")
    t.add_argument("--param", action="append", default=[], help="name=value")
    t.add_argument("--confirm", action="store_true", help="run the dangerous steps Studio listed")
    t.add_argument("--real", action="store_true", help="Test-run on a real Project after Studio's warning")
    t.add_argument("--switch", choices=("open", "restart", "here"))
    pb = sub.add_parser("publish")
    pb.add_argument("--revision", type=int)
    sub.add_parser("status")
    return ap


def main(argv=None, out: Optional[TextIO] = None) -> int:
    out = out or sys.stdout
    a = parser().parse_args(argv)
    path = a.state or default_state()
    st = load(path)
    au = Author(Client(a.url), st, out)
    handler = {"apps": au.apps, "projects": au.projects, "new": au.new, "use": au.use, "say": au.say,
               "approvals": au.approvals, "approve": lambda x: au.decide(x, True),
               "deny": lambda x: au.decide(x, False), "script": au.script, "test-run": au.test_run,
               "publish": au.publish, "status": au.status}[a.cmd]
    try:
        code = handler(a)
    except ApiError as e:
        print(f"!! {e}", file=out)
        code = 1
    except urllib.error.URLError as e:
        print(f"!! Studio is not reachable at {a.url}: {e.reason} (start it: py -m uiagent studio --no-window)", file=out)
        code = 1
    finally:
        save(path, st)
    return code


if __name__ == "__main__":
    sys.exit(main())
