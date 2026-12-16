"""Headless Author client: drive Studio through its HTTP API, one person-like turn per call, with no browser; it
starts the engine (studio/engine.py) when none is running. Made so that an agent (Claude Code) can play the Author end to end (docs/studio.md, "Driving Studio
headlessly"). Standard library only; it uses only routes the Studio page uses.

  py -m uiagent author apps                                   registered apps
  py -m uiagent author projects [APP]                         the app's Projects (* = playground)
  py -m uiagent author new APP [--playground | --project PID] [--provider copilot|claude] [--model M] [--script SID] [--background]
                                                              a new Script chat; it becomes the current chat.
                                                              --background: its app runs on the hidden desktop;
                                                              --explore | --no-explore: the answer for an app
                                                              without an App Model (explore/first.py)
  py -m uiagent author use CHAT [--app APP]                   make an existing chat the current one
  py -m uiagent author say "TEXT"                             send a message; prints the streamed answer, one line
                                                              per tool call, a Script draft or script_error, and
                                                              Approval requests
  py -m uiagent author approvals                              the current chat's pending Approval requests
  py -m uiagent author approve [RID] | deny [RID]             answer one (default: the only pending one)
  py -m uiagent author script [--code]                        the current Script: steps in plain words, revision,
                                                              published, needs a passing run; --code its Python
  py -m uiagent author test-run [--param k=v ...] [--set SCOPE/ID] [--confirm] [--real] [--switch open|restart|here]
                                                              a Test run (on the playground); prints each step,
                                                              expected vs found on a failure
  py -m uiagent author publish [--revision N]
  py -m uiagent author status                                 what the client remembers

Options: --json after any command (one JSON object instead of text); before it --url (default $UIAGENT_STUDIO_URL,
else this PC's engine), --state FILE (default: author.json in the Studio folder). The state file remembers the app,
chat and Script between calls.

Output and exit codes are those of every command (uiagent/commands/__init__.py): 0 done; 1 failed (HTTP error, a
failed Test run); 2 Studio asks the Author first (a 409: dangerous steps, no playground, a real or another Project
open). The question is printed with the flag that answers it.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Optional, TextIO

from ..commands import Failed, Parser, Question, finish, pairs
from .client import ApiError, Client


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


def playground(client: Client, app: str) -> dict:
    """The app's playground Project."""
    for x in client.get("/api/apps/{}/projects", app)["projects"]:
        if x.get("playground"):
            return x
    raise Failed(f"{app} has no playground Project (add one in Studio, or POST .../projects)")


