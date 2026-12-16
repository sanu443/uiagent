"""The headless Author client (uiagent/studio/author.py) against Studio's HTTP API, with the fake provider and the
fake app the Scripts run on (scriptapp.py). Ticket 01 of agent-authored-scripts: a chat that yields a Script draft,
an Approval round trip, a Test run with a failing step, Publish. The client remembers the chat between calls."""
import json

import pytest

from uiagent.explore import gate as G
from uiagent.studio import author

from .fakeprovider import FakeProvider
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_chats import answer
from .test_studio_params import TWO
from .test_studio_projects import PC, Proj, project_app
from .test_studio_repair import BROKEN


@pytest.fixture
def studio(dirs):  # noqa: F811
    s = Proj(FakeProvider(), PC())
    yield s
    s.httpd.shutdown()


@pytest.fixture
def ask(studio, dirs, capsys):  # noqa: F811
    """Run one client command as Claude Code would (`py -m uiagent author ...`): (exit code, printed text)."""
    state = dirs / "author.json"

    def run(*args):
        code = author.main(["--url", studio.base, "--state", str(state), *args])
        return code, capsys.readouterr().out
    return run


def fake_app(studio, dirs):  # noqa: F811
    """A registered app with an App Model and a playground Project that the running (fake) app shows."""
    a = studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe"})[1]
    from pathlib import Path
    (Path(a["model_dir"]) / "index.md").write_text("# Fake\n")
    (Path(a["model_dir"]) / "graph.json").write_text('{"states": {"main": {"title": "Fake"}}}')
    (dirs / "work" / "play").mkdir(parents=True)
    p = studio("POST", f"/api/apps/{a['id']}/projects", {"path": str(dirs / "work" / "play"), "playground": True})[1]
    studio.pc.app = project_app(p["path"])
    return a, p


def test_a_chat_yields_a_script_draft_that_the_client_shows(studio, dirs, ask):  # noqa: F811
    a, p = fake_app(studio, dirs)
    code, out = ask("new", a["id"], "--playground", "--provider", "copilot")
    assert code == 0 and "chat" in out
    [listed] = studio("GET", f"/api/apps/{a['id']}/chats")[1]["chats"]
    chat = studio("GET", f"/api/apps/{a['id']}/chats/{listed['id']}")[1]
    assert chat["provider"] == "copilot" and chat["project"] == p["id"] and "ui_act" in chat["tools"]

    studio.fake.turns.append([{"type": "tool", "id": "t1", "name": "ui_snapshot", "input": {"window": "Fake"},
                               "status": "done"}, {"type": "text", "text": answer(TWO)}])
    code, out = ask("say", "Make a project called Demo")
    assert code == 0
    assert "ui_snapshot" in out and "Here is the Script." in out               # tool line, streamed answer
    assert "Script draft" in out and "revision 1" in out
    assert studio.fake.chat_convs[-1].sent[-1].endswith("Make a project called Demo")

    code, out = ask("script")                                                  # the remembered draft
    assert code == 0 and TWO["title"] in out and "1." in out and "not published" in out


def test_a_new_chat_has_the_provider_of_the_settings(studio, dirs, ask):  # noqa: F811
    a, p = fake_app(studio, dirs)
    studio("POST", "/api/settings", {"provider": "claude"})
    assert "(claude" in ask("new", a["id"])[1]


def test_an_approval_round_trip(studio, dirs, ask):  # noqa: F811
    a, p = fake_app(studio, dirs)
    studio.pc.app = project_app(str(dirs / "work" / "real"))      # a real Project is open: the chat must ask
    opened = []
    factory = studio.httpd.conversation_factory
    studio.httpd.conversation_factory = lambda app, *rest: (opened.append(app), factory(app, *rest))[1]
    ask("new", a["id"], "--provider", "claude")
    studio.fake.turns += ["Looking at the app.", "I need to press Finish."]
    ask("say", "make a project")
    env = opened[-1]["mcp_env"]
    assert env["UIAGENT_SAFETY"] == "ask"
    with pytest.raises(G.NeedsApproval):                          # the chat's MCP server refuses and files a request
        G.Gate("ask", env["UIAGENT_APPROVALS"]).check("ui_act", "click", "Finish")

    code, out = ask("say", "go on")
    assert code == 0 and "Approval needed" in out and "Finish" in out
    code, out = ask("approvals")
    assert "Finish" in out
    code, out = ask("approve")                                    # the only pending one
    assert code == 0 and "approved" in out
    G.Gate("ask", env["UIAGENT_APPROVALS"]).check("ui_act", "click", "Finish")       # now it runs, once
    assert "no pending" in ask("approvals")[1]


def test_a_failing_test_run_shows_expected_and_found_and_goes_into_the_chat(studio, dirs, ask):  # noqa: F811
    a, p = fake_app(studio, dirs)
    ask("new", a["id"], "--playground", "--provider", "claude")
    studio.fake.turns.append(answer(BROKEN))
    ask("say", "Make a project")
    code, out = ask("test-run", "--param", "name=T1")
    assert code == 1
    assert "FAIL   5. Click Create" in out or "FAIL" in out and 'button "Create"' in out
    assert "expected:" in out and "found:" in out and "FAILED at step" in out
    assert "put into Script chat" in out

    studio.fake.turns.append(answer(TWO, "The button is Finish."))
    code, out = ask("say", "")                                    # sends the failure on, as the page does
    sent = studio.fake.chat_convs[-1].sent[-1]
    assert 'button "Create"' in sent and "revision 2" in out
    code, out = ask("publish")                                    # a repair needs a passing run first
    assert code == 1 and "passing run" in out
    studio.pc.app = project_app(p["path"])                        # the failed run left the wizard open
    code, out = ask("test-run", "--param", "name=T2")
    assert code == 0 and "PASSED" in out


