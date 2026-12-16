"""Conversations by id (exe-blackbox-tests ticket 08): a turn belongs to the engine, not to the command that started it.

`uiagent chat say --no-wait`, `chat wait`, `chat approvals|approve|deny`, `chat list` without an app, messages from a
file or stdin, how a turn ended, and the refusal of a second message, against Studio's HTTP API with the fake provider
(uiagent/commands/chat.py, uiagent/studio/turns.py). No LLM is called.
"""
import io
import sys
import threading
import time

import pytest

from uiagent.explore import gate as G
from uiagent.studio import chats as CH

from .test_command_chat import app, cli, new, studio  # noqa: F401 - fixtures
from .test_studio import dirs  # noqa: F401 - fixture


def test_a_message_is_sent_without_waiting_and_the_answer_is_collected_later(cli, studio, app):
    cid = new(cli, app)
    go = threading.Event()
    studio.fake.turns.append([lambda: go.wait(10), {"type": "text", "text": "The answer."}])
    code, data = cli.json("chat", "say", app, cid, "hello", "--no-wait")
    assert code == 0 and data["answering"] is True and data["ended"] is None
    go.set()
    code, data = cli.json("chat", "wait", app, cid)
    assert code == 0 and data["text"] == "The answer." and data["ended"] == "answered" and data["answering"] is False
    code, out, _ = cli("chat", "wait", app, cid)                 # already finished: printed again
    assert code == 0 and "The answer." in out


def _send_and_hang_up(base, app, cid, text):
    """POST a message, read the first event of the answer, then close the connection (a stopped `chat say`)."""
    import http.client
    import json
    from urllib.parse import urlparse
    u = urlparse(base)
    c = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    c.request("POST", f"/api/apps/{app}/chat", json.dumps({"chat_id": cid, "message": text}),
              {"Content-Type": "application/json", "X-Studio": "1"})
    r = c.getresponse()
    while not r.fp.readline().startswith(b"data: "):
        pass
    c.close()


def test_stopping_the_waiting_command_does_not_stop_the_answer(cli, studio, app):
    cid = new(cli, app)
    gone = threading.Event()
    studio.fake.turns.append([{"type": "text", "text": "First half, "}, lambda: gone.wait(10),
                              lambda: time.sleep(0.3), {"type": "text", "text": "second half."}])
    _send_and_hang_up(studio.base, app, cid, "hello")
    gone.set()
    code, data = cli.json("chat", "wait", app, cid)
    assert code == 0 and data["text"] == "First half, second half." and data["ended"] == "answered"
    assert not studio.fake.chat_convs[-1].cancelled
    msgs = cli.json("chat", "show", app, cid)[1]["chat"]["messages"]
    assert msgs[-1]["parts"] == [{"t": "text", "text": "First half, second half."}] and msgs[-1]["ended"] == "answered"


def test_a_second_message_to_a_chat_that_is_answering_is_refused(cli, studio, app):
    cid = new(cli, app)
    go = threading.Event()
    studio.fake.turns.append([lambda: go.wait(10), {"type": "text", "text": "Done."}])
    assert cli.json("chat", "say", app, cid, "first", "--no-wait")[0] == 0
    code, data = cli.json("chat", "say", app, cid, "second")
    assert code == 1 and "still answering" in data["error"] and f"chat wait {app} {cid}" in data["error"]
    code, body = studio("POST", f"/api/apps/{app}/chat", {"chat_id": cid, "message": "from the page"})
    assert code == 400 and "still answering" in body["error"]                          # the page gets the same
    go.set()
    assert cli.json("chat", "wait", app, cid)[1]["text"] == "Done."
    users = [m["text"] for m in cli.json("chat", "show", app, cid)[1]["chat"]["messages"] if m["role"] == "user"]
    assert users == ["first"] and len(studio.fake.chat_convs[-1].sent) == 1


MESSAGE = 'He said "go" — then:\n  line two with ăîșțâ ĂÎȘȚÂ\n\tand a tab. '


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
def test_a_message_from_a_file_arrives_unchanged(cli, studio, app, tmp_path, encoding):
    cid = new(cli, app)
    f = tmp_path / "message.txt"
    f.write_bytes(MESSAGE.encode(encoding))
    studio.fake.turns.append("Read it.")
    code, data = cli.json("chat", "say", app, cid, "--file", str(f))
    assert code == 0 and data["text"] == "Read it."
    assert studio.fake.chat_convs[-1].sent[0] == MESSAGE
    assert cli.json("chat", "show", app, cid)[1]["chat"]["messages"][0]["text"] == MESSAGE


def test_a_message_from_stdin_arrives_unchanged(cli, studio, app, monkeypatch):
    cid = new(cli, app)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(MESSAGE.encode("utf-16"))))
    studio.fake.turns.append("Read it.")
    assert cli.json("chat", "say", app, cid, "--file", "-")[0] == 0
    assert studio.fake.chat_convs[-1].sent[0] == MESSAGE


