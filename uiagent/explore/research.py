"""Web research about an app, through the provider CLI's own web search, into the App Model's online/ subtree.

    research(folder, app, web_search) -> {topics, sources, facts}

`web_search(app) -> answer` is injectable (tests pass a fake). The default, `cli_search`, asks the `claude` CLI
(`claude -p` with only its WebSearch and WebFetch tools) or, when only Copilot is installed, `copilot -p` with
only its web fetch tool, for JSON in the shape `online.add` takes:

    {"purpose": "...", "topics": [{"name", "summary", "sources": [{"url", "title", "date", "facts": [str]}]}]}

The CLI signs in by itself (ADR 0002); no key passes through uiagent. Store and pages: explore/online.py.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess

from . import online
from .appmodel import AppModel

SYSTEM = """You research a Windows desktop application on the web for other agents that will automate it.
Search the web (vendor documentation, manuals, help pages, well-known tutorials), read the best pages and answer
with ONE JSON object and nothing else:
{"purpose": "one sentence: what the app is for",
 "topics": [{"name": "short topic name in the app's own words (e.g. Projects and workspaces)",
             "summary": "2-4 sentences: what a user does in this part of the app",
             "sources": [{"url": "https://...", "title": "page title", "date": "publication or update date, or ''",
                          "facts": ["one short fact per item: a menu path, a dialog, a term, a workflow step"]}]}]}
Rules: 4 to 10 topics covering the app's main workflows, menus, dialogs and terms; 1 to 4 sources per topic; at most
8 facts per source, each under 200 characters, in your own words. Never copy page text, never include HTML.
Only facts the sources state; no guesses."""


def prompt(app: dict) -> str:
    exe = app.get("exe") or ""
    return (f"Research the Windows desktop application \"{app.get('name')}\""
            + (f" (executable {exe})" if exe else "") + ". Answer with the JSON object only.")


def _run(argv, stdin: str, timeout: float = 900, env: dict = None) -> str:
    p = subprocess.run(argv, input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                       env=env)                         # env: the whole environment, or None for this process's
    if p.returncode and not p.stdout.strip():
        raise RuntimeError(f"{argv[0]} exited {p.returncode}: {p.stderr.strip()[:300]}")
    return p.stdout


def cli_search(app: dict, run=_run) -> dict:
    """The provider CLI's web search. Claude Code when installed, else Copilot CLI."""
    from .llm import extract_json
    from .. import copilotcli
    claude = shutil.which("claude")
    try:
        copilot = None if claude else copilotcli.find()
    except (copilotcli.Missing, copilotcli.Refused):
        copilot = None
    if claude:
        argv = [claude, "-p", "--output-format", "json", "--no-session-persistence",
                "--tools", "WebSearch,WebFetch", "--allowedTools", "WebSearch,WebFetch", "--system-prompt", SYSTEM]
        out = json.loads(run(argv, prompt(app)))
        if out.get("is_error"):
            raise RuntimeError(f"claude CLI: {out.get('result') or out.get('subtype')}")
        return extract_json(out.get("result") or "")
    if copilot:
        argv = [copilot.path, "-p", SYSTEM + "\n\n" + prompt(app), "--no-color", "--allow-tool", "web_fetch",
                "--deny-tool", "shell", "--deny-tool", "write"]
        return extract_json(run(argv, "", env=copilot.environ()))
    raise RuntimeError("no provider CLI for web research: install Claude Code (claude), or get Copilot CLI with "
                       "`uiagent provider install copilot`")


def research(folder, app: dict, web_search=None) -> dict:
    """Search the web about `app` and write the online/ subtree of the App Model in `folder`. Returns counts."""
    answer = (web_search or cli_search)(app)
    model = AppModel.at(folder, app.get("name"))
    counts = online.add(model, answer)
    model.save()
    return counts
