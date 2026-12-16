"""The MCP server in the background: `ui_start` (a registered app under the already-open rule), the launch of
`ui_attach`, the config entry, and a Studio chat that works on the hidden desktop. Desktops and the app are faked
here; tests/integration/test_mcp_background.py runs the server on a real one."""
import json
from pathlib import Path

import pytest

from uiagent import background as B
from uiagent.mcp_server import Server
from uiagent.session import TargetError
from uiagent.studio import runs as R

from .test_background import NPP, desks, main  # noqa: F401 - desks is a fixture
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_approvals import playground, say, showing, studio  # noqa: F401 - studio is a fixture


class App:
    """Notepad++ as the session sees it: no window until it was started on this desktop."""
    policy = "no-input"

    def __init__(self, desks, monkeypatch):  # noqa: F811
        self.desks, self.pid, self.started = desks, None, []
        monkeypatch.setattr(R, "launch", self._launch)
        monkeypatch.setattr(B, "track", lambda: None)

    def _launch(self, app, command=None):
        self.started.append(command or app["exe"])
        self.desks.add(self.desks.here, pid=50)

    def attach(self, window=None, pid=None, process=None, timeout=0.0):
        for w in self.desks.list:
            if w["desktop"] == self.desks.here and w["process"] == process and pid in (None, w["pid"]):
                self.pid = w["pid"]
                return {"pid": w["pid"], "process": w["process"], "window": w["title"]}
        raise TargetError("no window matches")

    def launch(self, command, window=None, timeout=60.0):
        self.started.append(command)
        return {"pid": 50, "process": "x.exe", "window": "x"}


@pytest.fixture
def app(desks, monkeypatch, tmp_path, dirs):  # noqa: F811
    """Notepad++ registered in a workspace; the fake app behind the server's session."""
    for k in ("UIAGENT_APP_WINDOW", "UIAGENT_APP_PROCESS", "UIAGENT_APP_PID", "UIAGENT_SAFETY", "UIAGENT_APP_MODEL"):
        monkeypatch.delenv(k, raising=False)
    d = tmp_path / "ws" / "apps" / "npp"
    d.mkdir(parents=True)
    (d / "app.json").write_text(json.dumps({"id": "npp", **NPP}), encoding="utf-8")
    (d / "profile.json").write_text('{"new_instance": ["${app_exe}", "-multiInst"]}', encoding="utf-8")
    monkeypatch.setenv("UIAGENT_WORKSPACE", str(tmp_path / "ws"))
    return App(desks, monkeypatch)


def tool(session, name, **args):
    r = Server(session)._tool(name, args)
    return r["isError"], r["content"][0]["text"]


# ------------------------------------------------------------------ ui_start

def test_a_registered_app_is_started_once_and_attached(app):
    err, out = tool(app, "ui_start", app="npp")
    assert not err and json.loads(out)["started"] is True and json.loads(out)["pid"] == 50
    err, out = tool(app, "ui_start", app="Notepad++")            # its name works too; it runs now
    # started with the profile's own-settings command line: in the background never the user's settings (ticket 12)
    assert not err and json.loads(out)["started"] is False and app.started == [[NPP["exe"], "-multiInst"]]


def test_an_app_the_user_has_open_is_a_question_and_nothing_starts(app, desks):  # noqa: F811
    desks.add("Default")
    err, out = tool(app, "ui_start", app="npp")
    assert err and "already open on your desktop" in out and "Ask the user" in out
    assert "new_instance=true" in out and "--new-instance" not in out       # the answer, in this tool's words
    assert app.started == []
    err, out = tool(app, "ui_start", app="npp", new_instance=True)
    assert not err and app.started == [[NPP["exe"], "-multiInst"]]


def test_an_unknown_app_names_the_registered_ones(app):
    err, out = tool(app, "ui_start", app="word")
    assert err and "npp" in out


def test_an_app_registered_in_studio_can_be_started(app, desks):  # noqa: F811
    from uiagent.studio import store as S
    a = S.save_app({"name": "My Editor", "exe": r"C:\x\notepad++.exe", "process": "notepad++.exe"})
    err, out = tool(app, "ui_start", app=a["id"])
    assert not err and app.started == [r"C:\x\notepad++.exe"]


