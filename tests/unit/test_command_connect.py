"""Connecting uiagent to Copilot (`uiagent provider connect|disconnect|status copilot`, studio/connect.py) against Studio's
HTTP API. A fake Copilot CLI imitates the device flow (it prints a URL and a code, then waits for a file that stands for
the person's approval in a browser), `login --with-token` and enough of `--acp` to list models. No real account is signed
in or out, and nothing reaches GitHub."""
import io
import json
import sys
import threading
import time
from http.server import ThreadingHTTPServer

import pytest

from uiagent.runlog import Sanitizer, leaks

from .commandline import Cli
from .fakeprovider import FakeProvider
from .test_studio import dirs  # noqa: F401 - fixture

TOKEN = "github_pat_" + "Z9y8X7w6V5" * 4
FAKE = r'''import json, os, pathlib, sys, time
here = pathlib.Path(__file__).parent
args = sys.argv[1:]
home = pathlib.Path(os.environ["COPILOT_HOME"])
tokens = [k for k in ("COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN") if os.environ.get(k)]
with open(here / "calls.txt", "a") as f:
    f.write(" ".join(args) + "|env=" + ",".join(tokens) + "\n")
host = args[args.index("--host") + 1] if "--host" in args else "https://github.com"

def sign_in(login):
    home.mkdir(parents=True, exist_ok=True)
    user = {"host": host, "login": login}
    (home / "config.json").write_text(json.dumps({"trusted_folders": ["C:\\x"], "lastLoggedInUser": user,
                                                  "loggedInUsers": [user]}))

if args == ["--version"]:
    print("GitHub Copilot CLI 1.2.3.")
elif args[:2] == ["login", "--device-code"]:
    if (here / "garbled").exists():
        print("Sign in on the page Copilot opened for you, then come back here.", flush=True)
    else:
        print("\x1b[1m! First copy your one-time code: WDJB-MJHT\x1b[0m", flush=True)
        print(f"Then open {host}/login/device in a browser.", flush=True)
    end = time.time() + 20
    while time.time() < end:
        if (here / "approve").exists():
            sign_in("octo")
            print("Signed in successfully as octo.")
            sys.exit(0)
        if (here / "deny").exists():
            print("Error: Copilot CLI is disabled by your organization's policy.")
            sys.exit(1)
        time.sleep(0.05)
    sys.exit(3)
elif args[:2] == ["login", "--with-token"]:
    token = sys.stdin.read().strip()
    if (here / "refuse").exists():
        sys.exit("Error: bad credentials for token " + token)
    sign_in("pat-user")
elif args[:1] == ["--acp"]:
    cfg = home / "config.json"
    signed = tokens or (cfg.exists() and json.loads(cfg.read_text()).get("lastLoggedInUser"))
    for line in sys.stdin:
        msg = json.loads(line)
        if msg.get("method") == "initialize":
            out = {"result": {}}
        elif msg.get("method") == "session/new":
            if (here / "policy").exists():
                out = {"error": {"code": -32000, "message": "Copilot CLI is disabled by your enterprise's policy"}}
            elif not signed:
                out = {"error": {"code": -32000, "message": "Not authenticated"}}
            else:
                out = {"result": {"sessionId": "s1", "models": {"currentModelId": "gpt-5", "availableModels": [
                    {"modelId": "gpt-5", "name": "GPT-5"}, {"modelId": "claude-sonnet", "name": "Sonnet"}]}}}
        else:
            continue
        print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], **out}), flush=True)
'''


class Fake:
    """The fake CLI's folder: `approve()` / `deny()` stand for the person in the browser."""

    def __init__(self, folder):
        self.bin = folder

    def calls(self):
        f = self.bin / "calls.txt"
        return f.read_text().splitlines() if f.exists() else []

    def flag(self, name):
        (self.bin / name).write_text("")

    def approve(self, after=0.0):
        threading.Timer(after, self.flag, ["approve"]).start()


