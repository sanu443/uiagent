"""The chat providers (Claude Code, GitHub Copilot): sign-in state, login, token, logout, models."""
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


def _host(c) -> None:
    c.add_argument("--host", help="Copilot: the GitHub host, saved in the settings (https://ORG.ghe.com; "
                                  "'' for github.com)")


def status(ctx, a) -> dict:
    out = {}
    for p in [a.provider] if a.provider else PROVIDERS:
        st = out[p] = ctx.api.get("/api/providers/{}/status", p, query={"deep": "1" if a.deep else None})
        state = ("not installed" if not st.get("installed") else "signed in" if st.get("signed_in") else "signed out")
        more = "  ".join(str(st[k]) for k in ("account", "plan", "host", "detail") if st.get(k))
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
