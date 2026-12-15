"""The question "explore this app first?" at the commands that start work on an app without an App Model
(uiagent/explore/first.py): `chat new`, `author new`, `call ui_start`, and `explore first`, which shows or changes the answer."""
import io
import json
import sys

import pytest

from uiagent.studio import jobs as J
from uiagent.studio import store as S

from .commandline import Cli
from .fakeprovider import FakeProvider
from .test_command_call import pc  # noqa: F401 - fixture
from .test_mcp_explore_first import with_model
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_chats import answer
from .test_studio_params import TWO
from .test_studio_projects import PC, Proj, project_app


@pytest.fixture
def studio(dirs, monkeypatch):  # noqa: F811
    monkeypatch.setenv("UIAGENT_AGENT", "none")
    s = Proj(FakeProvider(), PC())
    s.httpd.jobs = J.Jobs()                                         # not the plans other tests left
    yield s
    s.httpd.shutdown()


@pytest.fixture
def cli(studio, capsys):
    return Cli(studio.base, capsys)


@pytest.fixture
def app(studio):
    return studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe"})[1]["id"]


def chats(cli, app):
    return cli.json("chat", "list", app)[1]["chats"]


def jobs(cli, app):
    return cli.json("explore", "list", app)[1]["jobs"]


@pytest.fixture
def terminal(monkeypatch, capsys):
    """A person at the keyboard who types these lines."""
    def types(text):
        monkeypatch.setattr(sys, "stdin", io.StringIO(text))
        monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
        monkeypatch.setattr(sys.stderr, "isatty", lambda: True, raising=False)
    return types


@pytest.fixture(autouse=True)
def nobody(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))


@pytest.mark.parametrize("command", [("chat", "new"), ("chat", "new", "--for-script")])
def test_with_no_one_to_answer_it_exits_2_and_names_both_flags(cli, app, command):
    code, data = cli.json(*command, app)
    assert code == 2 and "no App Model" in data["question"]
    assert "--explore" in data["answer"] and "--no-explore" in data["answer"]
    assert chats(cli, app) == [] and jobs(cli, app) == []           # nothing was done
    code, _, err = cli(*command, app)
    assert code == 2 and "--explore" in err and "--no-explore" in err


def test_no_goes_on_and_is_remembered(cli, app):
    assert cli("chat", "new", app, "--no-explore")[0] == 0
    assert cli("chat", "new", app)[0] == 0                          # not asked again
    assert len(chats(cli, app)) == 2


def test_yes_shows_the_plan_and_nothing_runs(cli, studio, app):
    code, out, _ = cli("chat", "new", app, "--explore")
    assert code == 0 and "at most 200 actions" in out and f"explore start {app}" in out
    [job] = jobs(cli, app)
    assert job["status"] == "awaiting_ok" and chats(cli, app) == []
    code, data = cli.json("chat", "new", app)                       # remembered: exploring is still to be done
    assert code == 2 and "explore it first" in data["question"] and data["answer"] == "--no-explore"
    assert len(jobs(cli, app)) == 1
    assert cli("chat", "new", app, "--no-explore")[0] == 0 and len(chats(cli, app)) == 1


def test_at_a_terminal_it_is_a_question(cli, app, terminal):
    terminal("what?\ny\n")
    code, out, err = cli("chat", "new", app)
    assert code == 0 and "[y/n]" in err and "Nothing runs until you start it" in out and chats(cli, app) == []
    cli("explore", "first", app, "ask")
    terminal("no\n")
    assert cli("chat", "new", app)[0] == 0 and len(chats(cli, app)) == 1
    terminal("")
    assert cli("chat", "new", app)[0] == 0                          # answered already: no prompt
    cli("explore", "first", app, "ask")
    assert cli("chat", "new", app)[0] == 2                          # the input ended without an answer


def test_the_answer_can_be_seen_and_changed(cli, app):
    assert cli.json("explore", "first", app) == (0, {"ok": True, "app_model": False, "answer": None})
    assert cli.json("explore", "first", app, "no")[1]["answer"] == "no"
    assert "no" in cli("explore", "first", app)[1]
    assert cli("chat", "new", app)[0] == 0
    assert cli.json("explore", "first", app, "ask")[1]["answer"] is None
    assert cli("chat", "new", app)[0] == 2


def test_answers_are_kept_per_app_and_go_with_it(cli, studio, app):
    other = studio("POST", "/api/apps", {"name": "Other"})[1]["id"]
    cli("explore", "first", app, "no")
    assert cli("chat", "new", other)[0] == 2
    cli("app", "forget", app)
    studio("POST", "/api/apps", {"name": "Fake"})
    assert cli("chat", "new", app)[0] == 2