def test_launch_in_the_background_follows_the_rule_too(app, desks):  # noqa: F811
    desks.add("Default")
    err, out = tool(app, "ui_attach", launch=r'"C:\npp\notepad++.exe" a.txt')
    assert err and "already open" in out and app.started == []
    desks.here = "Default"                          # a server on the user's desktop launches as before
    assert not tool(app, "ui_attach", launch=r'"C:\npp\notepad++.exe" a.txt')[0]


def test_physical_input_is_refused_on_the_hidden_desktop(app, desks):  # noqa: F811
    err, out = tool(app, "ui_policy", policy="keyboard")
    assert err and "hidden desktop" in out
    desks.here = "Default"
    assert not tool(app, "ui_policy", policy="keyboard")[0]


def test_the_model_is_told_it_works_on_the_hidden_desktop(app, desks):  # noqa: F811
    def told():
        r = Server(app).handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        return r["result"]["instructions"]
    assert "hidden desktop" in told()
    desks.here = "Default"
    assert "hidden desktop" not in told()


# ------------------------------------------------------------------ the server process and its config entry

def test_mcp_background_serves_on_the_hidden_desktop(desks, monkeypatch):  # noqa: F811
    desks.here = "Default"
    assert main(["mcp", "--background"]) == 7
    assert desks.runs == [(["mcp", "--background"], "uiagent")]
    monkeypatch.setenv("UIAGENT_MCP_BACKGROUND", "1")        # how a Studio chat asks for it
    assert main(["mcp"]) == 7


def test_mcp_config_background_writes_the_entry(capsys, monkeypatch):
    monkeypatch.delenv("UIAGENT_DESKTOP", raising=False)
    assert main(["mcp-config", "--background"]) == 0
    entry = json.loads(capsys.readouterr().out)["mcpServers"]["uiagent"]
    assert entry["args"][-2:] == ["mcp", "--background"] and "UIAGENT_DESKTOP" not in entry["env"]
    monkeypatch.setenv("UIAGENT_DESKTOP", "mine")
    main(["mcp-config", "--background"])
    assert json.loads(capsys.readouterr().out)["mcpServers"]["uiagent"]["env"]["UIAGENT_DESKTOP"] == "mine"
    main(["mcp-config"])
    assert json.loads(capsys.readouterr().out)["mcpServers"]["uiagent"]["args"][-1] == "mcp"


# ------------------------------------------------------------------ a Studio chat

def chat_env(studio, chat, a, text="go"):  # noqa: F811
    studio.fake.turns = ["ok"]
    say(studio, a, chat, text)
    return studio.opened[-1]["mcp_env"]


def test_a_background_chat_runs_its_server_in_the_background(studio):  # noqa: F811
    a = studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake.exe"})[1]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude", "background": True})[1]
    assert chat["background"] is True
    env = chat_env(studio, chat, a)
    assert env["UIAGENT_MCP_BACKGROUND"] == "1" and env["UIAGENT_SAFETY"] == "ask"
    assert env["UIAGENT_APP_EXE"] == r"C:\fake.exe"
    assert "hidden desktop" in studio.fake.chat_convs[-1].system
    studio("POST", f"/api/apps/{a['id']}/chats/{chat['id']}", {"background": False})
    assert "UIAGENT_MCP_BACKGROUND" not in chat_env(studio, chat, a)
    assert "hidden desktop" not in studio.fake.chat_convs[-1].system


def test_what_the_user_has_open_never_makes_a_background_chat_a_sandbox(studio, tmp_path, monkeypatch):  # noqa: F811
    a, proj = playground(studio, tmp_path)
    showing(studio, proj["path"])                   # on the engine's desktop, not where this chat acts
    chat = studio("POST", f"/api/apps/{a['id']}/chats",
                  {"provider": "claude", "project": proj["id"], "background": True})[1]
    assert chat_env(studio, chat, a)["UIAGENT_SAFETY"] == "ask"
    monkeypatch.setattr(B, "here", B.name)          # an engine started with --background looks at the same desktop
    assert chat_env(studio, chat, a)["UIAGENT_SAFETY"] == "sandbox"


