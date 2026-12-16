"""The chat providers (Claude Code, GitHub Copilot): the Copilot CLI that comes with uiagent, sign-in state, login, token,
logout, models."""
from __future__ import annotations

import getpass
import os
import sys

from . import Failed

PROVIDERS = ("claude", "copilot")


def register(group) -> None:
    c = group.command("status", status, "is the provider's CLI installed and signed in?")
    c.add_argument("provider", nargs="?", choices=PROVIDERS, help="default: both")
    c.add_argument("--deep", action="store_true", help="Copilot: open a session to prove that the sign-in works")
    c = group.command("login", login, "open the CLI's own sign-in in a console on the user's desktop")
    c.add_argument("provider", choices=PROVIDERS)
    _host(c)
    c = group.command("token", token, "Copilot: sign in with a fine-grained token read from stdin or --env")
    c.add_argument("provider", choices=("copilot",))
    c.add_argument("--env", metavar="NAME", help="read the token from this environment variable, not from stdin")
    _host(c)
    c = group.command("logout", logout, "sign the provider's CLI out on this PC")
    c.add_argument("provider", choices=PROVIDERS)
    c = group.command("models", models, "the models the account may use")
    c.add_argument("provider", choices=PROVIDERS)
    c = group.command("install", install, "put the Copilot CLI that comes with uiagent into uiagent's data folder")
    c.add_argument("provider", choices=("copilot",))
    c.add_argument("--from", dest="zip", metavar="ZIP",
                   help="the zip downloaded by hand (copilot-win32-x64.zip of the pinned version), instead of downloading it")


def _host(c) -> None:
    c.add_argument("--host", help="Copilot: the GitHub host, saved in the settings (https://ORG.ghe.com; "
                                  "'' for github.com)")


def status(ctx, a) -> dict:
    out = {}
    for p in [a.provider] if a.provider else PROVIDERS:
        st = out[p] = ctx.api.get("/api/providers/{}/status", p, query={"deep": "1" if a.deep else None})
        state = ("not installed" if not st.get("installed") else "signed in" if st.get("signed_in") else "signed out")
        program = f"{st['version'] or 'version ?'} ({st['source']}: {st['path']})" if st.get("source") else ""
        more = "  ".join(str(st[k]) for k in ("account", "plan", "host", "detail") if st.get(k))
        more = "  ".join(filter(None, [program, more]))
        ctx.say(f"{p}: {state}  {more}".rstrip())
    return {"providers": out}


def login(ctx, a) -> dict:
    r = ctx.api.post("/api/providers/{}/login", a.provider, body={} if a.host is None else {"host": a.host})
    check = f"uiagent provider status {a.provider}{' --deep' if a.provider == 'copilot' else ''}"
    ctx.say(f"opened a console on the user's desktop ({r['started']}). The user finishes there; then check: {check}")
    return {**r, "check": check}


def _read_token(env) -> str:
    """The token, never from an argument (other programs can read a command line) and never shown."""
    if env:
        # taken out of this process: an engine started by this command must not inherit it
        text = os.environ.pop(env, "")
        source = f"the environment variable {env}"
    elif sys.stdin is not None and sys.stdin.isatty():
        text, source = getpass.getpass("Token (not shown): "), "the prompt"
    else:
        text, source = (sys.stdin.read() if sys.stdin else ""), "stdin"
    text = text.strip("﻿ \t\r\n")
    if not text:
        raise Failed(f"no token in {source}")
    return text


def token(ctx, a) -> dict:
    body = {"token": _read_token(a.env)}
    if a.host is not None:
        body["host"] = a.host
    ctx.api.post("/api/providers/{}/token", a.provider, body=body)
    ctx.say("token stored by Copilot CLI in the Windows credential store. Check: uiagent provider status copilot --deep")
    return {}


def logout(ctx, a) -> dict:
    ctx.api.post("/api/providers/{}/logout", a.provider)
    ctx.say(f"{a.provider}: signed out")
    return {}


def models(ctx, a) -> dict:
    found = ctx.api.get("/api/providers/{}/models", a.provider)["models"]
    for m in found:
        ctx.say(f"{m['id']:<28} {m.get('name', '')}  {m.get('note') or ''}".rstrip())
    return {"models": found}


def install(ctx, a) -> dict:
    """Here, not in the engine: a download of 150 MB must not hold up the engine, and needs none."""
    from .. import copilotcli as C
    there = C.bundled().is_file()
    if not there:
        ctx.say(f"Copilot CLI {C.PIN['version']}: " + (f"from {a.zip}" if a.zip else f"downloading {C.PIN['url']}"))
    shown = [-1]

    def progress(done, total):
        tenth = done * 10 // total if total else -1
        if tenth > shown[0]:                     # on stderr, also with --json: nobody waits without a word
            shown[0] = tenth
            print(f"  {done // 1_000_000} of {total // 1_000_000} MB", file=sys.stderr, flush=True)
    try:
        cli = C.install(a.zip, progress)
    except C.Refused as e:
        raise Failed(str(e)) from None
    if cli.first_start is not None:
        ctx.say(f"installed and checked: {cli.path} (first start {cli.first_start:.1f} s)")
    else:
        ctx.say(f"already there and intact: {cli.path}")
    ctx.say(f"Copilot CLI {cli.version}. Sign-in and settings: {cli.env['COPILOT_HOME']}. Next: uiagent provider status copilot")
    return {"path": cli.path, "version": cli.version, "source": cli.source, "copilot_home": cli.env["COPILOT_HOME"],
            "first_start_s": None if cli.first_start is None else round(cli.first_start, 1)}
