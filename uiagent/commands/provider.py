"""The chat providers (Claude Code, GitHub Copilot): the Copilot CLI that comes with uiagent, connecting it to a personal or
company account, sign-in state, login, token, logout, models."""
from __future__ import annotations

import getpass
import os
import sys
import time
from types import SimpleNamespace

from . import Failed, Question
from ..studio.client import ApiError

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
    c = group.command("connect", connect, "Copilot: connect uiagent to a personal or company GitHub account (device flow "
                                          "or a fine-grained token)")
    c.add_argument("provider", choices=("copilot",))
    c.add_argument("--host", help="a company's GHE.com host (https://ORG.ghe.com); '' for github.com, also for company "
                                  "accounts and EMU. Default: the saved one")
    c.add_argument("--token-file", metavar="FILE", help="sign in with the fine-grained token (\"Copilot Requests\") in "
                                                       "this file; - reads stdin. Without it: the device flow")
    c.add_argument("--use-env", metavar="NAME", choices=("COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"),
                   help="sign in with the token already in this environment variable (it reaches Copilot from now on)")
    c.add_argument("--again", action="store_true", help="connect although uiagent is connected already")
    c.add_argument("--no-wait", action="store_true", help="print the URL and code and return; run it again to wait")
    c.add_argument("--timeout", type=float, default=900, metavar="S",
                   help="seconds to wait for the person's approval (default 900, the code's life)")
    c.add_argument("--cancel", action="store_true", help="stop a device flow that is waiting")
    c = group.command("disconnect", disconnect, "Copilot: remove uiagent's own sign-in (never the user's own Copilot's)")
    c.add_argument("provider", choices=("copilot",))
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
        state = ("not installed" if not st.get("installed") else
                 ("connected" if st.get("signed_in") else "not connected") if p == "copilot" else
                 "signed in" if st.get("signed_in") else "signed out")
        program = f"{st['version'] or 'version ?'} ({st['source']}: {st['path']})" if st.get("source") else ""
        more = "  ".join(str(st[k]) for k in ("account", "kind", "plan", "host", "detail") if st.get(k))
        if st.get("model_ids"):
            more += f"  models: {', '.join(st['model_ids'])}"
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


def connect(ctx, a) -> dict:
    """One way to connect, for a person or for an agent that tells the person what to do (studio/connect.py)."""
    if a.cancel:
        st = ctx.api.post("/api/providers/copilot/connect/cancel")
        ctx.say("no device flow was waiting" if st["state"] == "none" else f"device flow: {st['state']}")
        return {"flow": st}
    if a.use_env:
        if not os.environ.get(a.use_env):
            raise Failed(f"{a.use_env} is not set in this environment")
        ctx.api.post("/api/providers/copilot/connect", body={"use_env": a.use_env})
        return _checked(ctx, {"state": "token_env", "token_env": a.use_env},
                        f"Copilot now signs in with the token in {a.use_env} (when the engine has it in its environment).")
    body = {"again": a.again}
    if a.host is not None:
        body["host"] = a.host
    if a.token_file is not None:
        from ..studio.author import message_text
        st = ctx.api.get("/api/providers/{}/status", "copilot")
        if st.get("connected") and not a.again:
            raise Question(f"uiagent is already connected to Copilot as {st.get('account') or st.get('token_env')} on "
                           f"{st.get('host')}. Or first: uiagent provider disconnect copilot", "--again")
        body["token"] = message_text(SimpleNamespace(file=a.token_file, text=None)).strip("\ufeff \t\r\n")
        r = ctx.api.post("/api/providers/{}/token", "copilot", body=body)
        who = (r.get("account") or {}).get("login")
        return _checked(ctx, {"state": "connected", "way": "token", "account": r.get("account")},
                        f"token accepted{' for ' + who if who else ''}; it is in the Windows credential store, not uiagent.")
    try:
        st = ctx.api.post("/api/providers/copilot/connect", body=body)
    except ApiError as e:
        if e.status == 409 and isinstance(e.data, dict):
            raise Question(e.data.get("error") or "already connected", "--again",
                           connected=e.data.get("connected")) from None
        raise
    _tell(ctx, st)
    if a.no_wait or st["state"] in ("connected", "failed", "expired", "cancelled"):
        return _ended(ctx, st, a.no_wait)
    end = time.monotonic() + a.timeout
    while st["state"] not in ("connected", "failed", "expired", "cancelled"):
        left = end - time.monotonic()
        if left <= 0:
            raise Failed(f"not approved within {a.timeout:.0f} s. The code {st.get('code') or ''} stays valid until "
                         f"{st['expires_at']}: run `uiagent provider connect copilot` again to keep waiting (the same "
                         f"code), or `--cancel`.", flow=st)
        st = ctx.api.get("/api/providers/copilot/connect", query={"wait": str(int(min(30, max(1, left))))})
        if st["state"] == "none":
            raise Failed("the device flow is gone (the engine was restarted?): run `uiagent provider connect copilot` again")
    return _ended(ctx, st, False)


def _tell(ctx, st: dict) -> None:
    """The one line for the person, at once: on stdout, or on stderr with --json (where stdout holds one object)."""
    if ctx.json:
        print(st["do"], file=sys.stderr, flush=True)
    else:
        ctx.say(st["do"])


def _ended(ctx, st: dict, no_wait: bool) -> dict:
    if no_wait and st["state"] in ("starting", "waiting"):
        ctx.say("Then run `uiagent provider connect copilot` again: it waits for this code until it is approved.")
        return {"flow": st}
    if st["state"] != "connected":
        raise Failed(st["do"], flow=st)
    return _checked(ctx, {"flow": st}, None)


def _checked(ctx, out: dict, said) -> dict:
    """Prove the sign-in by opening a Copilot session (no prompt is sent), and show the models."""
    if said:
        ctx.say(said)
    st = ctx.api.get("/api/providers/{}/status", "copilot", query={"deep": "1"})
    out["status"] = st
    if not st.get("verified"):
        raise Failed(f"signed in, but Copilot refused a session: {st.get('detail')}", **out)
    ctx.say(f"connected: {st.get('account') or st.get('token_env') or '?'} ({st['kind']}, {st['host']}); "
            f"{st.get('models', 0)} models: {', '.join(st.get('model_ids') or [])}")
    return out


def disconnect(ctx, a) -> dict:
    r = ctx.api.post("/api/providers/copilot/disconnect")
    ctx.say(f"removed from uiagent's Copilot sign-in: {', '.join(r['removed']) or 'nothing (none was there)'}. "
            f"Your own Copilot CLI and the Windows credential store are unchanged.")
    return r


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
