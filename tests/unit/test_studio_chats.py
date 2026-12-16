"""Script chats through the Studio HTTP API with a fake provider (tests/unit/fakeprovider.py).

Ticket 04: New script opens a chat whose agent answer becomes a Script draft; chats live on disk per Script and
survive a restart (the earlier turns are sent again). Ticket 05: every agent change is a draft revision; roll
back, compare, Publish. Ticket 10: long chats are condensed for the provider; the full transcript stays.
"""
import json
import threading
import time
from http.server import ThreadingHTTPServer

import pytest

from .fakeprovider import FakeProvider
from .test_studio import call, dirs  # noqa: F401 - fixture
from .test_studio_scripts import CREATE, events


def answer(script: dict, before: str = "Here is the Script.") -> str:
    """An agent answer carrying a Script the way the brief asks: one fenced uiagent-script JSON block."""
    return f"{before}\n\n```uiagent-script\n{json.dumps(script, indent=1)}\n```\n\nRun it when ready."


class Studio:
    """Studio servers on free ports sharing one fake provider; `restart()` starts a fresh server (new CLI
    conversations, same files on disk), as closing and reopening Studio does."""

    def __init__(self, fake):
        self.fake, self.httpd, self.base = fake, None, None
        self.restart()

    def restart(self):
        from uiagent.studio.server import Conversations, Handler
        if self.httpd:
            self.httpd.conversations.close_all()
            self.httpd.shutdown()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.conversation_factory = self.fake.factory
        self.httpd.conversations = Conversations()
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def __call__(self, method, path, body=None, headers=None):
        return call(self.base, method, path, body, headers)

    def say(self, app_id, chat_id, message):
        code, stream = self("POST", f"/api/apps/{app_id}/chat", {"chat_id": chat_id, "message": message})
        assert code == 200, stream
        return events(stream)


@pytest.fixture
def studio(dirs):  # noqa: F811
    fake = FakeProvider()
    s = Studio(fake)
    yield s
    s.httpd.shutdown()


def new_app(studio):
    return studio("POST", "/api/apps", {"name": "Fake"})[1]


# ------------------------------------------------------------------------------------------- ticket 04

def test_new_script_chat_turns_the_agent_answer_into_a_titled_draft(studio):
    a = new_app(studio)
    studio.fake.turns = [answer(CREATE)]
    code, chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude"})
    assert code == 200 and chat["script"] is None and chat["messages"] == []
    evs = studio.say(a["id"], chat["id"], "Make a new project called whatever I say")
    [made] = [e for e in evs if e["type"] == "script"]
    assert made["title"] == "Create a project" and made["created"] is True and evs[-1]["type"] == "done"

    scripts = studio("GET", f"/api/apps/{a['id']}/scripts")[1]["scripts"]
    assert [(s["id"], s["title"], s["status"]) for s in scripts] == [(made["id"], "Create a project", "draft")]
    got = studio("GET", f"/api/apps/{a['id']}/scripts/{made['id']}")[1]
    assert got["steps_text"][:3] == ["Choose File > New Project...", "Wait for New Project", "Type {name} into Name"]
    # the chat now belongs to the Script: listed under it, no longer among the app's own chats
    assert [c["id"] for c in studio("GET", f"/api/apps/{a['id']}/scripts/{made['id']}/chats")[1]["chats"]] == [chat["id"]]
    assert studio("GET", f"/api/apps/{a['id']}/chats")[1]["chats"] == []
    # the brief the agent got asks for that block, not Python
    assert "```uiagent-script" in studio.fake.conversations[0].system


def test_an_answer_with_a_broken_script_saves_nothing_and_says_why(studio):
    a = new_app(studio)
    studio.fake.turns = [answer(dict(CREATE, steps=[{"do": "fly"}])), "Just a question back: which name?"]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {})[1]
    evs = studio.say(a["id"], chat["id"], "Make a project")
    [bad] = [e for e in evs if e["type"] == "script_error"]
    assert "do" in bad["error"] and studio("GET", f"/api/apps/{a['id']}/scripts")[1]["scripts"] == []
    evs = studio.say(a["id"], chat["id"], "Call it Alpha")            # a plain answer is not a Script
    assert not [e for e in evs if e["type"].startswith("script")]


