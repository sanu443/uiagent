"""`uiagent test`, `report` and `mcp-config`: test runs that leave a run log, the work-PC side of the test loop
(docs/run-log.md). Headless: no Studio.

  uiagent test <target> [--param k=v] [--params-file F] [--start] [--strict | --names-only] [--redact FILE] [--log PATH]
               [--goal TEXT] [--json]
               [--background [--use-open | --new-instance]]
      Runs one Script and writes a sanitized run log (uiagent/runlog.py). <target>: a script.json, a Script folder,
      a Python Script (.py), or `<app>/<script>` under the workspace (`--workspace`, UIAGENT_WORKSPACE, else the
      repo's workspace/; the exe carries the workspace's apps). `--start` starts the app from its app.json `exe`
      when it is not running. `--params-file`: a JSON object of Parameter values kept on this PC. On failure it
      prints the Markdown failure report. Exit code: 0 passed, 1 a step failed, 2 the app or Script was not found, or a
      question to answer with a flag. `--background`: the whole run, app included, on a hidden desktop
      (uiagent/background.py); apps it leaves running are printed as `::open` lines.
  uiagent report <log file or folder> [--goal TEXT] [--commit TEXT]
      The failure report of a log (a folder: its newest log), then the self-check on stderr.
  uiagent mcp-config [--log PATH] [--strict | --names-only] [--redact FILE] [--background] [--out FILE]
      The MCP server entry for Copilot CLI (`copilot --additional-mcp-config @file`) with the run log switched on,
      so an agent driving the app through MCP leaves the same sanitized log. `--background`: its apps are on the hidden
      desktop (`uiagent mcp --background`). Claude Code takes the same file (`claude --mcp-config FILE`).

Every line these commands print goes through the same Sanitizer as the log. `--names-only` hides only the redact
file's terms (default %LOCALAPPDATA%\\uiagent\\local\\redact.txt) and secrets; paths, user and host names stay.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

from . import runlog as L

REPO = Path(__file__).resolve().parent.parent


def default_log_dir() -> Path:
    """Logs live outside the repo (a `git reset --hard` / clean never meets them, a commit never picks them up)."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "uiagent" / "logs"


def log_target() -> str:
    """`UIAGENT_LOG` when it names a file or folder, else the default folder (also when it says off)."""
    env = os.environ.get("UIAGENT_LOG", "").strip()
    return env if env and env.lower() not in L.OFF else str(default_log_dir())


def _workspace(arg: Optional[str]) -> Path:
    return Path(arg or os.environ.get("UIAGENT_WORKSPACE") or REPO / "workspace")


def resolve(target: str, workspace: Optional[str] = None) -> tuple:
    """(kind "steps" | "py", path, app dict) of a test target, or raises FileNotFoundError."""
    p = Path(target)
    if not p.exists():
        app, _, rest = target.replace("\\", "/").partition("/")
        p = _workspace(workspace) / "apps" / app / "scripts" / rest
        if not p.exists() and p.with_suffix(".py").is_file():
            p = p.with_suffix(".py")
    if p.is_dir():
        p = p / "script.json"
    if not p.is_file():
        raise FileNotFoundError(f"no Script {target!r} (a script.json, a Script folder, a .py, or <app>/<script>)")
    app = {}
    for parent in p.parents:                       # apps/<app>/app.json above the Script, if any
        f = parent / "app.json"
        if f.is_file():
            try:
                app = {"model_dir": str(parent), **json.loads(f.read_text(encoding="utf-8-sig"))}
            except ValueError:
                pass
            break
        if parent.name == "apps":
            break
    return ("py" if p.suffix == ".py" else "steps"), p, app


def _app_info(path: Path, app: dict) -> dict:
    """The app of a Script: its app.json, with what the Script itself says about its app on top."""
    try:
        own = json.loads(path.read_text(encoding="utf-8-sig")).get("app") if path.suffix != ".py" else None
    except (ValueError, OSError, AttributeError):       # reported when the Script is loaded
        own = None
    return dict(app, **{k: v for k, v in (own or {}).items() if v})


