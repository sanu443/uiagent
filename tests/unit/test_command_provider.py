"""`uiagent provider ...` against Studio's HTTP API (uiagent/commands/provider.py). The Claude and Copilot CLIs are
fake programs on PATH that note how they were called: the user's real sign-in is never touched."""
import io
import sys

import pytest

from uiagent.studio import providers as P

from .test_command_app import cli  # noqa: F401 - fixture
from .test_studio import dirs  # noqa: F401 - fixture

TOKEN = "github_pat_" + "A1b2C3d4E5" * 4
FAKE = """import pathlib, sys
here = pathlib.Path(__file__).parent
args = sys.argv[1:]
stdin = sys.stdin.read() if "--with-token" in args else ""
with open(here / "calls.txt", "a") as f:
    f.write(" ".join(args) + "|" + stdin.strip() + "\\n")
if args[-2:] == ["auth", "status"]:
    print('{"loggedIn": true, "email": "a@b.c", "subscriptionType": "max", "authMethod": "claude.ai"}')
if (here / "refuse").exists():
    sys.exit("bad credentials: " + stdin)
"""


@pytest.fixture
def clis(dirs, monkeypatch):  # noqa: F811
    """Only the fake CLIs can be found; `calls()` is what they were run with."""
    bin_ = dirs / "bin"
    bin_.mkdir()
    (bin_ / "fake.py").write_text(FAKE)
    for name in ("claude", "copilot"):
        (bin_ / f"{name}.cmd").write_text(f'@"{sys.executable}" -I "{bin_ / "fake.py"}" %*\n')
    monkeypatch.setattr(P, "exe", lambda name: str(bin_ / f"{name}.cmd"))
    monkeypatch.setenv("COPILOT_HOME", str(dirs / "copilot-home"))
    for k in ("COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    calls = bin_ / "calls.txt"
    clis = lambda: calls.read_text().splitlines() if calls.exists() else []  # noqa: E731
    clis.bin = bin_
    return clis


def test_status_of_both_or_one_provider(cli, clis):  # noqa: F811
    code, data = cli.json("provider", "status")
    assert code == 0 and set(data["providers"]) == {"claude", "copilot"}
    assert data["providers"]["claude"]["signed_in"] is True and data["providers"]["copilot"]["signed_in"] is False
    code, out, _ = cli("provider", "status", "claude")
    assert code == 0 and "signed in" in out and "a@b.c" in out and "copilot" not in out


def test_models(cli, clis):  # noqa: F811
    code, data = cli.json("provider", "models", "claude")
    assert code == 0 and "opus" in [m["id"] for m in data["models"]]
    assert "opus" in cli("provider", "models", "claude")[1]


def test_login_opens_the_cli_s_console_on_the_user_s_desktop(cli, clis, monkeypatch):  # noqa: F811
    started = []
    monkeypatch.setattr(P, "start_console", started.append)
    code, out, _ = cli("provider", "login", "copilot", "--host", "https://org.ghe.com")
    assert code == 0 and "console" in out and "provider status copilot --deep" in out
    assert started == [[str(clis.bin / "copilot.cmd"), "login", "--host", "https://org.ghe.com"]]
    assert cli.json("settings", "show")[1]["settings"]["copilot_host"] == "https://org.ghe.com"
    cli("provider", "login", "copilot")                                     # without --host the saved one stays
    assert started[-1][-1] == "https://org.ghe.com"


def test_logout(cli, clis):  # noqa: F811
    assert cli("provider", "logout", "claude")[0] == 0 and "auth logout|" in clis()
    code, data = cli.json("provider", "logout", "copilot")
    assert code == 1 and "/logout" in data["error"]


@pytest.mark.parametrize("source", ["stdin", "environment"])
def test_a_token_is_passed_on_and_never_shown(cli, clis, monkeypatch, source):  # noqa: F811
    args = ["provider", "token", "copilot"]
    if source == "stdin":
        monkeypatch.setattr(sys, "stdin", io.StringIO("\ufeff" + TOKEN + "\r\n"))
    else:
        monkeypatch.setenv("MY_PAT", TOKEN)
        args += ["--env", "MY_PAT"]
    code, out, err = cli(*args)
    assert code == 0 and clis() == [f"login --with-token|{TOKEN}"]           # over stdin, not as an argument
    assert TOKEN not in out + err                                            # err has the engine's log too


def test_a_refused_token_is_not_repeated_in_the_error(cli, clis, monkeypatch):  # noqa: F811
    (clis.bin / "refuse").write_text("")
    for token in (TOKEN, "an-unusual-token-format"):
        monkeypatch.setenv("MY_PAT", token)
        code, out, err = cli("provider", "token", "copilot", "--env", "MY_PAT")
        assert code == 1 and "bad credentials" in err and token not in out + err


def test_a_token_given_as_an_argument_or_missing_is_refused(cli, clis, monkeypatch):  # noqa: F811
    code, out, err = cli("provider", "token", "copilot", TOKEN)
    assert code == 1 and TOKEN not in out + err
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert "no token" in cli.json("provider", "token", "copilot")[1]["error"]
    assert "MY_PAT" in cli.json("provider", "token", "copilot", "--env", "MY_PAT")[1]["error"]
    assert clis() == []
