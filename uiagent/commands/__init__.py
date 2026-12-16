"""Commands that do what Studio's page does, from a terminal: `uiagent <group> <command> ...`.

One module per group: the file name is the group's name (`provider.py` -> `uiagent provider ...`; `_` becomes `-`),
found by itself, with nothing to register elsewhere. Its docstring's first line is the group's help. It defines

    def register(group):
        c = group.command("list", list_apps, "registered apps")     # an argparse parser; --json and --url are there
        c.add_argument("app")

    def list_apps(ctx, a) -> dict:                      # a: the parsed arguments
        data = ctx.api.get("/api/state")                # studio/client.py; starts the engine when none is running
        ctx.say("text for a person")                    # printed at once; silent with --json
        return {"apps": data["apps"]}                   # printed as one JSON object with --json, plus "ok": true

Every command has the same exit codes: 0 done; 1 failed (`raise Failed(text, **data)`, an HTTP error, wrong usage);
2 a question to answer (`raise Question(text, "--flag", **data)`: nothing was done, run it again with the flag; a 409
that the command does not translate itself is also a question). With --json the one object on stdout is
{"ok": false, "error": ...} or {"ok": false, "question": ..., "answer": "--flag"}, plus the data.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import pkgutil
import sys
from contextlib import contextmanager
from typing import Callable, Optional, TextIO

from ..studio.client import ApiError, Client, EngineError

DONE, FAILED, QUESTION = 0, 1, 2


class Failed(Exception):
    """The command could not do it: exit 1."""

    def __init__(self, text: str, /, **data):
        super().__init__(text)
        self.data = data


class Question(Exception):
    """Nothing was done; the user (or agent) decides first: exit 2. `answer`: the flag that answers it."""

    def __init__(self, text: str, answer: Optional[str] = None, /, **data):
        super().__init__(text)
        self.answer, self.data = answer, data


def read_json(path: str, what: str) -> dict:
    """The JSON object in a file, or on stdin for "-" (UTF-8 or UTF-16, with or without a BOM, as PowerShell writes)."""
    if path == "-":
        raw = getattr(sys.stdin, "buffer", sys.stdin).read() if sys.stdin else ""
    else:
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except OSError as e:
            raise Failed(f"can't read {path}: {e.strerror or e}") from None
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise Failed(f"{'stdin' if path == '-' else path} is not valid JSON: {e}") from None
    if not isinstance(data, dict):
        raise Failed(f"{what}: one JSON object is needed, not {type(data).__name__}")
    return data


def pairs(items: list) -> dict:
    """What `--param NAME=VALUE ...` gave."""
    bad = [x for x in items if "=" not in x]
    if bad:
        raise Failed(f"{bad[0]!r} is not NAME=VALUE")
    return dict(x.split("=", 1) for x in items)


def script_args(c):
    """The arguments of a command about one Script."""
    c.add_argument("app")
    c.add_argument("script", help="the Script's id")
    return c


class Parser(argparse.ArgumentParser):
    """argparse exits 2 on wrong usage, which here means "a question": exit 1. A token typed as an argument by
    mistake is not repeated in the message."""

    def error(self, message):
        from ..runlog import hide_secrets
        self.print_usage(sys.stderr)
        self.exit(FAILED, f"{self.prog}: error: {hide_secrets(message)}\n")


class Context:
    """What a command works with: `api` (the engine's client), `say` (text for a person)."""

    def __init__(self, url: Optional[str], as_json: bool):
        self.api, self.json = Client(url), as_json

    def say(self, *parts) -> None:
        if not self.json:
            print(*parts, flush=True)


def background_options(c) -> None:
    """The options of a command that runs something in an app; read by `run_in_background`."""
    c.add_argument("--background", action="store_true",
                   help="on a hidden desktop: the engine starts there (one already running on your desktop has to be "
                        "stopped first), and the app stays open there afterwards")
    c.add_argument("--new-instance", action="store_true",
                   help="with --background, when the app is open on your desktop: start a second one in the background")
    c.add_argument("--use-open", action="store_true",
                   help="without --background, when the engine is on your desktop and the app is open there: run in that "
                        "copy (else that is a question, exit 2)")


@contextmanager
def run_in_background(ctx: Context, a, data: dict):
    """Around a run with `background_options`: the engine on the hidden desktop, the already-open question, and at the
    end which apps stay open there (also in `data`)."""
    if a.background and a.use_open:
        raise Failed("--use-open works in the copy open on your desktop, --background never does: give one of them")
    if a.background:
        ctx.api.in_background()
    elif a.new_instance:
        raise Failed("--new-instance goes with --background")
    try:
        yield
    except Failed as e:
        data = e.data
        raise
    except ApiError as e:                               # also without --background, on an engine that is there
        if not (isinstance(e.data, dict) and e.data.get("already_open")):
            raise
        if e.data.get("user_desktop"):                  # the engine is on the user's desktop (studio/runs.py `guard`)
            from ..studio.runs import USE_OPEN
            raise Question(f"{e.data['error']}. {USE_OPEN}", "--use-open", already_open=True, user_desktop=True) from None
        raise Question(f"{e.data['error']}. Close it, or start a second one in the background with --new-instance (an app "
                       "that allows only one may hand that over to the open one). To work in the open one: `uiagent "
                       "engine stop`, then run without --background.", "--background --new-instance",
                       already_open=True) from None
    finally:
        say_still_open(ctx, data)


def say_still_open(ctx: Context, data: dict) -> None:
    """Which apps stay open on the hidden desktop, when the engine is there (with or without --background)."""
    from .. import background as B
    data["still_open"] = B.started() if ctx.api.hidden() else []
    for x in data["still_open"]:
        ctx.say(f"still running in the background: {B.line(x)}; `uiagent background close` closes it")


class Group:
    def __init__(self, parser: Parser):
        self._sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def command(self, name: str, run: Callable, help: str, engine: bool = True) -> argparse.ArgumentParser:
        """`engine=False`: the command never talks to Studio's engine, so it takes no --url."""
        p = self._sub.add_parser(name, help=help, description=help)
        p.add_argument("--json", action="store_true", help="print the result as one JSON object")
        if engine:
            p.add_argument("--url", default=os.environ.get("UIAGENT_STUDIO_URL"),
                           help="use the engine at this address only (default: this PC's, started when needed)")
        p.set_defaults(run=run)
        return p


def names() -> list:
    """The command groups there are."""
    return sorted(m.name.replace("_", "-") for m in pkgutil.iter_modules(__path__) if not m.name.startswith("_"))


def parser(name: str) -> Parser:
    module = importlib.import_module(f"{__name__}.{name.replace('-', '_')}")
    ap = Parser(prog=f"uiagent {name}", description=(module.__doc__ or "").strip().splitlines()[0])
    module.register(Group(ap))
    return ap


def main(argv: list) -> int:
    a = parser(argv[0]).parse_args(argv[1:])
    ctx = Context(getattr(a, "url", None), a.json)
    return finish(lambda: a.run(ctx, a), a.json)


def finish(run: Callable[[], Optional[dict]], as_json: bool, out: Optional[TextIO] = None,
           err: Optional[TextIO] = None) -> int:
    """Run a command's body and turn its result or exception into output (stdout, stderr) and an exit code."""
    try:
        code, text, data = DONE, "", {"ok": True, **(run() or {})}
    except Question as e:
        code, text, data = QUESTION, str(e), {"ok": False, "question": str(e), "answer": e.answer, **e.data}
        if e.answer:
            text += f"\nRun it again with {e.answer}."
    except Failed as e:
        code, text, data = FAILED, str(e), {"ok": False, "error": str(e), **e.data}
    except ApiError as e:
        detail = e.data if isinstance(e.data, dict) else {"error": str(e.data)}
        text = str(detail.get("error") or f"HTTP {e.status}")
        if e.status == 409:
            code, data = QUESTION, {"ok": False, "question": text, "answer": None, **detail}
        else:
            code, data = FAILED, {"ok": False, **detail, "error": text}
    except (EngineError, OSError) as e:
        code, text, data = FAILED, str(e), {"ok": False, "error": str(e)}
    if as_json:
        print(json.dumps(data, indent=1, ensure_ascii=False), file=out or sys.stdout, flush=True)
    elif text:
        print(text, file=err or sys.stderr, flush=True)
    return code
