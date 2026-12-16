"""`uiagent script ...` (authoring a Script) against Studio's HTTP API, the fake provider and the fake app
(uiagent/commands/script.py): a Script made from a file with no LLM, its revisions, and Test run, repair, Publish."""
import io
import json
from pathlib import Path

import pytest

from .commandline import Cli
from .fakeprovider import FakeProvider
from .scriptapp import projects, typed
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
def cli(studio, capsys):
    return Cli(studio.base, capsys)


@pytest.fixture
def app(studio, dirs):  # noqa: F811
    """An app with an App Model and a playground Project that the running (fake) app shows."""
    a = studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe"})[1]
    (Path(a["model_dir"]) / "index.md").write_text("# Fake\n")
    (dirs / "play").mkdir()
    p = studio("POST", f"/api/apps/{a['id']}/projects", {"path": str(dirs / "play"), "playground": True})[1]
    studio.pc.app = project_app(p["path"])
    studio.fresh = lambda: setattr(studio.pc, "app", project_app(p["path"]))
    return a["id"]


@pytest.fixture
def saved(cli, app, tmp_path):
    """Save a Script from a file: its id."""
    def save(script, *args):
        f = tmp_path / "in.json"
        f.write_text(json.dumps(script), encoding="utf-8")
        code, data = cli.json("script", "save", app, str(f), *args)
        assert code == 0, data
        return data["script"]["id"]
    return save


def test_a_script_is_made_from_a_file_read_edited_and_deleted_without_an_llm(cli, studio, app, saved, tmp_path):
    sid = saved(TWO)
    assert studio.fake.conversations == []
    code, out, _ = cli("script", "list", app)
    assert code == 0 and sid in out and TWO["title"] in out
    code, out, _ = cli("script", "show", app, sid)
    assert code == 0 and "revision 1, not published" in out and "Click Finish" in out and "name='Demo'" in out
    code, out, _ = cli("script", "code", app, sid, "--out", str(tmp_path / "made.py"))
    assert code == 0 and "main(SCRIPT)" in (tmp_path / "made.py").read_text(encoding="utf-8")
    assert "main(SCRIPT)" in cli("script", "code", app, sid)[1]

    f = tmp_path / "edit.json"                                             # read, edit, save again
    assert cli("script", "show", app, sid, "--out", str(f))[0] == 0
    draft = json.loads(f.read_text(encoding="utf-8"))
    draft["title"] = "Proiect nou ăîș"
    f.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    code, data = cli.json("script", "save", app, str(f), "--id", sid)
    assert code == 0 and (data["script"]["id"], data["script"]["revision"]) == (sid, 2)
    assert data["script"]["script"]["title"] == "Proiect nou ăîș"

    assert cli("script", "delete", app, sid)[0] == 0
    code, data = cli.json("script", "show", app, sid)
    assert code == 1 and sid in data["error"]


def test_a_script_is_saved_from_stdin_and_a_broken_one_is_refused(cli, app, tmp_path, monkeypatch):
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(TWO).encode("utf-16"))))
    assert cli.json("script", "save", app, "-")[1]["script"]["revision"] == 1
    f = tmp_path / "bad.json"
    for text, said in (("{", "not valid JSON"), ("[1]", "object"), ('{"title": "x", "steps": [{"do": "fly"}]}', "must be one of")):
        f.write_text(text)
        code, data = cli.json("script", "save", app, str(f))
        assert code == 1 and said in data["error"]
    assert len(cli.json("script", "list", app)[1]["scripts"]) == 1
    code, data = cli.json("script", "save", app, str(tmp_path / "bad.json"), "--id", "nope")
    assert code == 1


def test_comparing_shows_a_change_that_the_steps_text_hides(cli, app, saved):
    """A repair that only corrects a selector: the step's own words ("say") stay the same."""
    def script(button, state="gone"):
        return {"title": "T", "steps": [{"do": "menu", "value": "File > Close"},
                                        {"do": "click", "target": f'window "Save" >> button "{button}"', "say": "Answer No",
                                         "expect": [{"target": 'window "Save"', "state": state}]}]}
    sid = saved(script("Discard"))
    saved(script("No"), "--id", sid)
    diff = cli.json("script", "compare", app, sid, "1", "2")[1]["diff"]
    assert [d["text"] for d in diff if d["op"] == "-"] == ['Answer No  [target: window "Save" >> button "Discard"]']
    assert [d["text"] for d in diff if d["op"] == "+"] == ['Answer No  [target: window "Save" >> button "No"]']
    saved(script("No", "disabled"), "--id", sid)
    out = cli("script", "compare", app, sid, "2", "3")[1]
    assert "- Answer No  [expect: " in out and "disabled" in out and "button" not in out