def test_chat_survives_a_restart_and_the_next_message_sends_the_earlier_turns(studio):
    a = new_app(studio)
    studio.fake.turns = [
        [{"type": "tool", "id": "t1", "name": "ui_snapshot", "input": "{}", "status": "running"},
         {"type": "tool", "id": "t1", "status": "done", "output": "window Main"},
         {"type": "text", "text": "Which project name should it use?"}],
        answer(CREATE), "Done: the name is a Parameter."]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude", "model": "haiku"})[1]
    studio.say(a["id"], chat["id"], "Automate making a project in the fake app")
    studio.say(a["id"], chat["id"], "Ask me the name each time")
    assert len(studio.fake.chat_convs) == 1                         # warm: one CLI conversation for both turns

    studio.restart()
    got = studio("GET", f"/api/apps/{a['id']}/chats/{chat['id']}")[1]
    assert [m["role"] for m in got["messages"]] == ["user", "assistant"] * 2
    assert (got["provider"], got["model"]) == ("claude", "haiku")
    tool = got["messages"][1]["parts"][0]
    assert (tool["t"], tool["name"], tool["status"], tool["output"]) == ("tool", "ui_snapshot", "done", "window Main")

    studio.say(a["id"], chat["id"], "Thanks, one more check")
    resumed = studio.fake.chat_convs[-1]
    assert len(studio.fake.chat_convs) == 2 and len(resumed.sent) == 1
    sent = resumed.sent[0]
    for earlier in ("Automate making a project in the fake app", "Which project name should it use?",
                    "Ask me the name each time", "ui_snapshot", "Thanks, one more check"):
        assert earlier in sent
    assert sent.index("Automate making") < sent.index("Ask me the name") < sent.index("Thanks, one more")


def test_a_script_can_hold_several_chats_and_each_revises_it(studio):
    a = new_app(studio)
    renamed = dict(CREATE, title="Create a named project")
    studio.fake.turns = [answer(CREATE), "It types the name into Name, then presses Finish.", answer(renamed)]
    first = studio("POST", f"/api/apps/{a['id']}/chats", {})[1]
    sid = [e for e in studio.say(a["id"], first["id"], "Make a project") if e["type"] == "script"][0]["id"]

    asking = studio("POST", f"/api/apps/{a['id']}/chats", {"script": sid})[1]
    assert asking["script"] == sid
    studio.say(a["id"], asking["id"], "What does step 3 do?")
    # a chat on an existing Script shows the agent that Script with the message
    assert '"title": "Create a project"' in studio.fake.chat_convs[-1].sent[0]
    fixing = studio("POST", f"/api/apps/{a['id']}/chats", {"script": sid})[1]
    evs = studio.say(a["id"], fixing["id"], "Give it a clearer title")
    [made] = [e for e in evs if e["type"] == "script"]
    assert (made["id"], made["created"], made["title"]) == (sid, False, "Create a named project")

    chats = studio("GET", f"/api/apps/{a['id']}/scripts/{sid}/chats")[1]["chats"]
    assert {c["id"] for c in chats} == {first["id"], asking["id"], fixing["id"]}
    assert studio("GET", f"/api/apps/{a['id']}/scripts/{sid}")[1]["script"]["title"] == "Create a named project"
    assert studio("DELETE", f"/api/apps/{a['id']}/chats/{asking['id']}")[0] == 200
    assert len(studio("GET", f"/api/apps/{a['id']}/scripts/{sid}/chats")[1]["chats"]) == 2
    assert studio("GET", f"/api/apps/{a['id']}/chats/{asking['id']}")[0] == 404
    assert studio("GET", f"/api/apps/{a['id']}/chats/..%5Capps")[0] in (400, 404)


# ------------------------------------------------------------------------------------------- ticket 05

def _two_drafts(studio):
    a = new_app(studio)
    second = dict(CREATE, title="Create a project and check it",
                  steps=CREATE["steps"] + [{"do": "expect", "target": 'treeitem "${name}"', "say": "Check the tree"}])
    studio.fake.turns = [answer(CREATE), answer(second, "I added a check at the end.")]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {})[1]
    sid = [e for e in studio.say(a["id"], chat["id"], "Make a project") if e["type"] == "script"][0]["id"]
    [made] = [e for e in studio.say(a["id"], chat["id"], "Also check it is there") if e["type"] == "script"]
    return a, sid, chat, made


