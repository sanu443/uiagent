"""Connecting uiagent to GitHub Copilot: a personal account or a company's (github.com, also EMU; GHE.com with a host), by
the device flow or a fine-grained token. One code path for `uiagent provider connect|disconnect copilot` and Studio's
Settings, both through the engine's routes (server.py, `/api/providers/copilot/connect...`). Guide: docs/copilot-connect.md.

    host = host_of(given)          # None for github.com, "https://ORG.ghe.com", or ValueError (GHE Server, nonsense)
    flow = DeviceFlow(host).start()    # `copilot login --device-code [--host H]` with uiagent's COPILOT_HOME
    flow.wait_for_code(20); flow.state()   # {state, url, code, lines, parsed, host, kind, expires_at, detail, account}
    check_token(token)             # refuses a classic ghp_ token before it reaches the CLI
    disconnect()                   # removes the accounts from uiagent's own COPILOT_HOME only

The CLI's device-flow text was never seen (that means signing in): the URL and the code are found by pattern, and when
they are not, `lines` (the CLI's own words, secrets hidden) say it instead (`parsed` false). The flow ends `connected`
(the CLI exited 0), `failed` (it exited otherwise; its last line is the detail), `expired` (time limit, default 15
minutes like GitHub's device codes) or `cancelled`.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from .. import copilotcli
from ..runlog import hide_secrets

LIMIT = 900                       # seconds a device code lives at GitHub (expires_in of the device flow)
URL = re.compile(r"https?://[^\s\"'<>()\[\]]+")
CODE = re.compile(r"\b[A-Z0-9]{4}-[A-Z0-9]{4}\b")
FINAL = ("connected", "failed", "expired", "cancelled")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

GHES = ("{host} is not github.com or a GHE.com host (https://ORG.ghe.com), so it looks like GitHub Enterprise Server. "
        "Copilot does not sign in there: a company's Copilot seat lives on github.com or on its GHE.com host, also when the "
        "code is on GHE Server. Connect that account instead: `uiagent provider connect copilot` for github.com (personal "
        "and company accounts, also Enterprise Managed Users), or `--host https://ORG.ghe.com`. GHE Server's air-gapped "
        "mode is not supported by uiagent.")
CLASSIC = ("this is a classic personal access token (ghp_...), which Copilot CLI does not accept. Make a fine-grained "
           "token with the permission \"Copilot Requests\" (github.com: Settings > Developer settings > Fine-grained "
           "tokens; on GHE.com the same page of that host), or connect with the device flow: `uiagent provider connect "
           "copilot`.")


def host_of(given: Optional[str]) -> Optional[str]:
    """The host to sign in to: None for github.com (empty, `github.com`, `https://github.com/`), `https://ORG.ghe.com`
    for GHE.com. Anything else is refused with what to do (ValueError)."""
    text = (given or "").strip()
    if not text:
        return None
    name = urlparse(text if "://" in text else "https://" + text).hostname or ""
    if name in ("github.com", "www.github.com"):
        return None
    if re.fullmatch(r"[a-z0-9-]+\.ghe\.com", name):
        return f"https://{name}"
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", name):
        raise ValueError(f"{text!r} is not a host. Give https://ORG.ghe.com, or nothing for github.com.")
    raise ValueError(GHES.format(host=text))


def kind(host: Optional[str]) -> str:
    """personal: github.com (a personal account, or a company seat there); enterprise: a GHE.com host."""
    return "enterprise" if host else "personal"


def check_token(token: str) -> str:
    token = (token or "").strip("﻿ \t\r\n")
    if not token:
        raise ValueError("no token given")
    if token.startswith("ghp_"):
        raise ValueError(CLASSIC)
    return token


# What Copilot (or GitHub) says when an account or a company's policy stands in the way, and what to do. The CLI's exact
# words were not all seen; the patterns are loose (docs/copilot-connect.md, "Errors an enterprise policy can give").
POLICY = [
    (r"(?i)\b(disabled|turned off|not enabled|blocked)\b.*\b(polic|organi[sz]ation|enterprise|administrator|admin)|"
     r"\bpolic(y|ies)\b.*\b(disabled|not allowed|denied)",
     "Copilot CLI (or this feature) is turned off by your organization's or enterprise's policy. Only an owner or "
     "administrator can turn it on (Copilot policies: \"Copilot CLI\"); connecting again does not help."),
    (r"(?i)\b(no|without|not have|doesn't have|does not have)\b.*\b(copilot )?(access|subscription|seat|license)\b",
     "This account has no Copilot seat on that host. A company seat belongs to the account the company assigned it to "
     "(on github.com, or on ORG.ghe.com with --host); check which account is signed in: uiagent provider status copilot."),
    (r"(?i)\b(saml|sso|single sign-on)\b",
     "The organization uses SAML single sign-on: authorize the sign-in (or the token) for that organization in the "
     "browser, then connect again."),
    (r"(?i)\bip allow ?list\b|\bIP address\b.*\ballow",
     "The organization or enterprise allows only certain IP addresses; this PC's address is not one of them. Ask its "
     "administrator, or connect from the company network."),
    (r"(?i)\b(fine-grained|personal access token)s?\b.*\b(not allowed|disabled|restricted|forbidden)|"
     r"\btoken\b.*\b(not been approved|pending approval|requires approval)",
     "The organization does not allow (or has not yet approved) fine-grained tokens. Ask for approval, or use the "
     "device flow: uiagent provider connect copilot."),
    (r"(?i)\bbad credentials\b|\b401\b|\binvalid token\b",
     "GitHub did not accept the credentials: a token that expired, was revoked, lacks \"Copilot Requests\", or belongs "
     "to another host (a GHE.com token needs --host)."),
]


def explain(text: str) -> str:
    """The CLI's error, plus what to do when it matches a known account or policy problem."""
    for pattern, hint in POLICY:
        if re.search(pattern, text or ""):
            return f"{text} -- {hint}"
    return text


