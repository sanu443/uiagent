"""An agent on MCP and an app with no App Model: it is told so and to ask the user, it can't explore before the user said
yes, and the answer is remembered per app (uiagent/explore/first.py). The app is the fake Notepad++ of
test_mcp_background.py."""
import json
from pathlib import Path

import pytest

from uiagent.mcp_server import Server

from .test_background import desks  # noqa: F401 - fixture
from .test_mcp_background import app, in_chat, tool  # noqa: F401 - fixtures
from .test_studio import dirs  # noqa: F401 - fixture


@pytest.fixture(autouse=True)
def explored(app, monkeypatch):  # noqa: F811
    """The fake app can be explored; the GUI-map crawls that were made."""
    app.crawls = []
    monkeypatch.setattr(type(app), "explore", lambda self, **kw: self.crawls.append(kw) or "mapped", raising=False)
    return app.crawls


def start(session, **args):
    err, out = tool(session, "ui_start", app="npp", **args)
    assert not err, out
    return json.loads(out)


def with_model(folder, states=1):
    (Path(folder) / "graph.json").write_text(json.dumps({"states": {f"s{i}": {"title": "Main"} for i in range(states)}}))


def test_the_agent_is_told_to_ask_the_user_and_can_work_meanwhile(app):  # noqa: F811
    at = start(app)
    assert at["pid"] == 50 and at["started"] is True
    assert "no App Model" in at["app_model"] and "Ask the user" in at["app_model"]
    assert "explore=true" in at["app_model"] and "explore=false" in at["app_model"]


def test_an_app_with_an_app_model_is_not_asked_about(app, tmp_path):  # noqa: F811
    with_model(tmp_path / "ws" / "apps" / "npp")
    assert "app_model" not in start(app)


def test_notes_without_one_known_screen_are_not_an_app_model(app, tmp_path):  # noqa: F811
    with_model(tmp_path / "ws" / "apps" / "npp", states=0)
    (tmp_path / "ws" / "apps" / "npp" / "knowledge.json").write_text('{"purpose": "an editor"}')
    assert "no App Model" in start(app)["app_model"]


def test_the_agent_never_explores_before_the_user_said_yes(app, explored):  # noqa: F811
    srv = Server(app)
    srv._tool("ui_start", {"app": "npp"})
    for name, args in (("ui_explore", {}), ("ui_learn", {"goal": "open a file"})):
        r = srv._tool(name, args)
        assert r["isError"] and "ask the user" in r["content"][0]["text"].lower()
    srv._tool("ui_start", {"app": "npp", "explore": False})
    assert srv._tool("ui_explore", {})["isError"] and explored == []
    srv._tool("ui_start", {"app": "npp", "explore": True})
    assert not srv._tool("ui_explore", {})["isError"] and len(explored) == 1


def test_no_is_remembered_and_tells_how_to_go_on(app):  # noqa: F811
    for args in ({"explore": False}, {}):                   # the second server asks nothing again
        said = start(app, **args)["app_model"]
        assert "Ask the user" not in said and "without" in said and "Script" in said


def test_yes_starts_nothing_and_names_the_plan(app):  # noqa: F811
    at = start(app, explore=True)
    assert app.started == [] and at["started"] is False and "uiagent call ui_start --app npp --explore" in at["app_model"]
    assert "explore it first" in start(app)["app_model"]    # remembered; the app starts when the agent asks again
    assert "without" in start(app, explore=False)["app_model"]      # and changed


def test_the_plan_of_an_app_that_studio_knows_is_one_command(app):  # noqa: F811
    from uiagent.studio import store as S
    a = S.save_app({"name": "My Editor", "exe": r"C:\x\notepad++.exe"})
    said = json.loads(tool(app, "ui_start", app=a["id"], explore=True)[1])["app_model"]
    assert f"uiagent explore plan {a['id']}" in said


def test_a_window_picked_by_hand_belongs_to_its_registered_app(app, desks):  # noqa: F811
    start(app, explore=False)
    err, out = tool(app, "ui_attach", process="notepad++.exe")
    assert not err and "without" in json.loads(out)["app_model"]


def test_an_app_nobody_registered_is_asked_about_too(app, desks):  # noqa: F811
    desks.add(desks.here, pid=60, process="other.exe", title="Other")
    said = json.loads(tool(app, "ui_attach", process="other.exe")[1])["app_model"]
    assert "Ask the user" in said and "uiagent app add" in said
    said = json.loads(tool(app, "ui_attach", process="other.exe", explore=False)[1])["app_model"]
    assert "Ask the user" not in said


def test_in_a_chat_the_plan_is_a_block_in_the_answer(in_chat):  # noqa: F811
    err, out = tool(in_chat, "ui_start", explore=True)
    assert not err and "uiagent-explore" in json.loads(out)["app_model"] and in_chat.started == []


def test_the_model_is_not_told_to_explore_by_itself(app):  # noqa: F811
    r = Server(app).handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert "First time on an app: ui_explore" not in r["result"]["instructions"]
    assert "ask the user" in r["result"]["instructions"]
