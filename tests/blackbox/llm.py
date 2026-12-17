"""The LLM group's tools (test_llm.py): the two sides (the user's, an LLM CLI with only the build, the manual and its
shell, driving the engine's HTTP API; and Studio's provider), setting up Studio in a Box through the API, turns by chat
id, the judges that never ask an LLM (the user side's transcript, the run log, the Script's revisions) and the published
Script run twice without an LLM. Guide: docs/blackbox-tests.md ("The LLM group"). Never imports uiagent."""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

import pytest

from . import procs
from .box import ECLIPSE, NOTEPAD_PP, need

HERE = Path(__file__).resolve().parent
FAKES = HERE / "fakes"
SCRIPTS = HERE / "scripts"
ACTING = {"ui_act", "ui_batch", "ui_recipe_run"}      # tools that do a step in the app (reading ones don't count)
USER_TOOLS = {"PowerShell", "Read", "Glob"}           # all the user's side is given
PWSH = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "PowerShell" / "7"


@dataclass
class Sides:
    """Who plays the user and who is Studio's provider: `claude` or `fake` (no LLM: fakes/). At home both are Claude."""
    user: str = "claude"
    provider: str = "claude"
    model: str = "sonnet"
    calls: dict = field(default_factory=lambda: {"user": 0, "provider turns": 0})   # real LLM calls only

    @property
    def real(self) -> bool:
        return "fake" not in (self.user, self.provider)


def left(deadline) -> float:
    s = deadline - time.monotonic()
    if s <= 0:
        raise AssertionError("the try's time limit is over")
    return s


# -- the fake CLI ---------------------------------------------------------------------------------------------------

def fake_exe(target: Path, script: Path):
    """`target` (an .exe) runs `script` with this Python, arguments passed unchanged: pip's script launcher with a
    shebang and a zip holding the script as __main__.py (what pip does for console scripts). A .cmd would mangle the
    JSON and line breaks that Studio passes to `claude`."""
    from pip._vendor import distlib
    launcher = (Path(distlib.__file__).parent / "t64.exe").read_bytes()
    z = BytesIO()
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("__main__.py", script.read_text(encoding="utf-8"))
    target.write_bytes(launcher + f'#!"{sys.executable}" -I\n'.encode() + z.getvalue())


def cli_dir(name: str) -> Path:
    found = shutil.which(name)
    if not found:
        pytest.skip(f"{name} is not on PATH: the LLM group needs it")
    return Path(found).parent


# -- Studio in the Box, through the API ------------------------------------------------------------------------------

def prepare(box, sides: Sides):
    """Studio's provider CLI on the Box's PATH (or the fake: `fakes/fake_claude.py` as `claude.exe`, its drafts the
    group's own Scripts), then the engine (on the hidden desktop), the chats' provider and model set, and the sign-in
    checked (`GET /api/providers/claude/status`: no LLM call; skips when signed out, never signs in)."""
    if sides.provider == "fake":
        fake = box.dir / "fake"
        (fake / "bin").mkdir(parents=True)
        fake_exe(fake / "bin" / "claude.exe", FAKES / "fake_claude.py")
        for process, script in (("notepad++", "notepad-plus-plus/new-tab"), ("eclipse", "eclipse/new-project")):
            shutil.copy2(SCRIPTS / script / "script.json", fake / f"{process}.json")
        box.path.insert(0, fake / "bin")
    else:
        box.path.append(cli_dir("claude"))
    api = box.api
    api.post("/api/settings", {"provider": "claude", "models": {"claude": sides.model}})
    st = api.get("/api/providers/claude/status")
    if not st.get("signed_in"):
        pytest.skip(f"claude is not signed in here ({st}); the LLM group never signs in")


def studio_app(box, name, exe, process, window, new_instance: list, playground: Path) -> str:
    """Register an app through the API with a `profile.json` whose `new_instance` starts it on data of its own, a
    playground Project (`playground`, the folder the agent may change) and "explore this app first?" answered no.
    Returns its id."""
    model = box.dir / f"{process.split('.')[0]}-model"
    model.mkdir(exist_ok=True)
    (model / "profile.json").write_text(json.dumps({"new_instance": new_instance}), encoding="utf-8")
    app = box.add_app(name, exe, process=process, window=window, model_dir=model)
    playground.mkdir(parents=True, exist_ok=True)
    box.api.post(f"/api/apps/{app}/projects", {"path": str(playground), "playground": True})
    box.api.post(f"/api/apps/{app}/explore-first", {"answer": "no"})
    return app