@pytest.fixture
def in_chat(app, monkeypatch, tmp_path):
    """The server of a Studio chat about Notepad++ in `ask` mode."""
    for k, v in {"UIAGENT_APP_NAME": "Notepad++", "UIAGENT_APP_EXE": NPP["exe"], "UIAGENT_APP_PROCESS": NPP["process"],
                 "UIAGENT_APP_WINDOW": NPP["window"], "UIAGENT_APP_MODEL": str(tmp_path / "ws" / "apps" / "npp"),
                 "UIAGENT_SAFETY": "ask", "UIAGENT_APPROVALS": str(tmp_path / "approvals")}.items():
        monkeypatch.setenv(k, v)
    return app


def test_a_chat_starts_only_its_own_app(in_chat):
    err, out = tool(in_chat, "ui_start", app="calculator")
    assert not err and in_chat.started == [[NPP["exe"], "-multiInst"]]     # the profile's own settings (ticket 12)


def test_in_a_chat_a_second_instance_needs_the_users_approval(in_chat, desks, tmp_path):  # noqa: F811
    from uiagent.explore import gate as G
    desks.add("Default")
    err, out = tool(in_chat, "ui_start", new_instance=True)
    assert err and "approval" in out and in_chat.started == []
    [req] = G.requests(tmp_path / "approvals")
    G.decide(tmp_path / "approvals", req["id"], True)
    assert not tool(in_chat, "ui_start", new_instance=True)[0] and len(in_chat.started) == 1


def test_a_sandbox_chat_never_starts_the_app_itself(in_chat, monkeypatch):
    """Sandbox was decided for the instance that showed the playground; a fresh one may open a real Project."""
    monkeypatch.setenv("UIAGENT_SAFETY", "sandbox")
    err, out = tool(in_chat, "ui_start")
    assert err and "playground" in out and in_chat.started == []


def test_launch_takes_the_users_answer_too(app, desks):  # noqa: F811
    desks.add("Default")
    assert not tool(app, "ui_attach", launch=r'"C:\npp\notepad++.exe" a.txt', new_instance=True)[0]
    assert app.started == [r'"C:\npp\notepad++.exe" a.txt']


# ------------------------------------------------------------------ what a command line starts

@pytest.mark.parametrize("command", [
    "cmd /c start notepad++.exe", r'cmd.exe /d /c "C:\npp\notepad++.exe" a.txt', r'cmd /c start "" /min "C:\npp\notepad++.exe"',
    r"C:\npp\notepad++ a.txt", r"C:\my tools\run npp.cmd"])
def test_launch_sees_the_open_app_behind_a_shell_or_its_registered_wrapper(app, desks, tmp_path, command):  # noqa: F811
    d = tmp_path / "ws" / "apps" / "wrapped"
    d.mkdir()
    (d / "app.json").write_text(json.dumps({"id": "wrapped", "name": "Wrapped", "exe": r"C:\my tools\run npp.cmd",
                                            "process": "notepad++.exe"}), encoding="utf-8")
    desks.add("Default")
    err, out = tool(app, "ui_attach", launch=command)
    assert err and "already open on your desktop" in out and app.started == []
    desks.list.clear()
    assert not tool(app, "ui_attach", launch=command)[0] and app.started == [command]


@pytest.mark.parametrize("command", [
    r"C:\tools\editor.cmd", "cmd /c C:\\tools\\a.bat", "cmd /c start editor && start other", "powershell -File x.ps1",
    'powershell -Command "start notepad++"', "cmd /c start some-word", r"C:\tools\editor.lnk"])
def test_launch_of_something_nobody_can_see_through_is_a_question(app, command):
    err, out = tool(app, "ui_attach", launch=command)
    assert err and "can't tell which program" in out and "new_instance=true" in out and app.started == []
    assert not tool(app, "ui_attach", launch=command, new_instance=True)[0] and app.started == [command]