@pytest.fixture
def fake(dirs, monkeypatch):  # noqa: F811
    folder = dirs / "bin"
    folder.mkdir()
    (folder / "fake.py").write_text(FAKE)
    (folder / "copilot.cmd").write_text(f'@"{sys.executable}" -I "{folder / "fake.py"}" %*\n')
    monkeypatch.setenv("UIAGENT_COPILOT", str(folder / "copilot.cmd"))
    for k in ("COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    return Fake(folder)


@pytest.fixture
def cli(dirs, capsys):  # noqa: F811
    from uiagent.studio.server import Conversations, Handler
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.conversation_factory = FakeProvider().factory
    httpd.conversations = Conversations()
    httpd.connect_limit = 8                                  # a short-lived device code
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    c = Cli(f"http://127.0.0.1:{httpd.server_address[1]}", capsys)
    c.httpd = httpd
    yield c
    flow = getattr(httpd, "copilot_flow", None)
    if flow:
        flow.cancel()
    httpd.shutdown()


def test_the_device_flow_prints_the_url_and_code_and_waits_for_the_approval(cli, fake):
    fake.approve(after=1.0)
    code, out, _ = cli("provider", "connect", "copilot")
    assert code == 0, out
    first = out.splitlines()[0]                               # one line says what the person must do
    assert "https://github.com/login/device" in first and "WDJB-MJHT" in first and "personal" in first
    assert "connected: octo (personal, https://github.com)" in out and "gpt-5, claude-sonnet" in out
    assert any(c.startswith("login --device-code|") for c in fake.calls())
    code, data = cli.json("provider", "status", "copilot")
    st = data["providers"]["copilot"]
    assert (st["connected"], st["account"], st["kind"], st["host"]) == (True, "octo", "personal", "https://github.com")
    assert "connected" in cli("provider", "status", "copilot")[1]


def test_with_json_and_no_wait_an_agent_gets_the_code_at_once_and_joins_the_same_flow_later(cli, fake):
    code, data = cli.json("provider", "connect", "copilot", "--no-wait")
    flow = data["flow"]
    assert code == 0 and flow["state"] == "waiting" and flow["parsed"] is True
    assert (flow["url"], flow["code"]) == ("https://github.com/login/device", "WDJB-MJHT") and "WDJB-MJHT" in flow["do"]
    fake.approve(after=0.5)
    code, out, err = cli("provider", "connect", "copilot", "--json")
    data = json.loads(out)
    assert code == 0 and data["flow"]["state"] == "connected" and data["status"]["model_ids"] == ["gpt-5", "claude-sonnet"]
    assert "WDJB-MJHT" in err                                  # the line for the person, while stdout holds one object
    assert sum(c.startswith("login --device-code") for c in fake.calls()) == 1     # joined, not started twice


def test_approved_before_the_agent_waits_is_connected_not_a_question(cli, fake):
    """The person approves while no command waits; the agent's next `connect` reports it (found by the exe's test)."""
    assert cli.json("provider", "connect", "copilot", "--no-wait")[1]["flow"]["state"] == "waiting"
    fake.flag("approve")
    end = time.time() + 15
    while not cli.httpd.copilot_flow.final() and time.time() < end:      # approved; nobody asked since
        time.sleep(0.1)
    code, data = cli.json("provider", "connect", "copilot")
    assert code == 0 and data["flow"]["state"] == "connected" and data["status"]["account"] == "octo"
    assert sum(c.startswith("login --device-code") for c in fake.calls()) == 1


def test_an_enterprise_host_on_ghe_com_is_passed_to_the_cli_and_saved(cli, fake):
    fake.approve(after=0.5)
    code, data = cli.json("provider", "connect", "copilot", "--host", "acme.ghe.com/")
    assert code == 0 and data["flow"]["host"] == "https://acme.ghe.com" and data["flow"]["kind"] == "enterprise"
    assert data["flow"]["url"] == "https://acme.ghe.com/login/device"
    assert any(c.startswith("login --device-code --host https://acme.ghe.com|") for c in fake.calls())
    assert cli.json("settings", "show")[1]["settings"]["copilot_host"] == "https://acme.ghe.com"
    st = cli.json("provider", "status", "copilot")[1]["providers"]["copilot"]
    assert (st["kind"], st["host"], st["account"]) == ("enterprise", "https://acme.ghe.com", "octo")


def test_ghe_server_and_nonsense_hosts_are_refused_with_what_to_do(cli, fake):
    code, data = cli.json("provider", "connect", "copilot", "--host", "https://github.acme.example")
    assert code == 1 and "GitHub Enterprise Server" in data["error"] and "ORG.ghe.com" in data["error"]
    code, data = cli.json("provider", "connect", "copilot", "--host", "not a host")
    assert code == 1 and "not a host" in data["error"]
    assert fake.calls() == []


def test_already_connected_is_a_question_answered_by_again(cli, fake):
    fake.flag("approve")
    assert cli("provider", "connect", "copilot")[0] == 0
    code, data = cli.json("provider", "connect", "copilot")
    assert code == 2 and data["answer"] == "--again" and "octo" in data["question"]
    code, out, err = cli("provider", "connect", "copilot")
    assert code == 2 and "--again" in err
    assert cli("provider", "connect", "copilot", "--again")[0] == 0


def test_a_policy_refusal_ends_the_flow_with_exit_1_and_says_what_to_do(cli, fake):
    fake.flag("deny")
    code, data = cli.json("provider", "connect", "copilot")
    assert code == 1 and data["flow"]["state"] == "failed"
    assert "disabled by your organization's policy" in data["error"] and "administrator" in data["error"]


def test_signed_in_but_refused_a_session_by_policy_is_exit_1(cli, fake):
    fake.flag("approve")
    fake.flag("policy")
    code, data = cli.json("provider", "connect", "copilot")
    assert code == 1 and "refused a session" in data["error"] and "administrator" in data["error"]


def test_unparsed_output_is_passed_through(cli, fake):
    fake.flag("garbled")
    code, data = cli.json("provider", "connect", "copilot", "--no-wait")
    flow = data["flow"]
    assert code == 0 and flow["parsed"] is False and flow["code"] is None
    assert "Sign in on the page Copilot opened" in flow["do"]


def test_waiting_ends_at_the_timeout_and_at_the_code_s_life(cli, fake):
    code, data = cli.json("provider", "connect", "copilot", "--timeout", "1")
    assert code == 1 and "not approved within 1 s" in data["error"] and "again" in data["error"]
    code, data = cli.json("provider", "connect", "copilot")                  # the flow's own limit: 8 s here
    assert code == 1 and data["flow"]["state"] == "expired"


def test_cancel_stops_a_waiting_flow(cli, fake):
    cli.json("provider", "connect", "copilot", "--no-wait")
    code, data = cli.json("provider", "connect", "copilot", "--cancel")
    assert code == 0 and data["flow"]["state"] == "cancelled"
    assert cli.json("provider", "connect", "copilot", "--cancel")[1]["flow"]["state"] == "cancelled"


def test_a_token_from_a_file_or_stdin_never_shows_and_a_classic_one_is_refused(cli, fake, dirs, monkeypatch):  # noqa: F811
    f = dirs / "pat.txt"
    f.write_bytes(("\ufeff" + TOKEN + "\r\n").encode("utf-16"))
    code, out, err = cli("provider", "connect", "copilot", "--token-file", str(f))
    assert code == 0 and "pat-user" in out and TOKEN not in out + err
    assert any(c.startswith("login --with-token|") for c in fake.calls())
    monkeypatch.setattr(sys, "stdin", io.StringIO("ghp_" + "a" * 36))
    code, out, err = cli("provider", "connect", "copilot", "--token-file", "-", "--again")
    assert code == 1 and "classic" in err and "Copilot Requests" in err and "ghp_" + "a" * 36 not in out + err
    (fake.bin / "refuse").write_text("")
    monkeypatch.setattr(sys, "stdin", io.StringIO(TOKEN))
    code, out, err = cli("provider", "connect", "copilot", "--token-file", "-", "--again")
    assert code == 1 and "bad credentials" in err and TOKEN not in out + err and "expired" in err


def test_tokens_in_the_user_s_environment_never_reach_copilot_unless_chosen(cli, fake, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", TOKEN)
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    st = cli.json("provider", "status", "copilot")[1]["providers"]["copilot"]
    assert st["connected"] is False and "GH_TOKEN, GITHUB_TOKEN are set" in st["detail"] and TOKEN not in json.dumps(st)
    fake.approve(after=0.5)
    assert cli("provider", "connect", "copilot")[0] == 0
    assert all(c.endswith("|env=") for c in fake.calls()), fake.calls()
    code, data = cli.json("provider", "connect", "copilot", "--use-env", "GH_TOKEN")
    assert code == 0 and data["status"]["token_env"] == "GH_TOKEN"
    assert fake.calls()[-1].endswith("|env=GH_TOKEN")                        # the chosen one only
    assert "signed in with the token in GH_TOKEN" in cli("provider", "status", "copilot")[1]


def test_disconnect_removes_only_uiagent_s_sign_in(cli, fake, dirs, monkeypatch):  # noqa: F811
    own = dirs / "user" / ".copilot"
    own.mkdir(parents=True)
    (own / "config.json").write_text('{"lastLoggedInUser": {"login": "me", "host": "https://github.com"}}')
    monkeypatch.setenv("USERPROFILE", str(dirs / "user"))
    monkeypatch.delenv("COPILOT_HOME", raising=False)
    fake.flag("approve")
    assert cli("provider", "connect", "copilot")[0] == 0
    code, out, _ = cli("provider", "disconnect", "copilot")
    assert code == 0 and "octo" in out
    left = json.loads((dirs / "studio" / "copilot" / "home" / "config.json").read_text())
    assert left == {"trusted_folders": ["C:\\x"]}                            # the rest of its config stays
    assert "me" in (own / "config.json").read_text()                        # the user's own: untouched
    assert cli.json("provider", "status", "copilot")[1]["providers"]["copilot"]["connected"] is False
    cli("settings", "set", "copilot_signin=shared")
    code, data = cli.json("provider", "disconnect", "copilot")
    assert code == 1 and "copilot_signin=own" in data["error"]
    assert "me" in (own / "config.json").read_text()


def test_without_the_cli_connect_says_to_install_it(cli, dirs, monkeypatch):  # noqa: F811
    monkeypatch.delenv("UIAGENT_COPILOT", raising=False)
    monkeypatch.setenv("PATH", str(dirs / "empty"))
    code, data = cli.json("provider", "connect", "copilot")
    assert code == 1 and "provider install copilot" in data["error"]


def test_the_new_output_passes_the_sanitizer(cli, fake, monkeypatch):
    """What connect prints, with a token in the environment and a refused token: no secret for the run log to leak."""
    monkeypatch.setenv("GH_TOKEN", TOKEN)
    (fake.bin / "refuse").write_text("")
    monkeypatch.setattr(sys, "stdin", io.StringIO(TOKEN))
    said = "".join(cli("provider", "connect", "copilot", "--token-file", "-")[1:])
    said += "".join(cli("provider", "status", "copilot")[1:]) + "".join(cli("provider", "connect", "copilot", "--no-wait")[1:])
    assert TOKEN not in said
    san = Sanitizer([], names_only=True)
    assert leaks(san.text(said), san) == [] and san.text(TOKEN) == "<SECRET>"


def test_studio_s_install_button_puts_the_same_checked_copy_there(cli, dirs, monkeypatch):  # noqa: F811
    """The page's Install button (POST .../install) runs copilotcli.install, as `provider install copilot` does."""
    import hashlib
    import zipfile
    from urllib.request import Request, urlopen

    from uiagent import copilotcli as C
    monkeypatch.delenv("UIAGENT_COPILOT", raising=False)
    monkeypatch.setenv("PATH", str(dirs / "empty"))
    good = dirs / "copilot-win32-x64.zip"
    with zipfile.ZipFile(good, "w") as z:
        z.writestr("copilot.exe", b"MZ fake")
    monkeypatch.setattr(C, "PIN", {**C.PIN, "version": "9.9.9", "zip_sha256": hashlib.sha256(good.read_bytes()).hexdigest(),
                                    "exe_sha256": hashlib.sha256(b"MZ fake").hexdigest()})
    monkeypatch.setattr(C, "_warm_up", lambda cli: 0.0)
    monkeypatch.setattr(C, "_fetch", lambda url, dest, progress=None: dest.write_bytes(good.read_bytes()))
    req = Request(cli.base + "/api/providers/copilot/install", data=b"{}", method="POST",
                  headers={"Content-Type": "application/json", "X-Studio": "1"})
    r = json.loads(urlopen(req, timeout=30).read())
    assert r["version"] == "9.9.9" and r["status"]["source"] == "uiagent"
    assert r["path"] == str(dirs / "studio" / "copilot" / "9.9.9" / "copilot.exe")
