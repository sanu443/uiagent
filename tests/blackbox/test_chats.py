"""Group "chats": Studio's conversations by id through the engine's API, as AGENT_MANUAL.md promises (API REFERENCE; the routes
of the command `chat`, A CONVERSATION BY ID): listing, creating, renaming, deleting and the errors, with no LLM; and a turn
of a fake `claude` (`Box.fake_claude`, no LLM either) that belongs to the engine: answered, picked up again by the chat's
id, refused while it answers, cancelled, reset. Statuses: 200 done, 400 refused (also a second message to a busy chat),
404 no such app or chat."""
import time

NOBODY = "0123456789ab"


def setup(box) -> str:
    """An app nobody runs (its program does not exist), with "explore this app first?" answered no."""
    app = box.add_app("Chatty", box.dir / "bb-nothing.exe")
    box.api.post(f"/api/apps/{app}/explore-first", {"answer": "no"})
    return app


def test_chats_are_created_listed_renamed_and_deleted(box):
    api = box.api
    app = setup(box)
    cid = api.post(f"/api/apps/{app}/chats", {"provider": "claude", "title": "First"})["id"]
    chats = api.get("/api/chats")["chats"]
    assert [(c["id"], c["app"], c["title"], c["provider"], c["answering"], c["ended"]) for c in chats] == [
        (cid, app, "First", "claude", False, None)]
    renamed = api.post(f"/api/apps/{app}/chats/{cid}", {"title": "Renamed - ăîșț"})
    assert renamed["title"] == "Renamed - ăîșț"
    assert api.get(f"/api/apps/{app}/chats")["chats"][0]["title"] == "Renamed - ăîșț"
    shown = api.get(f"/api/apps/{app}/chats/{cid}")
    assert shown["messages"] == [] and shown["answering"] is False and shown["title"] == "Renamed - ăîșț"
    assert api.get(f"/api/apps/{app}/approvals", query={"chat": cid})["approvals"] == []
    said = api.post(f"/api/apps/{app}/approvals/0123456789", {"chat": cid, "approve": False}, ok=404)   # none waits
    assert "0123456789" in said["error"]
    api.delete(f"/api/apps/{app}/chats/{cid}")
    assert api.get("/api/chats")["chats"] == []
    api.get(f"/api/apps/{app}/chats/{cid}", ok=404)


def test_the_errors_name_what_is_wrong(box):
    """The group's test that must fail: each wrong id, app or provider is refused with its name, and nothing is made."""
    api = box.api
    app = setup(box)
    cid = api.post(f"/api/apps/{app}/chats", {"provider": "claude"})["id"]
    for method, path, body, query in (
            ("GET", f"/api/apps/{app}/chats/{NOBODY}", None, None),
            ("DELETE", f"/api/apps/{app}/chats/{NOBODY}", None, None),
            ("POST", f"/api/apps/{app}/chats/{NOBODY}", {"title": "x"}, None),
            ("GET", f"/api/apps/{app}/approvals", None, {"chat": NOBODY}),
            ("POST", f"/api/apps/{app}/chat", {"chat_id": NOBODY, "message": "hi", "wait": False}, None),
            ("GET", f"/api/apps/{app}/chat/events", None, {"chat": NOBODY})):
        said = api.call(method, path, body, ok=404, query=query)
        assert NOBODY in said["error"], (method, path, said)
    assert "no-such-app" in api.get(f"/api/apps/no-such-app/chats/{cid}", ok=404)["error"]
    assert "nobody" in api.post(f"/api/apps/{app}/chats", {"provider": "nobody"}, ok=404)["error"]
    assert "../x" in api.get(f"/api/apps/{app}/approvals", query={"chat": "../x"}, ok=None)["error"]
    assert [c["id"] for c in api.get("/api/chats")["chats"]] == [cid]


def test_a_turn_is_answered_followed_again_refused_while_busy_cancelled_and_reset(box):
    """A fake claude answers; a slow turn goes on after the request that started it returned (`wait: false`), a second
    message is a 400, a cancel ends it, and `reset` starts the provider's conversation afresh."""
    fake = box.fake_claude("Hello from the fake.")
    api = box.api
    app = setup(box)
    cid = api.post(f"/api/apps/{app}/chats", {"provider": "claude"})["id"]
    events = api.stream("POST", f"/api/apps/{app}/chat", {"chat_id": cid, "message": "First message"})
    assert "Hello from the fake." in "".join(e.get("text", "") for e in events if e["type"] == "text")
    assert events[-1]["type"] == "done" and events[-1]["ended"] == "answered", events[-1]
    assert "First message" in (fake / "inbox.txt").read_text(encoding="utf-8")
    again = api.stream("GET", f"/api/apps/{app}/chat/events", query={"chat": cid})     # picked up by the chat's id
    assert [e["type"] for e in again] == [e["type"] for e in events]
    shown = api.get(f"/api/apps/{app}/chats/{cid}")
    assert [m["role"] for m in shown["messages"]] == ["user", "assistant"]
    assert api.get(f"/api/apps/{app}/chats")["chats"][0]["ended"] == "answered"

    (fake / "delay.txt").write_text("60")
    assert api.post(f"/api/apps/{app}/chat", {"chat_id": cid, "message": "Second message", "wait": False})["ok"]
    assert api.get(f"/api/apps/{app}/chats")["chats"][0]["answering"] is True
    busy = api.post(f"/api/apps/{app}/chat", {"chat_id": cid, "message": "A third one", "wait": False}, ok=400)
    assert "answering" in busy["error"] or "busy" in busy["error"], busy
    start = time.monotonic()
    assert api.post(f"/api/apps/{app}/chat/cancel", {"chat_id": cid})["running"] is True
    ended = api.stream("GET", f"/api/apps/{app}/chat/events", query={"chat": cid})
    assert ended[-1]["ended"] == "cancelled" and time.monotonic() - start < 50, ended[-1]
    listed = api.get(f"/api/apps/{app}/chats")["chats"][0]
    assert (listed["answering"], listed["ended"]) == (False, "cancelled")

    (fake / "delay.txt").unlink()
    api.post(f"/api/apps/{app}/chat/reset", {"chat_id": cid})
    events = api.stream("POST", f"/api/apps/{app}/chat", {"chat_id": cid, "message": "After the reset"})
    assert events[-1]["ended"] == "answered"
    assert not [c for c in (fake / "calls.txt").read_text(encoding="utf-8").splitlines() if "login" in c or "logout" in c]