class Author:
    """Each command prints for a person (`p`, silent with --json) and returns its data for --json."""

    def __init__(self, client: Client, st: dict, out: TextIO, as_json: bool = False):
        self.c, self.st, self.out, self.json = client, st, out, as_json

    def p(self, *parts) -> None:
        if not self.json:
            print(*parts, file=self.out, flush=True)

    def text(self, s: str) -> None:
        if not self.json:
            self.out.write(s)
            self.out.flush()

    def need(self, *keys: str) -> None:
        missing = [k for k in keys if not self.st.get(k)]
        if missing:
            hint = "`new APP` or `use CHAT`" if "chat" in missing or "app" in missing else "a chat that made a Script"
            raise Failed(f"no current {' / '.join(missing)}: start with {hint}")

    # -- apps and projects
    def apps(self, a) -> dict:
        apps = self.c.get("/api/state")["apps"]
        for x in apps:
            self.p(f"{x['id']:<24} {x.get('name', '')}  {x.get('exe') or ''}")
        return {"apps": apps}

    def projects(self, a) -> dict:
        app = a.app or self.st.get("app")
        if not app:
            raise Failed("name the app: projects APP")
        found = self.c.get("/api/apps/{}/projects", app)["projects"]
        for x in found:
            self.p(f"{'*' if x.get('playground') else ' '} {x['id']:<24} {x.get('name', '')}  {x.get('path', '')}")
        return {"projects": found}

    # -- chats
    def new(self, a) -> dict:
        from ..commands.explore import ask_first
        ctx = SimpleNamespace(api=self.c, say=self.p, json=self.json)
        if not a.script and (shown := ask_first(ctx, a.app, a.explore)):
            return shown
        project = a.project
        if a.playground:
            project = playground(self.c, a.app)["id"]
        body = {"provider": a.provider, "for_script": True, "script": a.script, "project": project}
        if a.background:
            body["background"] = True
        if a.model:
            body["model"] = a.model
        chat = self.c.post("/api/apps/{}/chats", a.app, body=body)
        self.st.clear()
        self.st.update(app=a.app, chat=chat["id"], script=chat.get("script"), project=chat.get("project"))
        self.p(f"chat {chat['id']} ({chat.get('provider')}{', on Project ' + project if project else ''})")
        return {"chat": chat}

    def use(self, a) -> dict:
        app = a.app or self.st.get("app")
        if not app:
            raise Failed("name the app: use CHAT --app APP")
        chat = self.c.get("/api/apps/{}/chats/{}", app, a.chat)
        self.st.update(app=app, chat=chat["id"], script=chat.get("script"), project=chat.get("project"))
        self.p(f"chat {chat['id']}: {chat.get('title') or ''} ({len(chat.get('messages') or [])} messages)")
        return {"chat": chat}

    def say(self, a) -> dict:
        self.need("app", "chat")
        state = {"text": False, "failed": None}
        events, saved = [], {}
        inputs: dict = {}                       # a tool's input comes with its first event (ACP), not its last

        def end_text():
            if state["text"]:
                self.text("\n")
                state["text"] = False

        def on(ev: dict) -> None:
            t = ev.get("type")
            events.append(ev)
            if t == "text":
                self.text(ev.get("text") or "")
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
                saved.update({k: ev.get(k) for k in ("id", "title", "revision", "created")})
                self.p(f"== Script draft saved: {ev['id']} revision {ev['revision']} ({ev.get('title', '')})")
            elif t == "script_error":
                self.p(f"!! The Script in this answer was not saved: {ev.get('error')}")
            elif t == "approval":
                r = ev["request"]
                self.p(f"== Approval needed {r['id']}: {r.get('text')}  (approve / deny)")
            elif t == "explore":
                self.p(f"== Exploration plan {ev['job'].get('id')}: {_short(ev['job'].get('estimate') or ev['job'])}")
            elif t in ("error", "explore_error"):
                state["failed"] = str(ev.get("text") or ev.get("error"))
                self.p(f"!! {state['failed']}")
            elif t == "done":
                s = ev.get("stats") or {}
                if s.get("seconds") is not None:
                    self.p(f"-- turn done in {s['seconds']:.1f} s")

        self.c.stream("/api/apps/{}/chat", self.st["app"], body={"chat_id": self.st["chat"], "message": a.text},
                      on_event=on)
        end_text()
        data = {"text": "".join(e.get("text") or "" for e in events if e.get("type") == "text"),
                "script": saved or None, "approvals": [e["request"] for e in events if e.get("type") == "approval"],
                "events": [e for e in events if e.get("type") not in ("text", "thought")]}
        if state["failed"]:
            raise Failed("the turn had an error: " + state["failed"], **data)
        return data

    # -- approvals
    def _pending(self) -> list:
        return [r for r in self.c.get("/api/apps/{}/approvals", self.st["app"],
                                     query={"chat": self.st["chat"]})["approvals"]
                if r.get("status", "pending") == "pending"]

    def approvals(self, a) -> dict:
        self.need("app", "chat")
        pend = self._pending()
        for r in pend:
            self.p(f"{r['id']}: {r.get('text')}")
        if not pend:
            self.p("no pending Approval requests")
        return {"approvals": pend}

    def decide(self, a, yes: bool) -> dict:
        self.need("app", "chat")
        rid = a.request
        if not rid:
            pend = self._pending()
            if len(pend) != 1:
                raise Failed(f"{len(pend)} pending requests: name one ({', '.join(r['id'] for r in pend)})")
            rid = pend[0]["id"]
        r = self.c.post("/api/apps/{}/approvals/{}", self.st["app"], rid,
                        body={"chat": self.st["chat"], "approve": yes})
        self.p(f"{rid}: {r['request']['status']}")
        return {"request": r["request"]}

    # -- the Script
    def script(self, a) -> dict:
        self.need("app", "script")
        if a.code:
            code = self.c.get("/api/apps/{}/scripts/{}/code", self.st["app"], self.st["script"])["code"]
            self.p(code)
            return {"code": code}
        return {"script": self.show()}

    def show(self) -> dict:
        """Print the current Script in plain words."""
        s = self.c.get("/api/apps/{}/scripts/{}", self.st["app"], self.st["script"])
        title = (s.get("script") or {}).get("title") or s.get("title") or self.st["script"]
        pub = f"published revision {s['published']}" if s.get("published") else "not published"
        self.p(f"{title}  [{self.st['script']}, revision {s.get('revision')}, {pub}"
               f"{', needs a passing run before Publish' if s.get('needs_passing_run') else ''}]")
        params = (s.get("script") or {}).get("params") or []
        if params:
            self.p("Parameters: " + ", ".join(f"{x['name']}={x.get('default', '')!r}" for x in params))
        for i, line in enumerate(s.get("steps_text") or [], 1):
            self.p(f"{i:>3}. {line}")
        return s

    def test_run(self, a) -> dict:
        self.need("app", "script")
        body = {"test": True, "values": pairs(a.param)}
        if a.set:
            body["set"] = a.set
        if self.st.get("project"):
            body["project"] = self.st["project"]
        if a.confirm:
            body["confirm"] = True
        if a.real:
            body["confirm_real"] = True
        if a.switch:
            body["switch"] = a.switch
        data: dict = {"steps": [], "done": {}, "repair_chat": None}

        def on(ev: dict) -> None:
            t = ev.get("type")
            if t == "status":
                self.p(f"   {ev.get('text')}")
            elif t == "start":
                self.p(f"Test run: {ev.get('total')} steps")
            elif t == "step":
                data["steps"].append(ev)
                mark = "ok  " if ev.get("ok") else "FAIL"
                self.p(f"{mark} {ev['index'] + 1:>3}. {ev.get('text')}  ({ev.get('seconds', 0):.2f} s)")
                if not ev.get("ok"):
                    self.p(f"        expected: {ev.get('expected')}")
                    self.p(f"        found:    {ev.get('found')}")
            elif t == "repair":
                self.p(f"-- the failure was put into Script chat {ev['chat']}: `say \"\"` sends it to the agent")
                self.st["chat"] = data["repair_chat"] = ev["chat"]
            elif t == "done":
                data["done"] = ev
                if ev.get("error"):
                    self.p(f"FAILED: could not run: {ev['error']}")
                else:
                    secs = f" in {ev['seconds']:.1f} s" if ev.get("seconds") is not None else ""
                    self.p(("PASSED" if ev.get("ok") else f"FAILED at step {ev['failed_step'] + 1}") + secs
                           + (f"  (run {ev['run']})" if ev.get("run") else ""))

        try:
            self.c.stream("/api/apps/{}/scripts/{}/run", self.st["app"], self.st["script"], body=body, on_event=on)
        except ApiError as e:
            self._asked(e)
        if not data["done"].get("ok"):
            raise Failed("the Test run failed", **data)
        return data

    def _asked(self, e: ApiError) -> None:
        """A refused Test run: Studio's question with the flag that answers it, or what is wrong."""
        d = e.data if isinstance(e.data, dict) else {}
        if e.status == 409:
            if d.get("danger"):
                steps = "\n".join(f"  step {x['index'] + 1}: {x.get('text')}: {x.get('why')}" for x in d["danger"])
                raise Question(f"Studio asks first: dangerous steps:\n{steps}", "--confirm", **d)
            for key in ("no_playground", "real_project"):
                if d.get(key):
                    raise Question(f"Studio asks first: {d[key].get('warning')}", "--real", **d)
            if d.get("project_open"):
                po = d["project_open"]
                raise Question(f"Studio asks first: {po.get('warning') or 'another Project is open'} "
                               f"(open: {po.get('open')}, target: {po.get('target')})",
                               "--switch open|restart|here", **d)
        if e.status == 400 and d.get("errors"):
            raise Failed("\n".join(f"{k}: {v}" for k, v in d["errors"].items()), errors=d["errors"])
        raise e

    def publish(self, a) -> dict:
        self.need("app", "script")
        r = self.c.post("/api/apps/{}/scripts/{}/publish", self.st["app"], self.st["script"],
                        body={} if a.revision is None else {"revision": a.revision})
        self.p(f"published revision {r['published']}")
        return {"published": r["published"]}

    def status(self, a) -> dict:
        self.p(json.dumps(self.st, indent=1))
        return dict(self.st)