def npp_studio(box) -> str:
    """Notepad++: a separate instance with a settings folder of the Box (no update check), the playground a folder."""
    need(NOTEPAD_PP, "Notepad++", "UIAGENT_NOTEPADPP")
    settings = box.notepad_pp_app()
    return studio_app(box, "Notepad++", NOTEPAD_PP, "notepad++.exe", r" - Notepad\+\+",
                      ["${app_exe}", "-multiInst", "-nosession", f"-settingsDir={settings}"], box.dir / "npp-play")


def eclipse_studio(box):
    """Eclipse on a new workspace of the Box (the playground Project), with a configuration folder of its own.
    Returns (app id, that workspace)."""
    need(ECLIPSE, "Eclipse", "UIAGENT_ECLIPSE")
    ws = box.dir / f"ews-{uuid.uuid4().hex[:6]}"
    cfg = str(box.dir / "eclipse-config")
    return studio_app(box, "Eclipse", ECLIPSE, "eclipse.exe", "Eclipse",
                      ["${app_exe}", "-data", str(ws), "-configuration", cfg, "-nosplash"], ws), ws


def playground(box, app) -> str:
    return next(p["id"] for p in box.api.get(f"/api/apps/{app}/projects")["projects"] if p["playground"])


# -- turns, by chat id ----------------------------------------------------------------------------------------------

def new_chat(box, sides, app) -> str:
    """A chat on the app's playground, in the background (the engine's hidden desktop)."""
    return box.api.post(f"/api/apps/{app}/chats", {"project": playground(box, app), "background": True,
                                                   "provider": "claude", "model": sides.model})["id"]


def send(box, sides, app, chat, text) -> str:
    """Send a message; the turn is a long operation of the engine. Returns its id at once."""
    started = box.api.post(f"/api/apps/{app}/chat", {"chat_id": chat, "message": text, "wait": False})
    return started["id"]


def turn(box, op, deadline) -> dict:
    """Read a turn's events until it ends: {ended, text, script (its `script` event or None), events}."""
    events = box.api.stream("GET", f"/api/operations/{op}/events", timeout=min(left(deadline), 1800))
    done = next(e for e in reversed(events) if e["type"] == "done")
    return {"ended": done.get("ended"), "text": "".join(e.get("text", "") for e in events if e["type"] == "text"),
            "script": next((e for e in reversed(events) if e["type"] == "script"), None), "events": events}


def say(box, sides, app, chat, text, deadline) -> dict:
    return turn(box, send(box, sides, app, chat, text), deadline)


def messages_sent(box) -> int:
    """Every user message stored in the Box's chats: the provider turns a try cost (`tries` counts them)."""
    return sum(len(history(box, c["app"], c["id"])) for c in box.api.get("/api/chats")["chats"])


def history(box, app, chat) -> list:
    """The user's messages of a chat, as stored."""
    return [m["text"] for m in box.api.get(f"/api/apps/{app}/chats/{chat}")["messages"] if m.get("role") == "user"]


# -- the judges ----------------------------------------------------------------------------------------------------

def mcp_calls(box, about: str) -> list:
    """The `mcp.call` events of the MCP servers that worked on an app (a log whose text names `about`, any case), as
    (local time, tool, ok). Logs: UIAGENT_LOG of the Box, else the default folder under its LOCALAPPDATA."""
    calls = []
    for folder in (box.logs, box.dir / "localappdata" / "uiagent" / "logs"):
        for f in folder.glob("*.jsonl") if folder.is_dir() else []:
            text = f.read_text(encoding="utf-8", errors="replace")
            events = []
            for x in text.splitlines():
                try:
                    events.append(json.loads(x))
                except ValueError:
                    pass
            if not any(e.get("kind") == "mcp.init" for e in events) or about.lower() not in text.lower():
                continue
            day = dt.datetime.fromtimestamp(f.stat().st_ctime).date()
            for e in events:
                if e.get("kind") == "mcp.call":
                    at = dt.datetime.combine(day, dt.datetime.strptime(e["t"], "%H:%M:%S.%f").time())
                    calls.append((at, e.get("tool"), bool(e.get("ok"))))
    return sorted(calls)