def test_publish_and_the_script_shows_published(studio, dirs, ask):  # noqa: F811
    a, p = fake_app(studio, dirs)
    ask("new", a["id"], "--playground")
    studio.fake.turns.append(answer(TWO))
    ask("say", "Make a project")
    assert ask("test-run")[0] == 0
    code, out = ask("publish")
    assert code == 0 and "published revision 1" in out
    assert "published revision 1" in ask("script")[1]
    assert "main(SCRIPT)" in ask("script", "--code")[1]
    published = studio("GET", f"/api/apps/{a['id']}/published")[1]["scripts"]
    assert [x["title"] for x in published] == [TWO["title"]]


def test_studio_not_running_is_said_plainly(dirs, capsys):  # noqa: F811
    code = author.main(["--url", "http://127.0.0.1:9", "--state", str(dirs / "s.json"), "apps"])
    assert code == 1 and "not reachable" in capsys.readouterr().out


def test_a_tool_line_shows_the_input_sent_before_the_tool_finished(studio, dirs, ask):  # noqa: F811
    # ACP (Copilot) sends a tool's input with its first event and only the status and output with the last one
    a, p = fake_app(studio, dirs)
    ask("new", a["id"], "--playground", "--provider", "copilot")
    studio.fake.turns.append([
        {"type": "tool", "id": "t1", "name": "uiagent-ui_act", "input": '{"action": "click", "target": "OK"}',
         "status": "running"},
        {"type": "tool", "id": "t1", "name": "uiagent-ui_act", "status": "failed", "output": "TargetError: no OK"},
        {"type": "text", "text": "No OK button yet."}])
    code, out = ask("say", "press OK")
    [line] = [x for x in out.splitlines() if "[tool failed]" in x]
    assert '"action": "click"' in line and "TargetError" in line


def test_every_author_command_can_answer_in_json(studio, dirs, ask):  # noqa: F811
    a, p = fake_app(studio, dirs)

    def js(*args):
        code, out = ask(*args, "--json")
        return code, json.loads(out)
    assert js("apps") == (0, {"ok": True, "apps": studio("GET", "/api/state")[1]["apps"]})
    assert js("projects", a["id"])[1]["projects"][0]["id"] == p["id"]
    code, d = js("new", a["id"], "--playground", "--provider", "claude")
    assert code == 0 and d["chat"]["project"] == p["id"]
    assert js("status")[1]["chat"] == d["chat"]["id"]
    assert js("use", d["chat"]["id"])[1]["chat"]["id"] == d["chat"]["id"]
    studio.fake.turns += [[{"type": "tool", "id": "t", "name": "ui_find", "input": {}, "status": "done"},
                           {"type": "text", "text": answer(BROKEN)}]]
    code, d = js("say", "Make a project")
    assert code == 0 and "Here is the Script." in d["text"] and d["script"]["revision"] == 1
    assert [e["name"] for e in d["events"] if e["type"] == "tool"] == ["ui_find"]
    assert js("approvals") == (0, {"ok": True, "approvals": []})
    assert js("script")[1]["script"]["revision"] == 1 and "main(SCRIPT)" in js("script", "--code")[1]["code"]
    code, d = js("test-run")
    assert code == 1 and d["ok"] is False and d["done"]["failed_step"]
    assert [s for s in d["steps"] if not s["ok"]][0]["expected"]
    studio.pc.app = project_app(p["path"])
    studio.fake.turns.append(answer(TWO))
    js("say", "")
    code, d = js("publish")
    assert code == 1 and "passing run" in d["error"]
    assert js("test-run")[0] == 0
    assert js("publish")[1]["published"] == 2


def test_a_question_names_its_flag_in_json_and_wrong_usage_is_a_failure(studio, dirs, ask):  # noqa: F811
    a = studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe"})[1]      # no playground
    code, out = ask("script", "--json")
    assert code == 1 and "no current" in json.loads(out)["error"]
    ask("new", a["id"], "--no-explore")
    studio.fake.turns.append(answer(TWO))
    ask("say", "Make a project")
    code, out = ask("test-run", "--json")
    d = json.loads(out)
    assert code == 2 and d["ok"] is False and d["answer"] == "--real" and d["no_playground"]
    with pytest.raises(SystemExit) as e:
        ask("nonsense")
    assert e.value.code == 1


def test_author_starts_the_engine_itself(dirs, monkeypatch, capsys):  # noqa: F811
    from uiagent.commands import main as command

    from .test_engine import free_port
    monkeypatch.setenv("UIAGENT_STUDIO_PORT", str(free_port()))
    monkeypatch.delenv("UIAGENT_STUDIO_URL", raising=False)
    try:
        assert author.main(["status"]) == 0 and command(["engine", "status"]) == 0
        assert "not running" in capsys.readouterr().out             # what it remembers needs no engine
        assert author.main(["apps"]) == 0
        assert "started the Studio engine" in capsys.readouterr().err
    finally:
        command(["engine", "stop", "--force"])