def test_run_options(p: argparse.ArgumentParser) -> None:
    """The options of a Test run (`Author.test_run`), also those of `uiagent script test-run`."""
    p.add_argument("--param", action="append", default=[], metavar="NAME=VALUE", help="a value for this run only")
    p.add_argument("--set", metavar="SCOPE/ID", help="run with this Parameter file (default: the default one)")
    p.add_argument("--confirm", action="store_true", help="run the dangerous steps Studio listed")
    p.add_argument("--real", action="store_true", help="run on a real Project, after Studio's warning")
    p.add_argument("--switch", choices=("open", "restart", "here"),
                   help="another Project is open: open the target in the app, restart the app on it, or run here")


def parser() -> argparse.ArgumentParser:
    ap = Parser(prog="uiagent author", description="Drive Studio as the Author, with no browser.")
    ap.add_argument("--url", default=os.environ.get("UIAGENT_STUDIO_URL"),
                    help="use the engine at this address only (default: this PC's, started when needed)")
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
    n.add_argument("--provider", choices=("copilot", "claude"), help="default: the setting")
    n.add_argument("--model")
    n.add_argument("--script", help="a chat about this existing Script")
    n.add_argument("--background", action="store_true", help="the agent works on the hidden desktop, never on the screen")
    from ..commands.explore import first_option
    first_option(n)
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
    test_run_options(t)
    pb = sub.add_parser("publish")
    pb.add_argument("--revision", type=int)
    sub.add_parser("status")
    for p in sub.choices.values():
        p.add_argument("--json", action="store_true", help="print the result as one JSON object")
    return ap


def main(argv=None, out: Optional[TextIO] = None) -> int:
    out = out or sys.stdout
    a = parser().parse_args(argv)
    path = a.state or default_state()
    st = load(path)
    au = Author(Client(a.url), st, out, a.json)
    handler = {"apps": au.apps, "projects": au.projects, "new": au.new, "use": au.use, "say": au.say,
               "approvals": au.approvals, "approve": lambda x: au.decide(x, True),
               "deny": lambda x: au.decide(x, False), "script": au.script, "test-run": au.test_run,
               "publish": au.publish, "status": au.status}[a.cmd]
    try:
        return finish(lambda: handler(a), a.json, out, out)
    finally:
        save(path, st)


if __name__ == "__main__":
    sys.exit(main())