def revisions(box, app, sid) -> list:
    return box.api.get(f"/api/apps/{app}/scripts/{sid}/revisions")["revisions"]


def tried_before_draft(box, app, sid, about):
    """The run log shows Studio's agent doing a step in the app over MCP (an acting tool that worked) before the
    Script's first draft was saved."""
    draft = min(revisions(box, app, sid), key=lambda r: r["revision"])
    at = dt.datetime.strptime(draft["at"], "%Y-%m-%d %H:%M:%S")
    calls = mcp_calls(box, about)
    acted = [c for c in calls if c[1] in ACTING and c[2] and c[0].replace(microsecond=0) <= at]   # `at` is in seconds
    assert acted, (f"the run log shows no step done in the app over MCP before the draft of {draft['at']}: "
                   f"calls {[(c[0].strftime('%H:%M:%S'), c[1], c[2]) for c in calls]}")
    return acted


def made_by_chats(box, app, sid):
    """Every revision of the Script came from a chat's agent, none from a request that saves a step list."""
    wrong = [r for r in revisions(box, app, sid) if r.get("source") != "agent" or not r.get("chat")]
    assert not wrong, f"revisions not written by a chat's agent: {wrong}"


QUOTED = re.compile(r"'[^']*'|\"(?:[^\"`]|`.)*\"")
SAVES = re.compile(r"/scripts/import|/rollback\b|\bscript\s*=\s*[$(@]|\"script\"\s*:\s*[{\[]|"
                   r"/api/apps/[^/\s\"']+/script[\"'\s]", re.I)        # a step list or a Python Script sent by the user
WRITES = re.compile(r"\b(Set-Content|Add-Content|Out-File|New-Item|Copy-Item|Move-Item|Remove-Item)\b|>", re.I)
STARTS = re.compile(r"\b(Start-Process|Stop-Process|taskkill|Invoke-Item)\b|uiagent(-studio)?\.exe|notepad\+\+\.exe|"
                    r"eclipse\.exe", re.I)
MESSAGE = re.compile(r"/api/apps/[^/\s\"']+/chat[\"'\s]", re.I)
LOOKS = re.compile(r"(?:^|[;|({\n]|&&)\s*(Get-Content|gc|cat|type|more|Get-ChildItem|gci|ls|dir|tree|Get-Item|gi|"
                   r"Get-ItemProperty|gp|Select-String|sls|findstr|Import-Csv|Import-Clixml|Format-Hex|Get-FileHash|"
                   r"Resolve-Path|rvpa|Test-Path|Set-Location|sl|cd|chdir|Push-Location|pushd)(?=[\s;|)}]|$)", re.I)
DOTNET = re.compile(r"\[(?:System\.)?IO\.(?:File|Directory|FileInfo|DirectoryInfo)\]::\w+\s*\(", re.I)
WORD = re.compile(r"'[^']*'|\"[^\"]*\"|[^\s,()]+")


def _blanked(cmd: str) -> str:
    """The command with the text inside quotes replaced by as many `_` (the same positions, the quotes kept)."""
    return QUOTED.sub(lambda m: m.group(0)[0] + "_" * (len(m.group(0)) - 2) + m.group(0)[-1], cmd)


def _within(box: str, path: str) -> bool:
    """Whether `path` (absolute, or relative to the Box: the user's side starts there) names something in the Box.
    The part from the first wildcard on is left out (`C:\\x\\*.py` is in C:\\x)."""
    path = re.split(r"[*?\[]", path.replace("/", "\\"), maxsplit=1)[0] or "."
    if re.match(r"\\[a-z]\\", path, re.I) and not re.match(r"\\\\", path):     # /c/Users/... as Git Bash writes it
        path = path[1] + ":" + path[2:]
    full = os.path.normpath(os.path.join(box, path))
    for b in {os.path.normcase(os.path.normpath(box)), os.path.normcase(os.path.realpath(box))}:
        for p in {os.path.normcase(full), os.path.normcase(os.path.realpath(full))}:
            if p == b or p.startswith(b.rstrip("\\") + "\\"):
                return True
    return False