def test_an_app_with_an_app_model_is_not_asked_about(cli, app):
    with_model(S.app(app)["model_dir"])
    assert cli("chat", "new", app)[0] == 0
    assert cli.json("explore", "first", app)[1]["app_model"] is True


def test_the_author_is_asked_too(cli, app, dirs):  # noqa: F811
    def author(*args):
        cli.capsys.readouterr()
        from uiagent.studio import author as A
        return A.main(["--url", cli.base, "--state", str(dirs / "a.json"), *args]), cli.capsys.readouterr().out
    code, out = author("new", app, "--provider", "claude")
    assert code == 2 and "--no-explore" in out
    code, out = author("new", app, "--explore")
    assert code == 0 and "explore start" in out and chats(cli, app) == []
    assert author("new", app, "--provider", "claude", "--no-explore")[0] == 0 and len(chats(cli, app)) == 1


def test_nothing_about_an_existing_script_is_asked(cli, studio, app, dirs):  # noqa: F811
    """Saving, testing and running a Script and talking about it never wait for the answer."""
    (dirs / "play").mkdir()
    p = studio("POST", f"/api/apps/{app}/projects", {"path": str(dirs / "play"), "playground": True})[1]
    studio.pc.app = project_app(p["path"])
    f = dirs / "two.json"
    f.write_text(json.dumps(TWO), encoding="utf-8")
    code, data = cli.json("script", "save", app, str(f))
    assert code == 0
    sid = data["script"]["id"]
    assert cli("script", "test-run", app, sid)[0] in (0, 1)         # it ran, whatever it found
    assert len(studio("GET", f"/api/apps/{app}/scripts/{sid}/runs")[1]["runs"]) == 1
    assert cli("chat", "new", app, "--script", sid)[0] == 0


def test_a_chats_agent_knows_the_answer(cli, studio, app):
    cid = studio("POST", f"/api/apps/{app}/chats", {"provider": "claude"})[1]["id"]     # started in the page: not asked
    studio.fake.turns += [answer(TWO), "ok"]
    cli("chat", "say", app, cid, "hello")
    assert "ask the user in one line whether to explore it first" in studio.fake.chat_convs[-1].system
    cid = cli.json("chat", "new", app, "--no-explore")[1]["chat"]["id"]
    cli("chat", "say", app, cid, "hello")
    said = studio.fake.chat_convs[-1].system
    assert "go on without one" in said and "whether to explore it first" not in said


# ------------------------------------------------------------------ uiagent call

@pytest.fixture
def call(pc, studio, capsys, monkeypatch, tmp_path):  # noqa: F811
    """`uiagent call` on the app "npp" of a workspace, whose window "One" is open; its plans go to the test's engine."""
    d = tmp_path / "apps" / "npp"
    d.mkdir(parents=True)
    (d / "app.json").write_text(json.dumps({"id": "npp", "window": "One", "exe": "npp.exe"}), encoding="utf-8")
    monkeypatch.setenv("UIAGENT_WORKSPACE", str(tmp_path))
    from uiagent.studio import engine
    monkeypatch.setattr(engine, "ensure", lambda *a, **k: {"url": studio.base})
    return Cli(None, capsys)


def test_call_ui_start_asks_before_anything_starts(call, pc, studio):  # noqa: F811
    code, data = call.json("call", "ui_start", "--app", "npp")
    assert code == 2 and "--explore" in data["answer"] and "--no-explore" in data["answer"] and pc.hosts == []
    code, data = call.json("call", "ui_start", "--app", "npp", "--no-explore")
    assert code == 0 and "without" in data["result"]["app_model"]
    assert call("call", "ui_start", "--app", "npp", "--session", "two")[0] == 0     # remembered
    call("explore", "first", "npp", "ask")
    assert call("call", "ui_attach", "--window", "One", "--session", "three")[0] == 0   # a window is never held back


def test_call_ui_start_yes_shows_the_plan_also_of_an_app_only_the_workspace_knows(call, pc, studio, tmp_path):  # noqa: F811
    code, data = call.json("call", "ui_start", "--app", "npp", "--explore")
    assert code == 0 and data["job"]["status"] == "awaiting_ok" and pc.hosts == []
    assert call.json("explore", "first", "npp")[1]["answer"] == "yes"       # the engine knows the app now
    with_model(tmp_path / "apps" / "npp")                                   # ... and explored it
    code, data = call.json("call", "ui_start", "--app", "npp")
    assert code == 0 and "app_model" not in data["result"]