def test_a_message_is_given_once(cli, studio, app, tmp_path):
    cid = new(cli, app)
    code, data = cli.json("chat", "say", app, cid)
    assert code == 1 and "--file" in data["error"]
    code, data = cli.json("chat", "say", app, cid, "text", "--file", str(tmp_path / "missing.txt"))
    assert code == 1 and "once" in data["error"]
    code, data = cli.json("chat", "say", app, cid, "--file", str(tmp_path / "missing.txt"))
    assert code == 1 and "missing.txt" in data["error"]


def _asks(app, cid, wait, got):
    """What the chat's uiagent MCP server does in the middle of a turn on a real Project: Finish needs the user's OK, and
    the tool call waits for it (explore/gate.py)."""
    from uiagent.studio import approvals as AP

    def act():
        try:
            got.append(G.Gate("ask", AP.folder({"id": app}, cid), wait=wait).check("ui_act", "click", "Finish"))
        except G.NeedsApproval as e:
            got.append(e)
    return act


def test_an_approval_is_answered_by_chat_id_while_the_turn_waits(cli, studio, app):
    cid = new(cli, app, "--for-script")
    got = []
    studio.fake.turns.append([{"type": "text", "text": "I need to press Finish. "}, _asks(app, cid, 10, got),
                              {"type": "text", "text": "Pressed it."}])
    code, data = cli.json("chat", "say", app, cid, "make the project")
    assert code == 0 and data["ended"] == "approval" and data["answering"] is True
    [req] = data["approvals"]
    assert "Finish" in req["text"] and data["text"] == "I need to press Finish. "
    code, out, _ = cli("chat", "approvals", app, cid)                  # from a second command
    assert code == 0 and req["id"] in out
    assert [c["answering"] for c in cli.json("chat", "list")[1]["chats"]] == [True]
    code, data = cli.json("chat", "approve", app, cid)
    assert code == 0 and data["request"]["status"] == "approved"
    code, data = cli.json("chat", "wait", app, cid)
    assert code == 0 and data["ended"] == "answered" and data["text"] == "I need to press Finish. Pressed it."
    assert data["approvals"] == [] and got == [req["id"]]
    [part] = [p for p in cli.json("chat", "show", app, cid)[1]["chat"]["messages"][-1]["parts"] if p["t"] == "approval"]
    assert part["request"]["status"] == "approved"                    # what became of it is kept


def test_a_denied_approval_is_a_no_for_the_waiting_agent(cli, studio, app):
    cid = new(cli, app, "--for-script")
    got = []
    studio.fake.turns.append([_asks(app, cid, 10, got), {"type": "text", "text": "I won't press it."}])
    data = cli.json("chat", "say", app, cid, "make the project", "--no-wait")[1]
    assert data["ended"] is None
    code, data = cli.json("chat", "wait", app, cid)
    assert code == 0 and data["ended"] == "approval"
    rid = data["approvals"][0]["id"]
    assert cli.json("chat", "deny", app, cid, rid)[1]["request"]["status"] == "denied"
    assert cli.json("chat", "wait", app, cid)[1]["ended"] == "answered"
    assert isinstance(got[0], G.NeedsApproval) and "said no" in str(got[0])


def test_an_approval_nobody_answers_counts_as_a_no_and_the_chat_says_so(cli, studio, app):
    cid = new(cli, app, "--for-script")
    got = []
    studio.fake.turns.append([_asks(app, cid, 0.5, got), {"type": "text", "text": "No answer, so I stopped."}])
    cli.json("chat", "say", app, cid, "make the project", "--no-wait")
    time.sleep(1.5)                                                    # nobody answers
    code, data = cli.json("chat", "wait", app, cid)
    assert code == 0 and data["ended"] == "answered" and data["approvals"] == []
    assert isinstance(got[0], G.NeedsApproval) and "did not answer" in str(got[0])
    [part] = [p for p in cli.json("chat", "show", app, cid)[1]["chat"]["messages"][-1]["parts"] if p["t"] == "approval"]
    assert part["request"]["status"] == "expired"
    code, data = cli.json("chat", "approve", app, cid, part["request"]["id"])     # too late
    assert code == 1 and "no longer waits" in data["error"]


def test_the_agents_tools_are_told_how_long_to_wait(cli, studio, app):
    seen = []
    factory = studio.httpd.conversation_factory
    studio.httpd.conversation_factory = lambda a, *rest: seen.append(a) or factory(a, *rest)
    cid = new(cli, app)
    studio.fake.turns.append("hi")
    cli("chat", "say", app, cid, "hello")
    assert seen[-1]["mcp_env"]["UIAGENT_APPROVAL_WAIT"] == "300"
    studio("POST", "/api/settings", {"approval_wait": 60})
    cli("chat", "reset", app, cid)
    studio.fake.turns.append("hi")
    cli("chat", "say", app, cid, "hello")
    assert seen[-1]["mcp_env"]["UIAGENT_APPROVAL_WAIT"] == "60"