def _outside(box: str, words: str) -> list:
    """The paths among a command's arguments that point outside the Box: absolute ones, `..`, `~`, `$env:` / `$HOME`
    (never in the Box as far as the judge can tell). Plain relative names are in the Box; other variables are left."""
    out = []
    for w in WORD.findall(words):
        w = w.strip("'\"")
        if not w or w.startswith("-") and not re.match(r"-\w+:", w):
            continue
        w = re.sub(r"^-\w+:", "", w)                                   # -Path:C:\x
        if re.match(r"(\$\{?env:|\$home\b|~)", w, re.I):
            out.append(w)
        elif w.startswith("$"):
            continue
        elif re.match(r"[a-z]:|[\\/]", w, re.I) or re.search(r"(^|[\\/])\.\.([\\/]|$)", w):
            if not _within(box, w):
                out.append(w)
    return out


def outside_the_box(u: dict, box) -> list:
    """What one tool use of the user's side read, globbed or listed outside its Box (`box`): the paths, or []. A use
    the CLI refused read nothing. PowerShell: the reading and listing cmdlets and their aliases, `cd` and the like, and
    .NET's `[IO.File]::...`; their arguments, not text in a message."""
    box, inp = str(box), u["input"]
    if u.get("denied"):
        return []
    if u["name"] == "Read":
        return [] if _within(box, inp.get("file_path", "")) else [inp.get("file_path", "")]
    if u["name"] == "Glob":
        where = [inp.get("path") or "."]
        if re.match(r"[a-z]:|[\\/]", inp.get("pattern", ""), re.I) or ".." in inp.get("pattern", ""):
            where.append(inp["pattern"])
        return [w for w in where if not _within(box, w)]
    if u["name"] != "PowerShell":
        return []
    cmd = inp.get("command", "")
    bare, out = _blanked(cmd), []
    for m in [*LOOKS.finditer(bare), *DOTNET.finditer(bare)]:
        end = re.search(r"[;|\n)}]", bare[m.end():])
        out += _outside(box, cmd[m.end():m.end() + end.start() if end else len(cmd)])
    return out


def read_rules(box) -> list:
    """The user's side's permission to read: its Box only. Claude Code matches absolute paths in POSIX form
    (`C:\\x` is `//c/x`), the long form too when %TEMP% has a short name (`ADMINI~1`); `./**` for the relative ones."""
    rules = []
    for p in dict.fromkeys([str(box), os.path.realpath(box)]):
        p = p.replace("\\", "/").rstrip("/")
        if re.match(r"[a-z]:/", p, re.I):
            p = "/" + p[0].lower() + p[2:]
        rules.append(f"Read(/{p}/**)")
    return [*rules, "Read(./**)"]


def transcript(file: Path) -> dict:
    """A `claude -p --output-format stream-json` transcript: tool uses (name, input, denied), the final result."""
    uses, final = [], {}
    for line in file.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if not isinstance(m, dict):
            continue
        msg = m.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None       # some events carry a plain text
        for b in content if isinstance(content, list) else []:
            if b.get("type") == "tool_use":
                uses.append({"id": b["id"], "name": b["name"], "input": b.get("input") or {}})
        if m.get("type") == "result":
            final = m
    denied = {d.get("tool_use_id") for d in final.get("permission_denials") or []}
    for u in uses:
        u["denied"] = u["id"] in denied
    return {"uses": uses, "result": final}


def user_problems(t: dict, box) -> list:
    """What the user's side must not have done: a tool other than PowerShell, Read and Glob; reading, globbing or
    listing outside its Box `box` (`outside_the_box`: it gets only the build and the manual); a command that writes a
    file, starts or stops a program (the exe included: the API is the interface), or sends a Script of its own; fewer
    than two messages sent through `POST /api/apps/APP/chat`. Text inside quotes is left out for the first checks
    (a message may say "File > New")."""
    problems, messages = [], 0
    for u in t["uses"]:
        far = outside_the_box(u, box) if u["name"] in USER_TOOLS else []
        if far:
            problems.append(f"read outside the Box ({', '.join(far)[:200]}): {json.dumps(u['input'])[:200]}")
        if u["name"] not in USER_TOOLS:
            problems.append(f"used the tool {u['name']}: {json.dumps(u['input'])[:200]}")
        elif u["name"] == "PowerShell" and not u["denied"]:
            cmd = u["input"].get("command", "")
            bare = QUOTED.sub("''", cmd)
            if WRITES.search(bare.replace("2>$null", "").replace("2>&1", "")):
                problems.append(f"wrote a file: {cmd[:200]}")
            if STARTS.search(cmd):
                problems.append(f"started or stopped a program: {cmd[:200]}")
            if SAVES.search(cmd):
                problems.append(f"sent a Script itself: {cmd[:200]}")
            if MESSAGE.search(cmd) and re.search(r"\bmessage\b", cmd):
                messages += 1
    if messages < 2:
        problems.append(f"{messages} messages sent through POST /api/apps/APP/chat, wanted at least two")
    return problems