def test_two_agent_turns_make_two_revisions_and_rollback_restores_the_first(studio):
    a, sid, chat, made = _two_drafts(studio)
    url = f"/api/apps/{a['id']}/scripts/{sid}"
    assert made["revision"] == 2
    revs = studio("GET", f"{url}/revisions")[1]["revisions"]
    assert [(r["revision"], r["source"], r["chat"], r["title"]) for r in revs] == [
        (2, "agent", chat["id"], "Create a project and check it"), (1, "agent", chat["id"], "Create a project")]
    assert len(studio("GET", url)[1]["steps_text"]) == 7

    code, diff = studio("GET", f"{url}/compare?a=1&b=2")
    assert code == 200
    assert {"op": "+", "text": "Check the tree"} in diff["diff"]
    assert {"op": "-", "text": "Title: Create a project"} in diff["diff"]
    assert {"op": " ", "text": "Type {name} into Name"} in diff["diff"]
    one = studio("GET", f"{url}/revisions/1")[1]
    assert one["script"]["title"] == "Create a project" and len(one["steps_text"]) == 6

    code, back = studio("POST", f"{url}/rollback", {"revision": 1})
    assert code == 200 and back["revision"] == 3
    assert back["script"]["title"] == "Create a project" and back["steps_text"] == one["steps_text"]
    assert studio("GET", f"{url}/revisions")[1]["revisions"][0] == {
        **studio("GET", f"{url}/revisions")[1]["revisions"][0], "revision": 3, "source": "rollback", "from": 1}
    # a user save is a revision too; the Parameter file is not
    studio("POST", f"{url}/values", {"values": {"name": "X"}})
    assert studio("POST", url, {"script": dict(CREATE, title="By hand")})[1]["revision"] == 4
    assert studio("POST", f"{url}/rollback", {"revision": 9})[0] == 404


def test_publish_marks_one_revision_and_later_drafts_do_not_change_it(studio):
    a, sid, chat, _ = _two_drafts(studio)
    url = f"/api/apps/{a['id']}/scripts/{sid}"
    assert studio("GET", f"{url}/published")[0] == 404                   # nothing published yet
    assert studio("GET", url)[1]["published"] is None
    code, r = studio("POST", f"{url}/publish", {"revision": 1})
    assert code == 200 and r["published"] == 1

    studio.fake.turns = [answer(dict(CREATE, title="Third draft"))]
    studio.say(a["id"], chat["id"], "Rename it")
    assert studio("GET", url)[1]["script"]["title"] == "Third draft"      # the Author sees the newest draft
    pub = studio("GET", f"{url}/published")[1]
    assert (pub["revision"], pub["script"]["title"]) == (1, "Create a project")
    [listed] = studio("GET", f"/api/apps/{a['id']}/scripts")[1]["scripts"]
    assert listed["published"] == 1 and listed["revision"] == 3
    assert [r["revision"] for r in studio("GET", f"{url}/revisions")[1]["revisions"] if r["published"]] == [1]

    assert studio("POST", f"{url}/publish", {})[1]["published"] == 3        # no revision: the current draft
    assert studio("GET", f"{url}/published")[1]["script"]["title"] == "Third draft"
    assert studio("POST", f"{url}/publish", {"revision": 7})[0] == 404
    assert studio("POST", f"{url}/publish", {}, {"X-Studio": ""})[0] == 403


# ------------------------------------------------------------------------------------------- ticket 10

def test_a_long_chat_sends_the_summary_and_recent_turns_and_keeps_the_full_transcript(studio):
    a = new_app(studio)
    assert studio("POST", "/api/settings", {"chat_context_chars": 1500})[0] == 200
    big = "X" * 5000                                                    # a large tool output
    studio.fake.turns = [
        [{"type": "tool", "id": "s1", "name": "ui_snapshot", "input": "{}", "status": "done", "output": big},
         {"type": "text", "text": "OLDEST-ANSWER " + "a" * 200}]] + \
        [f"ANSWER-{i} " + "b" * 200 for i in range(2, 6)]
    studio.fake.summary = "SUMMARY: the user wants a project wizard Script; name is a Parameter."
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {})[1]
    for i in range(1, 6):
        studio.say(a["id"], chat["id"], f"QUESTION-{i} " + "q" * 200)
    summarised = [c for c in studio.fake.conversations if c not in studio.fake.chat_convs]
    assert summarised and "QUESTION-1" in summarised[0].sent[0]         # one summarise call on the provider
    assert big not in summarised[0].sent[0] and "more characters" in summarised[0].sent[0]

    studio.fake.turns = ["LAST-ANSWER"]
    studio.say(a["id"], chat["id"], "QUESTION-6")
    sent = studio.fake.chat_convs[-1].sent[0]                            # a fresh conversation after condensing
    assert "SUMMARY: the user wants a project wizard Script" in sent
    assert "QUESTION-5" in sent and "ANSWER-5" in sent and "QUESTION-6" in sent
    assert "QUESTION-1" not in sent and "OLDEST-ANSWER" not in sent and big not in sent
    assert len(sent) < 1500 + 400

    got = studio("GET", f"/api/apps/{a['id']}/chats/{chat['id']}")[1]
    texts = [m.get("text") or "".join(p.get("text", "") for p in m["parts"]) for m in got["messages"]]
    assert len(got["messages"]) == 12 and texts[0].startswith("QUESTION-1") and texts[-1] == "LAST-ANSWER"
    assert got["messages"][1]["parts"][0]["output"] == big                # the transcript keeps everything
    assert got["summary"]["text"].startswith("SUMMARY:") and 0 < got["summary"]["upto"] < 12