def config(home) -> dict:
    """uiagent's (or the shared) COPILOT_HOME/config.json: `lastLoggedInUser`, `loggedInUsers`. May have // comments."""
    try:
        text = (Path(home) / "config.json").read_text(encoding="utf-8")
        return json.loads(re.sub(r"^\s*//.*$", "", text, flags=re.M))
    except (OSError, ValueError):
        return {}


def account(home) -> Optional[dict]:
    """The account uiagent's Copilot uses: {login, host}, or None."""
    last = config(home).get("lastLoggedInUser") or {}
    return {"login": last.get("login"), "host": last.get("host") or "https://github.com"} if last else None


def disconnect(settings: dict) -> dict:
    """Remove the accounts from uiagent's own COPILOT_HOME (its config.json); nothing else. The token in the Windows
    credential store stays, since the user's own Copilot CLI may share it. Refused with copilot_signin=shared."""
    if settings.get("copilot_signin") == "shared":
        raise ValueError("uiagent uses your own Copilot sign-in (setting copilot_signin=shared), so disconnecting would "
                         "sign out your own Copilot CLI too; uiagent does not do that. Use your own sign-in no more: "
                         "`uiagent settings set copilot_signin=own`.")
    home = Path(copilotcli.child_env(settings)["COPILOT_HOME"])
    cfg = config(home)
    was = [u.get("login") for u in cfg.get("loggedInUsers") or []] or (
        [cfg["lastLoggedInUser"].get("login")] if cfg.get("lastLoggedInUser") else [])
    gone = [cfg.pop(k, None) for k in ("lastLoggedInUser", "loggedInUsers")]
    if any(g is not None for g in gone):
        (home / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return {"removed": [w for w in was if w], "copilot_home": str(home)}


class DeviceFlow:
    """`copilot login --device-code` as a background process whose output is read for the URL and the code."""

    def __init__(self, host: Optional[str] = None, limit: float = LIMIT):
        self.host, self.limit = host, limit
        self.proc: Optional[subprocess.Popen] = None
        self.lines: list = []
        self.url = self.code = None
        self.status, self.detail = "starting", ""
        self.started = self.last_line = time.time()
        self.ended: Optional[float] = None
        self.reported = False             # its end was handed to someone (a command or the page)
        self._changed = threading.Condition()

    def start(self) -> "DeviceFlow":
        cli = copilotcli.find()                       # Missing / Refused: the fix is in the text
        args = [cli.path, "login", "--device-code"] + (["--host", self.host] if self.host else [])
        env = {**cli.environ(), **({"COPILOT_GH_HOST": self.host} if self.host else {})}
        self.home = cli.env["COPILOT_HOME"]
        self.proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace", env=env, creationflags=NO_WINDOW)
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._expire, daemon=True).start()
        return self

    def _read(self):
        for raw in self.proc.stdout:
            line = hide_secrets(re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", raw).rstrip())
            if not line.strip():
                continue
            with self._changed:
                self.lines = (self.lines + [line])[-30:]
                self.last_line = time.time()
                urls = URL.findall(line)
                if urls and not self.url or any("/login/device" in u for u in urls):
                    self.url = next((u for u in urls if "/login/device" in u), urls[0]).rstrip(".,;:")
                m = CODE.search(line)
                if m and not self.code:
                    self.code = m.group(0)
                if self.status == "starting" and self.url and self.code:
                    self.status = "waiting"
                self._changed.notify_all()
        code = self.proc.wait()
        with self._changed:
            self.ended = time.time()
            if self.status not in FINAL:
                self.status = "connected" if code == 0 else "failed"
                if code:
                    self.detail = explain(self.lines[-1] if self.lines else f"copilot login exited {code}")
            self._changed.notify_all()

    def _expire(self):
        while self.proc.poll() is None:
            if time.time() - self.started > self.limit:
                self._stop("expired", f"not approved within {int(self.limit // 60)} minutes; the code is no longer valid")
                return
            time.sleep(0.5)

    def _stop(self, status: str, detail: str):
        with self._changed:
            if self.status in FINAL:
                return
            self.status, self.detail = status, detail
            self._changed.notify_all()
        if self.proc and self.proc.poll() is None:
            self.proc.kill()

    def cancel(self):
        self._stop("cancelled", "cancelled")

    def wait_for_code(self, seconds: float = 20, quiet: float = 2) -> dict:
        """Until the URL and code are there, the flow ended, `seconds` passed, or the CLI said something without them
        and then nothing for `quiet` seconds (its words are passed on). Then the state."""
        end = time.time() + seconds
        with self._changed:
            while (self.status == "starting" and time.time() < end
                   and not (self.lines and time.time() - self.last_line > quiet)):
                self._changed.wait(min(0.5, max(0.01, end - time.time())))
        return self.state()

    def wait(self, seconds: float) -> dict:
        end = time.time() + seconds
        with self._changed:
            while self.status not in FINAL and time.time() < end:
                self._changed.wait(min(0.5, max(0.01, end - time.time())))
        return self.state()

    def unreported_success(self, seconds: float = LIMIT) -> bool:
        """Approved, but nobody was told yet (the person approved before the command that waits was run)."""
        return (self.status == "connected" and not self.reported and self.ended is not None
                and time.time() - self.ended < seconds)

    def final(self) -> bool:
        return self.status in FINAL

    def state(self) -> dict:
        with self._changed:
            st = {"state": self.status, "host": self.host or "https://github.com", "kind": kind(self.host),
                  "url": self.url, "code": self.code, "parsed": bool(self.url and self.code), "lines": list(self.lines),
                  "expires_at": time.strftime("%H:%M", time.localtime(self.started + self.limit)),
                  "detail": self.detail}
        if self.status == "connected":
            st["account"] = account(self.home)
        if self.status in FINAL:
            self.reported = True
        st["do"] = do_line(st)
        return st


def do_line(st: dict) -> str:
    """The one line that says what the person must do now (shown by the command and the page)."""
    s = st["state"]
    if s == "waiting" or (s == "starting" and st["lines"]):
        if st["parsed"]:
            return (f"Open {st['url']} in a browser, sign in to the {st['kind']} account on {st['host']}, and enter the code "
                    f"{st['code']} (valid until {st['expires_at']}).")
        return "Do what Copilot CLI says: " + " / ".join(st["lines"][-6:])
    if s == "starting":
        return "Copilot CLI is starting the sign-in."
    if s == "connected":
        a = st.get("account") or {}
        return f"Connected{' as ' + a['login'] if a.get('login') else ''} ({st['kind']}, {st['host']})."
    return f"Not connected: {st['detail']}"
