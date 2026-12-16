"""Command line. With no arguments it opens Studio (so a double-clicked uiagent.exe opens the GUI).

  python -m uiagent mcp [--background]                    # MCP server on stdio (its apps on a hidden desktop)
  python -m uiagent studio [--port 8770] [--no-window]    # desktop web app (docs/studio.md)
  python -m uiagent windows [filter]
  python -m uiagent snapshot --window "Eclipse IDE" [--root SEL] [--interactive]
  python -m uiagent tree --window "Eclipse IDE" [--watch]  # every element as JSON; a line per change (tree.py)
  python -m uiagent find --window "Eclipse IDE" 'button "Finish"'
  python -m uiagent menu --window "Eclipse IDE" ["File > New"]
  python -m uiagent run recipes/eclipse_new_java_project.json [--param project=Demo]
  python -m uiagent run-script create-a-project.uiagent-script.zip [--set NAME] [--param name=Demo] [--json] [--background]
                                                          # an exported Script (Studio: Export), no Studio needed
  uiagent.exe run-py script.py [args] [--background]      # run a Python Script file (how the exe runs them)
  python -m uiagent author new eclipse --playground       # make a Script in a chat as the Author, no browser
  python -m uiagent author say "Make a Java project"      # (studio/author.py)
  python -m uiagent test excel/table-and-sort --start     # test run with a sanitized log (headless.py)
  python -m uiagent test notepad-plus-plus/new-tab --start --background    # on a hidden desktop (background.py);
                                                          # windows/snapshot/tree/find/describe/menu take it
  python -m uiagent background list | close               # the apps left running there
  python -m uiagent call ui_attach --window Notepad       # then any MCP tool, one command per step, refs kept:
  python -m uiagent call ui_act --action click --target e12   # (sessions.py); `session list` / `session detach`
  python -m uiagent report                                # failure report of the newest log
  python -m uiagent mcp-config --out uiagent-mcp.json         # Copilot CLI: --additional-mcp-config @uiagent-mcp.json
  python -m uiagent app list                              # Studio from the terminal: app, engine, provider, settings,
                                                          # project, explore, model, chat, script, params, operator, python
                                                          # (uiagent/commands/; they start the engine themselves)
  uiagent.exe --version                                   # the commit this exe was built from (AGENT_MANUAL.md)
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys


def parser() -> argparse.ArgumentParser:
    """The commands of this file. The others have their own: `commands.parser(group)`, and `parser` / `*_parser` in
    headless.py, background.py and studio/author.py (tests/unit/test_manual.py reads them all)."""
    from . import commands
    ap = argparse.ArgumentParser(prog="uiagent", epilog="Studio from the terminal (each has its own --help): "
                                                        + ", ".join(commands.names()))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("mcp").add_argument("--background", action="store_true",
                                       help="serve on the hidden desktop: the apps the agent starts are never on screen")
    w = sub.add_parser("windows")
    w.add_argument("filter", nargs="?")
    for name in ("snapshot", "tree", "find", "menu", "describe"):
        p = sub.add_parser(name)
        p.add_argument("--window")
        p.add_argument("--process")
        if name == "snapshot":
            p.add_argument("--root")
            p.add_argument("--interactive", action="store_true")
            p.add_argument("--offscreen", action="store_true")
            p.add_argument("--max-nodes", type=int, default=400)
        elif name == "tree":
            from . import tree
            tree.options(p)
        elif name in ("find", "describe"):
            p.add_argument("selector")
        else:
            p.add_argument("path", nargs="?")
    for name in ("windows", "snapshot", "tree", "find", "describe", "menu"):
        sub.choices[name].add_argument("--background", action="store_true", help="look at the hidden desktop")
    for name in ("windows", "snapshot", "find", "describe", "menu"):     # tree prints JSON always
        sub.choices[name].add_argument("--json", action="store_true",
                                       help="print the answer as JSON (the same as the engine's read route)")
    r = sub.add_parser("run")
    r.add_argument("recipe")
    r.add_argument("--param", action="append", default=[])
    r.add_argument("--json", action="store_true")
    rs = sub.add_parser("run-script", help="run an exported Script zip (docs/studio.md, Export and import)")
    rs.add_argument("zip")
    rs.add_argument("rest", nargs=argparse.REMAINDER, help="--set NAME, --param name=value, --json, --background")
    rp = sub.add_parser("run-py", help="run a Python Script file with the bundled uiagent (frozen exe)")
    rp.add_argument("file")
    rp.add_argument("rest", nargs=argparse.REMAINDER, help="the Script's own arguments, --background")
    for name, text in (("test", "run one Script without Studio, with a sanitized log and failure report (headless.py)"),
                       ("report", "the failure report of a sanitized run log"),
                       ("mcp-config", "Copilot CLI MCP config for uiagent with the sanitized log on"),
                       ("background", "list or close the apps running on the hidden desktop (background.py)")):
        sub.add_parser(name, help=text).add_argument("rest", nargs=argparse.REMAINDER)
    au = sub.add_parser("author", help="make a Script in a Studio chat as the Author, with no browser (studio/author.py)")
    au.add_argument("rest", nargs=argparse.REMAINDER, help="`uiagent author --help` lists its commands")
    st = sub.add_parser("studio")
    st.add_argument("--port", type=int)
    st.add_argument("--no-window", action="store_true")
    st.add_argument("--auto", action="store_true", help=argparse.SUPPRESS)   # started by a command (studio/engine.py)
    return ap


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    from . import commands
    args = sys.argv[1:] if argv is None else list(argv)
    if args[:1] in (["--version"], ["-V"], ["version"]):
        from .frozen import version_line
        print(version_line())
        return 0
    if args[:1] and args[0] in commands.names():    # one module per group, found by its file name
        return commands.main(args)
    if args[:1] == ["author"]:                      # its own parser (its options may come first)
        from .studio.author import main as author_main
        return author_main(args[1:])
    if args[:1] in (["test"], ["report"], ["mcp-config"]):    # headless.py parses its own options
        from . import headless as H
        return {"test": H.test_main, "report": H.report_main, "mcp-config": H.mcp_config_main}[args[0]](args[1:])
    if args[:1] == ["background"]:
        from .background import main as background_main
        return background_main(args[1:])
    a = parser().parse_args(args or ["studio"])
    if a.cmd in ("run-script", "run-py") and "--background" in a.rest:     # the run on the hidden desktop
        from . import background as B
        if not B.hidden():
            return B.run(args)
        a.rest = [x for x in a.rest if x != "--background"]
    if a.cmd == "tree":
        from . import tree
        return tree.main(a, args)
    if getattr(a, "background", False) or (a.cmd == "mcp" and os.environ.get("UIAGENT_MCP_BACKGROUND")):
        from . import background as B
        if not B.hidden():
            return B.run(args)

    if a.cmd == "studio":
        from .studio.server import main as studio_main
        return studio_main((["--port", str(a.port)] if a.port else []) + (["--no-window"] if a.no_window else [])
                           + (["--auto"] if a.auto else []))
    if a.cmd == "run-py":
        import runpy
        from . import background as B
        sys.argv = [a.file, *a.rest]
        if B.hidden():                                  # the apps it starts are nowhere to be seen: remember them
            B.track()
        try:
            runpy.run_path(a.file, run_name="__main__")
        except SystemExit as e:
            return e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        finally:
            B.save()
        return 0
    if a.cmd == "run-script":
        from .studio.exchange import run_zip
        return run_zip(a.zip, a.rest)
    if a.cmd == "mcp":
        from .mcp_server import serve
        serve(io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8"),
              io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="\n"))
        return 0
    from .session import Session
    s = Session()
    if a.cmd == "windows":
        from .reads import read
        found = read(s, "windows", {"filter": a.filter})
        if a.json:
            return _json(found)
        for x in found:
            print(f"{x['process']:<22} pid={x['pid']:<6} {x['title']}")
        return 0
    if a.cmd == "run":
        from . import recipe as R
        params = dict(p.split("=", 1) for p in a.param)
        rep = R.run(a.recipe, s, params, log=lambda e: print(("ok  " if e["ok"] else "FAIL") + f" {e['i']:>2} {e['do']} {e.get('target') or ''}", file=sys.stderr))
        print(json.dumps(rep, indent=1, ensure_ascii=False) if a.json else R.format_report(rep))
        return 0 if rep["ok"] else 1
    try:
        return _read(s, a)
    except (LookupError, ValueError, TimeoutError) as e:    # no such window or control, a bad selector, a hung app
        print(e, file=sys.stderr)
        return 1


def _read(s, a) -> int:
    """The reading commands; their answer is `reads.read`'s, as the engine's read routes give it."""
    from .reads import read
    s.attach(window=a.window, process=a.process, timeout=5)
    args = {"snapshot": lambda: {"root": a.root, "interactive": a.interactive, "offscreen": a.offscreen,
                                 "max_nodes": a.max_nodes},
            "find": lambda: {"selector": a.selector}, "describe": lambda: {"selector": a.selector},
            "menu": lambda: {"path": a.path}}[a.cmd]()
    data = read(s, a.cmd, args)
    if a.json or a.cmd in ("describe", "menu"):
        return _json(data)
    if a.cmd == "snapshot":
        print(data["snapshot"])
    else:
        for m in data:
            print(f"{m['line']}\n    selector: {m['selector']}")
    return 0


def _json(data) -> int:
    print(json.dumps(data, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