def _print(line: str, out=None) -> None:
    print(line, file=out or sys.stdout, flush=True)


def _say(ev: dict, as_json: bool) -> None:
    if as_json:
        return _print(json.dumps(ev, ensure_ascii=False))
    k = ev.get("kind")
    if k == "script.start":
        _print(f"::start {ev.get('script_title')} ({ev.get('total')} steps)")
    elif k == "script.step":
        _print(f"::step {'ok' if ev.get('ok') else 'fail'} {ev.get('seconds', 0):.2f} {ev.get('text')}")
        if not ev.get("ok"):
            _print(f"::expected {ev.get('expected')}\n::found {ev.get('found')}")
    elif k == "script.done":
        _print(f"::done {'PASSED' if ev.get('ok') else 'FAILED'} {ev.get('seconds', 0):.2f}s")
    elif k == "run.error":
        _print(f"::{'question' if ev.get('stage') == 'question' else 'error'} {ev.get('error')}")
    elif k == "run.open":
        _print(f"::open {ev.get('app')} still runs in the background; `uiagent background close` closes it")


def _finish(log: L.RunLog, ok: bool, goal: str) -> None:
    print(f"log: {log.path}", file=sys.stderr, flush=True)       # this PC only: the path is never in the report
    if ok:
        return
    text = L.report(log.path, goal=goal)
    _print("\n" + text)
    for w in L.leaks(text, log.san):
        print(f"self-check: {w} - read it before passing the report on", file=sys.stderr, flush=True)


