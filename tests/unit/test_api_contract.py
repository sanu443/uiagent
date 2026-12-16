"""The HTTP API's contract (docs/api.md, ADR 0005): the engine says which API version it serves, and every refusal that
asks something is a 409 question in one shape: `error` (the text), `asks` (the key naming the question, also present
in the body with its data) and `answer_with` (the request field that answers it; null when no field does).

The questions one route asks are checked here; the others are checked where their route is tested
(test_studio_runs, _repair, _projects, _exchange), all through `question()` below.
"""
import re
import urllib.request
from pathlib import Path

import pytest

from .test_studio import call, dirs, server  # noqa: F401 - fixtures

ROOT = Path(__file__).resolve().parents[2]

# The spec's list (.scratch/http-api/spec.md, "Contract"): question key -> the request field that answers it.
EXPECTED = {
    "danger": "confirm",
    "project_open": "switch",
    "no_playground": "confirm_real",
    "real_project": "confirm_real",
    "already_open": "new_instance",          # "use_open" when the body says user_desktop
    "explore_first": "explore",
    "needs_app": "app_path",
    "needs_project": "project_path",
    "needs_app_model": None,
    "connected": "again",
    "in_use": "force",
}


def question(body: dict, key: str) -> dict:
    """`body` is the 409 question `key` in the documented shape; returns it."""
    assert isinstance(body.get("error"), str) and body["error"], body
    assert body.get("asks") == key and key in body, body
    want = "use_open" if key == "already_open" and body.get("user_desktop") else EXPECTED[key]
    assert body.get("answer_with") == want, body
    return body


def documented() -> dict:
    """The question table of docs/api.md: `key` -> answer field (None for "none")."""
    text = (ROOT / "docs" / "api.md").read_text(encoding="utf-8")
    table = text.split("\n## Questions", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| `(\w+)` \| (.+?) \| (`(\w+)`|none)", table, flags=re.M)
    return {key: field or None for key, _, _, field in rows}


def test_state_and_engine_report_the_api_version(server):  # noqa: F811
    assert call(server, "GET", "/api/state")[1]["api"] == 1
    assert call(server, "GET", "/api/engine")[1]["api"] == 1


def test_the_questions_are_the_documented_ones():
    from uiagent.studio import api
    assert documented() == EXPECTED
    assert {k: q.answer for k, q in api.QUESTIONS.items()} == EXPECTED


def test_a_409_without_a_known_question_is_left_as_it_was():
    from uiagent.studio import api
    assert api.question({"error": "x"}) == {"error": "x"}


def test_a_stop_while_a_window_is_open_asks_for_force(server):  # noqa: F811
    window = urllib.request.urlopen(urllib.request.Request(server + "/api/engine",
                                                           headers={"Accept": "text/event-stream"}), timeout=30)
    try:
        assert window.readline().startswith(b"data: ")           # the page's window is counted from here on
        code, body = call(server, "POST", "/api/engine/stop", {})
        assert code == 409 and question(body, "in_use")["windows"] == 1
    finally:
        window.close()


def test_already_connected_asks_for_again(server, monkeypatch):  # noqa: F811
    from uiagent.studio import providers as P
    monkeypatch.setattr(P, "status", lambda *a, **k: {"connected": True, "account": "octo", "host": "https://github.com"})
    code, body = call(server, "POST", "/api/providers/copilot/connect", {})
    assert code == 409 and question(body, "connected")["answer"] == "--again"     # the CLI's flag stays


@pytest.mark.parametrize("users", [True, False], ids=["user-desktop", "hidden-desktop"])
def test_an_app_already_open_asks_for_use_open_or_new_instance(server, monkeypatch, users):  # noqa: F811
    from uiagent import background as B
    from uiagent.studio import runs as R
    a = call(server, "POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe"})[1]
    monkeypatch.setattr(B, "hidden", lambda: not users)
    if users:
        monkeypatch.setattr(R, "guard", lambda app, use_open: (_ for _ in ()).throw(R.UsersApp("Fake is open on your desktop")))
    else:
        monkeypatch.setattr(B, "check_open", lambda app, new: (_ for _ in ()).throw(B.AlreadyOpen("Fake is open on your desktop")))
    code, body = call(server, "POST", f"/api/apps/{a['id']}/script/run", {"path": "x.py"})
    assert code == 409 and question(body, "already_open").get("user_desktop", False) is users


def test_every_route_says_where_and_which_process_an_already_open_app_is(server, monkeypatch):  # noqa: F811
    """One already-open fact for a background run: the desktop, the process and its pid (background.open_elsewhere),
    also when an Exploration asks (a Script file run: test_studio_operations)."""
    from uiagent import background as B
    a = call(server, "POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe"})[1]
    monkeypatch.setattr(B, "hidden", lambda: True)
    monkeypatch.setattr(B, "here", lambda: "uiagent-test")
    monkeypatch.setattr(B, "name", lambda: "uiagent-test")
    monkeypatch.setattr(B, "open_on", lambda app: {B.USER_DESKTOP: {"process": "fake.exe", "pid": 42}})
    fact = "Fake is already open on your desktop (fake.exe, pid 42), so it was not started in the background"
    job = call(server, "POST", f"/api/apps/{a['id']}/explore", {"mode": "survey"})[1]["job"]
    code, body = call(server, "POST", f"/api/apps/{a['id']}/jobs/{job['id']}/start", {})
    assert code == 409 and question(body, "already_open")["error"].startswith(fact)
