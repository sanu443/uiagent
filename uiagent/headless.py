"""Headless test runs, no Studio and no browser: the work-PC side of the test loop (docs/headless.md).

  uiagent test <target> [--param k=v] [--params-file F] [--start] [--strict | --names-only] [--redact FILE] [--log PATH]
               [--goal TEXT] [--json]
      Runs one Script and writes a sanitized run log (uiagent/runlog.py). <target>: a script.json, a Script folder,
      a Python Script (.py), or `<app>/<script>` under the workspace (`--workspace`, UIAGENT_WORKSPACE, else the
      repo's workspace/; the exe carries the workspace's apps). `--start` starts the app from its app.json `exe`
      when it is not running. `--params-file`: a JSON object of Parameter values kept on this PC. On failure it
      prints the Markdown failure report. Exit code: 0 passed, 1 a step failed, 2 the app or Script was not found.
  uiagent report <log file or folder> [--goal TEXT] [--commit TEXT]
      The failure report of a log (a folder: its newest log), then the self-check on stderr.
  uiagent mcp-config [--log PATH] [--strict | --names-only] [--redact FILE] [--out FILE]
      The MCP server entry for Copilot CLI (`copilot --additional-mcp-config @file`) with the run log switched on,
      so an agent driving the app through MCP leaves the same sanitized log.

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
                app = json.loads(f.read_text(encoding="utf-8-sig"))
            except ValueError:
                pass
            break
        if parent.name == "apps":
            break
    return ("py" if p.suffix == ".py" else "steps"), p, app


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
        _print(f"::error {ev.get('error')}")


def _finish(log: L.RunLog, ok: bool, goal: str) -> None:
    print(f"log: {log.path}", file=sys.stderr, flush=True)       # this PC only: the path is never in the report
    if ok:
        return
    text = L.report(log.path, goal=goal)
    _print("\n" + text)
    for w in L.leaks(text, log.san):
        print(f"self-check: {w} - read it before passing the report on", file=sys.stderr, flush=True)


def test_main(argv) -> int:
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
    a = ap.parse_args(argv)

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
    if kind == "py":
        return _run_py(a, path, log)
    return _run_steps(a, path, app, log)


def _run_steps(a, path: Path, app: dict, log: L.RunLog) -> int:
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
            info = dict(app, **{k: v for k, v in (script.get("app") or {}).items() if v})
            backend, started = start_or_attach(info, script, lambda _a, s: SC.backend_for(s))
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


def report_main(argv) -> int:
    ap = argparse.ArgumentParser(prog="uiagent report")
    ap.add_argument("log", nargs="?", default=str(default_log_dir()))
    ap.add_argument("--goal", default=os.environ.get("UIAGENT_TEST_GOAL", ""))
    ap.add_argument("--commit", default="")
    a = ap.parse_args(argv)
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
               names_only: bool = False) -> dict:
    """Copilot CLI's MCP config for the uiagent server with the sanitized log on (UIAGENT_LOG)."""
    from .studio.providers import mcp_server_spec
    env = {"UIAGENT_LOG": str(log or default_log_dir())}
    if strict:
        env["UIAGENT_LOG_STRICT"] = "1"
    if names_only:
        env["UIAGENT_LOG_NAMES_ONLY"] = "1"
    if redact:
        env["UIAGENT_REDACT_FILE"] = str(Path(redact).resolve())
    spec = mcp_server_spec(env)
    return {"mcpServers": {"uiagent": {"type": "local", "command": spec["command"], "args": spec["args"],
                                       "env": spec["env"], "tools": ["*"]}}}


def mcp_config_main(argv) -> int:
    ap = argparse.ArgumentParser(prog="uiagent mcp-config")
    ap.add_argument("--log")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--names-only", action="store_true")
    ap.add_argument("--redact")
    ap.add_argument("--out", help="write the JSON to this file (UTF-8) instead of printing it")
    a = ap.parse_args(argv)
    text = json.dumps(mcp_config(a.log, a.strict, a.redact, a.names_only), indent=1)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    else:
        _print(text)
    return 0