def test_revisions_are_listed_shown_compared_rolled_back_and_published(cli, studio, app, saved):
    sid = saved(TWO)
    saved(dict(TWO, title="Quick project"), "--id", sid)
    code, out, _ = cli("script", "revisions", app, sid)
    assert code == 0 and [x.split()[0] for x in out.splitlines()] == ["2", "1"]
    assert TWO["title"] in cli("script", "show", app, sid, "--revision", "1")[1]
    code, out, _ = cli("script", "compare", app, sid, "1")
    assert code == 0 and f"- Title: {TWO['title']}" in out and "+ Title: Quick project" in out
    data = cli.json("script", "compare", app, sid, "2", "1")[1]
    assert (data["a"], data["b"]) == (2, 1) and {"op": "+", "text": f"Title: {TWO['title']}"} in data["diff"]

    assert cli.json("script", "publish", app, sid, "--revision", "1")[1]["published"] == 1
    code, data = cli.json("script", "rollback", app, sid, "1")
    assert code == 0 and data["script"]["revision"] == 3 and data["script"]["script"]["title"] == TWO["title"]
    assert data["script"]["published"] == 1                               # a rollback publishes nothing
    assert cli.json("script", "publish", app, sid)[1]["published"] == 3
    [first] = [x for x in cli("script", "revisions", app, sid)[1].splitlines() if x.startswith("3 ")]
    assert "published" in first and "rollback" in first
    assert cli.json("script", "rollback", app, sid, "9")[0] == 1


def test_a_test_run_takes_values_and_a_parameter_file_and_asks_with_the_flag(cli, studio, app, saved, dirs):  # noqa: F811
    sid = saved(TWO)
    cli("params", "create", app, sid, "Lib", "--param", "name=FromFile", "--param", "template=Library")
    code, out, _ = cli("script", "test-run", app, sid, "--set", "author/lib", "--param", "name=Typed")
    assert code == 0 and "PASSED" in out
    assert projects(studio.pc.app) == ["Typed"] and "Library" in typed(studio.pc.app).values()
    code, data = cli.json("script", "test-run", app, sid, "--param", "name")
    assert code == 1 and "NAME=VALUE" in data["error"]
    code, data = cli.json("script", "test-run", app, sid, "--param", "nmae=Typo")      # not dropped silently
    assert code == 1 and "nmae" in data["error"]
    (dirs / "real").mkdir()
    real = studio("POST", f"/api/apps/{app}/projects", {"path": str(dirs / "real")})[1]["id"]
    code, data = cli.json("script", "test-run", app, sid, "--project", real)
    assert code == 2 and data["answer"] == "--real"


def test_a_failed_test_run_is_repaired_and_needs_a_passing_run_before_publish(cli, studio, app, saved):
    sid = saved(BROKEN)
    code, data = cli.json("script", "test-run", app, sid)
    assert code == 1 and data["done"]["failed_step"] == 4                # counted from 0, as in every event
    run = data["done"]["run"]
    studio.fresh()
    assert "FAILED at step 5" in cli("script", "test-run", app, sid)[2]      # for a person: from 1
    code, data = cli.json("script", "repair", app, sid, run)
    cid = data["chat"]["id"]
    assert code == 0 and data["chat"]["script"] == sid and 'button "Create"' in data["chat"]["pending"]
    assert 'button "Create"' in cli("chat", "show", app, cid)[1]           # what waits to be sent

    studio.fake.turns.append(answer(TWO, "The button is Finish."))
    assert cli.json("chat", "say", app, cid, "")[1]["script"]["revision"] == 2
    assert "needs a passing run" in cli("script", "show", app, sid)[1]
    code, data = cli.json("script", "publish", app, sid)
    assert code == 1 and "passing run" in data["error"]
    studio.fresh()                                                        # the failed run left the wizard open
    assert cli("script", "test-run", app, sid)[0] == 0
    assert cli.json("script", "publish", app, sid)[1]["published"] == 2


def test_a_script_with_a_check_nobody_knows_is_refused(cli, app, tmp_path):
    f = tmp_path / "typo.json"
    f.write_text(json.dumps({**TWO, "postcondition": [{"target": "tree", "conut": 99}]}), encoding="utf-8")
    code, data = cli.json("script", "save", app, str(f))
    assert code == 1 and "conut" in data["error"]


def test_a_repair_chat_is_set_up_like_the_scripts_last_chat_unless_told_otherwise(cli, studio, app, saved):
    """The settings' provider (Copilot here) must not take over a Script that Claude wrote."""
    sid = saved(BROKEN)
    run = cli.json("script", "test-run", app, sid)[1]["done"]["run"]

    def repaired(*args):
        code, data = cli.json("script", "repair", app, sid, run, *args)
        assert code == 0, data
        return data["chat"]["provider"], data["chat"]["model"], bool(data["chat"].get("background"))

    assert repaired() == ("copilot", None, False)                          # no one talked about it yet: the settings
    for c in cli.json("chat", "list", app, "--script", sid)[1]["chats"]:     # (the failed Test run made one too)
        assert cli("chat", "delete", app, c["id"])[0] == 0
    assert cli("chat", "new", app, "--script", sid, "--provider", "claude", "--model", "sonnet", "--background",
               "--no-explore")[0] == 0
    assert repaired() == ("claude", "sonnet", True)
    assert repaired("--provider", "claude") == ("claude", "sonnet", True)
    assert repaired("--provider", "copilot") == ("copilot", None, True)      # sonnet is Claude's
    assert "copilot" in cli("script", "repair", app, sid, run, "--provider", "copilot")[1]    # it says who will get the failure


def test_repair_without_an_app_model_says_why(cli, studio, app, saved, dirs):  # noqa: F811
    sid = saved(BROKEN)
    run = cli.json("script", "test-run", app, sid)[1]["done"]["run"]
    [a] = studio("GET", "/api/state")[1]["apps"]
    (Path(a["model_dir"]) / "index.md").unlink()
    code, data = cli.json("script", "repair", app, sid, run)
    assert code == 1 and data["needs_app_model"] and "App Model" in data["error"]