def test_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="uiagent test", description=__doc__.split("\n\n")[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target")
    ap.add_argument("--param", action="append", default=[], help="name=value (repeatable)")
    ap.add_argument("--workspace")
    ap.add_argument("--start", action="store_true", help="start the app from app.json's exe when not running")
    ap.add_argument("--strict", action="store_true", help="also replace UI text that is not a generic label")
    ap.add_argument("--names-only", action="store_true",
                    help="hide only the redact file's terms and secrets (paths, user and host names stay)")
    ap.add_argument("--redact", help="file of extra terms to hide, one per line (`term => <PLACEHOLDER>`); "
                                     "default %%LOCALAPPDATA%%\\uiagent\\local\\redact.txt")
    ap.add_argument("--params-file", help="JSON object of Parameter values (kept on this PC, never in the repo)")
    ap.add_argument("--log", help="log file (.jsonl) or folder (default %%LOCALAPPDATA%%\\uiagent\\logs)")
    ap.add_argument("--goal", default=os.environ.get("UIAGENT_TEST_GOAL", ""), help="one sentence, for the report")
    ap.add_argument("--timeout", type=float, default=10.0, help="seconds a step waits for its control")
    ap.add_argument("--json", action="store_true", help="print the sanitized events as JSON lines")
    ap.add_argument("--background", action="store_true",
                    help="start and drive the app on a hidden desktop, away from your screen, focus and mouse")
    answer = ap.add_mutually_exclusive_group()
    answer.add_argument("--use-open", action="store_true",
                        help="with --background, when the app is already open: run in it, where it is")
    answer.add_argument("--new-instance", action="store_true",
                        help="with --background, when the app is already open: start a second one in the background")
    return ap


def test_main(argv) -> int:
    ap = test_parser()
    a = ap.parse_args(argv)
    if (a.use_open or a.new_instance) and not a.background:
        ap.error("--use-open and --new-instance go with --background")
    hidden = False                                  # this process is on the hidden desktop and the run belongs there
    if a.background:
        from . import background as B
        try:
            _, path, app = resolve(a.target, a.workspace)
            desktop = B.choose(_app_info(path, app), a.use_open)
        except FileNotFoundError:
            desktop = B.here()                      # reported below
        if B.here() != desktop:
            return B.run(["test", *argv], desktop)
        hidden = desktop == B.name()
        a.start = a.start and hidden                # --use-open: the app is open, never start one on the user's desktop

    san = L.Sanitizer.from_env(strict=a.strict or None, redact_file=a.redact, names_only=a.names_only or None)
    log = L.RunLog.from_env("test", a.log or log_target(), san)        # a test run always logs, even with =off
    try:
        kind, path, app = resolve(a.target, a.workspace)
    except FileNotFoundError as e:
        _say(log.event("run.error", stage="load", error=str(e)), a.json)
        _finish(log, False, a.goal)
        return 2
    log.event("run.start", target=f"{path.parent.name}/{path.name}", script_kind=kind, goal=a.goal,
              commit=L.commit(), strict=san.strict, names_only=san.names_only, start=a.start)
    if not hidden:
        return _run(a, kind, path, app, log)
    return _run_hidden(a, kind, path, app, log)


def _run(a, kind: str, path: Path, app: dict, log: L.RunLog, launch=None) -> int:
    return _run_py(a, path, log) if kind == "py" else _run_steps(a, path, app, log, launch)


def _run_hidden(a, kind: str, path: Path, app: dict, log: L.RunLog) -> int:
    """The run on the hidden desktop: the already-open rule first, and at the end what is left running there."""
    from . import background as B
    try:
        B.check_open(_app_info(path, app), a.new_instance)
        B.track()
        return _run(a, kind, path, app, log, launch=lambda info: B.start(info, a.new_instance))
    except B.AlreadyOpen as e:
        _say(log.event("run.error", stage="question", error=str(e), flags=list(B.FLAGS)), a.json)
        return 2
    finally:
        B.save()
        for x in B.started():
            _say(log.event("run.open", app=f"{x['process']} (pid {x['pid']})", windows=x["windows"]), a.json)


def _run_steps(a, path: Path, app: dict, log: L.RunLog, launch=None) -> int:
    from . import script as SC
    try:
        script = json.loads(path.read_text(encoding="utf-8-sig"))
        values = SC.defaults(script)
        if a.params_file:
            values.update(json.loads(Path(a.params_file).read_text(encoding="utf-8-sig")))
        values = SC.params(values, [x for p in a.param for x in ("--param", p)], script="")
    except (ValueError, OSError) as e:
        _say(log.event("run.error", stage="load", error=f"{type(e).__name__}: {e}"), a.json)
        _finish(log, False, a.goal)
        return 2
    try:
        if a.start:
            from .studio.runs import start_or_attach
            backend, started = start_or_attach(_app_info(path, app), script, lambda _a, s: SC.backend_for(s),
                                               **({"start": launch} if launch else {}))
            if started:
                log.event("run.started_app")
        else:
            backend = SC.backend_for(script)
    except Exception as e:  # noqa: BLE001 - AppNotRunning, a bad exe, a UIA error while attaching
        _say(log.event("run.error", stage="launch", error=f"{type(e).__name__}: {e}"), a.json)
        _finish(log, False, a.goal)
        return 2
    ok = False
    try:
        for ev in SC.run(script, values, backend, timeout=a.timeout, diagnose=True):
            fields = {("script_title" if k == "title" else k): v for k, v in ev.items() if k != "type"}
            _say(log.event("script." + ev["type"], **fields), a.json)
            ok = ev["ok"] if ev["type"] == "done" else ok
    except Exception as e:  # noqa: BLE001 - a bad step list (normalize) or a runtime bug: reported, not raised
        _say(log.event("run.error", stage="run", error=f"{type(e).__name__}: {e}"), a.json)
    _finish(log, ok, a.goal)
    return 0 if ok else 1


def _run_py(a, path: Path, log: L.RunLog) -> int:
    from .frozen import python_command
    env = dict(os.environ, UIAGENT_LOG=str(log.path), PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8",
               UIAGENT_LOG_STRICT="1" if log.san.strict else os.environ.get("UIAGENT_LOG_STRICT", ""),
               UIAGENT_LOG_NAMES_ONLY="1" if log.san.names_only else "")
    if a.params_file:
        env["UIAGENT_PARAMS"] = json.dumps(json.loads(Path(a.params_file).read_text(encoding="utf-8-sig")))
    if a.redact:
        env["UIAGENT_REDACT_FILE"] = a.redact
    args = python_command(str(path)) + [x for p in a.param for x in ("--param", p)]
    p = subprocess.run(args, cwd=str(path.parent), env=env, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    for line in (p.stdout or "").splitlines():
        _print(log.san.text(line))
    ok = p.returncode == 0
    if not ok and not any(e.get("kind") == "py.step" and not e.get("ok") for e in L.read(log.path)):
        tail = [ln for ln in (p.stderr or "").splitlines() if ln.strip()][-3:]
        _say(log.event("run.error", stage="run", error=" | ".join(tail) or f"exit code {p.returncode}"), a.json)
    log.event("run.done", ok=ok, exit_code=p.returncode)
    _finish(log, ok, a.goal)
    return 0 if ok else (2 if p.returncode == 2 else 1)


def newest_log(path: str) -> Path:
    p = Path(path)
    if p.is_dir():
        logs = sorted(p.glob("*.jsonl"), key=lambda f: f.stat().st_mtime)
        if not logs:
            raise FileNotFoundError(f"no .jsonl log in {path}")
        return logs[-1]
    return p


def report_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="uiagent report")
    ap.add_argument("log", nargs="?", default=str(default_log_dir()))
    ap.add_argument("--goal", default=os.environ.get("UIAGENT_TEST_GOAL", ""))
    ap.add_argument("--commit", default="", help="the commit to name in it (default: this build's)")
    return ap


def report_main(argv) -> int:
    a = report_parser().parse_args(argv)
    try:
        path = newest_log(a.log)
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 2
    text = L.report(path, goal=a.goal, commit_line=a.commit or L.commit())
    _print(text)
    for w in L.leaks(text, L.Sanitizer.from_env(names_only=L.names_only_log(path) or None)):
        print(f"self-check: {w} - read it before passing the report on", file=sys.stderr, flush=True)
    return 0


def mcp_config(log: Optional[str] = None, strict: bool = False, redact: Optional[str] = None,
               names_only: bool = False, background: bool = False) -> dict:
    """The MCP config of the uiagent server with the sanitized log on (UIAGENT_LOG), for Copilot CLI and Claude Code
    (both take `stdio`; Claude Code refuses Copilot's other name for it, `local`)."""
    from .studio.providers import mcp_server_spec
    env = {"UIAGENT_LOG": str(log or default_log_dir())}
    if strict:
        env["UIAGENT_LOG_STRICT"] = "1"
    if names_only:
        env["UIAGENT_LOG_NAMES_ONLY"] = "1"
    if redact:
        env["UIAGENT_REDACT_FILE"] = str(Path(redact).resolve())
    if background and os.environ.get("UIAGENT_DESKTOP"):
        env["UIAGENT_DESKTOP"] = os.environ["UIAGENT_DESKTOP"]
    spec = mcp_server_spec(env)
    return {"mcpServers": {"uiagent": {"type": "stdio", "command": spec["command"],
                                       "args": spec["args"] + ["--background"] * background,
                                       "env": spec["env"], "tools": ["*"]}}}


def mcp_config_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="uiagent mcp-config")
    ap.add_argument("--log")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--names-only", action="store_true")
    ap.add_argument("--redact")
    ap.add_argument("--background", action="store_true", help="the server works on the hidden desktop")
    ap.add_argument("--out", help="write the JSON to this file (UTF-8) instead of printing it")
    return ap


def mcp_config_main(argv) -> int:
    a = mcp_config_parser().parse_args(argv)
    text = json.dumps(mcp_config(a.log, a.strict, a.redact, a.names_only, a.background), indent=1)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    else:
        _print(text)
    return 0