def test_every_apps_conversations_are_listed_with_their_state(cli, studio, app):
    from .test_studio_chats import answer
    from .test_studio_params import TWO
    other = studio("POST", "/api/apps", {"name": "Other"})[1]["id"]
    plain = new(cli, other)
    scripted = new(cli, app, "--for-script")
    studio.fake.turns += [answer(TWO), "Hello."]
    cli("chat", "say", app, scripted, "Make a project")                  # it now belongs to a Script
    cli("chat", "say", other, plain, "hi")
    fresh = new(cli, app)
    code, data = cli.json("chat", "list")
    assert code == 0
    got = {c["id"]: (c["app"], c["answering"], c["ended"]) for c in data["chats"]}
    assert got == {plain: (other, False, "answered"), scripted: (app, False, "answered"), fresh: (app, False, None)}
    assert all(c["title"] and c["updated"] for c in data["chats"])
    code, out, _ = cli("chat", "list")
    assert code == 0 and scripted in out and plain in out and "Make a project" in out
    assert cli.json("chat", "list", "--script", "x")[0] == 1


def test_a_cancelled_answer_says_so(cli, studio, app):
    cid = new(cli, app)
    working, stopped = threading.Event(), threading.Event()
    studio.fake.turns.append([{"type": "text", "text": "Working"}, working.set, lambda: stopped.wait(10),
                              {"type": "text", "text": " and done"}])
    cli.json("chat", "say", app, cid, "do it", "--no-wait")
    assert working.wait(10)
    assert cli.json("chat", "cancel", app, cid)[1]["running"] is True
    stopped.set()
    code, data = cli.json("chat", "wait", app, cid)
    assert code == 0 and data["ended"] == "cancelled" and data["text"] == "Working"


def test_waiting_with_a_time_limit_returns_what_was_said_so_far(cli, studio, app):
    cid = new(cli, app)
    go = threading.Event()
    studio.fake.turns.append([{"type": "text", "text": "So far"}, lambda: go.wait(10), {"type": "text", "text": "."}])
    cli.json("chat", "say", app, cid, "go", "--no-wait")
    code, data = cli.json("chat", "wait", app, cid, "--timeout", "1")
    assert code == 0 and data["ended"] is None and data["answering"] is True and data["text"] == "So far"
    go.set()
    assert cli.json("chat", "wait", app, cid)[1]["text"] == "So far."


def test_after_an_engine_restart_the_last_answer_is_read_from_disk(studio, app, capsys):
    from .commandline import Cli
    cli = Cli(studio.base, capsys)
    cid, stuck = new(cli, app), new(cli, app)
    go = threading.Event()
    studio.fake.turns += ["Kept on disk.", [{"type": "text", "text": "Half"}, lambda: go.wait(10)]]
    cli("chat", "say", app, cid, "first")
    cli.json("chat", "say", app, stuck, "second", "--no-wait")
    for _ in range(50):                                                  # what was said reaches the disk at once
        if CH.text_of(cli.json("chat", "show", app, stuck)[1]["chat"]["messages"][-1]) == "Half":
            break
        time.sleep(0.1)
    studio.restart()                                                     # the engine stopped in the middle of `stuck`
    cli = Cli(studio.base, capsys)
    try:
        code, data = cli.json("chat", "wait", app, cid)
        assert code == 0 and data["text"] == "Kept on disk." and data["ended"] == "answered"
        code, data = cli.json("chat", "wait", app, stuck)
        assert code == 1 and data["ended"] == "interrupted" and data["text"] == "Half" and "again" in data["error"]
        assert {c["id"]: c["ended"] for c in cli.json("chat", "list")[1]["chats"]}[stuck] == "interrupted"
    finally:
        go.set()


def test_two_conversations_used_in_turn_keep_their_own_history(cli, studio, app):
    one, two = new(cli, app), new(cli, app)
    studio.fake.turns += ["A1", "B1", "A2", "B2"]
    for cid, text in ((one, "a1"), (two, "b1"), (one, "a2"), (two, "b2")):
        assert cli.json("chat", "say", app, cid, text)[0] == 0
    for cid, said in ((one, ["a1", "A1", "a2", "A2"]), (two, ["b1", "B1", "b2", "B2"])):
        msgs = cli.json("chat", "show", app, cid)[1]["chat"]["messages"]
        assert [m.get("text") or m["parts"][0]["text"] for m in msgs] == said