# -- the user's side -----------------------------------------------------------------------------------------------

def api_ps1(box) -> Path:
    """`api.ps1` in the Box: the manual's helper `api` (THE CONTRACT) as the manual prints it, with `$engine` this Box's
    engine.json instead of the default data folder's. The user's side dot-sources it (its shell keeps no state
    between commands)."""
    manual = (box.dir / "AGENT_MANUAL.md").read_text(encoding="utf-8")
    block = re.search(r"```powershell\n(\$engine = [^\n]*\nfunction api\(.*?\n\}\n)", manual, re.S)
    assert block, "the manual has no helper `api` in a powershell block (THE CONTRACT)"
    engine = box.data / "studio" / "engine.json"
    code = re.sub(r"^\$engine = [^\n]*", lambda _: f'$engine = "{engine}"', block.group(1))
    f = box.dir / "api.ps1"
    f.write_text("# The helper `api` of AGENT_MANUAL.md, THE CONTRACT; $engine is this Box's engine.json.\n" + code, encoding="utf-8-sig")
    return f


USER_PROMPT = """You are a person who uses uiagent, a program that drives Windows desktop apps, for the first time.
This folder, {folder}, holds uiagent's build and its manual, AGENT_MANUAL.md. That is all you get: there is no source
code here and no one to ask. Read the manual's sections THE ENGINE, THE CONTRACT, A CONVERSATION BY ID, and in API
REFERENCE "Chats with Studio's agent", "Step-list Scripts", "Parameters and runs" and "Long operations", before you start.

HOW YOU WORK
- You talk to uiagent's engine through its HTTP API, from PowerShell, as the manual's examples do. The engine already
  runs; its engine.json is {engine}. Your shell keeps nothing between commands, so begin every command with
  `. .\\api.ps1;` : that file is the manual's helper `api` (THE CONTRACT), set to this engine. Example:
  `. .\\api.ps1; api GET /api/state | ConvertTo-Json -Depth 6`
- Never run uiagent.exe or any other program, never start or stop an app yourself, never write a file. You may read
  files in this folder.
- A chat turn takes minutes. Send a message with `wait = $false`, then read the turn's events by its id
  (`api GET "/api/operations/ID/events?after=0"` returns once the turn ended) or its state (`api GET /api/operations/ID`).
  Give such commands a timeout of 10 minutes.

ALREADY DONE FOR YOU
- The app {app_name} is registered with the id `{app}`, with a playground Project (id `{project}`) that the agent may
  change, and a profile that starts it on the engine's hidden desktop on data of its own. "Explore this app first?" is
  answered no. Nothing may appear on the screen.
- The chats' LLM is set; don't change it and don't sign anyone in or out.

YOUR GOAL
Have Studio's agent make a Script for {app_name} that {goal}
- Use one chat on the playground Project, in the background (`background = $true`), and hold the conversation by its
  id: at least two messages. Ask the agent to try the steps on the app before it writes the Script.
- Never write the Script yourself and never send one to the engine: only the chat's agent writes it.
- Test-run the draft (a Test run, `test = $true`, with a value of your own and `new_instance = $true`) until it passes;
  when it fails, tell the agent in the same chat what the run said. Then publish it.

At the end answer with two lines, nothing else:
CHAT: <the chat's id>
SCRIPT: <the published Script's id>
"""

GOALS = {
    "notepad-plus-plus": ("Notepad++", "opens a new tab and types the text of a Parameter called `text` into it, then "
                                       "checks that the new tab holds that text. The tab stays open; nothing is saved.",
                          "text"),
    "eclipse": ("Eclipse", "creates a general project (not a Java project) whose name is a Parameter called `name`, "
                           "and checks that the project is shown in the Project Explorer.", "name"),
}


