"""`uiagent chat ...` (Studio's chats) against Studio's HTTP API with the fake provider (uiagent/commands/chat.py)."""
import threading

import pytest

from .commandline import Cli
from .fakeprovider import FakeProvider
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_chats import answer
from .test_studio_params import TWO
from .test_studio_projects import PC, Proj


@pytest.fixture
def studio(dirs):  # noqa: F811
    s = Proj(FakeProvider(), PC())
    yield s
    s.httpd.shutdown()


@pytest.fixture
def cli(studio, capsys):
    return Cli(studio.base, capsys)


@pytest.fixture
def app(studio):
    return studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe"})[1]["id"]


def new(cli, app, *args):
    code, data = cli.json("chat", "new", app, "--no-explore", *args)
    assert code == 0, data
    return data["chat"]["id"]


def test_a_chat_is_started_talked_to_listed_and_read(cli, studio, app):
    studio("POST", "/api/settings", {"provider": "claude", "models": {"claude": "haiku"}})
    cid = new(cli, app)
    studio.fake.turns.append([{"type": "tool", "id": "t", "name": "ui_find", "input": {"q": "OK"}, "status": "done"},
                              {"type": "text", "text": "There is one button."}])
    code, out, _ = cli("chat", "say", app, cid, "What is on screen?")
    assert code == 0 and "ui_find" in out and "There is one button." in out
    code, out, _ = cli("chat", "list", app)
    assert code == 0 and cid in out and "What is on screen?" in out and "claude" in out and "haiku" in out
    code, out, _ = cli("chat", "show", app, cid)
    assert code == 0 and "User: What is on screen?" in out and "ui_find" in out and "There is one button." in out
    assert len(cli.json("chat", "show", app, cid)[1]["chat"]["messages"]) == 2
    assert studio.fake.chat_convs[-1].model == "haiku"


def test_a_script_chat_is_listed_under_its_script(cli, studio, app):
    cid = new(cli, app, "--for-script")
    assert "ui_act" in cli.json("chat", "show", app, cid)[1]["chat"]["tools"]         # a Script chat may act
    studio.fake.turns.append(answer(TWO))
    sid = cli.json("chat", "say", app, cid, "Make a project")[1]["script"]["id"]
    second = new(cli, app, "--script", sid, "--title", "Again")
    assert cli.json("chat", "list", app)[1]["chats"] == []
    assert {c["id"] for c in cli.json("chat", "list", app, "--script", sid)[1]["chats"]} == {cid, second}


def test_a_chat_is_changed_and_the_next_message_uses_it(cli, studio, app):
    studio("POST", "/api/settings", {"models": {"claude": "haiku"}})
    cid = new(cli, app, "--provider", "copilot", "--model", "gpt-x")
    code, data = cli.json("chat", "change", app, cid, "--title", "Renamed", "--provider", "claude",
                          "--tools", "ui_find,ui_snapshot")
    chat = data["chat"]                                        # the old provider's model means nothing to the new one
    assert code == 0 and (chat["title"], chat["provider"], chat["model"]) == ("Renamed", "claude", "haiku")
    studio.fake.turns.append("Hi.")
    cli("chat", "say", app, cid, "hello")
    conv = studio.fake.chat_convs[-1]
    assert conv.model == "haiku" and sorted(conv.tools) == ["ui_find", "ui_snapshot"]
    assert cli.json("chat", "change", app, cid, "--tools", "none")[1]["chat"]["tools"] == []
    assert "ui_act" in cli.json("chat", "change", app, cid, "--tools", "all")[1]["chat"]["tools"]
    read = cli.json("chat", "change", app, cid, "--tools", "read")[1]["chat"]["tools"]
    assert "ui_snapshot" in read and "ui_act" not in read
    assert cli.json("chat", "change", app, cid, "--model", "")[1]["chat"]["model"] is None      # provider's default
    code, data = cli.json("chat", "change", app, cid, "--tools", "ui_fnid", "--title", "No")
    assert code == 1 and "ui_fnid" in data["error"]
    assert cli.json("chat", "change", app, cid)[0] == 1                                        # nothing to change
    assert cli.json("chat", "show", app, cid)[1]["chat"]["title"] == "Renamed"


def test_an_answer_is_stopped_from_another_terminal(cli, studio, app):
    cid = new(cli, app)
    working, stopped = threading.Event(), threading.Event()
    studio.fake.turns.append([{"type": "text", "text": "Working"}, working.set, lambda: stopped.wait(10),
                              {"type": "text", "text": " and done"}])
    said = []
    t = threading.Thread(target=lambda: said.extend(studio.say(app, cid, "do it")))
    t.start()
    assert working.wait(10)
    code, data = cli.json("chat", "cancel", app, cid)
    stopped.set()
    t.join(10)
    assert code == 0 and data["running"] is True
    assert "".join(e.get("text", "") for e in said if e["type"] == "text") == "Working"
    code, data = cli.json("chat", "cancel", app, cid)
    assert code == 0 and data["running"] is False                        # nothing to stop: said, not an error


def test_a_reset_chat_starts_a_fresh_conversation_that_is_told_what_was_said(cli, studio, app):
    cid = new(cli, app)
    studio.fake.turns += ["One.", "Two.", "Three."]
    cli("chat", "say", app, cid, "first")
    cli("chat", "say", app, cid, "second")
    assert len(studio.fake.chat_convs) == 1
    assert cli("chat", "reset", app, cid)[0] == 0
    cli("chat", "say", app, cid, "third")
    assert len(studio.fake.chat_convs) == 2 and "first" in studio.fake.chat_convs[-1].sent[0]


def test_a_chat_is_deleted_and_an_unknown_one_is_said(cli, studio, app):
    cid = new(cli, app)
    assert cli("chat", "delete", app, cid)[0] == 0
    for command in ("show", "delete", "cancel", "reset"):
        code, data = cli.json("chat", command, app, cid)
        assert code == 1 and cid in data["error"], command


def test_a_turn_that_ends_in_an_error_fails_and_keeps_what_was_said(cli, studio, app):
    cid = new(cli, app)
    turn = [{"type": "text", "text": "Half an"}, {"type": "error", "text": "the CLI stopped"}]
    studio.fake.turns += [turn, turn]
    code, out, err = cli("chat", "say", app, cid, "hello")
    assert code == 1 and "Half an" in out and "the CLI stopped" in err
    code, data = cli.json("chat", "say", app, cid, "again")
    assert code == 1 and data["text"] == "Half an" and "the CLI stopped" in data["error"]


def test_a_chat_is_put_in_the_background_and_back(studio, cli):
    a = studio("POST", "/api/apps", {"name": "Fake"})[1]
    chat = cli.json("chat", "new", a["id"], "--provider", "claude", "--background", "--no-explore")[1]["chat"]
    assert chat["background"] is True
    assert cli.json("chat", "change", a["id"], chat["id"], "--no-background")[1]["chat"]["background"] is False


def test_a_playground_chat_without_a_playground_names_the_command_that_adds_one(cli, app):
    code, data = cli.json("chat", "new", app, "--no-explore", "--playground")
    assert code == 1 and f"uiagent project import {app} FOLDER --playground" in data["error"]
    assert "POST" not in data["error"]