@pytest.mark.parametrize("command", ["ms-settings:display", r"explorer.exe C:\npp", "cmd /c start ms-settings:"])
def test_launch_through_the_windows_shell_is_refused_in_the_background(app, command):
    for args in ({}, {"new_instance": True}):
        err, out = tool(app, "ui_attach", launch=command, **args)
        assert err and "on the user's desktop" in out and app.started == []


def test_in_a_chat_launch_needs_approval_of_the_exact_command(in_chat, desks, tmp_path):  # noqa: F811
    from uiagent.explore import gate as G
    folder, command = tmp_path / "approvals", r'"C:\npp\notepad++.exe" -multiInst a.txt'
    err, out = tool(in_chat, "ui_attach", launch=command)
    assert err and "approval" in out and in_chat.started == []
    [req] = G.requests(folder)
    assert command in req["text"]                                       # what the user decides about
    G.decide(folder, req["id"], True)
    assert tool(in_chat, "ui_attach", launch=command + " b.txt")[0] and in_chat.started == []       # not this one
    desks.add("Default")                                                # the user opened it meanwhile: nothing started
    assert "already open" in tool(in_chat, "ui_attach", launch=command)[1]
    assert {r["id"]: r["status"] for r in G.requests(folder)}[req["id"]] == "approved"
    err, out = tool(in_chat, "ui_attach", launch=command, new_instance=True)
    assert err and "approval" in out                                    # a second instance is another question
    [second] = [r for r in G.requests(folder) if "second" in r["text"]]
    assert command in second["text"]
    G.decide(folder, second["id"], True)
    assert not tool(in_chat, "ui_attach", launch=command, new_instance=True)[0] and in_chat.started == [command]


def test_in_a_chat_launching_just_the_chats_app_is_like_ui_start(in_chat):
    assert not tool(in_chat, "ui_attach", launch=f'"{NPP["exe"]}"')[0] and len(in_chat.started) == 1


def test_a_sandbox_chat_never_launches(in_chat, desks, monkeypatch):  # noqa: F811
    monkeypatch.setenv("UIAGENT_SAFETY", "sandbox")
    for desks.here in ("uiagent", "Default"):
        for args in ({}, {"new_instance": True}):
            err, out = tool(in_chat, "ui_attach", launch=NPP["exe"], **args)
            assert err and "playground" in out and in_chat.started == []


def test_a_background_playground_chat_starts_its_own_instance_beside_the_users(studio, tmp_path, desks, monkeypatch):  # noqa: F811
    """The user has the app open on their desktop; a background chat on the playground still starts the profile's
    `new_instance` (its own data) on the hidden desktop, as `--new-instance` does, and never uses the user's copy.
    Found by the black-box LLM group (ticket 10 of exe-blackbox-tests): the chat stayed without an app."""
    from uiagent.script import AppNotRunning

    from .test_studio_jobs import make_app
    monkeypatch.setattr(B, "here", B.name)                  # the engine runs on the hidden desktop
    monkeypatch.setattr(B, "track", lambda: None)
    desks.add("Default")                                    # the user's own Notepad++
    a = studio("POST", "/api/apps", {"name": "Notepad++", **{k: NPP[k] for k in ("exe", "process", "window")}})[1]
    Path(a["model_dir"]).mkdir(parents=True, exist_ok=True)
    (Path(a["model_dir"]) / "profile.json").write_text('{"new_instance": ["${app_exe}", "-multiInst", "-nosession"]}',
                                                      encoding="utf-8")
    (tmp_path / "play").mkdir()
    proj = studio("POST", f"/api/apps/{a['id']}/projects", {"name": "Play", "path": str(tmp_path / "play"),
                                                            "playground": True})[1]
    started = []

    def launch(app, command=None):
        started.append(command)
        desks.add(B.name(), pid=51)
    monkeypatch.setattr(R, "launch", launch)

    def attach(app, script):
        if not started:
            raise AppNotRunning("not running")
        return make_app()
    studio.httpd.backend_factory = attach
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude", "project": proj["id"], "background": True})[1]
    chat_env(studio, chat, a)
    assert started == [[NPP["exe"], "-multiInst", "-nosession"]]