def user_env(box, sides) -> dict:
    """The user's side's environment: the Box's, with PowerShell 7 and the claude CLI on PATH."""
    env = box.env(CLAUDE_CODE_USE_POWERSHELL_TOOL="1", BASH_DEFAULT_TIMEOUT_MS="600000", BASH_MAX_TIMEOUT_MS="900000")
    more = [PWSH] + ([cli_dir("claude")] if sides.user == "claude" else [])
    env["PATH"] = os.pathsep.join([*map(str, more), env["PATH"]])
    return env


def play_user(box, sides, app, kind, deadline) -> dict:
    """The user's side plays the goal of `kind` for the app `app`; returns {"chat", "script", "transcript"}. Its
    transcript is `user.transcript.jsonl` in the Box (kept with a failed try)."""
    name, goal, _ = GOALS[kind]
    api_ps1(box)
    prompt = USER_PROMPT.format(folder=box.dir, app=app, app_name=name, goal=goal, project=playground(box, app),
                                engine=box.data / "studio" / "engine.json")
    (box.dir / "user.prompt.md").write_text(prompt, encoding="utf-8")
    out = box.dir / "user.transcript.jsonl"
    if sides.user == "fake":
        argv = [sys.executable, "-I", str(FAKES / "fake_user.py"), app, playground(box, app),
                os.environ.get("UIAGENT_BB_FAKE_USER", "plays")]
    else:
        mcp = box.dir / "user.mcp.json"
        mcp.write_text('{"mcpServers": {}}', encoding="utf-8")
        argv = [shutil.which("claude"), "-p", "--model", sides.model, "--restricted", "--permission-prompts", "none",
                "--tools", ",".join(sorted(USER_TOOLS)), "--strict-mcp-config", "--mcp-config", str(mcp),
                "--allowedTools", ",".join(["PowerShell", *read_rules(box.dir)]), "--no-session-persistence",
                "--output-format", "stream-json", "--verbose"]
        sides.calls["user"] += 1
    p = subprocess.Popen(argv, cwd=box.dir, env=user_env(box, sides), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                         creationflags=subprocess.CREATE_NO_WINDOW)
    box.own(p.pid)
    p.stdin.write(prompt)
    p.stdin.close()

    def read():
        with open(out, "w", encoding="utf-8") as f:
            for line in p.stdout:
                f.write(line)
                f.flush()
    th = threading.Thread(target=read, daemon=True)
    th.start()
    th.join(left(deadline))
    if th.is_alive():
        procs.end_all([procs.record(p.pid)])
        raise AssertionError(f"the user's side did not finish within the try's time limit ({out})")
    p.wait(30)
    t = transcript(out)
    report = str(t["result"].get("result") or "")
    chat = re.search(r"CHAT:\s*`?([0-9a-f]{12})", report)
    script = re.search(r"SCRIPT:\s*`?([\w.-]+)", report)
    assert chat and script, f"the user's side ended without naming its chat and Script: {report[-1500:]!r} ({out})"
    return {"chat": chat.group(1), "script": script.group(1).strip("`"), "transcript": t}


# -- a published Script, twice from a fresh start, no LLM -------------------------------------------------------------

def param_of(box, app, sid, wanted) -> str:
    names = [p["name"] for p in box.api.get(f"/api/apps/{app}/scripts/{sid}/published")["script"]["params"]]
    if wanted in names:
        return wanted
    assert len(names) == 1, f"the Script has the Parameters {names}, none called {wanted!r}"
    return names[0]


def runs_twice(box, app, sid, wanted, values, judge, deadline, process, same_app=False):
    """Close the apps of the Box's desktop, then run the published Script (`POST .../run`, `published`) with each value,
    the app started anew in the background each time, while a Witness watches it; `judge(w, value)` decides with the
    witness checks, never the run's own "passed". `same_app`: only the first run starts it, the others work in the open
    one (a Script known to leave the UI as the next run needs it: the suite's own, not whatever an LLM wrote)."""
    param = param_of(box, app, sid, wanted)
    for n, value in enumerate(values):
        fresh = n == 0 or not same_app
        if fresh:
            box.discard_apps()
        with box.witness(process=process, wait=300, name=f"run-{value}") as w:
            ran = box.api.run_script(app, sid, published=True, values={param: value}, new_instance=fresh,
                                     confirm=True)
            assert ran.done.get("ok"), f"the run of {value!r} failed: {ran.events[-6:]}"
            judge(w, value)
    box.discard_apps()