def test_resending_shortens_large_tool_outputs(studio):
    a = new_app(studio)
    big = "Y" * 5000
    studio.fake.turns = [[{"type": "tool", "id": "s1", "name": "ui_snapshot", "input": "{}", "status": "done",
                           "output": big}, {"type": "text", "text": "Seen."}], "ok"]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {})[1]
    studio.say(a["id"], chat["id"], "Look at the app")
    studio.restart()
    studio.say(a["id"], chat["id"], "Go on")
    sent = studio.fake.chat_convs[-1].sent[0]
    assert "ui_snapshot" in sent and "Y" * 300 in sent and big not in sent and "more characters" in sent


def test_a_turn_is_on_disk_while_it_runs_so_a_killed_turn_keeps_what_the_agent_did(studio):
    a = new_app(studio)
    seen = {}

    def look():                     # Studio (or the provider) killed right here would leave this on disk
        seen["chat"] = studio("GET", f"/api/apps/{a['id']}/chats/{chat['id']}")[1]
    studio.fake.turns = [[{"type": "tool", "id": "t1", "name": "ui_attach", "input": "{}", "status": "running"},
                          {"type": "tool", "id": "t1", "status": "done", "output": "attached"},
                          {"type": "text", "text": "Attached to the app."}, look,
                          {"type": "text", "text": " Done."}]]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "copilot"})[1]
    studio.say(a["id"], chat["id"], "Look at the app")
    parts = seen["chat"]["messages"][1]["parts"]
    assert parts[0]["name"] == "ui_attach" and parts[0]["output"] == "attached"


def test_what_the_user_changes_while_the_agent_answers_is_kept(studio):
    a = new_app(studio)
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude"})[1]
    url = f"/api/apps/{a['id']}/chats/{chat['id']}"
    studio.fake.turns = [[lambda: studio("POST", url, {"title": "My title", "model": "opus"}), {"type": "text", "text": "Hi."}]]
    studio.say(a["id"], chat["id"], "hello")
    now = studio("GET", url)[1]
    assert (now["title"], now["model"], len(now["messages"])) == ("My title", "opus", 2)


def test_a_chat_deleted_while_the_agent_answers_stays_deleted(studio):
    a = new_app(studio)
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude"})[1]
    url = f"/api/apps/{a['id']}/chats/{chat['id']}"
    studio.fake.turns = [[lambda: studio("DELETE", url), {"type": "text", "text": answer(CREATE)}]]
    studio.say(a["id"], chat["id"], "hello")
    assert studio("GET", url)[0] == 404 and studio("GET", f"/api/apps/{a['id']}/scripts")[1]["scripts"] == []


def test_chats_of_the_same_second_are_listed_last_saved_first(studio, monkeypatch):
    from uiagent.studio import chats as CH
    monkeypatch.setattr(CH, "_now", lambda: "2026-12-16 10:00:00")
    a = new_app(studio)
    ids = []
    for _ in range(4):
        ids.append(studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude"})[1]["id"])
        time.sleep(0.02)
    assert [c["id"] for c in studio("GET", f"/api/apps/{a['id']}/chats")[1]["chats"]] == ids[::-1]


def test_a_new_script_chat_on_a_project_may_act_like_the_commands_one(studio, tmp_path):
    """`POST .../chats` with `project` ("New script" on a Project) and no `tools` gets the tools that act, as `chat new
    --project/--playground` does; a plain chat keeps the settings' reading tools, and `tools` given always wins. Found by
    the black-box LLM group (http-api 08): an API client's playground chat could not try a single step."""
    a = new_app(studio)
    (tmp_path / "play").mkdir()
    proj = studio("POST", f"/api/apps/{a['id']}/projects", {"path": str(tmp_path / "play"), "playground": True})[1]
    acting = {t["name"] for t in studio("GET", "/api/tools")[1]["tools"] if t["kind"] == "act"}
    on_project = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude", "project": proj["id"]})[1]
    plain = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude"})[1]
    chosen = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude", "project": proj["id"],
                                                           "tools": ["ui_snapshot"]})[1]
    assert acting and acting <= set(on_project["tools"])
    assert not acting & set(plain["tools"])
    assert chosen["tools"] == ["ui_snapshot"]
