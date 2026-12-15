"""Studio's side of ticket 13 through the HTTP API with the fake provider: Script chats get the act tools by default;
each chat's uiagent MCP server is told its App Model and safety mode (a real Project asks first, a playground Project
is a Sandbox); approval requests reach the chat and the user's decision goes back through Studio."""
import pytest

from uiagent.explore import gate as G

from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_jobs import Studio


@pytest.fixture
def studio(dirs):  # noqa: F811
    s = Studio()
    s.opened = []
    factory = s.httpd.conversation_factory

    def recording(app, *rest):
        s.opened.append(app)
        return factory(app, *rest)
    s.httpd.conversation_factory = recording
    yield s
    s.httpd.shutdown()


def say(studio, a, chat, text):
    from .test_studio_scripts import events
    code, stream = studio("POST", f"/api/apps/{a['id']}/chat", {"chat_id": chat["id"], "message": text})
    assert code == 200, stream
    return events(stream)


def test_script_chats_get_the_act_tools_and_app_chats_keep_the_default(studio):
    a = studio("POST", "/api/apps", {"name": "Fake"})[1]
    tools = {t["name"]: t["kind"] for t in studio("GET", "/api/tools")[1]["tools"]}
    assert tools["ui_note_screen"] == "learn" and tools["ui_act"] == "act" and tools["ui_snapshot"] == "read"
    script_chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude", "for_script": True})[1]
    assert "ui_act" in script_chat["tools"] and "ui_note_capability" in script_chat["tools"]
    plain = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude"})[1]
    assert "ui_act" not in plain["tools"]


def test_a_chat_on_a_real_project_asks_and_the_users_answer_goes_back(studio, tmp_path):
    a = studio("POST", "/api/apps", {"name": "Fake"})[1]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude", "for_script": True})[1]
    studio.fake.turns = ["Looking at the app.", "I need to press Finish."]
    say(studio, a, chat, "make a project")
    env = studio.opened[-1]["mcp_env"]
    assert env["UIAGENT_SAFETY"] == "ask" and env["UIAGENT_APP_MODEL"] == a["model_dir"]
    assert "approval" in studio.fake.chat_convs[-1].system      # the brief explains the rails
    # story 11: a missing piece is explored by the agent itself; the plan-and-Start flow is for larger Explorations
    system = studio.fake.chat_convs[-1].system
    assert "explore it yourself on the live app" in system and "don't explore it yourself" not in system.lower()

    # the chat's MCP server refuses Finish and files a request (as ui_act does through explore/gate.py)
    with pytest.raises(G.NeedsApproval):
        G.Gate("ask", env["UIAGENT_APPROVALS"]).check("ui_act", "click", "Finish")
    evs = say(studio, a, chat, "go on")
    [ev] = [e for e in evs if e["type"] == "approval"]
    req = ev["request"]
    assert req["status"] == "pending" and "Finish" in req["text"]
    listed = studio("GET", f"/api/apps/{a['id']}/approvals?chat={chat['id']}")[1]["approvals"]
    assert [r["id"] for r in listed] == [req["id"]]
    assert studio("POST", f"/api/apps/{a['id']}/approvals/{req['id']}", {"chat": chat["id"], "approve": True},
                  {"X-Studio": ""})[0] == 403
    code, r = studio("POST", f"/api/apps/{a['id']}/approvals/{req['id']}", {"chat": chat["id"], "approve": True})
    assert code == 200 and r["request"]["status"] == "approved"
    G.Gate("ask", env["UIAGENT_APPROVALS"]).check("ui_act", "click", "Finish")       # now it runs, once
    assert studio("POST", f"/api/apps/{a['id']}/approvals/../../x", {"chat": chat["id"], "approve": True})[0] == 404


def showing(studio, path):
    """The running app (as a run attaches to it) shows the Project at `path` in its title; None: not running."""
    from uiagent.script import AppNotRunning
    from .test_studio_jobs import make_app

    def attach(app, script):
        if path is None:
            raise AppNotRunning("not running")
        fake = make_app()
        fake.main.root.name = f"Fake - {path}"
        return fake
    studio.httpd.backend_factory = attach


def playground(studio, tmp_path):
    a = studio("POST", "/api/apps", {"name": "Fake"})[1]
    for name in ("play", "real"):
        (tmp_path / name).mkdir()
    code, proj = studio("POST", f"/api/apps/{a['id']}/projects", {"name": "Play", "path": str(tmp_path / "play"),
                                                                 "playground": True})
    assert code == 200, proj
    return a, proj


def test_a_chat_on_the_playground_project_is_a_sandbox_while_the_app_shows_it(studio, tmp_path):
    a, proj = playground(studio, tmp_path)
    showing(studio, proj["path"])
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude", "project": proj["id"]})[1]
    studio.fake.turns = ["ok", "ok", "ok"]
    say(studio, a, chat, "try it end to end")
    assert studio.opened[-1]["mcp_env"]["UIAGENT_SAFETY"] == "sandbox"
    assert "Sandbox" in studio.fake.chat_convs[-1].system

    showing(studio, str(tmp_path / "real"))          # the user opened a real Project in the app meanwhile
    say(studio, a, chat, "go on")
    assert studio.opened[-1]["mcp_env"]["UIAGENT_SAFETY"] == "ask"
    showing(studio, None)                            # the app isn't running: nothing proves it is the playground
    say(studio, a, chat, "go on")
    assert studio.opened[-1]["mcp_env"]["UIAGENT_SAFETY"] == "ask"


def test_a_script_chat_of_a_playground_project_script_inherits_its_project(studio, tmp_path):
    a, proj = playground(studio, tmp_path)
    showing(studio, proj["path"])
    script = {"title": "Try", "scope": "project", "project": proj["id"], "steps": [{"do": "wait", "target": "window"}]}
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": script})[1]["id"]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude", "script": sid})[1]
    studio.fake.turns = ["ok"]
    say(studio, a, chat, "try it")
    assert studio.opened[-1]["mcp_env"]["UIAGENT_SAFETY"] == "sandbox"


def test_a_chats_tools_are_pinned_to_the_apps_own_windows(studio):
    # another instance of the same program (the user's own work) must never be the one the chat attaches to
    a = studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe", "window": "^play - Fake$"})[1]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude", "for_script": True})[1]
    studio.fake.turns = ["ok"]
    say(studio, a, chat, "look")
    env = studio.opened[-1]["mcp_env"]
    assert env["UIAGENT_APP_WINDOW"] == "^play - Fake$" and env["UIAGENT_APP_PROCESS"] == "fake.exe"


def test_a_chats_mcp_server_gets_studios_input_policy_cap(studio, monkeypatch):
    monkeypatch.setenv("UIAGENT_MAX_POLICY", "headless")
    a = studio("POST", "/api/apps", {"name": "Fake"})[1]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude", "for_script": True})[1]
    studio.fake.turns = ["Looking at the app."]
    say(studio, a, chat, "make a project")
    assert studio.opened[-1]["mcp_env"]["UIAGENT_MAX_POLICY"] == "headless"
